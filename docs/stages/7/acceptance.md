# Stage 7 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 7`.

Amended 2026-12-11 (`/amend-acceptance 7`, owner): construction moves into `tests/harness/` so
the checks survive Stage 13 with only the harness changed (see "Harness needed"). The real
bridge of A15 is built by `harness.bridge` on a Tool fake instead of `OrchestratorBridge()`, and
the GUI checks' bridge stand-in accepts whatever the composition root passes the bridge class.
No check's assertion or expected value changed.

Amended 2026-12-24 (`/amend-acceptance 7`, owner, for Stage 23's EC7 / R10-18): no user-visible
string in `ui/`, `ui/core/` or `ui_nice/` may call a stored **Job** a "session" (the glossary's
**Session**, the conversation, keeps the word; the class `GuiSession` keeps its name). Five rows
pinned the old wording and now pin what must hold instead — the message names the Job and does
not use the word "session" (`\bsessions?\b`, case-insensitively), which is what
`tests/acceptance/23/test_stage23_structure.py::test_no_user_visible_gui_string_calls_a_job_a_session`
requires of the source:

| Row | Was pinned | Now pinned |
|---|---|---|
| A18 (`test_stage7_guards.py::test_busy_lives_in_the_gui_session_with_its_reasons`) | `DELETING == "Deleting session..."` | `DELETING` is a string that says a delete is running (`"delet"`), differs from `SAVING`, and holds no "session"; `SAVING == "Saving results..."` is unchanged |
| A19 (`test_stage7_gui.py::test_save_session_is_off_while_a_delete_runs`) | `controller.busy == "Deleting session..."` | `controller.busy == ui.core.state.DELETING` (the constant, whatever its text) |
| A25 (characterisation, `test_run_starts_a_job_with_the_validated_workflow`) | the reply `f"Starting docking session \`{job_id}\`..."` | the reply names the new Job's id, says "start", and holds no "session" |
| A25 (characterisation, `test_confirm_redock_of_a_plan_for_another_session_is_discarded`) | the error "Redock plan was for a different session and has been discarded — please try again." | an error that names a Job and holds no "session"; the plan is still discarded and no bridge starts |
| A25 (characterisation, `test_a_finished_run_gets_its_reply_once[cancelled]`) | the reply "Session stopped." | a reply matching `stopped` that holds no "session"; the other five rows keep their exact replies |
| A25 (characterisation, `test_undo_replies`) | `undo_to_revision` without an active Job returns "No active session — run or load one first." | a reply that names a Job, does not say "restored", and holds no "session"; no Session becomes active |

Stage 23 does not fix the replacement wording (its EC7 only forbids the word), so these rows pin
the part that must hold and nothing more. Element markers (`save-session`, `new-session`,
`delete-<job_id>`, `params-summary`) are identifiers, not user-visible strings, and are unchanged;
so are the `interactive_session` attribute names the checks read. No other Stage 7 check asserts
GUI wording, so nothing else moved.

Spec-test folders: `tests/acceptance/7/` (116 host checks in six files, plus 4 GUI-tier checks in
`test_stage7_gui.py`) and `tests/characterization/7/` (55 checks over `ui/core` form, uploads, run
control and sessions; all pass on today's code). No port contract suite (no port changes) and no
eval set (no prompt, ranking or agent behaviour changes).

On today's code the host acceptance set fails 105 checks, each for the defect or the missing
interface it names (verified 2026-12-05): a run after a mode switch carries the upload's
`protein_file` and `ligand_files`, the summary shows the upload in RCSB IDs, cleared fields keep
their old value and an unparsable one is dropped silently, `max_workers` raises `TypeError`,
`get_error()` is `""` or None, a finished bridge without an outcome returns False, the prep's
`cancelled` ending sets no error, Run/Confirm/Save start or write while blocked, a failed start
raises, a Load without Parameters resumes, the prep replaces the client's parser, a `TypeError`
in validation becomes "Validation error", `rename_session_file` swallows a `KeyError` and
`parse_failed` logs nothing. The 11 that pass are the constraints that must stay true (a
`ValueError` from validation still reads "Validation error: …", Rename still reports `OSError`,
`ValueError` and a missing results file, prep is not refused for a bad pH or Docking box field, a
non-empty exception message is kept). The 4 GUI checks fail on today's code (verified in
`mcp-docking-ui:latest`): no Mixed option, the summary shows the upload in RCSB IDs, Save Session
stays enabled during a delete.

Run them:

```sh
python3 -m pytest tests/acceptance/7 tests/characterization/7 -p no:cacheprovider        # host tier
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest -c ui_nice/pytest.ini \
  tests/acceptance/7/test_stage7_gui.py -p no:cacheprovider --fail-on-skip              # GUI tier
```

`tests/acceptance/7/test_stage7_gui.py` belongs in the CI `gui-tier` job's file list and in the
GUI-tier command of `CLAUDE.md` (it skips on the host).

## What the checks assume about the interface
Only the stage's "Public interface" section, plus the existing `ui/core` functions it keeps:
`ui.core.state.{INPUT_MODES, DEFAULT_INPUT_MODE, SAVING, DELETING, BUSY_REASONS, GuiSession.busy}`,
`ui.core.form.{FormError, SOURCE_KEYS, MODE_SOURCES, run_source, mode_for_source,
follow_named_source, collect_form_params, sync_form_into_params, max_workers, params_summary}`,
`ui.core.run_control.{blocked_reason, run_docking, confirm_redock, save_session,
process_docking_bridge}`, `OrchestratorBridge.get_error`, `ui.core.sessions.{resume_session,
rename_session_file}`, `ui.core.box_picker.{start_box_picker_prep, process_box_picker_bridge}`,
`ui.core.chat.{apply_parsed_message, parse_failed}`, `ui.core.uploads.{apply_protein_upload,
apply_ligand_uploads}`, and the GUI markers `input_mode`, `upload-mixed-protein`,
`upload-mixed-ligands`, `save-session`, `params-summary`, `action-error`. A bridge's run
Parameters are read from `start_workflow`'s first argument (`workflow["parameters"]`), as the
bridge protocol already defines.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 — "The Parameters a run … uses carry only the source keys the input mode uses (`MODE_SOURCES`). After a protein upload, switching to RCSB IDs and entering 6LU7 runs with `protein_id` 6LU7 and no `protein_file`. After New Session, switching back to Local Files runs with the upload again, without a new upload" | `tests/acceptance/7/test_stage7_source.py::test_after_a_protein_upload_rcsb_ids_runs_6lu7_and_local_files_runs_the_upload_again` | First run's Parameters and first checkpoint: source keys exactly `{protein_id, ligand_ids}`, `protein_id` "6LU7"; after New Session and Local Files: exactly `{protein_file, ligand_files}`, the same upload paths |
| A2 | EC1 — the same for "a redock plan or Save Session" | `test_stage7_source.py::test_a_redock_plan_carries_only_the_new_modes_source`, `::test_save_session_writes_only_the_new_modes_source` | The staged plan's and the draft's source keys are exactly `{protein_id, ligand_ids}` |
| A3 | EC1 — "The summary's Protein and Ligands lines come from the same keys, and a ligand folder appears there" | `test_stage7_source.py::test_the_summary_shows_the_source_the_run_would_use`, `::test_the_summary_shows_a_ligand_folder` | Local Files: `receptor.pdb` / `a.sdf`; RCSB IDs: `6LU7` / `ATP`; Batch Processing with a folder: the folder's name on the Ligands line |
| A4 | EC1 — `MODE_SOURCES` is the design's table; `mode_for_source` picks the first covering mode or None | `test_stage7_source.py::test_the_four_input_modes_and_their_source_keys`, `::test_mode_for_source_is_the_first_mode_that_covers_the_source` (11 cases) | Exact table; conflicts (Protein ID + file; folder + files) give None |
| A5 | EC1 — "GUI-tier test" | `tests/acceptance/7/test_stage7_gui.py::test_switching_to_rcsb_ids_runs_6lu7_and_back_runs_the_upload` | Through the real widgets: the summary shows 6LU7 and not the upload; the fake bridge receives `{protein_id, ligand_ids}`, then `{protein_file, ligand_files}` after New Session and Local Files |
| A6 | EC1 — "plus the headless probe at close" | Manual (at close): the real-data run below, steps 1–4, as a headless-browser check against a throwaway stack (`python3 tools/stack_harness.py up --tag <tag>`) | As in the real-data run |
| A7 | EC2 — "Mixed shows the Protein ID field, the protein upload, the Ligand IDs field and the ligand upload. An uploaded protein with ligand IDs and uploaded ligands runs with `protein_file`, `ligand_ids` and `ligand_files`" | `test_stage7_source.py::test_mixed_runs_an_uploaded_protein_with_ligand_ids_and_uploaded_ligands`; `test_stage7_gui.py::test_the_mixed_panel_runs_an_upload_with_ligand_ids_and_uploads` | The radio offers `mixed` labelled "Mixed"; the four widgets are visible; the run's source keys are exactly `{protein_file, ligand_ids, ligand_files}`; the summary names the upload and ATP |
| A8 | EC2 — "A Protein ID together with a protein upload is refused with an error naming the protein, and no run starts" | `test_stage7_source.py::test_mixed_refuses_a_protein_id_together_with_a_protein_upload`; `test_stage7_gui.py::test_mixed_refuses_a_protein_id_with_an_upload` | `run_source` raises `FormError` with `field == "Protein"`; `Outcome.error` contains "Protein"; no bridge, no Job folder; the GUI shows it in `action-error` |
| A9 | EC2 (design upload rule) — in Mixed a protein upload clears the Protein ID field | `test_stage7_source.py::test_a_protein_upload_in_mixed_clears_the_protein_id_field` | `param_protein_id` is `""`; `run_source` has `protein_file` and no `protein_id` |
| A10 | EC3 — "A chat message that names a source the current mode does not use switches the mode to `mode_for_source(...)`, and the reply says so. A named `protein_id` replaces a protein upload, a named `ligand_folder` replaces uploaded ligand files, and named `ligand_ids` replace a ligand folder" | `test_stage7_source.py::test_a_named_protein_id_replaces_the_upload_and_switches_the_mode`, `::test_a_named_protein_id_with_uploaded_ligands_switches_to_batch_processing`, `::test_a_named_ligand_folder_replaces_uploaded_ligand_files`, `::test_named_ligand_ids_replace_a_ligand_folder_and_switch_the_mode`, `::test_a_named_source_the_mode_uses_does_not_switch_it` | The replaced key is gone from `state.params`; `input_mode` becomes `rcsb` / `folder` as `mode_for_source` says; the last reply names the new mode's label; `run_source` is the named source; no switch and no line when the mode already uses the key |
| A11 | EC3 — "A Load sets the mode from the loaded Parameters" | `test_stage7_source.py::test_a_load_sets_the_mode_from_the_loaded_parameters` (rcsb, local_files, mixed) | `input_mode` equals the loaded Parameters' mode; `resume_session` returns True |
| A12 | EC4 — "If all three Center fields (or all three Box size fields) are empty, `center` (or `box_size`) is removed from the Parameters, and Run is refused naming `center` (`box_size`) as missing … A refusal starts no bridge, writes no checkpoint or draft … That includes an all-empty group in a redock: the plan checks for missing Parameters before it checkpoints" | `tests/acceptance/7/test_stage7_cleared_fields.py::test_an_emptied_docking_box_group_is_removed_and_run_is_refused_naming_it`, `::test_an_emptied_docking_box_group_in_a_redock_is_refused_and_writes_nothing` (center, box_size each) | The key is absent from `collect_form_params` and from `state.params`; no bridge, no Job folder; in a redock no staged plan, no new revision and no draft; `center`/`box_size` named in the error or the reply |
| A13 | EC4 — "A partly filled or unparsable Docking box field, or an empty or unparsable pH or Exhaustiveness field, returns an `Outcome.error` that names the field's label … This holds for Run, the redock plan and Save Session. A refusal starts no bridge, writes no checkpoint or draft, and leaves `state.params` unchanged" | `test_stage7_cleared_fields.py::test_collect_form_params_raises_a_form_error_naming_the_field`, `::test_run_is_refused_naming_the_field_and_changes_nothing`, `::test_a_redock_plan_is_refused_naming_the_field_and_changes_nothing`, `::test_save_session_is_refused_naming_the_field_and_writes_no_draft` (8 field cases each) | `FormError` (a `ValueError`) with `field` = the label and `str(e)` starting with it; each action's `Outcome.error` contains the label; no bridge, no Job folder, revision count unchanged, no draft, `state.params` equal to before |
| A14 | EC5 — "`max_workers(state)` with `param_max_workers` set to None or `""` returns the bound without raising" | `test_stage7_cleared_fields.py::test_max_workers_tolerates_an_empty_workers_field` | Returns `max_workers_for(cap, effective_cpu)` |
| A15 | EC6 — "A run raising an exception with an empty message ends as failed: `get_error()` is non-empty, the traceback is logged (logger `ui.orchestrator_bridge`), and `process_docking_bridge` sets `job_done` and posts a "Workflow failed: …" reply. The same holds for a `BaseException` that is not an `Exception`" | `tests/acceptance/7/test_stage7_run_ending.py::test_an_exception_with_an_empty_message_ends_as_a_failure`, `::test_a_base_exception_ends_as_a_failure`, `::test_an_exception_with_a_message_keeps_it` | Real bridge thread (the bridge built by `harness.bridge(harness.fake_tools())`, `WorkflowOrchestrator` patched by the test to raise): `get_error()` is `"RuntimeError"` / `"Halt"` (the type name) or the message when there is one; a `ui.orchestrator_bridge` record carries that exception's `exc_info`; `job_done` True and the reply starts "Workflow failed: " |
| A16 | EC6 — "A finished bridge with no result and no error, or a result whose status is not `completed`, `cancelled` or `failed`, also ends as failed with a reply" | `test_stage7_run_ending.py::test_a_finished_run_without_a_known_outcome_ends_as_failed` (no result, `running`, `""`, no status) | Returns True, `job_done` True, reply starts "Workflow failed"; a second poll posts nothing |
| A17 | EC7 — "any ending other than `completed` (including `cancelled`, or no result and no error) sets the panel error, and a geometry command waiting for it gets a chat reply" | `test_stage7_run_ending.py::test_the_box_picker_prep_ends_visibly` (cancelled, no result, unknown status), `::test_the_box_picker_prep_sets_the_panel_error_without_a_waiting_command` | `box_picker_error` set; exactly one new assistant reply when a command waited; the bridge and the queue are cleared; no geometry applied |
| A18 | EC8 — "While this client's docking bridge runs, or a save or a delete is in progress (`state.busy`), `run_control.run_docking`, `confirm_redock` and `save_session` return an `Outcome.error` with the reason. They start no bridge, write no checkpoint or draft, and keep a staged redock plan. The guard is `ui.core.run_control.blocked_reason(state)`" | `tests/acceptance/7/test_stage7_guards.py::test_busy_lives_in_the_gui_session_with_its_reasons`, `::test_blocked_reason_names_a_running_bridge_first_then_busy`, `::test_run_docking_is_refused_while_blocked`, `::test_a_redock_is_not_planned_while_blocked`, `::test_confirm_redock_is_refused_while_blocked_and_keeps_the_plan`, `::test_save_session_is_refused_while_blocked` (running, saving, deleting each) | `blocked_reason` None when idle, `BUSY_REASONS[busy]` while busy, the running reason first; each action's error contains that reason; no new bridge, no Job folder, revision count unchanged, no draft; `pending_rerun` equal to the staged plan |
| A19 | EC8 — "In the GUI, Save Session is disabled while a delete runs" | `test_stage7_gui.py::test_save_session_is_off_while_a_delete_runs` | `save-session` enabled before, disabled while the delete's rmtree is held, enabled after; `state.busy` was DELETING meanwhile; `ui_nice.controller` re-exports the same SAVING/DELETING |
| A20 | EC9 — "If starting the run fails (the bridge's `start_workflow` raises `RuntimeError` or `OSError`), the result is an `Outcome.error` and a logged traceback. `job_id`, `job_name`, `viewed_job_id`, `bridge`, `job_done`, `run_log` and the interactive session keep their values from before the click" | `test_stage7_guards.py::test_a_new_run_whose_start_fails_leaves_the_state_as_before`, `::test_a_redock_whose_start_fails_leaves_the_state_as_before` (each error type) | `Outcome.error` set; a log record carries the raised exception's `exc_info`; the seven values (bridge and session by identity) equal those before |
| A21 | EC10 — "a Job without saved Parameters … and a Job whose Parameters no input mode can show … `resume_session` returns False. The state is left as after New Session (`job_id` None, no active session, form unchanged), `viewed_job_id` is the loaded Job, and a reply says why" | `tests/acceptance/7/test_stage7_load.py::test_a_job_without_showable_parameters_loads_view_only` (prep Job; Protein ID + file Job) | False; `job_id` None; no active Session; form and `state.params` equal to before; `viewed_job_id` is the Job; the last message is an assistant reply other than the greeting |
| A22 | EC10 — "A following Run starts a new Job and writes nothing into the loaded Job's folder" | `test_stage7_load.py::test_a_run_after_a_view_only_load_starts_a_new_job`, `::test_a_job_with_showable_parameters_still_resumes` | A new Job id is started (not the loaded one, no redock plan); the loaded folder's files and bytes are unchanged; an ordinary Load still returns True and activates |
| A23 | EC11 — "Starting the box picker's prep leaves `state.parser.parsed_workflow` and `state.params` unchanged, so a chat follow-up still reports a missing Docking box. Prep needs only a protein source: an invalid pH or Docking box field does not refuse it" | `tests/acceptance/7/test_stage7_prep_and_catches.py::test_prep_leaves_the_parser_and_the_parameters_unchanged`, `::test_prep_needs_only_a_protein_source` (5 field cases) | Same `parsed_workflow` object, equal content, still missing `center`/`box_size`; `state.params` equal; the prep starts with the protein ID |
| A24 | EC12 — "a `ValueError` from validation shows "Validation error: …", but a programming error (for example a `TypeError`) propagates … In `rename_session_file`, an `OSError` or `ValueError` gives "Rename failed: …", and any other exception propagates. `chat.parse_failed` logs the exception with its traceback" | `test_stage7_prep_and_catches.py::test_run_docking_reports_a_validation_value_error`, `::test_run_docking_lets_a_programming_error_propagate`, `::test_prep_reports_a_validation_value_error`, `::test_prep_lets_a_programming_error_propagate`, `::test_rename_reports_os_and_value_errors`, `::test_rename_of_a_job_without_results_reports_it`, `::test_rename_lets_any_other_exception_propagate`, `::test_parse_failed_logs_the_exception_with_its_traceback` | "Validation error: bad workflow" for a `ValueError`; `TypeError` raised out of `run_docking` and `start_box_picker_prep`, no bridge; "Rename failed: …" for `OSError`/`ValueError`/missing results, `KeyError` raised; a `ui.core.chat` record at WARNING or above with the exception and its traceback, reply unchanged |
| A25 | EC13 — "The characterisation tests in `tests/characterization/7` stay green" | `python3 -m pytest tests/characterization/7 -p no:cacheprovider` | 55 passed |
| A26 | EC13 — "… and so do the host tier and the GUI tier" | Manual: `python3 -m pytest -q -p no:cacheprovider` and the GUI-tier command of `CLAUDE.md` with `tests/acceptance/7/test_stage7_gui.py` added | Both green (the GUI tier with `--fail-on-skip`) |
| A27 | EC "reproduced first" — "Each named defect is reproduced first (a failing test against today's code), then fixed" | Manual (builder, per slice): run the slice's acceptance checks on `stage-7-start` before the fix, and record the failing names in the commit message | Each slice's checks fail before its fix and pass after (the verified baseline is the paragraph at the top) |
| A28 | Q2 State integrity — "no Pose is ever labelled with Parameters that did not produce it" (the part this stage touches: the checkpointed source is the docked source) | A1 (the checkpoint assertion), A12, A13 (no checkpoint on a refusal), A20, A22 | A checkpoint never names a source or a box the run did not use; a refused or failed action writes none |

## Harness needed

Added by `/amend-acceptance 7` (2026-12-11): construction moved into `tests/harness/` so these
checks survive Stage 13 with only the harness changed. They use the functions of
`docs/stages/13/stage.md` ("Harness functions" and "Harness for the migration") as written, the
same way Stage 4's amended GUI stop checks do, and import nothing Stage 13 adds or removes (no
`FakeToolServices`, `HttpToolServices`, `common.tool_port`, `call_mcp_tool` or
`orchestrator.services`; no direct `OrchestratorBridge(...)` call). Used, and the behaviour the
checks rely on:

