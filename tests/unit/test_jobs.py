"""The background job runner, with small targets in place of HFSS runs (each job is a real process)."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Iterator

import pytest

from antenna_studio.core.errors import RunCancelledError, SolverError
from antenna_studio.jobs import Event, JobRunner, JobState

log = logging.getLogger("antenna_studio.test_jobs")


def double(x: int, stop: Callable[[], bool]) -> dict[str, int]:
    log.info("doubling %d", x)
    return {"x": 2 * x}


def solver_fails(stop: Callable[[], bool]) -> None:
    raise SolverError("HFSS reported an error while solving")


def bug(stop: Callable[[], bool]) -> None:
    raise ValueError("unexpected")


def dies(stop: Callable[[], bool]) -> None:
    os._exit(3)


def until_cancelled(stop: Callable[[], bool]) -> None:
    for i in range(600):  # one "solve" every 50 ms
        if stop():
            raise RunCancelledError("cancelled before the next solve")
        log.info("solve %d", i + 1)
        time.sleep(0.05)


def ignores_cancel(stop: Callable[[], bool]) -> None:
    time.sleep(60)


@pytest.fixture
def runner() -> Iterator[JobRunner]:
    r = JobRunner(grace_s=5)
    yield r
    r.grace_s = 1
    r.shutdown()


def test_a_job_runs_in_its_own_process_and_reports_its_result(runner: JobRunner) -> None:
    seen: list[Event] = []
    runner.on_event = seen.append
    job = runner.wait(runner.submit(double, 21, label="double").id, timeout=60)
    assert job.state is JobState.FINISHED
    assert job.result == {"x": 42}
    assert job.log == ["doubling 21"]
    assert [e.kind for e in seen] == ["started", "log", "finished"]
    assert not runner.busy


def test_errors_become_failed_jobs_with_their_message(runner: JobRunner) -> None:
    a = runner.submit(solver_fails)
    b = runner.submit(bug)
    c = runner.submit(dies)
    runner.wait(c.id, timeout=90)
    assert a.state is JobState.FAILED and a.error == "HFSS reported an error while solving"
    assert b.state is JobState.FAILED and b.error == "ValueError: unexpected"
    assert "Traceback" in b.events[-1].data
    assert c.state is JobState.FAILED and "exit code 3" in c.error


def test_a_worker_that_cannot_start_fails_its_job_instead_of_hanging(
    runner: JobRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    from multiprocessing.context import SpawnProcess

    def no_process(self: SpawnProcess) -> None:
        raise FileNotFoundError("[WinError 3] The system cannot find the path specified")

    monkeypatch.setattr(SpawnProcess, "start", no_process)
    seen: list[Event] = []
    runner.on_event = seen.append
    job = runner.submit(double, 1)
    assert job.state is JobState.FAILED
    assert "could not start the run's worker process" in job.error and "WinError 3" in job.error
    assert [e.kind for e in seen] == ["failed"]
    assert not runner.busy
    monkeypatch.undo()
    assert runner.wait(runner.submit(double, 2).id, timeout=60).result == {"x": 4}  # the next job still runs


def test_jobs_run_one_at_a_time_in_order(runner: JobRunner) -> None:
    first = runner.submit(until_cancelled)
    second = runner.submit(double, 1)
    deadline = time.time() + 60
    while not first.log and time.time() < deadline:
        runner.poll(timeout=0.2)
    assert first.state is JobState.RUNNING and second.state is JobState.QUEUED
    runner.cancel(first.id)
    runner.wait(second.id, timeout=60)
    assert first.state is JobState.CANCELLED and "before the next solve" in first.error
    assert second.state is JobState.FINISHED


def test_a_queued_job_can_be_cancelled_before_it_starts(runner: JobRunner) -> None:
    first = runner.submit(double, 1)
    second = runner.submit(double, 2)
    runner.cancel(second.id)
    runner.wait(first.id, timeout=60)
    assert second.state is JobState.CANCELLED and "before it started" in second.error
    assert runner.poll() == [] and not runner.busy


def test_a_job_that_ignores_cancel_is_terminated_after_the_grace_period(runner: JobRunner) -> None:
    runner.grace_s = 1
    job = runner.submit(ignores_cancel)
    deadline = time.time() + 60
    while not job.events and time.time() < deadline:
        runner.poll(timeout=0.2)
    runner.cancel(job.id)
    runner.wait(job.id, timeout=30)
    assert job.state is JobState.CANCELLED and "terminated" in job.error
