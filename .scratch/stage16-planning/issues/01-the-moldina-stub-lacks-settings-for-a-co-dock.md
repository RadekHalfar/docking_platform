# The test stub of moldina-runner cannot run a co-dock

Status: closed (fixed in review R11)
Severity: low (test tooling only)
Found in: `/plan-stage 15 16 17`, Stage 16's acceptance-author, 2026-12-16.

## Evidence
`tests/service_stubs.py`'s `StubMoldinaRunner` has no `_settings` attribute, so `run_docking` with
`co_dock=True` through `harness.stubbed_tool_server("moldina_runner", root)` raises
`AttributeError`, which the envelope answers as -32000. Unverified beyond the author's run.

## Recommendation
Give the stub the settings the real runner reads, when a test first needs a stubbed co-dock.

## Resolution
Review R11 reproduced it and gave the stub the real runner's default `ServerSettings`
(`tests/service_stubs.py`), pinned by `test_the_stub_runner_can_co_dock` in
`tests/test_service_stubs.py`: a stubbed co-dock now docks the assembly as one unit.