- `harness.fake_tools(handlers=None, *, healthy=True)`: with no handlers (A15); never called,
  because the orchestrator the bridge builds is the test's own raising stand-in.
- `harness.bridge(tools: ToolServices) -> OrchestratorBridge` (A15's three checks in
  `test_stage7_run_ending.py`). The checks keep patching
  `services.llm_orchestrator.orchestrator.WorkflowOrchestrator` themselves (as the design says),
  so the returned object must be the real `OrchestratorBridge`, which builds its orchestrator
  through that module attribute when `start_workflow` runs (accepting the patched class whatever
  arguments the bridge passes it: the stand-in takes `*args, **kwargs`), runs
  `execute_workflow` in its own thread, and exposes `start_workflow(workflow, job_id,
  output_base)`, `is_running()` and `get_error()`; an exception from `execute_workflow` is logged
  with its `exc_info` on logger `ui.orchestrator_bridge`, as today. `harness.bridge` adds no
  logging, patching or thread of its own.

No function beyond the design's list is needed.

The GUI-tier checks (`test_stage7_gui.py`: A5, A7, A8) replace `ui.orchestrator_bridge.
OrchestratorBridge` with a recording stand-in; that is the GUI's bridge seam, not a tool call,
and stays in the test. Its factory now accepts and ignores any arguments, because Stage 13 has
the GUI's composition root pass the tool-call port to the bridge class
(`OrchestratorBridge(tools)`). They rely on `tests.nicegui_harness` (not a spec file; the
builder keeps it working) giving a page whose runs reach `ui.orchestrator_bridge.
OrchestratorBridge` at call time, as `ui_nice.controller.bridge_factory` does today.

