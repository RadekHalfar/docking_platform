# Stage 23 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 23`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 23`).

Files (`tests/acceptance/23/`):
- `stage23_support.py`: helpers. `say` types a message the way a user does: the CLI's
  `split_commands`, then `recognize_intent`, then its dispatch; the GUI chat's `submit`. This is
  R10-33/R10-38's "user command paths". `gui_run_attempt` runs Run Docking and Confirm redock on
  the real `OrchestratorBridge` (`harness.bridge`). The helpers reuse Stage 9's drivers and Stage
  12's scripted CLI.
- `test_stage23_rerun_rule.py`: EC1, plus EC3's "what has not run" row.
- `test_stage23_one_run.py`: EC2. `hold_a_run.py` is not a test: it holds a run in another
  process.
- `test_stage23_parameters.py`: EC4 and EC5.
- `test_stage23_structure.py`: EC3, EC6, EC7 (source), EC8 (server), EC9 and EC10.
- `test_stage23_gui.py`: the **GUI tier**. It covers EC7 (the page as built) and EC8 (the
  widgets). The build must add it to the CI `gui-tier` job's file list and to CLAUDE.md's GUI-tier
  command. On the host it skips (`importorskip("nicegui")`).

Run (host): `python3 -m pytest tests/acceptance/23 -p no:cacheprovider`. The GUI tier is CLAUDE.md's
GUI-tier command with `tests/acceptance/23/test_stage23_gui.py` added.

Tests per exit criterion: EC1 24 · EC2 8 · EC3 11 · EC4 25 · EC5 30 · EC6 3 · EC7 2 host + 2 GUI
· EC8 4 host + 1 GUI · EC9 8 + 1 manual · EC10 1. That is 116 host tests and 3 GUI-tier tests.

