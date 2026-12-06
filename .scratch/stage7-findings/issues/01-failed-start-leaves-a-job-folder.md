# A run whose start fails leaves a new Job folder with one parameter checkpoint

Status: fixed in Stage 8 (awaiting acceptance)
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

## Comments
- 2026-12-06, Stage 8 close: fixed by removing the folder. `run_docking` calls
  `discard_unstarted_job(state_manager.job_dir)` when the start fails, and that removes the folder
  only when nothing but parameters, the manifest, the log and lock files are in it. Checked by
  `tests/acceptance/8/test_stage8_discard.py::test_a_gui_run_whose_start_fails_leaves_no_job_folder`
  and `tests/test_ui_core_run_control.py`.
