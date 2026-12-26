# The GUI tier never loads the spec gate

Status: fixed (`0d22b39`, Stage 25: the tier manifest's GUI command passes `--confcutdir /workspace`, so the root `conftest.py` and the spec gate load)
Severity: low
Found in: review R12 (R12-34), 2026-12-24, by `--trace-config` in `mcp-docking-ui-test:r11` (main reviewer).

## Evidence
The GUI tier runs `python -m pytest -c ui_nice/pytest.ini …` (CLAUDE.md, CI `gui-tier`). `-c`
makes `ui_nice/` the rootdir and the conftest cutoff, so the repository's root `conftest.py`,
which loads the playbook spec gate (`.playbook/spec_gate.py`), is never registered; only
`tests/conftest.py` is. The gate's rule (a spec test of a stage that has not started is skipped,
not failed) therefore does not apply in that tier. Today every GUI-tier spec file belongs to a
started stage, so nothing is visibly wrong; a spec file added for a future stage would fail the
`gui-tier` job instead of skipping. (The header of `ui_nice/pytest.ini` now says so.)

## Recommendation
Load the gate from `tests/conftest.py` when the root conftest has not (register the plugin by
name once), or run the GUI tier with `--rootdir /workspace -c ui_nice/pytest.ini` and check the
NiceGUI fixtures still resolve. Prove it with a scratch spec file of an unstarted stage in the
UI test image.
