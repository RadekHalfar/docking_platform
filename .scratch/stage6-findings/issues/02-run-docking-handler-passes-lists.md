# `run_docking` hands the runner lists, not tuples, since Stage 6; the chemistry CI job is red

Status: fixed in ff85e74 (fix-run-docking-tuples), accepted 2026-12-04
Found in: CI after the Stage 6 push, 2026-12-04 (`Tests` run 47346745343, job `chemistry`).
Severity: low for behaviour (the runner validates and converts both lists and tuples), but CI on
`main` is red until it is fixed.

## Evidence
`tests/test_mcp_contract.py::test_full_workflow_reaches_every_service_method_with_the_workflow_parameters`
fails with `assert [10.0, 20.0, 30.0] == (10.0, 20.0, 30.0)` at line 163, in CI and locally in
`mcp-ligand-preparer:latest`. Stage 6's slice 5 (`2e94b26`) removed the handler's
`tuple(center)` / `tuple(box_size)` in `services/moldina_runner/server.py`, so that a non-list
value reaches `require_docking_box` and is refused with a `ValueError` instead of a `TypeError`
from `tuple()`. The test pins the handler's contract with `run_moldina_docking`: tuples, as its
signature says.

This test is in the chemistry tier, which the Stage 6 close did not run (the close ran the host,
Linux host-tier and GUI tiers).

## Recommendation
Fix the code, not the test (G2): in the handler, convert a list or tuple to a tuple and pass any
other value through unchanged, so `require_docking_box` still names the field. Add a host-tier
unit test for the handler's conversion, so the host tier catches this from now on. Then run the
chemistry tier command from `CLAUDE.md`.
