# Stage 8 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 8`.

Amended 2026-12-11 (`/amend-acceptance 8`, owner): construction moves into `tests/harness/` so
the checks survive Stage 13 with only the harness changed (see "Harness needed"). The stand-in
orchestrators (`stage8_support.FakeOrchestrator`, characterisation's `_Orchestrator`) are now
the real orchestrator from `harness.orchestrator` on a Tool fake, with only `execute_workflow`
played in memory; `main()` builds its tool services through `harness.cli_tools`; the server
built in a child interpreter comes from `harness.tool_server`, and the services' `main()` get
`harness.service_env()`. No check's meaning, ID or expected value changed.

Amended 2026-12-24 (`/amend-acceptance 8`, owner) for the design of Stage 23
(`docs/stages/23/stage.md`, "Conflicts with frozen checks"): component ids are 1-5 characters in
the CLI as everywhere (R10-17), the GUI calls a stored Job a "Job" and not a "session" (R10-18),
one rerun rule owned by the Session module (R10-12, R10-16, R10-21) and one reader of a parameter
change (`read_change`, R10-22). What changed is listed under "Amended for Stage 23" below; the
rows that pin the new rule fail until Stage 23 is built.

Spec-test folders: `tests/acceptance/8/` (150 host checks in five files plus
`stage8_support.py`) and `tests/characterization/8/` (39 checks over the CLI's dispatch, Rerun
and save paths and the GUI save gate's messages; all passed on today's code until the Stage 23
amendment). No port contract suite (no port changes) and no eval set (no prompt, ranking or agent
behaviour changes). No GUI tier: `ui/core` runs on the host.

On today's code the acceptance set fails 119 checks, each for the defect or the missing
interface it names (verified 2026-12-05): a failed, cancelled or declined Rerun clears the pending
changes and the `rerun` dispatch returns True (so a chain goes on and, when a Step ran, the save
is allowed); the CLI saves after a run that did not complete; `save_block`, `SaveBlock`,
`discard_unstarted_job`, `validate_local_file`/`validate_local_folder`, `DEFAULT_BOX_SIZE`,
`_docking_box_offer`, `configure_cli_logging` and `configure_service_logging` do not exist; the
GUI gate reads `output_base / job_id`; a `new` whose run was started and failed (with or without a
Step executed) or was cancelled leaves the Session on the previous Job and returns True; a `new`
that failed before its run was started leaves the Session on the previous Job, keeps its folder
and returns True; a failed GUI start leaves its Job folder; an invalid local-file
flag or an unknown `CLARIFICATION_MODE` builds an LLM client first; the ligand helper returns free
text upper-cased and takes an out-of-range index as a cancel, and `search ligand` has its own
copy; ligand names typed during clarification are docked as IDs; the legacy clarification offers
`[10, 20, 30]`; importing the CLI and building an `MCPServer` call `basicConfig`; the tool
services' `main()` configure nothing; `compare` raises `UnicodeEncodeError` on a cp1250 pipe and
reads `--help` as a folder. The 29 that pass are constraints that must stay true: the GUI gate's
messages, the CLI's existing refusals, a `new` cancelled at confirmation, a completed `new`, a
single-command failure exiting 1, valid flags and modes not refused, a successful GUI start
keeping its folder, a listed index or ID taken at once, `compare` with no folder.

Run them:

```sh
python3 -m pytest tests/acceptance/8 tests/characterization/8 -p no:cacheprovider
```

The EC9 and EC10 checks start a fresh `python` subprocess (`sys.executable`; no socket, no
Docker, nothing written outside tmp and `__pycache__`), because the test process's root logger
already carries pytest's handlers.

## What the checks assume about the interface
Only the stage's "Public interface" section, plus existing names the CLI keeps:
`nlp_orchestrator.{main, process_workflow, _dispatch_intent, _run_command_chain,
_run_interactive_loop, _handle_save_results, _handle_search_ligand, _search_and_select_ligand_id,
_collect_missing_parameters, _docking_box_offer, configure_cli_logging,
VerbosityFilter, NO_LLM_MESSAGE, CLARIFICATION_MODE_HYBRID, CLARIFICATION_MODE_LEGACY}`, the
module attributes the existing CLI tests already replace (`parse_workflow_with_llm`,
`create_llm_client`, `WorkflowOrchestrator`, `compare_jobs`), and the orchestrator's `output_base`,
its ligand search (the CLI asks the
orchestrator to call the Tool `search_ligands` of `rcsb_downloader` with `{"name",
"max_results"}`; the checks see that call at the Tool fake, not at the orchestrator's tool-call
method) and `execute_workflow(workflow, job_id=, state_manager=)`. The stand-in orchestrator
(`stage8_support.FakeOrchestrator`) is the real orchestrator built by `harness.orchestrator` on
a Tool fake (`harness.fake_tools` with a `search_ligands` handler) with `execute_workflow`
replaced: it writes one state checkpoint per Step that ran and a merged `workflow_results.json`,
as the real one does. The tool services' modules are `services.<service>.server` with server
classes `RCSBDownloaderServer`, `LigandPreparerServer`, `ProteinPreparerServer`,
`MoldinaRunnerServer` and a `main()` each.

Two assumptions went with the Stage 23 amendment (2026-12-24):
- A parameter change is typed as a Session command and answered by a scripted LLM
  (`stage8_support.updates_client`, characterisation's `_updates_client`: a `FakeLLMClient` whose
  reply is `{"parameter_updates": {...}}`), so no check names the reader Stage 23 retargets
  (`extract_updates_from_command_with_llm` → `read_change(user_input, *, llm, current)`). The
  checks rely on the CLI reading the change with the LLM client it was given, and on the numbers a
  reply carries being typed in the command (R9-14).
- Which ligand answers are component ids is the one shared rule,
  `services.rcsb_downloader.structure_source.is_probable_component_id` (Stage 22's EC6, at the 1-5
  cap Stage 23's EC6 settles), not a CLI function: Stage 23's EC3 removes
  `nlp_orchestrator._is_probable_chem_comp_id`.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 — "A Rerun that ends `failed` or `cancelled` (a stopped dock), or that the user declines at "Execute partial rerun?", leaves `session.pending_changed_params` unchanged. `state` then shows `Last Status: parameters_changed`" … "The `rerun` dispatch returns False unless the Rerun completed" | `tests/acceptance/8/test_stage8_save_gate.py::test_a_rerun_that_did_not_complete_keeps_the_pending_changes` (failed with nothing run, failed after one Step, cancelled, declined) | Dispatch returns False; `pending_changed_params == {"protein_id"}` as before; `state` prints `Last Status: parameters_changed` |
| A2 | EC1 — "`save results as <name>` is refused: the message names the pending keys, no bundle folder is written and no question is asked" | `test_stage8_save_gate.py::test_save_after_a_rerun_that_did_not_complete_is_refused_naming_the_pending_keys` (same four endings) | Returns False; output has `❌ Cannot save:` and `protein_id`; no `saved_results/`; `input()` never called |
| A3 | EC1 — "Only a `completed` Rerun clears the pending changes" | `test_stage8_save_gate.py::test_only_a_completed_rerun_clears_the_pending_changes` | Failed Rerun: False, pending kept; completed Rerun: True, pending empty; then `save results as trial` writes `saved_results/trial` |
| A4 | EC1 — "… so a command chain stops there" | `test_stage8_save_gate.py::test_a_command_chain_stops_at_a_rerun_that_did_not_complete` | `rerun and save results as trial`: "0/2 steps completed", `Stopped after step 1 ("rerun") failed`, no bundle |
| A5 | EC1 (design slice 2: "`search_ligand`'s follow-up Rerun uses the same path") | `test_stage8_save_gate.py::test_the_search_ligand_follow_up_rerun_keeps_the_pending_changes_when_it_fails` | After choosing HEM and a failed Rerun: `ligand_ids` still pending; the save is refused naming `ligand_ids`; no bundle |
| A6 | EC2 — "One save gate, `save_block(session, running=...)`" (public interface: `SAVE_BLOCK_CODES`, frozen `SaveBlock`, re-exported) | `test_stage8_save_gate.py::test_the_save_gate_interface` | The five codes in the design's order; `SaveBlock` fields `code, changed=(), revision=None, status=None`; frozen; `services.llm_orchestrator.save_block`/`SaveBlock` are the same objects |
| A7 | EC2 — "One shared test table of Session states (no Job; a run going, GUI only; pending changes; Parameters not run; last run `failed`, `cancelled`, or no readable `workflow_results.json`; all clear)", decided in "today's GUI order" | `test_stage8_save_gate.py::test_save_block_decides_each_session_state` (11 rows: the 9 states, plus "a run going and pending changes" and "pending changes after a failed run" for the order) | `no_job`, `running`, `pending_changes` with `changed == ("center", "ph")`, `parameters_not_run` with the Parameters' Revision, `last_run_not_completed` with `status` `failed` / `cancelled` / None / None, None when all clear; the first refusing check wins |
| A8 | EC2 — "the CLI's `_handle_save_results` … call[s] it … the same allow-or-refuse and the same reason code … The CLI now also refuses when the last run did not complete (new)"; public interface: "refuses via save_block, before any input()" and the CLI's texts | `test_stage8_save_gate.py::test_the_cli_save_refuses_with_the_gate_code_before_any_question` (9 rows; the `running` rows are GUI only) | Each refusal returns False with the design's CLI lines for its code (e.g. `❌ Cannot save: the last run did not complete (status: failed).` / `(status: no results).` and `   Run 'rerun' first.`), asks nothing and leaves the Job folder byte-identical; all clear saves `trial` |
| A9 | EC2 — "the GUI's `save_block_reason`/`plan_save` call it … The GUI's messages are unchanged", as far as R10-18 leaves them (`pending_changes`, `parameters_not_run`) | `test_stage8_save_gate.py::test_the_gui_save_refuses_with_the_gate_code_and_its_message` (all 11 rows), `::test_each_save_refusal_has_its_own_gui_message` | `save_block_reason` equals this stage's text for `pending_changes` and `parameters_not_run`; for the three R10-18 reworded codes it names the fact the user needs (`no_job`: the Job; `running`: running; `last_run_not_completed`: the run) and never the word "session"; `plan_save` replies `Cannot save: <reason>` with no job; the five codes give five different messages; all clear gives a `SaveJob` |
| A10 | EC2 (design: the gate reads `workflow_results.json` "in `state_manager.job_dir`"; Risks: the GUI no longer reads `output_base / job_id`) | `test_stage8_save_gate.py::test_the_gui_reads_the_last_run_from_the_sessions_own_job_folder` | A Session whose own folder says `failed` is refused even when `output_base / job_id` holds a `completed` result: the same reason as from its own `output_base`, and a `last_run_not_completed` message (A9's rule) |
| A11 | EC3 — "A `new` whose run was started (`execute_workflow` returned) and ended `failed` or `cancelled` activates the new Job with that result, whether or not a Step completed … and the `new_workflow` dispatch returns False" | `tests/acceptance/8/test_stage8_failed_new.py::test_a_new_run_that_ends_with_errors_activates_the_new_job` (failed after one Step, failed with no Step executed, cancelled) | The run was started; dispatch False; the Session's `job_id` and state manager are the new folder; `last_results["status"]` is the run's; the new folder stays, with its `workflow_results.json` |
| A12 | EC3 — "`save results` is refused (EC2)" | `test_stage8_failed_new.py::test_save_is_refused_on_the_new_job_whose_run_ended_with_errors` (same three endings) | Refused before any question with the gate's line for the Job's state: `❌ Cannot save: the last run did not complete (status: failed)` (or `cancelled`) when a Step ran; `… have not been run yet.` when no Step executed (no state checkpoint, so `parameters_not_run` comes first in the gate's order); no bundle in either Job |
| A13 | EC3 — "the prompt shows its job id" | `test_stage8_failed_new.py::test_the_prompt_shows_the_new_job_after_its_run_failed` (one Step ran; no Step executed) | In the interactive loop after a completed Job and a started `new` that failed, the next prompt is `🧬 [<new job id>] > ` |
| A14 | EC3 — "A single-command run still exits 1" | `test_stage8_failed_new.py::test_a_single_command_run_that_fails_still_exits_1` | `main()` with a request whose started run fails with no Step executed returns 1 after one run |
| A15 | EC4 — "A `new` that fails before its run was started (clarification unresolved, ligand selection cancelled, or an exception before `execute_workflow` is called, such as one raised at "Execute this workflow?") leaves the Session on no Job …, makes the dispatch return False, and removes the Job folder it created" | `test_stage8_failed_new.py::test_a_new_that_fails_before_any_step_ran_leaves_no_job` (the three causes; the exception is raised at "Execute this workflow?") | Dispatch False; `job_id` and `state_manager` None; no run; `output_base` holds only the previous Job |
| A16 | EC4 — "A following `set`/`rerun`/`save`/`undo` answers "No active job" and changes no Job folder: the previous Job's folder is byte-identical before and after" | `test_stage8_failed_new.py::test_after_a_new_that_ran_nothing_no_command_touches_the_previous_job` (the three causes) | Each of the four returns False and prints "No active job"; the previous folder's files and bytes are unchanged; no new folder |
| A17 | EC4 — "(prompt `🧬 > `)" | `test_stage8_failed_new.py::test_the_prompt_shows_no_job_after_a_new_that_ran_nothing` | In the loop, after a completed Job and a `new` whose ligand choice is blank, the next prompt is `🧬 > `; only the first Job's folder exists |
| A18 | EC4 — "A `new` cancelled at "Execute this workflow?" behaves as today: it activates the new Job with status `cancelled` and returns True" | `test_stage8_failed_new.py::test_a_new_cancelled_at_the_confirmation_behaves_as_today`; boundary `::test_a_completed_new_activates_its_job_and_returns_true` | True; the new Job is active with `cancelled`; its folder stays; a completed `new` returns True and activates |
| A19 | EC5 — "`discard_unstarted_job(job_dir)` removes a Job folder only when every entry in it belongs to a Job no Step has run in: `workflow_manifest.json`, `workflow_parameters.json`, `draft_parameters.json`, `job.log`, lock files named `.*.lock`, and `checkpoints/` holding only `rev_<n>_parameters.json` files" | `tests/acceptance/8/test_stage8_discard.py::test_a_folder_no_step_ran_in_is_removed` (4 cases), `::test_the_folder_may_be_given_as_a_string`, `::test_the_folder_guard_is_re_exported` | True and the folder is gone |
| A20 | EC5 — "Anything else (a `workflow_results.json`, a state checkpoint, `local/`, `docking_results/`, an unknown file), or a folder that does not exist, returns False and changes nothing" | `test_stage8_discard.py::test_a_folder_with_anything_else_is_kept_unchanged` (10 cases, incl. `saved_results/`, an unknown file in `checkpoints/`, a folder named like a parameters checkpoint, `workflow.lock`), `::test_a_folder_that_does_not_exist_returns_false`, `::test_a_file_in_place_of_the_folder_is_kept` | False; the folder byte-identical; nothing created |
| A21 | EC5 — "An `OSError` while removing is logged and returns False" | `test_stage8_discard.py::test_an_oserror_while_removing_is_logged_and_returns_false` | With `shutil.rmtree` raising `PermissionError`: False and a log record at WARNING or above |
| A22 | EC5 — "The GUI's `run_docking` calls it when the start fails, so a failed GUI start leaves no folder; Stage 7's EC9 (the GUI state is as before) still holds" (closes Stage 7's issue 01) | `test_stage8_discard.py::test_a_gui_run_whose_start_fails_leaves_no_job_folder` (`RuntimeError`, `OSError`), `::test_a_gui_run_that_starts_keeps_its_job_folder`; Stage 7's EC9: `tests/acceptance/7/test_stage7_guards.py::test_a_new_run_whose_start_fails_leaves_the_state_as_before` | Failed start: `Outcome.error`, `output_base` empty, no active Session; a started run keeps exactly its Job folder; Stage 7's check stays green |
| A23 | EC6 — "An invalid `--protein-file` (missing, or not `.pdb`/`.cif`/`.mmcif`), `--ligand-files` entry (missing, or not `.sdf`/`.mol`/`.mol2`/`.pdbqt`) or `--ligand-folder` (not a directory) makes `main()` print one message naming the flag and the path and return 1 … before any LLM client is built, before any `input()` and before any Job folder exists, in single-command and `--interactive` mode alike" | `tests/acceptance/8/test_stage8_startup.py::test_an_invalid_local_file_flag_is_one_message_and_exit_1` (6 cases × 2 modes), `::test_one_bad_entry_among_good_ligand_files_is_the_one_named` | Returns 1; stdout+stderr hold exactly one non-empty line, containing the flag and the path; `create_llm_client`, the orchestrator and `input()` are never reached; no output folder content |
| A24 | EC6, the other side, and design slice 4 ("`WorkflowParser`'s own file rule … public as `validate_local_file(path, kind)`, and a folder check sits next to it") | `test_stage8_startup.py::test_valid_local_file_flags_pass_the_startup_check`, `::test_validate_local_file_is_the_parsers_rule` (7 cases), `::test_validate_local_folder` (4 cases) | Valid flags (an upper-case `.PDB` too) reach today's no-LLM message; the rule gives None, `"missing"` (blank) or `"invalid"` (wrong extension or no such file; protein/ligand extensions per kind; a folder that is not a directory) |
| A25 | EC7 — "The ligand search-and-select code exists once (`_search_and_select_ligand_id`), and `_handle_search_ligand` calls it" | `tests/acceptance/8/test_stage8_ligand_and_box.py::test_search_ligand_uses_the_one_helper` | With the helper replaced by a stub returning HEM, `_handle_search_ligand(…, "heme")` calls it once with `(orchestrator, "heme")`, checkpoints `ligand_ids == ["HEM"]` and marks `ligand_ids` pending |
| A26 | EC7 — "An answer that is neither a listed index nor a plausible component ID … is rejected with a message that quotes it, and the question is asked again; an out-of-range index likewise; a blank answer cancels", with the one shared rule's cap of 1-5 characters (R10-17) | `test_stage8_ligand_and_box.py::test_an_answer_that_is_not_a_component_id_is_rejected_quoted_and_asked_again` (3: a phrase, `ATP!`, `HEMES6`), `::test_an_out_of_range_index_is_rejected_and_asked_again` (0, 3, 7), `::test_a_listed_index_a_component_id_or_a_blank_is_taken_at_once` (4), `::test_search_ligand_never_stores_free_text_as_a_component_id`, `::test_search_ligand_cancelled_with_a_blank_changes_nothing` | Each rejected answer is one `is_probable_component_id` refuses: it appears in quotes in the output, the same question is asked a second time, then index 1 gives ATP; out of range: asked again, blank gives None; `2` → ADP, `atp` → ATP, `A1I98` → `A1I98` (five characters), blank → None after one question; `search ligand` stores ADP, never the free text; a blank writes no Revision |
| A27 | EC7 — "Ligand names given during clarification go through the same resolver before the Workflow runs, so no name is stored as a component ID" | `test_stage8_ligand_and_box.py::test_ligand_names_given_during_clarification_are_resolved_before_the_run` | Legacy clarification answer `ATP, aspirin`: one search for `aspirin`; the run's `ligand_ids` are `["ATP", "AIN"]`; exit 0 |
| A28 | EC8 — "With a valid `--protein-file` (`.pdb`), it offers that file's centre and, for the box size, its covering box, both from `compute_protein_center_and_box`. Otherwise the box-size offer is `DEFAULT_BOX_SIZE` from `services/llm_orchestrator/workflow_definition.py`" | `test_stage8_ligand_and_box.py::test_the_box_size_default_lives_in_the_workflow_definition`, `::test_without_a_protein_file_no_centre_is_offered_and_the_size_is_the_config_default`, `::test_the_box_size_offer_follows_the_checked_in_config`, `::test_with_a_protein_file_the_offer_is_its_centre_and_covering_box`, `::test_an_unusable_protein_file_falls_back_to_no_centre` (missing, no ATOM, `.cif`) | `DEFAULT_BOX_SIZE == [25.0, 30.0, 35.0]`; `_docking_box_offer` gives `(None, DEFAULT_BOX_SIZE)` without a usable PDB, follows a patched config value, and gives exactly `compute_protein_center_and_box(mini_protein.pdb)` with one |
| A29 | EC8 — "The legacy clarification offers no default centre … A centre must otherwise be typed as numbers" | `test_stage8_ligand_and_box.py::test_legacy_clarification_without_a_protein_file_asks_for_the_centre_as_numbers`, `::test_legacy_clarification_with_a_protein_file_offers_its_centre_and_box`, `::test_legacy_clarification_offers_can_be_declined_for_typed_numbers` | Without a protein file the first answer `1,2,3` is the centre and "y" takes `DEFAULT_BOX_SIZE`, no prompt shows `10, 20, 30]`; with `mini_protein.pdb` "y", "y" take its centre and covering box; "n" then numbers take the numbers |
| A30 | EC8 — "`nlp_orchestrator.py` holds no Docking box default of its own (no `[10, 20, 30]` default)" | `test_stage8_ligand_and_box.py::test_the_cli_holds_no_docking_box_default_of_its_own` | The source has no bracketed `[10, 20, 30]` or `[25, 30, 35]` list (any `.0` spelling) |
| A31 | EC9 — "An unknown `CLARIFICATION_MODE` makes `main()` exit 2 with a message naming `CLARIFICATION_MODE` and the value, before any LLM client is built" | `test_stage8_startup.py::test_an_unknown_clarification_mode_exits_2_naming_it` (both modes), `::test_a_known_clarification_mode_passes_the_startup_check` (hybrid, legacy) | `CLARIFICATION_MODE=fancy`: exit code 2, output names `CLARIFICATION_MODE` and `fancy`, `create_llm_client` never called; `hybrid`/`legacy` reach today's no-LLM message |
| A32 | EC9 — "Importing `nlp_orchestrator` adds no handler to the root logger and leaves its level alone; `main()` configures logging" | `test_stage8_startup.py::test_importing_the_cli_leaves_the_root_logger_alone`, `::test_main_configures_the_cli_logging` | Fresh interpreter: 0 handlers added and the level kept on import; after `main()` (`compare`, exit 1) the root logger has a handler with a `VerbosityFilter`; `configure_cli_logging(debug=True)` sets DEBUG |
| A33 | EC9 — "Constructing an `MCPServer` configures no logging; each tool service's `main()` does" | `test_stage8_startup.py::test_constructing_an_mcp_server_configures_no_logging`, `::test_each_tool_services_main_configures_logging` (4 services), `::test_configure_service_logging_uses_the_format_mcpserver_used` | Building the RCSB downloader's server (`harness.tool_server("rcsb_downloader", …)`, the harness and the service module imported first) adds no root handler and keeps the level; each service's `main()` (server class stubbed, nothing listens; `harness.service_env()` in the environment) leaves a root handler whose format starts `[<service name>]`, at INFO; `configure_service_logging("demo_service")` gives `[demo_service] %(asctime)s - %(levelname)s - %(message)s` |
| A34 | EC10 — "With stdout a cp1250 pipe (`PYTHONIOENCODING=cp1250`), `compare <missing folder>` prints its error line (emoji replaced) and exits 1 with no `UnicodeEncodeError`" | `test_stage8_startup.py::test_compare_on_a_cp1250_pipe_prints_its_error_line_and_exits_1` | Subprocess `python nlp_orchestrator.py compare <tmp>/missing_job_folder`: exit 1; no `UnicodeEncodeError` or traceback on stderr; exactly one stdout line names the folder, starting `?` where `❌` was |
| A35 | EC10 — "`compare --help` prints usage and exits 0 without reading any folder; `compare` with no folder prints usage and exits 1 (as today)" | `test_stage8_startup.py::test_compare_help_prints_usage_and_exits_0_without_reading_a_folder`, `::test_compare_with_no_folder_prints_todays_usage_line_and_exits_1` | `--help`: exit 0, `usage: nlp_orchestrator.py compare … JOB_DIR`, `compare_jobs` never called; no folder: exit 1 and `Usage: python nlp_orchestrator.py compare JOB_DIR [JOB_DIR ...]` |
| A36 | EC11 — "Characterisation tests over the CLI's dispatch, rerun and save paths, and the GUI save gate's messages, stay green" | `python3 -m pytest tests/characterization/8 -p no:cacheprovider` | 39 passed. Eight of the 39 pin what Stage 23 settled instead of what the code did at Stage 8 (`test_a_bare_rerun_with_nothing_changed_runs_nothing`, `test_a_rerun_of_a_job_whose_results_name_no_step_runs_nothing`, `test_no_job`, `test_a_run_going` and `test_last_run_not_completed`'s four cases), so they pass only once Stage 23 is built |
| A37 | EC "reproduced first" — "Each named defect is reproduced first (a failing test against today's code), then fixed" | Manual (builder, per slice): run the slice's acceptance checks on `stage-8-start` before the fix and record the failing names in the commit message | Each slice's checks fail before its fix and pass after (the verified baseline is the paragraph at the top) |
| A38 | Q2 State integrity — "no Pose is ever labelled with Parameters that did not produce it" (this stage: the CLI's save) | A1–A5, A8, A12 | After any Rerun or `new` that did not complete, the CLI refuses the save and writes no bundle |
| A39 | Q3 Front-end parity — "The same Session command yields the same decision in the CLI and the GUI, proven by one shared suite run against both front ends" (this stage: the save gate only; Stage 10 owns the rest) | A7, A8, A9 (one table, run through `save_block`, the CLI and the GUI) | Every row gives the same allow-or-refuse and the same code through both front ends |
| A40 | Q6 Suite trustworthiness — the default `pytest` run opens no socket and writes no repo state | Manual: `python3 -m pytest -q -p no:cacheprovider` | Green with this stage's folders included (the subprocess checks write only under tmp and `__pycache__`) |

## Harness needed

Added by `/amend-acceptance 8` (2026-12-11): construction moved into `tests/harness/` so these
checks survive Stage 13 with only the harness changed. They use the functions of
`docs/stages/13/stage.md` ("Harness functions" and "Harness for the migration") as written, and
import nothing Stage 13 adds or removes (no `call_mcp_tool`, no `orchestrator.services`, no
`call_tool`, no port class or adapter, no server constructor called directly). Used, and the
behaviour the checks rely on:

- `harness.fake_tools(handlers: Mapping[str, Callable[[dict], dict]] | None = None, *,
  healthy: bool = True)`: with `{"search_ligands": handler}` (`stage8_support.FakeOrchestrator`,
  A11–A18, A25–A27 and every check that builds one) and with no handlers (characterisation's
  `_Orchestrator`; the `main()` checks of A23, A24, A31). The checks rely on: the handler is
  called with the call's arguments (the dict the CLI passed: `name`, `max_results`) and its
  return value is the Tool's result, unchanged; a Tool with no handler raises an exception
  (`ToolRefusedError`, a `RuntimeError`), which the CLI's ligand search catches as it caught any
  failed search before.
- `harness.orchestrator(root: Path, tools: ToolServices, **kwargs) -> WorkflowOrchestrator`:
  with `root` an existing tmp folder (the test's `output_base`, or `tmp_path`) and no kwargs.
  The checks rely on: building it creates nothing inside `root` (A15–A17 and A11 compare the
  list of Job folders under it); the orchestrator's ligand search (today `call_mcp_tool` with
  the RCSB downloader's URL, after Stage 13 `call_tool("rcsb_downloader", ...)`) reaches
  `tools.call("rcsb_downloader", "search_ligands", {"name": ..., "max_results": 10}, ...)`
  synchronously, returns its result unchanged, and lets the fake's exception reach the caller;
  outside a Job (no `execute_workflow` of the real orchestrator has run) a Tool call writes no
  file under `root`. The stand-ins read every attribute they do not set themselves from this
  object (`__getattr__`), so whatever the CLI reaches besides `output_base` and
  `execute_workflow` is the real orchestrator's.
- `harness.cli_tools(monkeypatch, tools) -> None`: `main()` then builds its tool services on
  `tools` and needs no `MCP_SHARED_SECRET` or service URL in the environment (A14, A23, A24, A31).
  The checks rely on: it is called before the test's own `monkeypatch.setattr(cli,
  "WorkflowOrchestrator", …)` (A14's scripted orchestrator; the `guarded` fixture's "an
  orchestrator was built" guard in A23 and A31), and that later replacement of
  `nlp_orchestrator.WorkflowOrchestrator` wins: `main()` still builds its orchestrator by calling
  the module attribute `nlp_orchestrator.WorkflowOrchestrator` (with whatever arguments), so the
  guard still fires when an orchestrator is built and A14 still gets its scripted one; building
  the tool services is not an orchestrator build. Without a replacement (A24, A31's known
  modes), `main()` builds a real orchestrator on `tools` and reaches today's no-LLM message.
- `harness.tool_server(service: str, root: Path, **settings) -> MCPServer`: in a child
  interpreter (`PYTHONPATH` = the repository, `from tests import harness`), for
  `"rcsb_downloader"` with `root` the test's existing `tmp_path` (the cache goes under it) and
  no settings (A33). The checks rely on: importing `tests.harness` works in a plain interpreter (no pytest,
  no conftest); building the server opens no socket, adds no handler to the root logger and
  leaves its level, beyond what the server's own construction does (the harness itself
  configures no logging).
- `harness.service_env() -> dict[str, str]`: added to the child interpreter's environment that
  runs each tool service's `main()` with its server class stubbed (A33). The checks rely on
  `main()` getting past its startup (the secret, the settings) to build the stubbed server
  class (`services.<service>.server.<ServerClass>`, looked up on the module when `main()` runs)
  and call its `run()`, and configuring logging before that.

No function beyond the design's list is needed.

The old `FakeOrchestrator` and `_Orchestrator` were test-local objects that the CLI's ligand
search reached through `services["rcsb_downloader"]` and `call_mcp_tool(url, tool, arguments)`;
Stage 13 replaces that with `call_tool(service, tool, arguments, ...)`, so no test-local shape
fits both sides. They now wrap the real orchestrator from `harness.orchestrator` and keep only
the in-memory `execute_workflow` (not a tool call, and unchanged by Stage 13); the ligand
search's candidates and the recorded searches moved into the Tool fake's `search_ligands`
handler. A33's child interpreter built `RCSBDownloaderServer(port, host, cache_dir)`, which
Stage 13 changes, so it builds through `harness.tool_server`. A14's `main()`, A23's and A31's
guarded `main()` and A24's and A31's no-LLM `main()` now get `harness.cli_tools`, because after
Stage 13 `main()` builds the tool-call adapter from `MCP_SHARED_SECRET` (unverified where in
`main()`; the call makes the checks independent of it). The `compare` checks (A32, A34, A35)
are unchanged: `compare` returns before anything is built.

## Real-data run (performed by the owner)
In a CLI Session against the live stack (or the close's throwaway stack `script-runner` with the
local Ollama `gemma3:4b` and the LLM environment overridden). The protein ID must be one RCSB does
not have: any unused ID can become a real entry (9ZZZ did in January 2026), so check first that
`https://files.rcsb.org/download/<id>.pdb` answers 404 (9ZZX did on 2026-12-06) and use another
unused ID if it does not:

```
python3 nlp_orchestrator.py --interactive --llm-provider ollama --llm-model gemma3:4b
🧬 > new Download 6lu7 and ATP, prepare and dock with center 10,20,30 and box size 25,25,25
Execute this workflow? [Y/n]: y
🧬 [<job>] > set protein to 9ZZX
🧬 [<job>] > rerun
Execute partial rerun? [Y/n]: y
🧬 [<job>] > state
🧬 [<job>] > save results as trial
🧬 [<job>] > end
python3 nlp_orchestrator.py --protein-file missing.pdb "dock ATP"; echo "exit $?"
```
Expected: the Rerun's download of 9ZZX fails; `state` shows `Last Status: parameters_changed`;
`save results as trial` prints `❌ Cannot save: parameters changed since last docking
(protein_id).` and no `saved_results/trial` folder appears. In the GUI, the same sequence (Protein
ID 9ZZX, Run Docking, confirm the redock) fails the run; the Results tab then hides its "Save
results as…" panel (it shows only for the active session's completed results), so the refusal is
seen in the chat: `save results as trial` replies "Cannot save: Parameters changed since the last
completed run (protein_id) — click Run Docking first, or restore a revision." The last command prints one line naming
`--protein-file` and `missing.pdb`, asks nothing, and prints `exit 1`.

## Negative and edge cases
- A Rerun that failed after a Step ran (so `parameters_ran()` is True) → still refused, by the
  pending keys (A1, A2: the R0-8 case where today's save goes through).
- The gate's order: a run going beats pending changes; pending changes beat a failed run (A7).
- No `workflow_results.json`, or an unreadable one → `last_run_not_completed` with status None;
  the CLI says `(status: no results)` (A7, A8).
- A `new` cancelled at "Execute this workflow?" keeps today's behaviour (A18).
- A started `new` whose run fails with no Step executed (the first download fails) → the new Job
  is activated and kept, the dispatch returns False, and the save is refused as Parameters not
  run (A11–A14).
- After a `new` that ran nothing, every Job command is refused and the previous folder stays
  byte-identical (A16).
- Folder guard: a `.lock` name without the leading dot, a directory named like a parameters
  checkpoint, an unknown file inside `checkpoints/`, `saved_results/`, a path that is a file, a
  folder that does not exist → all kept (A20); `rmtree` failing → False and logged (A21).
- One bad `--ligand-files` entry among good ones → only that one named (A23); an upper-case `.PDB`
  is valid (A24).
- Ligand answers: `ATP!`, `HEMES6` (six characters), indices 0 and past the end → re-asked;
  `A1I98` (five characters) → taken as an id (A26, R10-17).
- An unusable `--protein-file` for the box offer (missing, no ATOM records, `.cif`) → no centre
  offered (A28).
- A bare `rerun` with nothing changed, and one on a Job whose completed results name no Step →
  nothing runs and the reply says there is nothing to rerun (characterisation 8, R10-12).
- With no active Job, a `set` is refused before the change is read: the scripted LLM is never
  called (A16).

## Amended for Stage 23 (2026-12-24)
Each row follows an owner decision recorded in `docs/stages/23/stage.md` (Scope and "Conflicts
with frozen checks"). Nothing else in this set changed.

| What | Where | Why | What it needs from the code |
|---|---|---|---|
| The rejected ligand answer `HEME5` is now `HEMES6`, and `A1I98` was added to the answers taken at once (A26) | `test_stage8_ligand_and_box.py` | R10-17/Stage 23 EC6: component ids are 1-5 characters in the CLI as everywhere, so five characters is an id. The promise (a non-id answer is rejected, quoted and asked again) is kept at the first length the rule still refuses, with the five-character boundary pinned from the other side | `_search_and_select_ligand_id` takes a five-character id and refuses six characters |
| `cli._is_probable_chem_comp_id(bad)` → `is_probable_component_id(bad)` (A26) | `test_stage8_ligand_and_box.py` | Stage 23's EC3 removes the CLI's own component-id function (its A18 allows none); Stage 22's EC6 made the shared check the one rule | The CLI asks the shared check, with no cap of its own |
| The GUI's `no_job`, `running` and `last_run_not_completed` texts are no longer pinned word for word; each is checked for the fact it must name and for holding no "session" (A9, A10) | `test_stage8_save_gate.py`, `tests/characterization/8/test_8_gui_save_gate_messages_unchanged.py` | R10-18/Stage 23 EC7: user-visible GUI text calls a stored Job a "Job". Stage 23 pins only that the word is gone, so the new wording is the builder's; the two texts without the word keep theirs | A refusal per code that names the Job, that it is running, or the last run, and never says "session" |
| New: the five codes give five different messages (A9) | `test_stage8_save_gate.py::test_each_save_refusal_has_its_own_gui_message` | The rewording loosened three rows; the states must still be distinguishable | No two save refusals read alike |
| `test_a_rerun_with_nothing_pending_reruns_every_step_that_ran` → `test_a_bare_rerun_with_nothing_changed_runs_nothing` | `tests/characterization/8/test_8_cli_dispatch_rerun_save_unchanged.py` | R10-12/R10-16 and Stage 23 EC1: one rerun rule, GUI-style. The CLI's `CORE_PARAMS` fallback (which ran every Step) goes | A bare `rerun` with nothing changed runs no Step and replies that there is nothing to rerun |
| `test_a_rerun_with_no_previous_execution_is_refused` → `test_a_rerun_of_a_job_whose_results_name_no_step_runs_nothing` | same file | Same decision: the CLI's "No previous workflow execution to rerun. Use 'new <request>' instead." guarded the fallback and goes with it (R10-21 moves the rerun fallback into the Session module) | The same answer as above on that Job state, with no question asked |
| `test_a_rerun_after_a_workflow_cancelled_at_confirmation_runs_every_planned_step` no longer writes `services_planned` by hand | same file | R9-8/R10-21: what the Job was asked to run is the run record's, not a caller's | A run that completed no Step resumes with every Step of the Job (today's result too, from the "not completed" fallback) |
| A parameter change is read from a scripted LLM reply instead of a replaced `extract_updates_from_command_with_llm` (A1–A5, A16, and characterisation's update and Rerun rows) | `stage8_support.py`, `test_stage8_failed_new.py`, `tests/characterization/8/test_8_cli_dispatch_rerun_save_unchanged.py` | R10-22: `read_change(user_input, *, llm, current) -> ParameterChange` replaces that reader with a different signature and return type. `ParameterChange`'s fields are settled in Stage 23's detailed design, so no row here names the reader or its result | The CLI reads a change with the LLM client it was given, and keeps a number the command types (R9-14) |

## Conflicts with frozen checks
- None found between this set and Stage 23's own checks (`tests/acceptance/23/`): the expected
  strings and shapes here were taken from there (the "nothing to rerun" wording, the five-character
  id `A1I98`, the "session" word rule, `read_change`'s name).
- Still unsettled, flagged for the owner at approval: whether the `rerun` dispatch returns False
  when the plan is empty. These rows keep Stage 8's own EC1 ("The `rerun` dispatch returns False
  unless the Rerun completed"), which Stage 23 neither restates nor contradicts.
- Two rows were left as they are, with the risk noted: A28's
  `test_the_box_size_offer_follows_the_checked_in_config` replaces
  `workflow_definition.DEFAULT_BOX_SIZE`, which Stage 23 keeps as a name derived from the
  parameter table (the row holds as long as the offer reads that module attribute), and the
  scripted replies here use `{"parameter_updates": {...}}`, the shape Stage 12's frozen checks pin
  for the update readers (`read_change`'s own reply shape is not pinned anywhere).

## Not covered
- A real terminal or Windows console (only a cp1250 pipe is in scope); Ctrl+C during a Rerun
  (today's goodbye, unchanged by the design).
- A real orchestrator run, a real RCSB download failure and a real stopped dock: the stand-in
  orchestrator's in-memory `execute_workflow` plays them (the real-data run covers them once).
- A real ligand search over HTTP: the Tool fake answers `search_ligands`.
- The hybrid clarification's ligand names (A27 drives the legacy collector, which needs no LLM;
  the design runs the same resolver after either collector).
- `process_workflow` raising `ValueError` for an unknown mode (design slice 7): not an exit
  criterion; `main()`'s refusal (A31) is what the user sees.
- The tool services' logging inside their real images (the stand-in server class replaces the
  Flask app); the services' log lines in a live stack are seen in the real-data run's logs only.
- A permission error on the shared volume itself (simulated by patching `rmtree`).
- Docs (`docs/LLM_ORCHESTRATION.md`, `docs/VERBOSITY_LEVELS.md`, `GLOSSARY.md` **Save gate**):
  checked by the close review, not by tests.
- `ParameterChange`'s fields and the name of the reader the CLI calls for a change: Stage 23's own
  checks pin its failure path (its gap 5), and these checks drive the LLM instead.
- The new wording of the three reworded GUI refusals, and the word rule over `ui/`, `ui/core/` and
  `ui_nice/`: Stage 23's EC7
  (`test_stage23_structure.py::test_no_user_visible_gui_string_calls_a_job_a_session`).
