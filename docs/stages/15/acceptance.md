# Stage 15 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 15`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 15`).

Spec-test folders: `tests/characterization/15/` (23 checks, host tier, green on today's code)
and `tests/acceptance/15/` (71: 64 host tier, 2 `docker`, 5 `docker`+`integration`). The
spec gate skips both until `stage-15-start` exists; before that, `PLAYBOOK_RUN_ALL_SPECS=1`
runs them.

Host tier (no socket, no Docker; about 40 s):

```
python3 -m pytest tests/characterization/15 tests/acceptance/15 -p no:cacheprovider
```

Docker tier: mypy and `lint-imports` in a throwaway `python:3.12-slim` container (each
installs its tool from PyPI; about a minute), and the real-data example in a throwaway stack
(images from `DOCKING_IMAGE_TAG`; the download reaches RCSB):

```
python3 -m pytest tests/acceptance/15/test_stage15_types_and_architecture.py -m docker -p no:cacheprovider
DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/15/test_stage15_real_data.py -m "docker or integration" -p no:cacheprovider
```

The scripted Tools (`tests/characterization/15/char15_support.py`, `World`) answer with
replies shaped like the v1 contract examples (`contracts/<service>/examples/`), with the paths
the call names and one extra key, `reply` (`"<tool>#<n>"`, the n-th call of that Tool), so a
check can tell which run each Step result came from. The acceptance checks drive
`execute_workflow` through the same `run(...)` as the characterisation.

File names below are in `tests/acceptance/15/` unless they say otherwise; `C::` is
`tests/characterization/15/test_15_workflow_runs_unchanged.py`.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 — a full run | `C::test_a_full_run_executes_the_five_steps_once_each_and_records_them`, `C::test_a_full_run_sends_each_step_the_previous_steps_outputs` | `workflow_results.json` equals the returned results: `completed`, five Steps executed, each result from its run's own Tool call, no errors; five Tool calls in Workflow order; the messages (a header and a ✅ line per Step, then `✅ WORKFLOW COMPLETED SUCCESSFULLY`); Revisions 2–6 are state checkpoints of the five Steps, each holding the run state keys pinned; the run record `completed` with five Steps; each Step is sent the previous Step's paths |
| A2 | EC1 — a Stop before each of the five Steps | `C::test_a_stop_before_a_step_ends_the_run_cancelled_after_the_steps_before_it` (5), `C::test_a_stop_from_the_prepare_protein_step_on_still_points_the_docking_folder_at_a_new_run` (5) | for a Stop before Step k: `cancelled`, the first k Steps executed and checkpointed, k Tool calls, their messages then `⏹ WORKFLOW CANCELLED (stopped before the next step)`, errors `["Workflow cancelled by user request"]`, run record `cancelled` with the k Steps; `current_docking_run.json` exists exactly when the Stop came during protein preparation or later (odd, pinned) |
| A3 | EC1 — a stopped dock | `C::test_a_stopped_dock_keeps_its_partial_result_but_not_as_executed_and_skips_visualize` | `cancelled`; the stopped dock's result kept in `results` but `dock` not executed and not checkpointed; no visualize call; message `⏹ Docking stopped: 1 docked, 1 not docked` |
| A4 | EC1 — a missing receptor | `C::test_a_receptor_preparation_that_names_no_receptor_fails_the_run_with_its_reason`, `C::test_a_download_that_returns_no_protein_fails_the_run_before_any_step_is_executed` | `failed` with `Protein preparation returned no prepared receptor: <reason>` (the protein result kept, not executed: odd, pinned); and `failed` with `The download returned no protein for protein_id '1HSG'; …`, nothing executed |
| A5 | EC1 — mixed local and RCSB inputs with Skipped ligands | `C::test_mixed_local_and_rcsb_inputs_with_a_skipped_ligand_complete_with_warnings`, `C::test_mixed_inputs_record_the_download_the_local_copies_and_the_renames`, `C::test_a_run_whose_every_rcsb_ligand_is_skipped_fails_naming_each_one` | the ⚠️ Step 1 line with `(partial)`, one note for the Skipped ligand (`… -- not docked`) and one for the rename (`… is docked as MK1__2 …`), `⚠️ WORKFLOW COMPLETED WITH WARNINGS`; the Step 1 result's paths, `input_renames`, `failed_ligands`; the local copies' content; all skipped → `No ligand could be downloaded from RCSB: 00Z: …; 11Y: …` |
| A6 | EC1 — a Redock merged into the first run's results | `C::test_a_redock_is_merged_into_the_first_runs_results`, `C::test_a_redock_docks_with_the_reloaded_parameters_and_the_first_runs_prepared_files`, `C::test_a_stopped_redock_keeps_its_partial_dock_and_drops_the_first_runs_dock_and_visualize`, `C::test_a_failed_redock_drops_the_first_runs_dock_and_visualize`, `C::test_a_run_without_a_state_manager_writes_results_but_no_checkpoint_or_record` | merged: five Steps executed, inputs and preparations from run 1, dock and visualize from run 2; Revisions 7 (Parameters), 8–9 (dock, visualize); run 2 recorded with its own two Steps and Revision 7; the Redock docks in the reloaded box with run 1's files; a stopped Redock keeps its own dock result and drops run 1's visualize; a failed Redock keeps neither; a run without a state manager writes results, no checkpoint, no record |
| A7 | EC2 — one Stop guard: Stop during the fifth Step | `test_stage15_step_table.py::test_a_stop_during_the_fifth_step_keeps_a_sixth_row_from_running` | default table plus a sixth row (work records that it ran); Stop requested during `convert_docked_poses`: the sixth work is never called; `cancelled`; five Steps executed; no `sixth` result; last checkpoint `visualize` |
| A8 | EC2 — no Stop: the sixth row runs and is recorded | `::test_without_a_stop_a_sixth_row_runs_after_visualize_and_is_recorded` | the sixth work runs once, right after the visualize Tool call; `results.sixth` is its result in `workflow_results.json`; `services_executed` is the five Steps then `sixth`; the last Revision is a state checkpoint for `sixth`; the run record lists it |
| A9 | Public interface — `StepContext` | `::test_a_rows_work_gets_the_job_folder_the_parameters_this_runs_results_and_the_tools`, `::test_a_rows_work_sees_parameters_changed_since_the_run_began` | `job_dir` is the Job folder; `parameters` hold the run's and are reloaded before the Step (a change saved during visualize is seen); `results` holds this run's five Step results by name; `tools` is the injected fake |
| A10 | EC3 — the rule | `test_stage15_services_list.py::test_a_list_that_would_leave_a_later_result_stale_is_refused` (8), `::test_a_list_that_leaves_nothing_stale_is_accepted` (8), `::test_the_refusal_names_the_list_and_the_stale_steps`, `::test_the_rule_follows_the_tables_upstream_sets_transitively` | hand-derived cases: `ServicesListError` (a `ValueError`) with `services` the list as a tuple and `stale` the Steps that would go stale (e.g. `["prepare_protein"]` over every result → `{dock, visualize}`; `["dock"]` → `{visualize}`); the download alone is accepted (exempt); the message names the list and the stale Steps; a row added with `upstream={"visualize"}` goes stale with visualize |
| A11 | EC3 — a name not in the table is refused over any Job | `::test_a_name_not_in_the_table_is_refused_over_any_job` (6), `::test_execute_workflow_refuses_an_unknown_name_over_a_fresh_job_before_anything_changes` | `["fold"]`, `["dock", "visualize", "fold"]`, `["Dock", "visualize"]`, over a Job with every result and over one with none → `ServicesListError` naming the unknown name; `execute_workflow` with `["get_input_files", "fold"]` on a fresh Job raises it with no Tool call and the Job folder unchanged |
| A12 | EC3 — every planned Rerun accepted | `::test_every_list_compute_rerun_steps_returns_is_accepted_over_a_job_with_every_result`, `::test_execute_workflow_runs_a_planned_rerun_over_a_job_with_every_result` (7) | `compute_rerun_steps` over every non-empty subset of `PARAM_INVALIDATION_MAP`'s keys (one key per distinct invalidation set, all combinations: the same unions), with and without `original_services`, is accepted over a Job holding every result; each distinct single-key plan runs through `execute_workflow`, `completed`, merged |
| A13 | EC3 — any list of known names over a fresh Job | `::test_any_list_of_known_steps_is_accepted_over_a_job_with_no_earlier_results`, `::test_execute_workflow_accepts_any_list_over_a_fresh_job` (4) | every non-empty subset of the Steps, forward and reversed, with no earlier results → accepted; `execute_workflow` with `["dock"]`, `["visualize", "dock"]`, the box picker's `["get_input_files", "prepare_protein"]`, `["prepare_ligands"]` on a fresh Job returns a result (no `ServicesListError`) |
| A13a | EC3 — a missing or corrupt `workflow_results.json` counts as no earlier results | `::test_a_missing_or_corrupt_results_file_counts_as_no_earlier_results` (2) | after a full run, the results file deleted, or replaced by truncated JSON: `["dock"]` (refused over the intact file) runs, `completed`, and the run record lists `dock` |
| A14 | EC3 — refused before any Step and before the Job folder changes | `::test_execute_workflow_refuses_a_stale_list_before_any_step_and_before_the_job_folder_changes` (4), `::test_execute_workflow_refuses_a_stale_list_without_a_state_manager_too` | over a Job with every result: `execute_workflow` raises `ServicesListError`; no Tool call, no message; every file and folder under the Job (record, manifest, checkpoints, `job.log`, results) byte-for-byte as before |
| A15 | EC4 — small runner, signature unchanged, rows carry the work | `test_stage15_step_table.py::test_execute_workflow_is_under_100_lines`, `::test_execute_workflow_names_no_step`, `::test_execute_workflow_keeps_its_signature`, `::test_default_steps_are_five_rows_named_as_the_workflow_steps_in_order`, `::test_the_five_rows_carry_the_steps_work`, `::test_the_orchestrator_takes_a_step_table_defaulting_to_the_five_rows` | `def` line to last line < 100 (636 on 2026-12-16); no string constant equal to a Step name inside it; parameters `(self, workflow, job_id=None, state_manager=None, job_name="", cancel_event=None)`; `DEFAULT_STEPS` a tuple of five frozen `Step`s named as `WORKFLOW_STEPS`; with each row's work wrapped, each Step's Tool call happens inside its own row, in order; `steps` keyword-only, default `DEFAULT_STEPS` |
| A16 | EC5 — R3-23's moves | `::test_the_retired_helpers_are_gone_from_the_orchestrator` (3), `::test_the_input_renames_are_derived_beside_the_allocation_code`; the text: A5 | `_report_step`, `_skipped_ligand_lines`, `_copy_local_inputs` defined nowhere in `orchestrator.py` and not attributes of the module or class; the `renamed_from` key is written only in the module that defines `allocate_ligand_inputs` (and read in `step_outcome.py`), never inside `WorkflowOrchestrator`; the skipped-ligand message reads as pinned in A5 |
| A16a | EC3 "the merge is reached from one place"; EC5 "the message is built from `interpret_step`'s notes" | Reviewer-checked (the stage file marks both so): read `orchestrator.py` and `step_table.py` at close | one call path reaches the merge; the RCSB-skip message is assembled from `interpret_step("get_input_files", …).notes` |
| A17 | EC6 — types | `test_stage15_types_and_architecture.py::test_the_mypy_baseline_is_zero`, `::test_pre_commit_runs_mypy_over_the_two_packages`, `::test_the_ci_types_job_fails_on_a_mypy_error`, `::test_call_tool_types_its_timeout_as_a_float`; docker: `::test_mypy_reports_no_error_on_the_two_packages` | `mypy_errors = 0`; a pre-commit mypy hook naming or matching both packages (or running once over `[tool.mypy] files`), no `\|\| true`; the CI `types` job and its mypy steps have no `continue-on-error`, no `\|\| true`/`exit 0`, and no pipe after mypy without `pipefail`; `call_tool`'s `timeout` hint is `float`, as the port's; mypy 2.4.1 with `requirements.txt` installed prints `Success: no issues found` (18 errors on 2026-12-16) |
| A18 | EC7 — architecture | `::test_the_import_linter_exceptions_did_not_grow`; docker: `::test_lint_imports_passes` | at most 3 `ignore_imports` lines in `.importlinter`; `lint-imports` 2.15 exits 0 with `0 broken` (passes on 2026-12-16) |
| A19 | Real-data example | `test_stage15_real_data.py` (5) | in a throwaway stack: 6LU7 with eight RCSB ligands (Vina, exhaustiveness 1), then a Redock of the Job after a ~1 Å box move (`compute_rerun_steps({"center"})` = dock, visualize); both `completed`; all eight ligands downloaded; `workflow_results.json` holds five Steps, inputs and preparations equal to run 1's, dock (new `run_id`, the pointer's) and visualize equal to the Redock's; both runs' `center_<run_id>.txt` present; the run record lists both runs with their own Steps; every JSON file of the Job folder validates against its `job-folder` definition |
| A20 | Q2 State integrity — no Pose labelled with Parameters that did not produce it | A14 (a list that would leave a stale visualize or dock is refused), A6 (the stopped and failed Redock drop the stale Steps) | as those rows |
| A21 | Q4 Portability — faking the tool services | A1–A16 run through `harness.fake_tools`; A19 through the real adapter | the orchestrator's code is the same in both |
| A22 | Q6 Suite trustworthiness — mypy blocking from Stage 15; exceptions only shrink; the host tier opens no socket | A17, A18; every host-tier check | as those rows; the suite plugin's guards stay quiet |

