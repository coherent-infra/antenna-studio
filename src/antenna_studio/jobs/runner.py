"""Run builds and tunes in a worker process.

A :class:`JobRunner` queues jobs and runs one at a time (AEDT handles one session per licence
seat well; two at once fight over files and licences). Each job runs in its own process, so a
long solve never blocks the caller, and sends :class:`Event` objects back over a queue: ``started``,
``log`` (every message the run logs), then one of ``finished`` (with the run's summary),
``failed`` or ``cancelled``.

Cancel is cooperative first: the worker checks a flag before each solve and stops cleanly, which
closes AEDT. A job that does not stop within ``grace_s`` (a solve can take minutes) is
terminated; AEDT may then leave a server process behind (``antenna-studio doctor`` lists them).

The caller drives the runner by calling :meth:`JobRunner.poll` (a GUI timer, or a loop): it moves
events from the worker into each job's list, starts the next queued job, and enforces cancels.
"""

from __future__ import annotations

import enum
import itertools
import logging
import multiprocessing as mp
import queue
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from multiprocessing.context import SpawnProcess
from multiprocessing.queues import Queue
from multiprocessing.synchronize import Event as MpEvent
from typing import Any

log = logging.getLogger(__name__)
PKG_LOGGER = "antenna_studio"
_ctx = mp.get_context("spawn")  # the same on every OS; fork is unsafe with AEDT's gRPC threads


