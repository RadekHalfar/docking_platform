# A run whose start fails leaves a new Job folder with one parameter checkpoint

Status: open (deferred; low)
Found in: Stage 7 close, 2026-12-05, while checking EC9 (a failed start leaves the state as before).
Severity: low. Nothing is docked and the GUI state is unchanged. The Sessions listing does not
show the Job (it has no `workflow_results.json`), but the folder stays in `OUTPUT_BASE`.

## Evidence
`ui/core/run_control.py` `run_docking` creates the Job folder and writes
`checkpoints/rev_000001_parameters.json` (`save_parameters_checkpoint`, source `initial_parse`)
before `_start` calls the bridge's `start_workflow`. The design orders it this way so that the
first checkpoint names the docked source (Q2). When `start_workflow` raises `RuntimeError` or
`OSError`, `_start` logs the error and returns None, and `run_docking` returns
`Outcome.error`. The folder and its checkpoint stay. EC9 and A20 check the GUI state only, so no
test fails. Found by reading the code; not reproduced in a running stack (a failed thread start
is hard to provoke there).

## Recommendation
Defer. Options: remove the new Job folder when the start fails, or write a failed result so that the
folder says why it holds no results. Stage 8 (session and state integrity, the rest of
`.scratch/r0-baseline/issues/03-stage-b-session-and-state-integrity.md`) is the natural owner.