## Real-data run (performed by the owner)

```
DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/15/test_stage15_real_data.py -m "docker or integration" -p no:cacheprovider
python3 -m pytest tests/acceptance/15/test_stage15_types_and_architecture.py -m docker -p no:cacheprovider
```

Then, in the GUI on the live stack: a new Job, 6LU7 with eight ligands (for example ATP, ADP,
AMP, GTP, SAH, NAD, MK1, BEN), Run Docking to the end; move the Docking box centre by 1 Å and
Run Docking again, confirm the redock plan (Run docking, Generate visualization); open the
Results tab.

Expected: both pytest runs pass (7 checks); in the GUI, the redock plan lists exactly the dock
and visualization Steps, the Redock completes, the Results tab shows the eight ligands with
the Redock's affinities (they need not match the first run's), and Load of the Job from the
Sessions tab shows it completed.

## Negative and edge cases

- A Stop before each Step, during the fifth Step (sixth row), and a stopped dock → `cancelled`,
  no later Step starts (A2, A3, A7).
- A stopped or failed Redock → the Steps it did not finish lose their earlier results (A6).
- A preparation that names no receptor; a download with no protein; every RCSB ligand skipped →
  `failed` with the pinned message (A4, A5).
- A local ligand whose stem clashes with a downloaded one → `MK1__2`, a rename note (A5).
- A services list that would leave visualize or dock stale; a name not in the table, including a
  different case (`Dock`), over a Job with results or a fresh one → `ServicesListError` before
  anything changes (A10, A11, A14).
