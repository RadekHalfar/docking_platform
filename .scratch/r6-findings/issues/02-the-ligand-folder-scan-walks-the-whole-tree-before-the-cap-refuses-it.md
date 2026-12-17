# The ligand-folder scan walks the whole tree before the cap refuses it

Status: open (needs the owner: the fix changes a frozen Stage 17 check)
Severity: low (a slow refusal, not a wrong one; nothing is copied before it)
Found in: review R6, 2026-12-17 (R6-10, stage-reviewer).

## Evidence
- `common/file_utils.py` `scan_ligand_folder` globs the whole recursive tree and runs `realpath`
  on every match before comparing the count with `max_files`, so a folder of 10^6 files is
  walked in full before it is refused.
- Stopping at cap+1 was built and reverted in R6 (`80094df`, reverted by the next commit):
  `tests/acceptance/17/test_stage17_ligand_folder.py::test_more_files_than_the_cap_fails_naming_the_count_and_the_cap`
  and `::test_the_default_cap_is_1000` require the refusal to name the folder's full count, which
  needs the full walk.

## Recommendation
`/amend-acceptance 17` so the refusal names "at least cap+1" (or "more than cap"), then stop the
walk at the first file past the cap. Until then the behaviour is correct, only slow.
