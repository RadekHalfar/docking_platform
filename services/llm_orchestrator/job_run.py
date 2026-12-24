"""One run of a Job at a time.

A live run holds an OS lock on ``.run.lock`` in its Job folder for as long as it runs
(:func:`held_run`); a second run of the same Job, from another thread, another GUI tab or
another process, is refused with :class:`JobAlreadyRunning` before it records or calls
anything. The OS frees the lock when the run's process dies, so an interrupted Job runs again
at once. The run record cannot tell a going run from an interrupted one (both stay
``running``); this lock can.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from common.run_lock import try_hold
from common.utils import ensure_shared_directory

#: The lock file in a Job folder. Its name ends in ``.lock``: folder listings and the unstarted-Job
#: check skip that suffix.
RUN_LOCK_NAME = ".run.lock"


class JobAlreadyRunning(Exception):
    """Another live run holds the Job."""

    def __init__(self, job_id: str):
        super().__init__(f"Job {job_id} is already running; wait for that run to end, or stop it, then try again.")
        self.job_id = job_id


@contextmanager
def held_run(job_dir: "str | Path") -> Iterator[None]:
    """Hold *job_dir*'s run lock for the ``with`` block; raises :class:`JobAlreadyRunning` when
    another live run holds it. The folder is created if missing (shared, like every Job folder)."""
    job_dir = Path(job_dir)
    ensure_shared_directory(job_dir)
    handle = try_hold(job_dir / RUN_LOCK_NAME)
    if handle is None:
        raise JobAlreadyRunning(job_dir.name)
    try:
        yield
    finally:
        handle.release()