Before the build (checked 2026-12-24 at `3e84d03` with `PLAYBOOK_RUN_ALL_SPECS=1`), 94 host tests
failed for the reasons the reviews give. 23 passed. Those 23 are the GUI half of a parity row
(today's GUI rule is the agreed rule), the typed-box rows, and guards that already hold: the run
order lives in one file, there are no import-linter exceptions, and Ctrl+C frees the Job.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 "A bare `rerun` with nothing changed since a completed run: both reply that there is nothing to rerun and no Tool is called" | `test_stage23_rerun_rule.py::test_a_bare_rerun_with_nothing_changed_runs_nothing[cli,gui]`, `::test_the_other_run_words_follow_the_same_rule` (`redock`, `run`) | The reply matches "nothing to rerun" (or "redock"). No Tool call, no new run record entry. |
| A2 | Public interface: `RerunPlan` "gains a `reason`" | `::test_an_empty_plan_says_why` | The empty plan has a truthy `reason`. A plan with Steps has none. |
| A3 | EC1 ""dock with vina" when the algorithm is already Vina: both reply "already"" | `::test_dock_with_vina_docks_once_then_says_already_vina[cli,gui]` | The first "dock with vina" plans dock + visualize. The second says "already … Vina", calls no Tool and adds no run. |
| A4 | EC1 "After a run that failed … at Step *k*: both plan Steps *k*..5" | `::test_after_a_failed_run_both_resume_from_the_step_that_failed` (dock, prepare_protein, prepare_ligands × cli, gui) | The plan is exactly *k*..5. The rerun completes and a save succeeds. |
| A5 | EC1 "… or was interrupted at Step *k*" | `::test_after_an_interrupted_run_both_plan_the_same_steps_from_the_interrupted_one` | On copies of one Job interrupted at the protein's preparation, the CLI plan equals the GUI plan. It includes prepare_protein, dock and visualize, in Workflow order. (Weaker than "exactly *k*..5"; see Gaps 1.) |
| A6 | EC1 "(only those the Job was asked to run)" | `::test_a_failed_run_resumes_only_steps_the_job_was_asked_for` | The Job ran `[get_input_files, prepare_protein]` and failed at the preparation. Both front ends plan `[prepare_protein]` alone. |
| A7 | EC1 "a smaller rerun still plans its Steps (Stage 9 EC6/EC7)" | `::test_a_smaller_rerun_after_an_interrupted_run_still_plans_its_steps` | A centre change after an interrupted run still plans prepare_protein, dock and visualize. Both front ends plan alike. |
| A8 | EC1 "A CLI request that does not mention visualization runs all five Steps" | `::test_a_cli_request_that_does_not_mention_visualization_runs_all_five_steps` | The LLM's reply lists four Steps. `convert_docked_poses` is still called, and `services_executed` lists all five Steps. |
| A9 | EC1 "A save reports and records the Steps it saved" | `::test_a_save_reports_and_records_the_steps_it_saved[cli,gui]`, `::test_a_save_of_a_job_that_never_visualized_does_not_claim_it` | `metadata.json` has `steps_saved` ⊇ {dock, visualize}. A Job that never visualized records dock and not visualize. The reply names every saved Step, by name or by `STEP_LABELS`. |
| A10 | Scope "one default box for both front ends (fork 1)" | `::test_both_front_ends_propose_the_same_default_box` (holds under both fork options); `::test_the_default_box_is_the_parameter_tables` (**fork 1 (a) only**) | The CLI's legacy offer, once taken, equals the box the GUI picker fills in. Under fork (a) both are [25.0, 30.0, 35.0]. |
| A11 | EC2 "a second run on that Job is refused in the CLI and in the GUI … (another thread, another GUI tab …). Nothing is appended …, and no Tool is called" | `test_stage23_one_run.py::test_a_second_run_while_one_is_going_is_refused` (cli→cli, cli→gui, gui→gui, gui→cli) | The second Session runs in another thread while the first is at its dock. Its output contains "already running". The run-record count is unchanged and its Tool services got no call. The first run completes. |
| A12 | Public interface `JobAlreadyRunning` from `execute_workflow` | `::test_the_orchestrator_refuses_a_second_live_run_of_a_job` | An exception named `JobAlreadyRunning` whose text says "already running". No Tool call, one run recorded. |
| A13 | EC2 "another process"; "After a run is interrupted (its process gone), the Job runs again without a manual step" | `::test_a_run_going_in_another_process_is_refused_then_the_killed_job_runs_again[cli,gui]` | A child process (`hold_a_run.py`) holds a run at its dock, and the run is refused as above. Once that process is killed, the next run completes without a manual step. **Fork 2 (a)**: under (b) the killed Job is refused until its heartbeat goes stale. |
| A14 | EC2, an interrupted run frees the Job at once | `::test_a_run_interrupted_by_ctrl_c_leaves_the_job_runnable_at_once` | After Ctrl+C, the same Session's `rerun` runs and completes. |
| A15 | EC3 "begin, merge and end … each live in one place in M2" | `test_stage23_structure.py::test_a_runs_begin_merge_and_end_each_live_in_one_place` | `begin_run`, `merge_results` and `end_run` are each called from at most one product file, under `services/llm_orchestrator/`. |
| A16 | EC3 "… and the save gate" | `::test_the_save_gate_is_defined_once` | One `save_block` definition, in M2. |
| A17 | EC3 "what has not run" in one place (R9-8: the run record) | `test_stage23_rerun_rule.py::test_a_rerun_already_run_by_another_session_is_not_planned_again` | Another Session ran this Session's pending change. Here `rerun` then says nothing to rerun, calls no Tool, and leaves nothing pending. |
| A18 | EC3 "the CLI's `services_planned`/`last_results` assembly, rerun fallback, component-id rule, update validation and folder precheck are gone" and "A check that names those rules replaces Stage 10's proxy" | `test_stage23_structure.py::test_the_cli_holds_no_session_rule` (5 named rules); `::test_an_update_the_parser_refuses_is_refused_by_the_cli_too` | `nlp_orchestrator.py` holds none of these: `CORE_PARAMS`, `services_planned`, a `last_results=` argument, a component-id function or `max_length=`, or `validate_local_file`/`validate_local_folder`/`LOCAL_FILE_EXTENSIONS`. A CLI update to a zero-size box writes nothing. |
| A19 | EC4 "A key … the parameter table does not hold is dropped from all four LLM readers' results" | `test_stage23_parameters.py::test_a_key_the_table_does_not_hold_is_dropped` (3 keys × 4 readers) | `{key: 42, "remove_waters": True}` reads as `{"remove_waters": True}`. |
| A20 | Public interface `PARAMETERS`/`ParameterSpec`; `DEFAULT_PARAMETERS`, `CORE_PARAMS` derived | `::test_the_table_holds_every_parameter_and_the_defaults_are_derived_from_it` | Each spec has `name`, `shape`, `default`, `steps`, `llm_settable` and `prompt`. The table covers both derived names, and its defaults equal `DEFAULT_PARAMETERS`. |
| A21 | EC4 "No parameter default is written outside the table: … `step_table.py`, `workflow_parser.py`'s fill loop, or the prompt text" | `::test_no_default_is_written_again_in_the_steps_or_the_parser[step_table.py, workflow_parser.py]`, `::test_no_prompt_writes_a_default_by_hand`, `::test_the_request_prompt_carries_each_settable_parameters_text_from_the_table` | None of these appears: `.get/.setdefault/.pop("<p>", <its default>)`; or a string line naming a parameter, "default" and its value. The request prompt holds every settable spec's `prompt`. |
| A22 | EC4 "The allowed-field lists are derived from the table" | `::test_the_allowed_field_lists_are_not_written_by_hand`, `::test_each_update_reader_offers_every_settable_parameter` | No string constant outside `workflow_definition.py` lists three or more parameter names. Both update readers' prompts name every LLM-settable parameter. |
| A23 | EC4 "One function reads a parameter change for both front ends. An `LLMError` there reaches the user as a typed failure, not `{}`" | `::test_the_one_change_reader_raises_an_llm_failure`, `::test_both_front_ends_read_a_change_through_the_one_reader`, `::test_a_cli_change_the_llm_cannot_read_tells_the_user_why`, `::test_a_gui_change_the_llm_cannot_read_tells_the_user_why` | `read_change` raises an `LLMError`. Both the CLI and `ui/` call `read_change`. The CLI and the GUI both show "the provider is down", and the Parameters are unchanged. |
| A24 | EC4 "`temperature` and the inline timeouts come from checked-in config" | `::test_temperature_and_the_timeouts_come_from_config` | No call in `services/llm_orchestrator/` or `nlp_orchestrator.py` passes `temperature=` or `timeout=` a number written in place. Today there are ten such calls. |
| A25 | EC5 "A reply whose `center` or `box_size` holds a number the user's text does not, sign included, has that box dropped"; "A box the user typed is kept"; "the lost-minus reproduction" | `::test_a_box_number_the_user_did_not_type_drops_that_box` (6 cases × 4 readers) | Four kinds of box are dropped: an invented centre, an invented size, `10.7` against a typed `-10.7`, and a box with one invented number. A typed box (decimals or not, sign kept) is kept. Other keys are kept. |
| A26 | EC5 "The "y" clarification answer" | `::test_a_clarification_answer_of_y_gives_no_box[center, box_size]`, `::test_the_cli_asks_again_after_an_answer_of_y` | `extract_updates_with_llm(..., "y", target)` gives `{}`. The CLI's hybrid clarification asks the centre question again. |
| A27 | EC5 "The front end asks for the box again, as it does when none was given" | `::test_the_cli_asks_again_for_a_box_the_user_did_not_give`, `::test_the_gui_asks_again_for_a_box_the_user_did_not_give`, `::test_the_cli_keeps_a_typed_minus_sign` | The CLI asks its first question, and the GUI replies, exactly as they do for a reply with no box. The GUI form's box stays empty. `-12, 5, 3` is saved as typed. A reply that loses the sign is asked about again. |
| A28 | EC6 "The same Parameters saved from the GUI and from the CLI give byte-identical `docking_box.json` and equal `box_size`/`center` in every checkpoint and in `metadata.json`" | `test_stage23_structure.py::test_the_same_box_saved_from_both_front_ends_gives_the_same_files` | Every Parameters checkpoint and `workflow_parameters.json` of both Jobs hold three floats. The bundles' `docking_box.json` bytes are identical once the CLI's Job id is replaced by the GUI's (see Gaps 3). The `metadata.json` boxes are equal as JSON text. |
| A29 | EC6 "A five-character component id typed at the CLI's ligand question is taken as an id" | `::test_a_five_character_component_id_is_taken_at_the_ligand_question`, `::test_a_five_character_component_id_in_a_request_is_not_searched_for` | `A1I98` becomes `ligand_ids`. A request naming it calls no `search_ligands`. |
| A30 | EC7 "No user-visible string in `ui/`, `ui/core/` or `ui_nice/` calls a Job a "session". The check lists the strings, with an allow-list" | `::test_no_user_visible_gui_string_calls_a_job_a_session`, `::test_the_word_check_sees_the_gui_strings`; GUI tier `test_stage23_gui.py::test_the_page_calls_a_stored_job_a_job[completed, failed]` | The source scan finds no such string; the list prints on failure. It skips docstrings, logging, `.mark/.classes/.props/.style` arguments and identifier-like strings. The `CONVERSATION` allow-list is empty. The page built (Setup, the stored-Jobs tab, Results viewing a completed and a failed Job) shows no such text. `GuiSession` keeps its name. |
| A31 | EC8 "`save_upload` refuses a file over the configured size and an upload batch over the configured count, with a message naming the limit and writing nothing" | `::test_the_limits_are_positive_whole_numbers`, `::test_a_file_over_the_size_limit_is_refused_naming_the_limit_and_writing_nothing`, `::test_a_batch_over_the_count_limit_is_refused_naming_the_limit_and_writing_nothing`, `::test_one_file_over_the_size_limit_refuses_its_whole_batch` | Over the limit, `UploadRefused` is raised, its text gives the limit, and the upload folder stays empty. A file or batch exactly at the limit is saved. |
| A32 | EC8 "The widget sets the same limits" | GUI tier `test_stage23_gui.py::test_the_upload_widgets_set_the_configured_limits` | Every `ui.upload` has `max-file-size` = the configured size. Every multi-file one has `max-files` = the configured count. |
| A33 | EC9 "Run status, Intent names and save scopes are enums" | `::test_run_status_intent_names_and_save_scopes_are_enums[run status, Intent names, save scopes]`, `::test_intent_recognition_gives_enum_members` | Each value set is held by an `Enum` class in `services/llm_orchestrator/` or `common/`. `deterministic_intent` returns enum members for the intent and the scope. |
| A34 | EC9 "`state_manager` is typed and the `isinstance` gate is gone" | `::test_state_manager_is_typed_and_the_isinstance_gate_is_gone` | No `state_manager` argument or attribute in M2 is unannotated or `Any`, and there is no `isinstance(…, WorkflowStateManager)`. |
| A35 | EC9 "`WorkflowParser` writes no Revision" | `::test_the_workflow_parser_writes_no_revision` | `workflow_parser.py` names no Revision writer. |
| A36 | EC9 "The package `__init__` exports no adapter class" | `::test_the_package_exports_no_adapter_class` | None of `llm_adapters`' `*Adapter` classes is in the package's `__all__` or reachable as its attribute. |
| A37 | EC9 "mypy stays at 0, and import-linter at 0 exceptions" | `::test_mypy_stays_at_zero_and_import_linter_at_no_exception`; Manual: `pre-commit run mypy --all-files` and CLAUDE.md's `lint-imports` container command | The baseline is ≤ 0 and `.importlinter` has no `ignore_imports` line. mypy passes; lint-imports keeps every contract with 0 broken. |
| A38 | EC10 "R10's stage file and the M3 gate text state the relaxed criterion. The plan's Future Work has a row for a recorded docking seed" | `::test_the_r10_gate_states_the_relaxed_criterion` | `docs/stages/R10/stage.md`'s Real-data example says "identical inputs and identical derived files" and no longer says "identical saved bundle contents". The Future Work row has no check: a recorded docking seed is delivered, and Stage 27's A6 and A19 check it. |
| A39 | Q3 front-end parity | A1, A3–A9, A11, A17, A23, A27, A28 | Each row runs the same Job state through both front ends via their user command paths. |
| A40 | Q2 state integrity (concurrent and interrupted writes) | A11–A14, A17 | A second live run is refused, and a dead run frees the Job. |

## Real-data run (performed by the owner)
A throwaway stack on the stage's images, with local Ollama `gemma3:4b`, in Git Bash at the repo root:
```
./docker_build.sh --tag s23 --test
python3 tools/stack_harness.py up --tag s23          # prints dockingtest-<id>
MSYS_NO_PATHCONV=1 docker compose -p dockingtest-<id> -f docker-compose.yml -f docker/compose.harness.yml \
  run --rm -it -e LLM_PROVIDER=ollama -e LLM_MODEL=gemma3:4b -e LLM_ENDPOINT=http://host.docker.internal:11434 \
  script-runner python nlp_orchestrator.py --interactive
docker compose -p dockingtest-<id> port ui 3000      # the GUI's address, for two browser tabs
python3 tools/stack_harness.py down --project dockingtest-<id>
```
(The compose flags follow `tools/stack_harness.py`'s own calls. They are unverified as a hand-typed
command, so adjust them to the harness's printout if they differ.)

Expected:
1. CLI: `new dock MK1 into 1HSG at -12, 5, 3 with a box of 20 20 20`. The summary shows
   `Docking Center: [-12.0, 5.0, 3.0]`; answer `y`. The run completes all five Steps.
2. CLI: `rerun` replies that there is nothing to rerun, and no Step runs.
3. CLI: `dock with vina` docks once (dock and visualization). Typed again, it says the algorithm
   is already Vina, and nothing runs.
4. CLI: `save results as cli_a` names the Steps it saved.
5. GUI tab 1: run 1HSG with MK1 and the same box; the run completes. Load the CLI's Job in tab 1 and
   tab 2, change the centre in both, and press Run Docking (then Confirm) in tab 1. While it runs,
   do the same in tab 2: it is refused with "already running", and tab 1's run completes.
6. GUI: save the GUI Job as `gui_a`. The reply names the Steps saved. The two bundles'
   `docking_box.json` differ only in `job_id`, and both show `[-12.0, 5.0, 3.0]` and
   `[20.0, 20.0, 20.0]`.
7. No page text calls a stored Job a "session".

## Negative and edge cases
- A run word other than `rerun` (`redock`, `run`) follows the same rule (A1).
- A box with one number the user did not type, decimals against integers, and a sign lost by the
  LLM (A25).
- A clarification answer of `y` for the centre or the size (A26).
- A batch with one oversize file writes none of its files. A file or batch exactly at the limit is
  saved (A31).
- A Job asked for a subset of Steps never gets a Step added to its plan (A6).
- A change another Session already ran is not planned again (A17).
- A Ctrl+C'd run, and a killed process's run, do not hold the Job (A13, A14).
- A five-character id in a request is not name-searched (A29).

## Harness needed
None. The checks use `harness.orchestrator`, `harness.bridge` and `harness.cli_tools` (through
Stage 12's `cli`), plus Stage 9's frozen drivers. The builder keeps those drivers working. The
GUI tier needs the existing `tests.nicegui_harness` helpers `open_sessions`, `open_results`,
`sessions_listed`, `results_loaded` and `completed_job_on_disk`. When the stored-Jobs tab is
renamed, the harness helper changes, not this test.

## Gaps in the stage design (proposed rewordings)
1. **EC1, interrupted at Step *k***. Read strictly, "plan Steps *k*..5" after an *interrupted*
   run contradicts Stage 9 EC7. There, an interrupted run's own Steps are all planned again (frozen
   `test_the_steps_of_an_interrupted_run_are_planned_again_and_then_it_can_be_saved` expects every
   Step). A5 and A7 check the form both can meet: both front ends plan alike, include *k*..5, and
   add nothing the Job was not asked for. Proposed: "after a failed run, *k*..5; after an
   interrupted run, at least *k*..5 and at most the interrupted run's Steps".
2. **EC1, "dock with vina" when already Vina with a change pending.** This is not checked. Scope says
   "no run", but today's GUI rule (the agreed one) redocks the pending change. Proposed: "with nothing
   else pending". If the owner means "no run even with a pending change", frozen
   characterisation 9 `test_dock_with_vina_reruns_the_dock_with_every_pending_change` conflicts
   (see below).
3. **EC6, "byte-identical `docking_box.json`".** The file holds its `job_id`, so two Jobs can never
   write the same bytes. A28 compares the bytes after replacing one Job id with the other. Proposed:
   "byte-identical apart from `job_id`".
4. **EC8, the batch count.** `save_upload(name, data, upload_dir)` saves one file and cannot see a
   batch. The checks call `ui.core.uploads.save_uploads(files: Sequence[tuple[str, bytes]],
   upload_dir: Path) -> list[Path]`, which refuses the whole batch with `UploadRefused` and writes
   nothing. They read the limits through `ui.core.uploads.upload_limits()`, which returns an object
   with `max_file_size: int` (bytes) and `max_files: int`, read from the checked-in config. Neither
   name is in the design; fix both at approval (a rename is a rewire). EC8 should name the batch
   function.
5. **EC4, `read_change`'s module.** The design does not name it. The checks import it from
   `services.llm_orchestrator.workflow_llm_parser`, next to the other readers (a move is a rewire).
   `ParameterChange`'s fields are not designed, so only the failure path is checked.
6. **EC9, "mypy stays at 0".** mypy is not installed on the host, so the test reads the recorded
   baseline. The run itself is manual row A37 and the CI `types` job.
7. **Where the checks run.** The stage file puts EC7 and the GUI half of EC2 in the GUI tier.
   EC7's string list runs on the host (a source scan needs no NiceGUI), and the GUI tier adds a
   page check. The GUI half of EC2 runs on the host through `ui.core.run_control` and the real
   `OrchestratorBridge`. The page tier's `FakeBridge` never calls `execute_workflow`, so a page-level
   check would test the harness, not the refusal.
8. **Scope items with no exit criterion, so not checked:** "one save flow and one table of refusal
   messages" (R10-43), "Step facts derived from the step table" (R9-33, `/amend-acceptance 6b`),
   "one path model" and the R10-39 view duplication. If "one table of refusal messages" makes the
   CLI and GUI texts equal, frozen Stage 9 `CLI_RUNNING`/`GUI_RUNNING` and Stage 8's save-gate texts
   conflict.
9. **EC5 scope.** The rule "a box number counts only when the user's text holds it" changes every
   frozen check whose fake LLM reply carries a box the request does not type (see conflicts). The
   owner should confirm the rule applies to all four readers before approval.

## Conflicts with frozen checks
The stage file's list is confirmed, with these corrections and additions. Each needs
`/amend-acceptance <id>` before `/approve-stage`, unless noted as a rewire.

**Confirmed (the stage file's list):**
- 9 (characterisation 9), `test_9_session_table_unchanged.py`:
  - `test_rerun_with_nothing_changed_the_cli_runs_every_step` (A1)
  - `test_rerun_after_a_first_run_that_did_not_complete`: the CLI plans everything; A4 expects
    *k*..5, and also for `cancelled`
  - `test_dock_with_vina_reruns_the_dock_with_every_pending_change`: only its second half, the
    already-Vina rerun of a pending protein change (Gaps 2)
- 9, `test_stage9_sessions.py`: the `interrupted_job` fixture. A bare CLI rerun with nothing changed
  no longer runs, so neither its Ctrl+C nor its "killed" copy happens. That breaks
  `test_a_save_after_an_interrupted_run_is_refused`,
  `test_the_steps_of_an_interrupted_run_are_planned_again_and_then_it_can_be_saved` and
  `test_a_smaller_rerun_after_an_interrupted_run_still_plans_its_steps`.
- 9, `test_stage9_source_and_docs.py::test_the_cli_uses_core_params_only_for_the_bare_rerun`: it
  requires one `CORE_PARAMS` use in the CLI, while A18 requires none.
- 8 (characterisation 8), `test_8_cli_dispatch_rerun_save_unchanged.py`:
  - `test_a_rerun_with_nothing_pending_reruns_every_step_that_ran` (A1)
  - `test_a_rerun_with_no_previous_execution_is_refused`: likely the stage's second row. Its
    hand-built `last_results` and its message come from the CLI-only rule.
- 10, `test_stage10_front_ends.py::test_a_cli_rerun_keeps_what_the_job_was_asked_to_run`: it reads
  `services_planned` (A18).
- 10, `test_stage10_session_module.py::test_a_plan_adds_the_unfinished_steps_and_never_one_the_job_was_not_asked_for`:
  it drives the plan from a hand-set `last_results`, while R9-8 makes the run record the only source.
- 12, `test_stage12_llm_replies.py::test_a_parameter_of_the_wrong_shape_is_left_out`: the
  `some_other_key` rows (A19).
- 8, `test_stage8_ligand_and_box.py::test_an_answer_that_is_not_a_component_id_is_rejected_quoted_and_asked_again[HEME5]` (A29)
- 22, `test_stage22_rules.py::test_the_cli_keeps_its_four_character_rule_through_the_shared_check`:
  `HEME5` is refused, and `cli._is_probable_chem_comp_id` exists, while A18 forbids a component-id
  function in the CLI.
- R10-18 labels: 8 `test_stage8_save_gate.py::_gui_text`; 9 `GUI_RUNNING`; the message rows of
  characterisation 7, 8 and 10.
- 10, Stage 10's proxy: `test_stage10_source.py::test_the_cli_defines_only_what_the_design_lists`
  and `::test_the_cli_has_at_most_1760_lines` (R10-34; A18 replaces them).
- 6b: Step facts derived from the step table (no check here; Gaps 8).

**Added:**
- 9, `test_stage9_sessions.py::test_a_save_from_a_second_session_during_a_run_is_refused[cli, gui]`.
  Its `cli.rerun()` after `start()` has nothing changed, so under A1 nothing runs. The hook never
  fires and `seen[0]` raises `IndexError`.
- 10, `test_stage10_session_module.py::test_a_plan_is_the_steps_a_change_invalidates_in_order_and_writes_nothing`,
  row `(set(), [])`. It expects `== RerunPlan(steps=[], missing=[])`, but an empty plan now carries
  a `reason` (A2). The other rows hold if `reason` defaults to `None`, and so does
  `test_a_plan_is_a_frozen_dataclass`, which builds `RerunPlan(steps=…, missing=…)` without one. The
  builder must give `reason` that default.
- 10, `test_stage10_session_module.py::test_record_run_keeps_the_earlier_plan`: it pins
  `services_planned` in `last_results`, which R9-8 and R10-21 remove.
- 8 (characterisation 8), `test_a_rerun_after_a_workflow_cancelled_at_confirmation_runs_every_planned_step`:
  it plans from a hand-set `services_planned`.
- R9-14 (EC5) changes every frozen check whose fake LLM reply carries a box the request text does
  not hold. Such a box is now dropped, so the CLI asks for the box and the scripted answers run out.
  This was found by reading the code, not by running the built rule:
  - 11: `test_stage11_swap_and_source.py` and `test_stage11_fallbacks.py` use `PARSED` (centre
    `[1, 2, 3]`, box 20) with `REQUEST = "Download 6lu7 and ATP, prepare and dock"`.
  - 12: `test_stage12_front_ends.py`, through `workflow_reply(**BOX)` with `REQUEST`. Also
    `test_stage12_llm_replies.py::test_a_parameter_of_the_wrong_shape_is_left_out`, the `center`
    and `box_size` rows, whose "right" values (`[1, 2, 3]`, `[1.5]`) the texts "dock it", "set it"
    and "that one" do not hold.
  - 12b: `test_stage12b_front_ends.py` (`BOX`).
  - 17: `test_stage17_ligand_folder.py` (`BOX`).
  - characterisation 12: `test_12_parsers_unchanged.py` (`PARAMETERS` with a centre).
  
  Each needs either the box written into its request text (an amendment) or an owner ruling on
  EC5's scope (Gaps 9).
- R10-22, the one change reader. These frozen checks replace
  `nlp_orchestrator.extract_updates_from_command_with_llm` with a lambda:
  - Stage 9's `CliDriver.change`, which many suites use, this one included
  - 8 `stage8_support.py` and `test_stage8_failed_new.py`
  - characterisation 8, rows 150, 160 and 201
  - characterisation 10, row 206
  
  Once the CLI reads changes through `read_change`, those patches either fail (the attribute is
  gone) or no longer take effect. Retargeting them to `read_change` is not a pure rename: the
  signature and the return type differ. The owner should decide whether that counts as a rewire.
- R10-18, more GUI labels:
  - 7 `test_stage7_guards.py` (`DELETING == "Deleting session..."`)
  - 7 `test_stage7_gui.py` (`controller.busy == "Deleting session..."`)
  - characterisation 7 rows: `Starting docking session`, `Redock plan was for a different
    session`, `Session stopped.`, `No active session`
  - characterisation 8 `test_8_gui_save_gate_messages_unchanged.py`'s three texts
- R10-15 floats: no frozen check was found that compares a box's JSON text, and value comparisons
  hold, since `20 == 20.0`. This was checked by reading only.

## Not covered
- EC10's Future Work row for a recorded docking seed. Every dock records its seed, so the plan need
  not list it as future work (A38).
- Whether "already running" is shown on the page itself (the NiceGUI view of a refused Run Docking).
  The host check stops at `ui.core.run_control` and the real bridge (Gaps 7).
- That the upload limits come from a *checked-in* file. The checks read them through
  `upload_limits()` but cannot tell a config file from a constant. Review checks it.
- That `temperature` and the timeouts come from checked-in config. A24 only proves they are not
  literals at the call sites.
- A digit inside an id (`1HSG`, `6lu7`, `MK1`) counting as a typed number. Whether `1` in `1HSG`
  counts for a centre of `[1, …]` is left to the design. A25's texts avoid the question.
- The live LLM's handling of a negative centre, beyond the fake replies. That is only in the
  real-data run (step 1).
- Mutation strength of the moved rules. That is measured at close and in R13 (R9-38).
- `ui_nice/mol_viewer.js` is scanned with a plain string-literal pattern, not parsed, and strings
  built at run time are not seen. The GUI-tier page check covers what is drawn.
