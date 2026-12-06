# The recorded mypy baseline is lower than the real count

Status: superseded by R2-21 (`a1acbb8` set the baseline to CI's count; see .scratch/stage6-findings/issues/01-mypy-baseline-off-by-one.md)
Found in: `/close-stage 4`, 2026-12-03.
Severity: low. mypy only reports until Stage 15, but Stage 15 starts from this number.

## Evidence
`pyproject.toml` `[tool.stage-baselines] mypy_errors = 69`. mypy 2.4.1, run on a clean
checkout with `requirements.txt` installed in `python:3.12-slim` (CI's `types` job setup),
prints `Found 71 errors in 8 files (checked 30 source files)`, both at `stage-4-start` and
at Stage 4's HEAD. So the two extra errors came in before Stage 4, and Stage 4 added none.

## Options
Find the commit that added them (`git bisect` over the mypy count), and fix them or raise
the baseline to 71 with the reason. CI prints both numbers but does not compare them, which
is why nothing failed.
- 2026-12-06, R3: closed as superseded. `pyproject.toml` records CI's count (61), and R3 measured 61.
