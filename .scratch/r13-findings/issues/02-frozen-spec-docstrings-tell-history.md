# Docstrings in frozen spec files tell history

Status: resolved (amended 2026-12-27 with `/amend-acceptance 4 8 9 10 12 23 24`; re-frozen the same day)
Severity: low (wording; `CODING_STANDARDS.md` says docs describe what is)
Found in: review R13, 2026-12-26 (Standards axis).

## Evidence
"Amended 2026-12-24 (/amend-acceptance 10)", "since Stage 23", "no longer calls the stored Job a
session" and similar, in `tests/characterization/10/test_10_session_rules_unchanged.py`,
`tests/characterization/10/char10_support.py`, `tests/characterization/12/test_12_parsers_unchanged.py`,
`tests/acceptance/9/test_stage9_sessions.py` and `tests/acceptance/8/test_stage8_save_gate.py`.

## Proposed fix
Reword them in the same amendment as issue 01 (`/amend-acceptance 8 9 10 12`); not worth one of its own.
