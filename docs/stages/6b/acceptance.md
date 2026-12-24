# Stage 6b — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 6b`.

Amended 2026-12-05 (`/amend-acceptance 6b`, owner decision): A22's map-wide closure check exempts
the sibling preparer below `get_input_files`, keeping the minimal plans of `protein_id` and the
ligand inputs that `tests/test_rerun_planner.py` pins.

Amended 2026-12-11 (`/amend-acceptance 6b`, owner): construction moves into `tests/harness/` so
the checks survive Stage 13 with only the harness changed (see "Harness needed"); the checks of
`get_max_tool_runtime_seconds` are removed, because Stage 13 deletes that function (R3-24) and a
bad or valid `MAX_JOB_RUNTIME_SECONDS` stays checked through `load_server_settings` and a
service's startup.

Amended 2026-12-16 (`/amend-acceptance 1 6 6b 12b 13`, owner) so the checks hold both before and
after Stages 15-17: the three characterisation checks of `_copy_local_inputs` are removed, because
Stage 15 retires that method (its EC5); the `_copy_local_input` (singular) checks stay. The
characterisation waitress pin's stand-in `waitress.serve` accepts further keyword arguments
(`**kwargs`), because Stage 17 passes `max_request_body_size` (its EC3); it still asserts
`("127.0.0.1", 9999, 12)`. The two stand-ins in `test_stage6b_config.py` (in `_start_service` and
in `test_a_valid_environment_sizes_the_server_from_its_settings`, A14 and A18) accept `**kwargs`
the same way; their assertions (`[5]`, `[5, 5]`) are unchanged. Nothing else changed.

Amended 2026-12-22 (`/amend-acceptance 6b`, owner decisions R9-1 (b) and R9-10 (a) of review R9):
- R9-1: a local `protein_file` or `ligand_files` entry is accepted only inside the roots a Ligand
  folder may lie in (the orchestrator's `ligand_folder_roots`: the output base, which holds the
  upload folder, then `DOCKING_LIGAND_FOLDER_ROOTS`, and for the CLI its working directory); a
  file outside them is refused at `get_input_files` before anything is fetched or copied. New
  checks A52–A55 in `test_stage6b_input_roots.py`. The EC1/EC2 checks of `test_stage6b_inputs.py`
  (A1–A3, A5, A7b, A9, A10) now write their local files under `<output base>/uploads`
  (`stage6b_support.uploads`) instead of elsewhere in the test's temp folder; what they assert is
  unchanged (a ligand named `ATP.pdb` beside a protein `ATP.pdb` still docks). The two
  `_copy_local_input` characterisation pins put their source and destination under the output
  base, so they pin the same copy wherever the roots check sits. `stage6b_support.run_workflow`
  takes `orchestrator_kwargs` (passed to `harness.orchestrator`).
