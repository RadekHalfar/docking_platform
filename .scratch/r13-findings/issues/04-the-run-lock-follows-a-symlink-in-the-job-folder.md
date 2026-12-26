# The run lock follows a symlink in the Job folder

Status: open
Severity: low (needs a second local user on a Linux host; Docker Desktop ignores the modes)
Found in: review R13, 2026-12-26 (security L2).

## Evidence
- `common/run_lock.py::try_hold` opens the path with `O_RDWR | O_CREAT` and then runs `os.chmod`
  on the path. Job folders are 0o777, so a link planted as the lock file is followed: its target
  is created or made 0o666.
- The lock is 0o666 by design, so any local user can also hold it and block a Job.

## Proposed fix
Open with `O_NOFOLLOW` where the platform has it and `os.fchmod` the descriptor (missing on
Windows in Python 3.12, where the modes mean nothing). Do it with
`.scratch/r6-findings/issues/05`, which has the same root: world-writable Job folders.
