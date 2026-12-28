# A redocking validation run stopped after 1HSG without saying why

Status: fixed in Stage 27 (`c86f58a`)
Severity: low (one of two runs on the same images; the re-run passed all 15 checks)
Found in: Stage 17, 2026-12-17, at close (A25).

## Evidence
- `DOCKING_IMAGE_TAG=s17 python3 -m pytest tests/validation -m validation` ran 23 min 29 s and failed
  12 of 15 checks: the report listed 1HSG only (`elapsed_seconds` 93.0) and had no `errors` key.
- `tools/redocking_run.py` writes the report after every complex and adds `errors` at the end, also
  for the failures it expects (`MeasurementFailed`, `RedockingSetupError`, `LookupError`,
  `OSError`). A report without `errors` means the process ended during 6W63 another way: an
  exception outside that list (for example a `ToolError` from a timed-out or unreachable call), or
  a kill. The ~20 minutes it spent there suggest a hung call.
- 6W63 alone on a fresh throwaway stack (same images) measured normally (rc 0, Moldina RMSD
  1.343 Å), and the full tier re-run passed 15/15 in 158 s.
- The fixture (`tests/validation/test_redocking.py::measured`) prints the container's stdout and
  stderr only when no report exists, so a partial report hides the cause.

## Recommendation
Let `redocking_run.py` record any exception of a complex in `errors` (it is the top of a one-off
run), and have the fixture include the container's output tail in the "does not cover" failure.
Both files are outside the spec folders, so a small fix covers them.

## Fix (Stage 27, `c86f58a`)

`tools/redocking_run.py` now seeds `report["errors"] = []` before the loop, so the key is in every
report it writes, and records any complex whose measurement raises one of the expected failures
(`MeasurementFailed`, `RedockingSetupError`, `LookupError`, `OSError`, `ToolCallError`) as
`"<pdb_id>: <ExceptionType>: <message>"` — a port error no longer ends the run without a report,
and `main()` returns 1. The fixture's "does not cover" `AssertionError` now carries the measuring
container's output tail (last 4000 characters) and its return code, so the cause is in the failure
itself. Pinned by `tests/acceptance/27/test_stage27_validation_report.py` (A33-A37).