- R9-10: A22's closure check reads the Step dependencies from the step table `execute_workflow`
  runs (`step_table.DEFAULT_STEPS`, each Step's `upstream`) instead of
  `workflow_definition.STEP_UPSTREAM`, which the runtime does not use and may now be deleted. In
  the running table `visualize` reads `prepare_protein` as well as `dock`; the map already plans
  `visualize` with every key that plans `prepare_protein`, so the check's expectation holds. No
  check depends on whether `STEP_UPSTREAM` still exists.

Amended 2026-12-24 (`/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`, for Stage 23's R9-33 "Step
facts derived from the step table"): the checks that restated a Step fact as a literal, or read it
from the place it is written today, now read it from the one table that holds it, so they pin the
fact and not its home. `stage6b_support` gained three readers — `workflow_steps()` (the Step names
in the order a run takes them, from `step_table.DEFAULT_STEPS`), `step_label(step)` (the label
`outcome_notes` prefixes a note with: the step table's row where the row carries one, otherwise
`workflow_definition.STEP_LABELS`) and `parameter_steps()` (the Steps each Parameter affects: the
parameter table's `steps` where `workflow_definition.PARAMETERS` holds it, otherwise
`PARAM_INVALIDATION_MAP` together with `PARAM_INVALIDATION_EXEMPT`, whose keys affect no Step on
purpose). What changed, row by row:
- A21 reads the account through `parameter_steps()`: every key of `DEFAULT_PARAMETERS` and
  `CORE_PARAMS` still has to have the Steps it affects written down (possibly none, deliberately).
  Its two assertions about today's shape — `PARAM_INVALIDATION_EXEMPT` being a `frozenset` and
  being disjoint from `PARAM_INVALIDATION_MAP` — are gone: with one table a Parameter cannot be
  both mapped and exempt, so there is nothing left to state. In their place A21 now asserts the
  derived fact: no Parameter of the defaults or the core set names a Step the step table does not
  hold.
- A22's per-key plans (`NEW_KEYS_PLAN`) are unchanged — they are EC6's promise, hand-derived from
  where the Steps read each parameter — but the "asked for every Step" services list now comes from
  `workflow_steps()`, and the map-wide closure check walks `parameter_steps()` and asserts that
  every Step a Parameter affects is a Step of the table.
- A41's expected lines are built from `workflow_steps()` and `step_label()` instead of
  `WORKFLOW_STEPS` and `STEP_LABELS` read directly.
- `stage6b_support.ALL_STEPS` (the five names written out) is gone: `run_workflow` asks for
  `workflow_steps()` when a check names no services list, and the two five-Step literals in
  `test_stage6b_step_outcomes.py` (the CLI's parsed `services`, and a past run's
  `services_executed`) read the same way.
Nothing else changed: the per-Step rows of EC11/EC12 still name the Step they are about
(`interpret_step("prepare_ligands", …)` and the like), `TOOL_OF_STEP` stays the fake's own map of
the Tool behind each Step, and A44's carve-out still names `step_outcome.py` as the one home of the
interpreter's message text (no `"partial"` literal lives there today, so moving the interpreter's
per-Step notes onto the table's rows does not break it).

Amended 2026-12-24 (`/amend-acceptance 3 4 6b 12b 16`, for Stage 24's EC2 "a box that contains no
receptor atom is refused"): the four docking pins of
`tests/characterization/6b/test_6b_status_unchanged.py` (A45, A50) dock the real golden receptor
`tests/golden/2/6LU7.receptor.pdbqt`, whose 2,918 ATOM records span x -51.1..-0.2, y -20.6..46.2,
z 28.0..88.0, and their box was `center=(1, 2, 3)`, `box_size=(20, 20, 20)` — a box holding none of
them, which Stage 24 refuses with `-32000` before the runner reaches the `status` these checks are
about. The box moves onto the receptor: `center=(-26, 13, 59)`, `box_size=(20, 20, 20)` (module
constants `CENTER` and `BOX_SIZE`), which holds 467 of those ATOM records, counted from the file.
Nothing else changed: each of `test_docking_every_ligand_is_ok`,
`test_docking_with_one_failure_is_partial_and_names_it`,
`test_docking_with_every_ligand_failing_raises` and
`test_docking_stopped_before_it_starts_reports_stopped` keeps its assertions, its stand-in engine
and its stems, because these pins are about the `status`, counts and messages the runner reports,
not about the box. Today's runner checks the box's shape only (`require_docking_box`), so the moved
numbers pass on today's code as well as after Stage 24. No acceptance check of Stage 6b passes a
box to a real receptor: the Workflow checks dock through `stage6b_support.FakeServices`, whose
`_run_docking` only reads the files it is handed, and the `center` in
`test_stage6b_tolerant_readers.py` belongs to a saved-parameters reader, not to a dock.

Spec-test folders: `tests/acceptance/6b/` (212 host checks, three of which run only where a
symbolic link can be made or only on Linux, and 3 GUI-tier checks) and `tests/characterization/6b/` (53 checks over input copying, `common.config`,
`job_comparator`, `ui/job_history`, `ui/settings.load_settings` and the four status producers;
all pass on today's code, on Windows and in the UI image on Linux). No port contract suite (no new
port) and no eval set (no prompt, ranking or agent behaviour changes).

On today's code the acceptance set fails 174 checks, each for the defect it names (verified on
2026-12-05: stem clashes collide or are refused, also case-only ones, the receptor PDBQT replaces
`prepared/ATP.pdbqt`, a missing protein fails at Step 3, `ConfigError`/`step_outcome`/`batch_status`
do not exist, readers raise on damaged content, ✅ and "WORKFLOW COMPLETED SUCCESSFULLY" are
printed for a run with `partial` Steps). The 28 that already pass are negative cases and ceilings
that must stay true (malformed listing content that does not break the listing today, the
`except Exception` ceilings, the unchanged clean-run messages of the GUI, the orchestrator and the
CLI partial rerun).

On 2026-12-22 (amendment R9-1/R9-10), on the code of that day, the whole host set passes except
the confinement checks of A52–A54 (5 on the Windows host, where the two symbolic-link cases
skip; 7 in the UI image on Linux): a file outside the roots is copied and the run completes.

Run them:

```sh
python3 -m pytest tests/acceptance/6b tests/characterization/6b -p no:cacheprovider        # host tier
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest \
  tests/acceptance/6b tests/characterization/6b -p no:cacheprovider                         # the same set on Linux (EC5's mode bits)
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest -c ui_nice/pytest.ini \
  tests/acceptance/6b/test_stage6b_gui.py -p no:cacheprovider --fail-on-skip                 # GUI tier
```

The GUI file belongs in the CI `gui-tier` job's file list and in the GUI-tier command of
`CLAUDE.md` (it skips on the host).

## What the checks assume about the interface

1. **The orchestrator seam** is `WorkflowOrchestrator.execute_workflow` on an orchestrator built
   by `harness.orchestrator` over `stage6b_support.FakeServices.tools`, which has the tool-call
   port's shape (`call(service, tool, arguments, *, timeout=300)`, `healthy()`); the checks patch
   no tool call. The fake preparers write `<output_dir>/<input
   stem>.pdbqt` — the real services' naming — embedding the input's bytes, and the fake dock reads
   every file it is handed; so an overwritten or mixed-up file shows up in what the dock receives.
2. **A Step's messages** are the `on_message` lines (at `VERBOSITY_LOW`) emitted from that Step's
   tool call up to the next Step's tool call, minus the run's closing `WORKFLOW …` lines. The checks
   do not depend on the Step header wording.
3. **"Fails at `get_input_files`"** (EC3) is read as: `status: failed`, an error naming both
   `protein_id` and `protein_file`, no Step checkpoint written through the `state_manager`, no tool
   other than the download called, and `get_input_files` not in `services_executed`.
4. **The port variables** (EC4) are the four the criterion names (`RCSB_DOWNLOADER_PORT`,
   `LIGAND_PREPARER_PORT`, `PROTEIN_PREPARER_PORT`, `MOLDINA_RUNNER_PORT`): `load_server_settings`
   checks all of them, so a bad one stops a service at startup. "`MCPServer` construction
   raises" (EC4) is checked at a service's startup, `services.rcsb_downloader.server.main()`,
   where the server is built from the environment both today (the server loads its settings)
   and after Stage 13 (`main()` loads them and passes them in); `waitress.serve` is replaced, so
   no socket opens. The import check runs a child interpreter (`PYTHONDONTWRITEBYTECODE=1`), so
   the import really happens under the bad value.
5. **"Logged"** is checked with `caplog` at WARNING or above, on the logger records' text; the
   failed restore (EC9) is injected at `os.rename`/`os.replace` (what `Path.rename`/`Path.replace`
   call), keyed on the destination being the bundle's final path.
6. **"A refused ligand by name"** (EC11) is satisfied by the file's stem (`sodium_acetate` for
   `/app/downloads/sodium_acetate.sdf`), as the preparer reports a path, not an id. The preparer
   fixtures are the contract examples in `contracts/`; the dock and download fixtures are the
   examples in `docs/contracts/moldina-runner.md` and `rcsb-downloader.md`.
7. **The GUI notes** are compared with markdown escapes (`\`) removed, since the chat and the
   Results view escape markdown in note text.
8. **Case-insensitive stems** (EC1): the checks compare ids and destinations with `.lower()`; they
   accept `atp__2` or `ATP__2` for the suffixed id, since the criterion fixes the clash, not the
   case of the suffixed id. The orchestrator's end line is read from the same `on_message` lines.
9. **The Step facts** a check needs (the Step names and their order, a Step's label, the Steps a
   Parameter affects) are read through `stage6b_support`'s `workflow_steps()`, `step_label()` and
   `parameter_steps()`, each taking the fact from the one table that holds it (2026-12-24). A check
   therefore pins the fact, not the module it is written in; the Step a check is *about* (EC11's
   `interpret_step("dock", …)`, EC6's five keys) is still named in the check.
10. **EC13's literal check** walks the AST of every `.py` in `services/` and `tools/` for a string
   constant exactly equal to `"partial"`; `services/llm_orchestrator/step_outcome.py` is the
   carve-out ("outside the interpreter's message text"). Docstrings mentioning `"partial"` inside
   longer text are not literals equal to it.

## Checklist

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 — a local `ATP.sdf` and a downloaded ATP both reach the dock; downloaded keeps `ATP`, local docked as `ATP__2`; the Step's message names the rename | `tests/acceptance/6b/test_stage6b_inputs.py::test_a_local_and_a_downloaded_atp_both_reach_the_dock_distinctly` | dock receives `ATP` (downloaded bytes) and `ATP__2` (local bytes); `input_renames == [{source: <local>, ligand_id: ATP__2, renamed_from: ATP}]`; a Step-1 message contains `ATP__2` and `ATP` |
| A2 | EC1 (design) — downloads stay in `downloads/`, local files in `local/protein/`, `local/ligands/` | `…::test_local_files_and_downloads_no_longer_share_a_folder` | protein at `local/protein/rec.pdb`, local ligand at `local/ligands/HEM.sdf`, download at `downloads/ATP.sdf`; nothing local in `downloads/` |
| A3 | EC1 — two local ligands sharing a stem (`a/x.sdf`, `b/x.mol2`; also `a/x.sdf`, `b/x.sdf`) are both kept | `…::test_two_local_ligands_sharing_a_stem_are_both_kept` (×2) | prepared as `x`, `x__2` in input order, own extension and content; run `completed`; one rename recorded |
| A4 | EC1 — a ligand folder with one basename in two subfolders | `…::test_a_ligand_folder_with_one_basename_in_two_subfolders_docks_both` | both prepared, as `ATP` and `ATP__2`; run `completed` (today: "collision" failure) |
| A5 | EC1 edge — one file listed twice | `…::test_the_same_local_file_listed_twice_still_maps_to_one_copy` | one id `HEM`; `input_renames == []` |
| A6 | EC1 — the allocator's order rule and `__<n>` suffixes | `…::test_the_allocator_gives_downloads_their_stem_first_then_locals_in_order` | download keeps `ATP`; locals `ATP__2.sdf`, `ATP__3.mol2`, `HEM.sdf` under `dest_dir`; download's destination is its own path |
| A7 | EC1 edge — ids never repeat (a local file already named `ATP__2`) | `…::test_the_allocator_never_hands_out_one_id_twice` | 4 distinct ids and destinations; each destination's stem is its id |
| A7b | EC1 — stems compared case-insensitively (`ATP.sdf` and `atp.sdf` clash) | `…::test_the_allocator_compares_stems_case_insensitively`; `…::test_two_local_ligands_differing_only_by_case_are_both_kept` | download keeps `ATP`; `atp.sdf` → `atp__2`, `Atp.mol2` → `atp__3` (case-folded); no two ids or destinations equal after case-folding; through the Workflow both files reach preparation with their own content and one rename recorded |
| A8 | EC1 edge — one source spelled two ways | `…::test_the_allocator_maps_one_source_listed_twice_to_one_destination` | one id, one destination, no rename |
| A9 | EC2 — protein `ATP.pdb` with ligand `ATP.sdf` or `ATP.pdb`: no copy or PDBQT overwritten; dock gets the ligand's own file | `…::test_a_protein_and_a_ligand_named_alike_do_not_overwrite_each_other` (×2) | input copies differ and keep their bytes after the run; dock's ligand file is the ligand's PDBQT, receptor file the receptor's |
| A10 | EC2 (design) — receptor written to `prepared/receptor/` | `…::test_receptor_preparation_writes_beside_not_over_the_prepared_ligands` | `prepared/ATP.pdbqt` is the ligand, `prepared/receptor/ATP.pdbqt` the receptor |
| A11 | EC3 — neither `protein_id` nor `protein_file` | `…::test_a_workflow_with_no_protein_at_all_fails_at_get_input_files` | `failed`, error names `protein_id` and `protein_file`, no checkpoint, no tool called |
| A12 | EC3 — a download without `protein_path` | `…::test_a_download_that_returns_no_protein_path_fails_at_get_input_files` | as A11, only the download called |
| A13 | EC4 — every bad value of the runtime, threads, reserve and the four ports raises `ConfigError` naming variable and value | `tests/acceptance/6b/test_stage6b_config.py::test_load_server_settings_refuses_each_bad_value_naming_variable_and_value` (×28) | `ConfigError` (a `ValueError`) with `.variable`, `.value`, `.reason`; `str == "<VAR>=<value!r>: <reason>"` |
| A14 | EC4 — `MCPServer` construction raises it | `…::test_constructing_an_mcp_server_with_a_bad_value_raises_config_error` (×28) | as A13, from the RCSB downloader's `main()` under that environment (plus `harness.service_env()`); `waitress.serve` never called |
| A15 | EC4 — importing `common.mcp_base` with a bad value raises nothing | `…::test_importing_mcp_base_with_a_bad_value_raises_nothing` (×3) | child interpreter exits 0 |
| A16 | EC4 — `get_service_port` raises `ConfigError` | `…::test_get_service_port_raises_config_error` | as A13 (`get_max_tool_runtime_seconds` is no longer checked: Stage 13 removes it, R3-24; a bad `MAX_JOB_RUNTIME_SECONDS` stays covered by A13 and A14) |
| A17 | EC4 — the stated bounds and defaults | `…::test_the_bounds_are_the_stated_ones` | `(1, 604800)`, `(1, 256)`, `(1, 64)`, `(1, 65535)`; defaults 8 and 4 |
| A18 | EC4 — valid values behave as today, bounds inclusive | `…::test_valid_values_are_accepted_inclusive_of_the_bounds` (×4); `…::test_a_valid_environment_sizes_the_server_from_its_settings`; `…::test_the_import_time_thread_constants_are_gone`; characterisation A44 | defaults 3600/8/4; edges accepted; the settings loaded from `MCP_SERVER_THREADS=3`, `MCP_HEALTH_RESERVE_THREADS=2`, `MAX_JOB_RUNTIME_SECONDS=90` give a `harness.probe_server` whose `settings` are 3/2/90 and whose `run()` gives waitress 5 threads, and the RCSB downloader's `main()` under that environment serves with 5 threads (read at startup); module constants gone |
| A19 | EC5 — `append_job_log` creates a missing Job folder with mode 0o777 under umask 022 | `tests/acceptance/6b/test_stage6b_small_fixes.py::test_append_job_log_creates_a_missing_job_folder_shared` (Linux only) | `S_IMODE == 0o777` |
| A20 | EC5 — through `ensure_shared_directory` (every platform) | `…::test_append_job_log_goes_through_ensure_shared_directory` | `ensure_shared_directory` called with the Job folder |
| A21 | EC6 — every key of `DEFAULT_PARAMETERS` and `CORE_PARAMS` has the Steps it affects written down (possibly none, deliberately) | `…::test_every_default_and_core_parameter_is_mapped_or_exempt` | none unaccounted in `stage6b_support.parameter_steps()`; no key names a Step the step table does not hold |
| A22 | EC6 — the five keys plan their Steps and everything downstream | `…::test_changing_a_preparation_parameter_plans_its_steps_and_everything_downstream` (×5); `…::test_every_mapped_parameter_invalidates_a_downstream_closed_set` | `add_hydrogens` → ligands, protein, dock, visualize; `remove_waters` → protein, dock, visualize; `generate_3d`/`optimize` → ligands, dock, visualize; `formats` → all five; every Parameter's Steps (`stage6b_support.parameter_steps()`) are Steps of the running step table and downstream-closed over its `upstream` sets (`step_table.DEFAULT_STEPS`), except that a key affecting `get_input_files` needs only the preparer of what it re-fetched (at least one preparer), so `protein_id` → no `prepare_ligands` and `ligand_ids`/`ligand_files`/`ligand_folder` → no `prepare_protein` stay minimal |
| A23 | EC7 — a damaged results file: listed among the failed, `damaged`, reason, WARNING | `tests/acceptance/6b/test_stage6b_tolerant_readers.py::test_a_damaged_results_file_is_listed_among_the_failed_marked_damaged` | failed entry with `damaged: True`, `first_error` "Results file is damaged: …"; the good Session still completed; a WARNING names the file or Session |
| A24 | EC7 — `results: null` and other wrong nested types, an entry without `ligand_id`, a non-numeric affinity do not break the listing | `…::test_malformed_content_does_not_break_the_listing` (×9) | no exception; both Sessions listed |
| A25 | EC7 — the Comparison leaves out an unreadable or missing job and lists it in `warnings`; logged | `…::test_the_comparison_leaves_out_a_job_it_cannot_read_and_says_so` | only the readable job is a column; a warning names each omitted folder; a WARNING record |
| A26 | EC7 — a dock entry without a string `ligand_id` or not a dict is skipped and listed | `…::test_the_comparison_skips_a_dock_entry_it_cannot_read` (×5) | the job's other ligands unchanged; a warning names the job; WARNING logged |
| A27 | EC7 — a non-numeric `best_affinity` in the Comparison | `…::test_the_comparison_survives_a_non_numeric_affinity` (×4) | no exception; no non-numeric cell; best is the other job; a warning names the ligand |
| A28 | EC7 negative — clean jobs give `warnings == []`; all unreadable → `ValueError` | `…::test_a_readable_comparison_has_no_warnings`; `…::test_the_comparison_raises_only_when_no_job_can_be_read` | as stated |
| A29 | EC7 — the CLI shows the Comparison's `warnings` | `…::test_the_cli_compare_command_prints_the_omissions` | exit 0; every warning and the table printed |
| A30 | EC7 — the GUI shows a damaged Session among the failed and the Comparison's `warnings` | GUI tier: `tests/acceptance/6b/test_stage6b_gui.py::test_a_damaged_session_is_listed_among_the_failed`, `…::test_the_comparison_shows_its_warnings` | the damaged row sits in `failed-sessions` and reads "damaged"; after selecting two Sessions and clicking Compare, each warning is on the page |
| A31 | EC7 — the chart skips malformed entries, each logged | `…::test_the_affinity_chart_skips_malformed_entries_and_logs_them`; `…::test_the_affinity_chart_with_nothing_usable_is_none` | `[("ATP", -8.0), ("HEM", -6)]`; WARNING text names `BADAFF` and `LISTAFF`; all-malformed → `None` |
| A32 | EC8 — `rename_job` reads UTF-8 | `…::test_rename_job_reads_and_writes_utf8` | other non-ASCII fields intact (fails today on the Windows host) |
| A33 | EC8 — damaged file → `JsonFileError` naming it; missing → `FileNotFoundError` | `…::test_rename_job_on_a_damaged_file_raises_json_file_error_naming_it` (×3); `…::test_rename_job_on_a_missing_file_raises_file_not_found` | `.path` is the file, message contains `workflow_results.json`; file unchanged |
| A34 | EC9 — a damaged `docking_box.json` still saves from the Parameters, logged | `…::test_a_damaged_docking_box_file_still_saves_from_the_parameters` (×3) | `success`; box from Parameters, `source: parameters_snapshot`; a WARNING mentions `docking_box.json` |
| A35 | EC9 — a failed restore inside the `OSError` handler is logged and in `error` | `…::test_a_failed_restore_of_the_replaced_bundle_is_reported_not_raised` | no exception; `success: False`; `error` contains both injected messages; WARNING+ log has the restore failure |
| A36 | EC10 — saved empty `model`/`base_url` win over env | `tests/acceptance/6b/test_stage6b_small_fixes.py::test_a_saved_empty_model_and_base_url_override_the_environment` | both `""` |
| A37 | EC10 — saved non-string values ignored | `…::test_a_saved_non_string_model_or_base_url_is_ignored` (×5) | env values kept |
| A38 | EC10 — empty `provider`/`endpoint` still fall back | `…::test_a_saved_empty_provider_or_endpoint_still_falls_back` | env values kept |
| A39 | EC11 — the interpreter names each problem kind | `tests/acceptance/6b/test_stage6b_step_outcomes.py::test_a_refused_ligand_is_named_with_its_reason`, `…failed_ligand_batch…`, `…receptor_fallback_reason…`, `…failed_dock_ligand…`, `…download_failures_name_resolutions_and_renames…`, `…pose_conversion_error…` | `status` from the result; `ok` False; each name and reason in the notes |
| A40 | EC11 — `partial` naming nothing gets one line; ok/skipped has none; status not re-decided | `…::test_a_partial_result_that_names_nothing_still_gets_one_line` (×3); `…::test_an_ok_result_has_no_notes` (×6); `…::test_the_interpreter_reads_the_status_it_does_not_redecide_it` | one note containing "partial"; `ok` True, `notes == ()`; an `ok` result stays `ok` |
| A41 | EC11 — `outcome_notes`: "<Step label>: <note>", Workflow order, `[]` when nothing | `…::test_outcome_notes_are_labelled_and_in_workflow_order`; `…::test_outcome_notes_is_empty_for_nothing_to_say` | equals the per-Step notes, each prefixed with that Step's label (`stage6b_support.step_label`), in the step table's Workflow order (`stage6b_support.workflow_steps`) |
| A42 | EC11 — the orchestrator prints no ✅ for a Step that is not ok; ⚠️, `partial` and every name instead; stored `status` stays `completed` | `…::test_a_step_that_is_not_ok_prints_a_warning_naming_its_problems_not_success` (×6: ligands, receptor, dock, dock naming nothing, poses, download) | as stated; the other ok Steps still print ✅ |
| A42b | EC11 — the orchestrator's end line reads `WORKFLOW COMPLETED WITH WARNINGS` when the run has a note | `…::test_a_run_with_notes_ends_workflow_completed_with_warnings`; `…::test_a_clean_run_still_ends_workflow_completed_successfully` | with a `partial` dock: "WORKFLOW COMPLETED WITH WARNINGS", no "WORKFLOW COMPLETED SUCCESSFULLY"; clean run: the reverse |
| A43 | EC12 — GUI outcome message and Results view, both CLI post-run summaries, through `outcome_notes`; "completed with warnings" | `…::test_the_gui_outcome_message_lists_every_note_and_ends_with_warnings`, `…without_notes_is_unchanged`, `…::test_the_results_view_reads_the_notes_through_outcome_notes`, `…::test_the_cli_post_run_summary_lists_every_note_and_ends_with_warnings`, `…::test_the_cli_partial_rerun_summary_lists_every_note_and_ends_with_warnings`, `…::test_the_cli_partial_rerun_summary_without_notes_still_succeeds`, `…::test_skipped_ligand_notes_is_gone`; GUI tier `test_stage6b_gui.py::test_the_results_view_shows_each_outcome_note` | every `outcome_notes` line in the GUI reply, the Results view, the `process_workflow` summary and the `_execute_partial_rerun` summary; "completed with warnings", not "completed successfully"; a clean run's GUI reply and partial-rerun summary unchanged |
| A44 | EC13 — the rule once, in `common/batch_status.py` | `…::test_the_shared_rule_on_hand_computed_cases`; `…::test_is_usable_is_true_for_ok_and_partial_only` (×8); `…::test_each_producer_and_the_redocking_tool_use_the_shared_rule` (×4); `…::test_no_partial_literal_remains_in_services_or_tools` | hand-computed ok/partial/failed; `is_usable` true for ok/partial only; the three producer modules and `tools/redocking_run.py` import `common.batch_status`; no `"partial"` literal outside `step_outcome.py` |
| A45 | EC13 — "same values as today for the same inputs" | `tests/characterization/6b/test_6b_status_unchanged.py` (all 29) | today's statuses for ligand, pose, receptor and docking inputs (the four docking pins dock the golden receptor with a box on it: `CENTER`/`BOX_SIZE`, 467 of its ATOM records inside) |
| A46 | EC14 — the import-linter exception deleted; results tab imports no orchestrator module | `…::test_the_results_tab_exception_is_deleted_from_the_import_contract`; `…::test_the_results_tab_no_longer_imports_the_orchestrator` | line absent from every `ignore_imports`; neither `orchestrator` nor `step_outcome` imported by `ui_nice/results_tab.py` |
| A47 | EC14 — the import contract holds | Manual: `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/w:ro" -w /w python:3.12-slim sh -c "pip install -q import-linter==2.15 && lint-imports --no-cache"` | every contract "KEPT", exit 0 |
| A48 | EC15 — no new `except Exception`; the `docking_box.json` catch gone | `tests/acceptance/6b/test_stage6b_throughout.py::test_no_new_broad_catch_in_a_file_this_stage_changes` (×21) | each changed file at or below today's count; `interactive_session.py`, `batch_status.py`, `step_outcome.py` at 0 |
| A49 | EC15 — each narrowed catch logs what it swallows | A34, A35 (the two catches the design names); any other catch narrowed during the build: Manual review at close (`git diff stage-6b-start..HEAD` for `except` lines) | each narrowed handler logs at WARNING or above |
| A50 | EC16 — characterisation stays green | `python3 -m pytest tests/characterization/6b -p no:cacheprovider` (53) | all pass |
| A52 | R9-1 (b) — a local `protein_file` outside the allowed roots is refused before anything is fetched or copied, also when it only looks inside (`<output base>/uploads/../../elsewhere/…`, or a symbolic link under the upload folder pointing out) | `tests/acceptance/6b/test_stage6b_input_roots.py::test_a_local_protein_file_outside_the_allowed_roots_is_refused_before_anything_is_copied` (×3: plain, dotdot, symlink) | `status: failed`; an error names `secret.pdb`; no Tool called; no checkpoint; `get_input_files` not executed; no file under `<job>/local/`; the file's bytes in no file of the Job folder |
| A53 | R9-1 (b) — one `ligand_files` entry outside the roots refuses the whole input | `…::test_a_local_ligand_file_outside_the_allowed_roots_is_refused_before_anything_is_copied` (×3) | as A52, naming `secret.sdf`; the allowed ligand and protein beside it are not copied either |
| A54 | R9-1 (b) — the roots: the output base and its upload folder with no configuration; a folder `DOCKING_LIGAND_FOLDER_ROOTS` names; nothing beside it | `…::test_local_files_in_the_upload_folder_are_accepted`; `…::test_local_files_under_a_folder_named_in_docking_ligand_folder_roots_are_accepted`; `…::test_a_local_file_outside_a_configured_root_is_still_refused`; and A1–A3, A5, A7b, A9, A10 (their files lie under `<output base>/uploads`) | upload folder: `completed`, each file reaches preparation with its own content; named root (roots from `common.config.load_ligand_folder_roots(<output base>, {"DOCKING_LIGAND_FOLDER_ROOTS": <folder>})`): `completed`, the dock receives the ligand `ATP.pdb`'s and the protein's own content; a file beside the named root: refused as A52 |
| A55 | R9-1 (b) — every route: the GUI, the CLI and a Redock all reach the copy through `execute_workflow`'s `get_input_files`, the route A52–A54 check | A52–A54 run `execute_workflow` directly, with no parser in front (as a Redock does); Manual: `grep -n "ligand_folder_roots" ui/orchestrator_bridge.py nlp_orchestrator.py` | both composition roots build the orchestrator with `load_ligand_folder_roots(...)` (the CLI adding its working directory) |
| A51 | EC16 nlp import by hand (design) — `nlp_orchestrator.py` imports `outcome_notes` from `services.llm_orchestrator.step_outcome` only | Manual: `grep -n "step_outcome\|skipped_ligand_notes" nlp_orchestrator.py` | one import from `services.llm_orchestrator.step_outcome`; no `skipped_ligand_notes` |

## Harness needed

Added by `/amend-acceptance 6b` (2026-12-11): construction moved into `tests/harness/` so these
checks survive Stage 13 with only the harness changed. They use the functions of
`docs/stages/13/stage.md` ("Harness functions" and "Harness for the migration") as written, the
same way Stages 4 and 6's amended checks do, and import nothing Stage 13 adds or removes (no
`call_mcp_tool`, no `orchestrator.services`, no `WorkflowOrchestrator` or `MCPServer`
constructor or subclass, no port class, no `get_max_tool_runtime_seconds`,
`MAX_TOOL_RUNTIME_ENV` or `MAX_TOOL_RUNTIME_DEFAULT`). Used, and the behaviour the checks rely on:

- `harness.SERVICE_NAMES`: the four service names; `FakeServices.tools.healthy()` reports each
  as healthy.
- `harness.orchestrator(root: Path, tools: ToolServices, **kwargs) -> WorkflowOrchestrator`:
  - in `stage6b_support.run_workflow` (A1–A12, A42, A42b), with `root = <tmp_path>/out` (created
    first), `tools = FakeServices.tools` (a test-local object with `call(service, tool,
    arguments, *, timeout=300) -> dict` and `healthy() -> dict[str, bool]`; it keeps state across
    calls, so `harness.fake_tools` does not fit), and `verbosity=VERBOSITY_LOW`,
    `on_message=<list>.append` passed through. The checks rely on: `root` is the `output_base`,
    so the Job folder is `<root>/<job_id>`; every Tool call of `execute_workflow` reaches
    `tools.call(<service name>, <tool>, <arguments>, timeout=...)` synchronously and in Step
    order, at the point the old `call_mcp_tool` was called, and its return value is the Tool's
    result (the checks split Step messages by the `on_message` count at each call); the harness
    sends no `on_message` line of its own at `VERBOSITY_LOW`.
  - in characterisation (`_copy_local_input`, `normalize_path`), with `root = <tmp_path>/out`
    (created first) and `harness.fake_tools()`, which is never called.
  - in `stage6b_support.run_workflow` with `orchestrator_kwargs={"ligand_folder_roots": roots}`
    (A54, added 2026-12-22): `ligand_folder_roots` passes through to the orchestrator's
    constructor, which takes it today. The checks rely on: with no `ligand_folder_roots` the
    allowed roots are the output base only (the test's temp folder outside it and the working
    directory are not roots); with them, exactly the given roots.
- `harness.fake_tools(handlers=None, *, healthy=True)`: with no handlers (characterisation;
  never called).
- `harness.probe_server(tools: Sequence[MCPTool], **settings) -> MCPServer`: called with
  `tool_runtime_seconds`, `tool_threads` and `health_reserve_threads` taken from
  `load_server_settings(environ)` (A18's server check; characterisation's runtime, waitress and
  health pins). The checks rely on: the given Tools are registered and answer `tool_call` through
  Flask's test client (`app`); `tool_runtime_seconds=1` takes effect as the tool timeout ("timed
  out after 1s"); `server.settings` holds the given values and `run()` calls `waitress.serve(app,
  host=server.host, port=server.port, threads=server.settings.waitress_threads)`, reading the
  settings at `run()` (before Stage 13 the harness replaces the loaded settings after
  construction, which `run()` then reads; the pool size does not change, and no check relies on
  it); `server.host` and `server.port` may be set before `run()`; `server.name` is a non-empty
  string that `/health` reports.
- `harness.auth_headers(secret: str = TEST_SECRET) -> dict[str, str]`: on every `/mcp` request
  (characterisation's runtime pin); before Stage 13 the server ignores it.
- `harness.service_env() -> dict[str, str]`: set in the environment before
  `services.rcsb_downloader.server.main()` runs (A14, A18). The checks rely on `main()` (with
  `sys.argv = ["server.py", "--cache-dir", <tmp>]`) building the server from the environment,
  letting a `ConfigError` for a bad server variable propagate unchanged before `waitress.serve` is
  reached, and otherwise calling `waitress.serve` with `threads` = tool threads + health reserve
  from the environment. Stage 13 must keep that: its `main()` loads the settings with
  `load_server_settings` and does not turn a `ConfigError` into an exit code.

No function beyond the design's list is needed.

The old A14 and A18 checks built a test subclass of `MCPServer` under a patched environment.
Stage 13 makes `MCPServer` take its settings as an argument, so "construction from a bad
environment raises" moves to the service's startup (`main()`), the one place that reads the
environment on both sides of Stage 13, and "valid values reach the server" is checked both
through `load_server_settings` plus a harness-built server and through `main()`. The
characterisation pins that set `MAX_JOB_RUNTIME_SECONDS` in the environment now give it to
`load_server_settings` and build the probe server from the result. The health pin compares the
reply with the server's own name instead of the test's former `"svc"`. The waitress pin sets
`server.port = 9999` as it already set `server.host`, so its expected `("127.0.0.1", 9999, 12)`
is unchanged. Its stand-in `waitress.serve` takes `app, host, port, threads` and any further keyword
arguments (2026-12-16), so a `run()` that also passes a request-body limit still records
`(host, port, threads)`.

## Real-data run (performed by the owner)

On the owner's stack, after the stage's images are built (`./docker_build.sh --tag <tag>`):

```
1. CLI (local files and RCSB ids combine there): with a copy of 6LU7 saved as ATP.pdb and any
   single-molecule SDF saved as ATP.sdf,
   (<dir> under the CLI's working directory or a folder DOCKING_LIGAND_FOLDER_ROOTS names)
   python3 nlp_orchestrator.py --protein-file <dir>/ATP.pdb --ligand-files <dir>/ATP.sdf \
     "dock ligand ATP, centre 10 20 30, box 25 25 25"
   then open the Session in the GUI's Results.
2. Edit one Session's workflow_results.json by hand: delete its last 40 bytes. Open Sessions.
3. A Workflow whose ligand list includes a salt the ligand preparer refuses
   (contracts/ligand-preparer/examples: sodium acetate as one SDF), run from the GUI, then the
   same request from the CLI: python3 nlp_orchestrator.py "dock ... into 6lu7".
4. In the GUI chat, ask to dock a protein file outside the output base and the ligand-folder
   roots (any readable .pdb outside them, e.g. "dock /tmp/x.pdb with ATP"), then type Redock.
```

Expected:
1. Step 1 reports the rename (`ATP` → `ATP__2`); the Job folder has `downloads/ATP.sdf`,
   `local/ligands/ATP__2.sdf`, `local/protein/ATP.pdb`, `prepared/ATP.pdbqt`,
   `prepared/ATP__2.pdbqt`, `prepared/receptor/ATP.pdbqt`; Results shows two docked ligands,
   `ATP` and `ATP__2`.
2. The Sessions list renders; the damaged Session is among the failed ones, its line saying
   "Results file is damaged: …"; every other Session is listed as before.
3. The ligand Step prints ⚠️ with "partial" and the salt's file name and reason (no ✅ for that
   Step); the GUI's outcome message and Results view name the salt; the run log ends
   "WORKFLOW COMPLETED WITH WARNINGS" and the run ends "completed with warnings" in the GUI and in
   the CLI summary; `workflow_results.json` still has
   `"status": "completed"`.
4. Both runs fail at Step 1 naming the file; the Job folder holds no copy of it (`local/` is
   empty or absent).

## Negative and edge cases

- The same local file listed twice → one copy, no `__2` (A5, A8).
- A local file already named `ATP__2.sdf` beside a renamed `ATP` → ids stay distinct (A7).
- Same stem with different extensions, and same basename in two folders (A3, A4).
- Stems differing only by case, against a download and between two local files (A7b).
- A download that returns `protein_path: null` while ligands download fine → fails at Step 1, no
  later Step (A12).
- Config bounds: each lower and upper bound accepted, one past each refused, non-numeric and
  non-integer (`4.5`, `1e9`, `8001.0`) refused (A13, A18).
- A saved `None`, list, dict, number or boolean for `model`/`base_url` → ignored (A37).
- Listing: `results` null or a list, `dock` null or a string, `dock.results` null, `errors` a string
  (A24).
- Comparison: missing results file, invalid JSON, dock entry null/string/without id/id not a string,
  affinity a string, list or dict; all unreadable → `ValueError` (A25–A28).
- Bundle: `docking_box.json` truncated, a JSON list, or not UTF-8 (A34).
- A `partial` result that names nothing (A40, A42); a `skipped` pose conversion is ok (A40).
- A local file outside the roots given plainly, through `..` from inside the output base, or as a
  symbolic link inside the upload folder pointing out (A52, A53; the link case skips where links
  cannot be made, e.g. the Windows host without the privilege).
- One bad `ligand_files` entry beside a good one and a good protein: nothing is copied (A53).
- A file beside a configured extra root (A54).
- A clean run keeps "Workflow completed successfully!" in the GUI, "WORKFLOW COMPLETED
  SUCCESSFULLY" in the orchestrator and the success line of the CLI partial rerun (A42b, A43).

## Not covered

- **Sibling preparer after an input change**: a key that re-fetches only the protein (or only the
  ligands) is not required to re-prepare the other input; A22 checks that at least one preparer
  follows `get_input_files`, not which one is right for the key (`tests/test_rerun_planner.py`
  pins the exact plans).
- **What the real preparers write.** EC2's overwrite is shown with fake services that copy the real
  `<stem>.pdbqt` naming; the real services' output (and the receptor preparer's own `__<n>`
  disambiguation) is covered by the real-data run and the existing chemistry tiers.
- **`name_resolutions` end to end**: the orchestrator calls the downloader with
  `enable_name_resolution: False`, so a real run never has one; the interpreter is checked on the
  field directly (A39).
- **The case of a suffixed id** (`atp__2` or `ATP__2`) is left open by EC1; the checks accept
  either.
- **EC5's mode bits on Windows**: A19 skips on the Windows host; it runs in the UI image and the CI
  Linux job.
- **Catches narrowed beyond the two the design names**: only review at close shows whether each logs
  (A49).
- **`lint-imports` itself** runs only in a container (A47); the host checks read `.importlinter`
  and the results tab's imports.
- **Copying several local inputs in one call** (2026-12-16): the characterisation no longer pins
  `_copy_local_inputs` (retired by Stage 15). One destination for a file listed twice stays
  checked (A5, A8); content and order through a Workflow are checked only where stems clash
  (A3, A7b), and kept basenames without a clash only for one ligand and one protein (A2). The
  order of several clash-free local ligands and an empty list of local files are not pinned.
- **The parser's own check of local files** (2026-12-22): `WorkflowParser` is not required to
  check the roots; it checks a file's extension and existence only, as it checks only that a
  Ligand folder exists. The roots are enforced where the Ligand folder's are, at
  `get_input_files`, before any copy, which every route reaches (A55). A GUI or CLI user may
  therefore confirm a Workflow that then fails at Step 1.
- **The CLI's working-directory root**: the CLI adds `Path.cwd()` to the roots it passes (the
  same tuple a Ligand folder uses); no host check runs the CLI through a Workflow with a local
  file (the stage-12 CLI checks that pass `--protein-file` decline the run). The real-data run
  (step 1) covers it.
- **The GUI's roots**: `ui/orchestrator_bridge.py` builds its orchestrator with
  `load_ligand_folder_roots(output_base)`; checked by reading it (A55), not through the GUI.
- **That the Step facts are written only once** (2026-12-24): the amended checks read each fact
  from the one table that holds it, so they pass whether or not a second copy still exists. "Step
  facts are derived from the step table" is Stage 23's EC9, which its acceptance leaves unchecked
  (`docs/stages/23/acceptance.md`, Gaps 8).

## Conflicts with frozen checks

Found 2026-12-22 (R9-1); not edited here, each needs its own `/amend-acceptance`:

- Stage 13, `tests/acceptance/13/test_stage13_docker.py:129-130` (docker tier): a Workflow on
  `harness.orchestrator(Path("/workspace/orchestrator_output"), ...)` with `protein_file`
  `/workspace/tests/fixtures/mini_protein.pdb` and `ligand_files`
  `["/workspace/tests/fixtures/benzene.sdf"]`, outside the output base (the default and only
  root): it fails at Step 1 once the roots apply.
- Stage 17, `tests/acceptance/17/test_stage17_docker.py:152` (docker tier): the same for
  `protein_file` `/workspace/tests/fixtures/mini_protein.pdb`, beside a Ligand folder under the
  output base.