- A missing or truncated `workflow_results.json` → no earlier results; nothing is refused (A13a).
- The download Step listed alone over a Job with every result → accepted (A10).
- Any list of known Steps on a fresh Job, in any order → no refusal (A13).
- A row added after `visualize` with `upstream={"visualize"}` → goes stale transitively (A10).

## Harness needed

`harness.orchestrator(root, tools, **kwargs)` already passes `steps=` through; `harness.fake_tools`
exists. The real-data check (A19) needs one new function, named in the stage's public interface;
its signature and the details the check relies on:

```python
def real_workflow_runs(stack: Any, root: Path, runs: Sequence[Mapping[str, Any]]) -> Path:
    """Run one Job in *stack*'s `script-runner` against its services: for each entry of *runs*
    (`{"services": [...], "parameters": {...}}`), in order, save its parameters as the Job's next
    Revision (source `initial_parse` for the first, `rerun` after) with the Job's
    `WorkflowStateManager`, and call `execute_workflow` with that state manager and the stack's
    `HttpToolServices`. Then copy the whole Job folder to *root*; return the copy. The list of
    each call's returned results is written to `root / "real_workflow_runs.json"` (outside the
    Job folder) and the container's output to `root / "real_workflow_runs.log"`; a script that
    raises fails the call. Like `real_workflow`, the loop lives in a script under `tests/`, not in
    the harness."""
```

