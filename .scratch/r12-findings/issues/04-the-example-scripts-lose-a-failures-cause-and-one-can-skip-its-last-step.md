# The example scripts lose a failure's cause, and the complete workflow can skip its last step and still succeed

Status: open (needs triage)
Severity: low
Found in: review R12 (R12-33), 2026-12-24, by reading the code (code-review and main reviewer).

## Evidence
- `example_complete_workflow.py` step 5 chooses the poses to convert by looking for local files
  under a relative `demo_output/`; when they are not visible (started from another folder, or the
  services' output not mounted there) it prints a warning, converts nothing and still ends
  "Workflow completed successfully!" with exit 0. The script's contract is exit 1 on any failure.
- `run()`'s top-level catch prints only `str(e)`, so a programming error such as
  `KeyError('results')` reads "Error: 'results'" with no type or traceback.
- `example_prepare_ligand.call_mcp` turns any exception, `TypeError` included, into a printed line
  and `None`, which then reads as a failed Tool result.

## Recommendation
Convert every result that names an `output_path` and let the service report a missing file (or
treat "nothing to convert" as a failure); print the exception type and traceback at the exit-1
boundary; narrow `call_mcp` to the client's typed errors. Stage 19's checks run `main()`; a new
unit test per case, no amendment expected.
