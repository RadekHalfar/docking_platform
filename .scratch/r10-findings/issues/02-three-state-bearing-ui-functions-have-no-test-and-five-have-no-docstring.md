# Three state-bearing UI functions have no test, and five public ones have no docstring

Status: open (needs triage)
Severity: low (one of the three hides a stale-receptor bug of the R10-1 family)
Found in: review R10, 2026-12-22 (`docs/reviews/R10-2026-12-22.md`, R10-36, R10-42).

## Evidence
Mutation testing (`tools/mutate.sh --tag r9 ui/core/*.py ui/*.py`) left three survivors in
state-bearing functions that the main reviewer judged real gaps:
- `finish_save`'s no-artifacts reply is untested: a mutant turns it into a `TypeError` that the
  handler reports as "Save failed" after the bundle was written.
- A `protein_file` key typo in `load_params_into_form` survives, so the picker's receptor is not
  cleared when the protein *file* changes — the same family as R10-1, which was fixed for the
  protein id.
- `resume_session`'s `viewed_job_id` (mutant 16), unverified.

The CLI run (`tools/mutate.sh --tag r10 nlp_orchestrator.py`) adds one of the same kind:
`_handle_save_results` survives with its `scope` argument and its `recheck=True` replaced by `None`,
so nothing pins what scope a CLI save asks for, or that it asks for the recheck.

Separately, five public `ui/core` functions have no docstring (`box_picker.py:172`,
`sessions.py:170,174`, `uploads.py:61,94`), and `ui/__init__.py` has none.

## Recommendation
Write the three tests in one slice, the `protein_file` one first; add the docstrings with the
Stage 23 pass that renames around them.