class JobState(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    FINISHED = "finished"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def done(self) -> bool:
        return self in (JobState.FINISHED, JobState.FAILED, JobState.CANCELLED)


@dataclass(frozen=True)
class Event:
    job_id: int
    kind: str  # started, log, finished, failed, cancelled
    message: str = ""
    data: Any = None
    time: float = field(default_factory=time.time)


# ------------------------------------------------------------------ worker side
class _QueueHandler(logging.Handler):
    def __init__(self, job_id: int, q: Queue[Event]) -> None:
        super().__init__(logging.INFO)
        self.job_id, self.q = job_id, q

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.q.put(Event(self.job_id, "log", record.getMessage(), {"level": record.levelname}))
        except Exception:  # a closed queue must not end the run
            self.handleError(record)


def run_build(request: Any, settings: Any, mode: str, stop: Callable[[], bool], **kw: Any) -> Any:
    """Job target for ``workflows.run``: returns the run's summary."""
    from antenna_studio import workflows

    return workflows.run(request, settings, mode=mode, stop=stop, **kw).summary()


def run_spec(spec_path: Any, settings: Any, mode: str, stop: Callable[[], bool], **kw: Any) -> Any:
    """Job target for ``workflows.run_custom`` (a custom antenna specification): returns the run's summary."""
    from antenna_studio import workflows

    return workflows.run_custom(spec_path, settings, mode=mode, stop=stop, **kw).summary()


def run_project(request: Any, settings: Any, stop: Callable[[], bool], **kw: Any) -> Any:
    """Job target for ``workflows.run_project``: returns the run's summary."""
    from antenna_studio import workflows

    return workflows.run_project(request, settings, stop=stop, **kw).summary()


def _worker(
    job_id: int,
    target: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    q: Queue[Event],
    cancel: MpEvent,
) -> None:
    pkg = logging.getLogger(PKG_LOGGER)
    pkg.addHandler(_QueueHandler(job_id, q))
    pkg.setLevel(logging.INFO)
    q.put(Event(job_id, "started"))
    try:
        data = target(*args, stop=cancel.is_set, **kwargs)
    except BaseException as e:
        from antenna_studio.core.errors import AntennaStudioError, RunCancelledError

        if isinstance(e, RunCancelledError) or (isinstance(e, KeyboardInterrupt) and cancel.is_set()):
            q.put(Event(job_id, "cancelled", str(e) or "cancelled"))
        elif isinstance(e, AntennaStudioError):
            q.put(Event(job_id, "failed", str(e)))
        else:
            q.put(Event(job_id, "failed", f"{type(e).__name__}: {e}", traceback.format_exc()))
    else:
        q.put(Event(job_id, "finished", "", data))


# ------------------------------------------------------------------ caller side
@dataclass
class Job:
    id: int
    label: str
    target: Callable[..., Any]
    args: tuple[Any, ...]
    kwargs: dict[str, Any]
    state: JobState = JobState.QUEUED
    events: list[Event] = field(default_factory=list)
    result: Any = None
    error: str = ""
    _process: SpawnProcess | None = field(default=None, repr=False)
    _cancel: MpEvent | None = field(default=None, repr=False)
    _cancel_at: float | None = field(default=None, repr=False)

    @property
    def log(self) -> list[str]:
        return [e.message for e in self.events if e.kind == "log"]


class JobRunner:
    def __init__(self, grace_s: float = 300.0, on_event: Callable[[Event], None] | None = None) -> None:
        self.grace_s = grace_s
        self.on_event = on_event
        self.jobs: dict[int, Job] = {}
        self._ids = itertools.count(1)
        self._queue: Queue[Event] = _ctx.Queue()

    def submit(self, target: Callable[..., Any], *args: Any, label: str = "", **kwargs: Any) -> Job:
        """Queue ``target(*args, stop=..., **kwargs)``. ``target`` must be importable by name (a module-level
        function) and its arguments picklable, since it runs in a new process."""
        job = Job(next(self._ids), label or getattr(target, "__name__", "job"), target, args, kwargs)
        self.jobs[job.id] = job
        self.poll()
        return job

    def cancel(self, job_id: int) -> None:
        job = self.jobs[job_id]
        if job.state is JobState.QUEUED:
            self._finish(job, Event(job.id, "cancelled", "cancelled before it started"))
        elif job.state is JobState.RUNNING and job._cancel is not None and job._cancel_at is None:
            job._cancel.set()
            job._cancel_at = time.time()
            log.info("job %d: cancel requested; it stops before its next solve", job.id)

    @property
    def running(self) -> Job | None:
        return next((j for j in self.jobs.values() if j.state is JobState.RUNNING), None)

    @property
    def busy(self) -> bool:
        return any(not j.state.done for j in self.jobs.values())

    def poll(self, timeout: float = 0.0) -> list[Event]:
        """Collect events (waiting up to ``timeout`` s for the first), start the next job, enforce cancels."""
        got: list[Event] = []
        deadline = time.time() + timeout
        while True:
            try:
                wait = max(0.0, deadline - time.time())
                ev = self._queue.get(timeout=wait) if wait > 0 and not got else self._queue.get_nowait()
            except queue.Empty:
                break
            got.append(ev)
            self._apply(ev)
        job = self.running
        if job is not None and job._process is not None and not job._process.is_alive():
            self._drain_after_exit(job, got)
        if job is not None and job._cancel_at is not None and time.time() - job._cancel_at > self.grace_s:
            self._kill(job)
        if self.running is None:
            nxt = next((j for j in self.jobs.values() if j.state is JobState.QUEUED), None)
            if nxt is not None:
                self._start(nxt)
        return got

    def wait(self, job_id: int, timeout: float | None = None) -> Job:
        """Block until the job is done (for scripts and tests; a GUI calls :meth:`poll` from a timer)."""
        end = None if timeout is None else time.time() + timeout
        job = self.jobs[job_id]
        while not job.state.done:
            if end is not None and time.time() > end:
                raise TimeoutError(f"job {job_id} still {job.state.value} after {timeout} s")
            self.poll(timeout=0.2)
        return job

    def shutdown(self) -> None:
        """Cancel everything; terminate a running job that does not stop within the grace period."""
        for j in list(self.jobs.values()):
            if not j.state.done:
                self.cancel(j.id)
        end = time.time() + self.grace_s
        while self.running is not None and time.time() < end:
            self.poll(timeout=0.2)
        if (job := self.running) is not None:
            self._kill(job)

    # ---------------------------------------------------------------- internals
    def _start(self, job: Job) -> None:
        job._cancel = _ctx.Event()
        job._process = _ctx.Process(
            target=_worker,
            args=(job.id, job.target, job.args, job.kwargs, self._queue, job._cancel),
            name=f"antenna-studio-job-{job.id}",
            daemon=False,  # AEDT itself starts child processes; a daemon may not
        )
        job.state = JobState.RUNNING
        try:
            job._process.start()
        except Exception as e:  # the worker process could not be created: fail the job, do not hang
            job._process = None
            log.error("job %d (%s) could not start its worker process: %s", job.id, job.label, e)
            self._finish(job, Event(job.id, "failed", f"could not start the run's worker process: {e}"))
            return
        log.info("job %d (%s) started in process %s", job.id, job.label, job._process.pid)

    def _apply(self, ev: Event) -> None:
        job = self.jobs.get(ev.job_id)
        if job is None:
            return
        if ev.kind in ("finished", "failed", "cancelled"):
            self._finish(job, ev)
            return
        job.events.append(ev)
        if self.on_event is not None:
            self.on_event(ev)

    def _finish(self, job: Job, ev: Event) -> None:
        if job.state.done:
            return
        job.state = {"finished": JobState.FINISHED, "failed": JobState.FAILED}.get(ev.kind, JobState.CANCELLED)
        if ev.kind == "finished":
            job.result = ev.data
        else:
            job.error = ev.message
        job.events.append(ev)
        if job._process is not None:
            job._process.join(timeout=30)
        if self.on_event is not None:
            self.on_event(ev)

    def _drain_after_exit(self, job: Job, got: list[Event]) -> None:
        """The worker exited: read what it sent last, or record that it died without a word."""
        end = time.time() + 2.0
        while not job.state.done and time.time() < end:
            try:
                ev = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            got.append(ev)
            self._apply(ev)
        if not job.state.done:
            code = job._process.exitcode if job._process else None
            self._finish(job, Event(job.id, "failed", f"the worker process ended unexpectedly (exit code {code})"))

    def _kill(self, job: Job) -> None:
        if job._process is not None and job._process.is_alive():
            log.warning("job %d did not stop within %.0f s; terminating it", job.id, self.grace_s)
            job._process.terminate()
            job._process.join(timeout=10)
        self._finish(job, Event(job.id, "cancelled", "terminated; AEDT may have left a server process running"))
