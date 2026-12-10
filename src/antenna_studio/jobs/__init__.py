"""Background jobs: runs in a worker process with events and cancel, so a caller (the desktop app)
never blocks. See :mod:`antenna_studio.jobs.runner`."""

from antenna_studio.jobs.runner import Event, Job, JobRunner, JobState

__all__ = ["Event", "Job", "JobRunner", "JobState"]
