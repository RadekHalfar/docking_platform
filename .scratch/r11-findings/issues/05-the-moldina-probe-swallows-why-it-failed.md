# The Moldina probe swallows why it failed

Status: open (needs triage)
Severity: low
Found in: review R11 (R11-10), 2026-12-23, by reading the code.

## Evidence
`MoldinaRunner._find_moldina_executable` (`services/moldina_runner/__init__.py:593-624`) ends each
probe with `except Exception: continue` or `except Exception: pass`, neither of which logs. A probe
that failed for an unexpected reason -- a broken WSL, a permission error on the candidate path --
is therefore indistinguishable from "the binary is not there", and the service starts and then
reports "Moldina not found" with no trace of the real cause.

The reply now names the missing binary (fixed as R11-9 in this review), but not why the probe
failed.

## Recommendation
`logger.debug` the swallowed exception per probe, or narrow the catch to `OSError` and
`subprocess.SubprocessError`. Cheapest with the launcher rework (plan Future Work, R11 candidate
C1), which this function is the centre of.
