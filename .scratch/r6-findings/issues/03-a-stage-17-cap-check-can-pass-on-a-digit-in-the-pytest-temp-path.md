# A Stage 17 cap check can pass on a digit in the pytest temp path

Status: open (needs the owner: frozen spec test)
Severity: low (test quality; the code under it is right today)
Found in: review R6, 2026-12-17, while building R6-10.

## Evidence
- `tests/acceptance/17/test_stage17_ligand_folder.py::test_more_files_than_the_cap_fails_naming_the_count_and_the_cap`
  asserts `"7" in message` (and the 1000-cap test `"1001" in message`). The message contains the
  folder path, which holds `pytest-of-<user>/pytest-<n>`. With the R6-10 change (message "at least
  6") one run passed and the next failed: the run that passed had a `7` in its temp path.

## Recommendation
At the next `/amend-acceptance 17`, match the count as a word next to its text (for example
`re.search(r"\b7 ligand files\b", message)`), not as a substring of the whole message.
