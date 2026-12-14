# A Stage 6b characterisation test sends an argument its probe Tool does not declare

Status: resolved (amended 2026-12-14, `c3ba400`; re-frozen the same day)
Severity: medium (the host suite is red until it is amended)

## Evidence
`tests/characterization/6b/test_6b_inputs_and_config_unchanged.py::test_a_valid_runtime_bounds_each_tool_call`
registers its probe Tool as `MCPTool(name="slow", ..., parameters=[], handler=slow)` (line 156),
then calls it with `{"seconds": 2.5}` (line 168). Stage 13's envelope rule EC5 (frozen in
`tests/acceptance/13/`) answers unknown argument names with -32602 "Unknown parameter(s): seconds",
so the call never reaches the handler and the timeout message the test expects never appears.

## Proposed amendment
Declare the parameter in the probe Tool: `parameters=[MCPToolParameter(name="seconds", type="number",
description="...", required=False)]`. The pinned behaviour (a call that outlives
`MAX_JOB_RUNTIME_SECONDS` is answered with a timeout error) is unchanged.

## Comments
- 2026-12-14: it also blocks mutation testing. `tools/mutate.sh` runs the host suite as mutmut's
  baseline, stops at this failure ("failed to collect stats"), and so fails Stage 1's
  `test_mutate_runs_mutmut_on_http_retry_without_touching_the_working_tree` in the `-m docker`
  tier. Stage 13's close mutation run waits on this amendment too.
