# Frozen spec files add 13 suppressions, so the batch's push turns the CI ratchet red

Status: resolved (amended 2026-12-27 with `/amend-acceptance 4 8 9 10 12 23 24`; re-frozen the same day)
Severity: medium (one CI job red on the push that accepts the batch; no product effect)
Found in: review R13, 2026-12-26 (main reviewer, confirmed by command).

## Evidence
- `python3 tools/ratchet.py check --base origin/main` (3e84d03) exits 1: `noqa` 219 -> 232.
- All 13 are in frozen files: `tests/acceptance/23/hold_a_run.py` (1),
  `stage23_support.py` (4 E402, 2 F401), `test_stage23_gui.py` (3),
  `tests/acceptance/24/test_stage24_sdf_records_chemistry.py` (2) and
  `tests/characterization/10/char10_support.py` (1).
- The CI `ratchet` job compares with the push before (`.github/workflows/ci.yml`), so the job
  fails once and passes again on the push after.
- The suppressions outside frozen files are gone (`418ec34`, `235c72a`).

## Proposed fix
`/amend-acceptance 10 23 24`: import what needs no optional package above the skip line, and
the rest inside the fixture or test that uses it. Otherwise accept one red run.