## Conflicts with frozen checks

- Stage 1 (resolved by amendment 2026-12-16, `/amend-acceptance 1 6 6b 12b 13`: the check no
  longer requires a report-only `types` job): `tests/acceptance/1/test_stage1_ratchet_and_lint.py::test_ci_runs_lint_types_and_the_ratchet_on_every_push_and_pull_request`
  asserts the `types` job "must report without failing the run until Stage 15"
  (`continue-on-error` on the job, or `|| true`/`exit 0` on every mypy step). EC6 requires the
  opposite, so this check fails once the stage meets EC6. Proposed: `/amend-acceptance 1` to
  drop the `never_fails` assertion (keep the job's presence and triggers), approved with this
  stage.
- Stage 6b (resolved by amendment 2026-12-16, `/amend-acceptance 1 6 6b 12b 13`: the three
  `_copy_local_inputs` checks are dropped): `tests/characterization/6b/test_6b_inputs_and_config_unchanged.py` —
  `test_copy_local_inputs_without_a_clash_keeps_order_names_and_content`,
  `test_copy_local_inputs_of_one_file_listed_twice_copies_it_to_one_destination` and
  `test_copy_local_inputs_of_nothing_returns_nothing` call `WorkflowOrchestrator._copy_local_inputs`,
  which EC5 retires. Planned in the stage scope as `/amend-acceptance 6b` (delete these three
  rows; the `_copy_local_input` rows of the same file are untouched unless the builder retires
  that method too, which would widen the amendment).

Not conflicts, but constraints the builder must keep (frozen checks that pass only if so):
- `tests/acceptance/6b/test_stage6b_inputs.py` imports `allocate_ligand_inputs` from
  `services.llm_orchestrator.orchestrator`: if the allocation code moves, that import is a rewire
  (P-1.10), not an amendment.
- `tests/characterization/14/test_14_results_readers_unchanged.py` runs `["get_input_files"]`
  over a Job whose results hold every Step: it stays green only with the download exemption (a
  table whose preparation rows list `get_input_files` upstream must still exempt it).
- `tests/acceptance/9/test_stage9_run_record.py::test_a_run_whose_results_could_not_be_written_stays_running`
  and the `missing`/`corrupt` variants of characterisation 14 run over a `workflow_results.json`
  that is a folder, missing or corrupt: EC3's check, which reads the earlier results before any
  Step, must read those as "no earlier results" (as the merge's tolerant read does today), not
  raise.
- `tests/acceptance/6b/test_stage6b_throughout.py` caps broad `except` handlers in
  `orchestrator.py` at 4; `step_table.py` is not in its list, so a broad catch that moves there
  (the dock row's clean-up around `run_docking`) is outside that check — the reviewer's to see.

## Not covered

- EC3's "the merge is reached from one place" and EC5's "the message is built from
  `interpret_step`'s notes" are marked reviewer-checked in the stage file (A16a). A14 shows the
  refusal comes before anything is written and A5 pins the message text.
- EC5's key check (A16) finds where the `renamed_from` key is spelled; renames built from a
  dataclass and serialised without spelling the key also pass it.
- A `workflow_results.json` that is a folder or unreadable (not missing, not corrupt) is outside
  EC3's wording; Stage 9's frozen check needs it read as "no earlier results" (see the
  constraints above).
- Affinities in the real-data run are not compared: docking is stochastic and seed control is
  Future Work.
- That the eight ligand ids exist in RCSB's Chemical Component Dictionary with an ideal SDF and
  that the 6LU7 box centre is near the N3 pocket are unverified in this session; A19 asserts the
  eight downloads, so a missing id shows as that assertion failing.
- `job.log` lines and Step timings are not pinned (timings vary; Stage 13's characterisation
  pins the per-call log lines).
- The MCP-demo verbosity and the `VERBOSITY_NORMAL` logger lines are not pinned here (Stage 13
  pins the demo blocks); the characterisation captures `on_message` at `VERBOSITY_LOW`.