## Real-data run (performed by the owner)
In the live GUI (and at close as a headless-browser check against a throwaway stack,
`python3 tools/stack_harness.py up --tag <tag>`, then `down`):
```
1. Setup tab, Local Files: upload a protein file (e.g. a 6LU7 .pdb you keep locally).
2. Switch to RCSB IDs; enter Protein ID 6LU7 and Ligand IDs ATP; fill the Docking box, then clear Center Y.
3. Press Run Docking.
4. Fill Center Y, press Run Docking, let it finish (the first parameter checkpoint is printed below).
   Then: python3 -c "import json,sys; p=json.load(open(sys.argv[1]))['parameters']; print({k: v for k, v in p.items() if k.startswith(('protein', 'ligand'))})" \
         <OUTPUT_BASE>/<job_id>/checkpoints/rev_000001_parameters.json
5. New Session; switch to Mixed; upload the same protein; enter Ligand IDs ATP; Run Docking.
```
Expected:
- Step 3: no run starts; the error next to the buttons names "Center Y".
- Step 4: the summary showed Protein 6LU7 before the run; the run docks 6LU7 (the Results tab
  shows 6LU7's receptor, not the upload); the printed first checkpoint has `protein_id` "6LU7",
  `ligand_ids` ["ATP"] and no `protein_file` or `ligand_files` key. (`workflow_manifest.json` holds only
  the revision events; the Parameters are in the checkpoint file the command reads.)
- Step 5: the summary names the uploaded file and ATP; the run docks the uploaded protein with ATP
  (the same command on that Job prints `protein_file` and `ligand_ids` ["ATP"], and no `protein_id`).

## Negative and edge cases
- Mixed with a Protein ID and an upload → refused naming "Protein", no Job (A8).
- Batch Processing with a folder and ligand files → `mode_for_source` None (A4); the chat and
  upload rules keep the GUI from building it (A10).
- A Job with both `protein_id` and `protein_file` (a CLI Job) → loads view only (A21, A22).
- A box-picker prep Job (results, no Parameters) → loads view only (A21).
- Unparsable values: `"ten"`, `"1,5"`, `"neutral"`, `"8.5x"`; empty values: `""` (A13).
- `param_max_workers` None or `""` (A14).
- An exception with an empty message; a `BaseException` subclass; a message kept as is (A15).
- A result with status `running`, `""` or no status after the thread ended (A16).
- The prep ending `cancelled`, with nothing, or with an unknown status; with and without a waiting
  geometry command (A17).
- Blocked by a running bridge and by `busy` at once → the running reason (A18).
- `start_workflow` raising `RuntimeError` and `OSError`, for a new Job and for a redock (A20).
- Prep with an invalid pH, Exhaustiveness or Docking box field → still starts (A23).
- `rename_job` raising `FileNotFoundError` (real), `OSError`, `ValueError`, `KeyError` (A24).

## Not covered
- The wording of the busy marker and of the four replies amended on 2026-12-24: the checks
  require the Job to be named and the word "session" to be absent, not a sentence. The source-wide
  list of GUI strings is Stage 23's EC7
  (`tests/acceptance/23/test_stage23_structure.py`, `test_stage23_gui.py`), not Stage 7's.
- The real browser and the real services: the GUI checks use NiceGUI's `user` fixture and a fake
  bridge. The headless probe and the owner's run (A6, real-data run) cover them.
- How NiceGUI reports a programming error that propagates out of an event handler (the stage
  marks it unverified). EC12 is checked at `ui/core` only; no GUI check asserts that the
  `TypeError` is logged rather than shown, because what NiceGUI does with it is not yet known.
  If the builder adds the logging wrapper the design mentions, its unit test is the builder's.
- The exact wording of the chat's mode-switch line and the view-only reply: the checks require the
  new mode's label and a non-greeting assistant reply, not the sentence.
- The log level split in `parse_failed` (WARNING for `ValueError`/`OSError`, ERROR otherwise) is a
  design detail, not an exit criterion; the check requires WARNING or above.
- Whether the bridge re-raises a non-`Exception` after recording it: EC6 does not require it; the
  check only requires that anything that escapes the thread is that same exception.
- A failed start's leftover Job folder (one checkpoint, no results) is accepted by the design's
  risks and is not checked.
- Thread timing of a real orchestrator run: only an immediate raise is exercised.
- The Sessions tab's Load handler ignoring the return value, the controller's `busy` property for
  SAVING (only DELETING is driven through the GUI), and the Run button's own guard in `setup_tab`:
  covered by the existing GUI tests and by A18 at core.
