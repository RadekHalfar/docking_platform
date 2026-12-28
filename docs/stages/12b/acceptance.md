# Stage 12b — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 12b`.

**Amended 2026-12-14** (`/amend-acceptance 12b`, owner): construction moves into `tests/harness/` so the
checks survive Stage 13 with only the harness changed (see "Harness needed"). The Workflow checks
(`stage12b_support.run_workflow`, used by acceptance and characterisation alike) build the orchestrator
with `harness.orchestrator` on `RecordingTools`, which now has the tool-call port's shape
(`call(service, tool, arguments, *, timeout=300)`, `healthy()`) and records each call's timeout itself,
instead of replacing the orchestrator's tool-call method; A22's step check reads the `run_docking`
timeout from those records. Step 1's "no tool is called" checks (A6, A11) build on `harness.orchestrator`
over `harness.fake_tools()` and assert its recorded calls stay empty, instead of a `Mock` that raises.
The Docker checks (A12, A28) call the throwaway stack's `moldina-runner` through `harness.stack_call` and
send their raw `tools/list` request with `harness.stack_headers`. The GUI checks' bridge stand-in accepts
whatever the composition root passes the bridge class. No check's meaning, ID or expected value changed.

**Amended 2026-12-16** (`/amend-acceptance 1 6 6b 12b 13`, owner): the checks hold both before and
after Stages 15–17 (the conflicts listed in `docs/stages/17/acceptance.md`, and one found while
amending). Four changes, none removing a check or loosening an assertion:
- The assembly-id case `ATP$1` (expected `complex_2xATP_1`) becomes `/a/b/ATP-1.pdbqt` twice,
  expected `complex_2xATP-1`: a stem of `[A-Za-z0-9._-]` only, whose id is the same under today's
  `sanitize_filename` and Stage 17's percent-encoding. The row still shows that the folder is dropped
  and the stem kept whole; it no longer shows an unsafe character being replaced (that is Stage 17's
  to pin).
- A16's pose viewer and pose download checks pass `tmp_path` as the output base, so the Job folder
  is `<output base>/<job_id>` (`tmp_path/job_two_atp`), the real one under Stage 17 EC4; same
  assertions.
- A12 and A28's Docker calls put every path of a call in that call's own work folder
  (`/app/orchestrator_output/job_co_dock/…` and `/app/orchestrator_output/job_co_dock_2/…`), so
  Stage 17's path confinement lets them reach the refusals they check; the files still need not
  exist; same assertions.
- A21's `test_both_front_ends_agree_on_the_folder_refusal` puts the Ligand folder under the CLI's
  output base (`tmp_path/out/ligs`, was `tmp_path/ligs`), and the GUI form is handed the same folder
  (the form's check has no output base of its own). Under Stage 17 EC6 a folder outside the
  orchestrator's ligand-folder roots (the output base by default) fails the Step, so without this the
  co-dock-off case would exit 1 for a reason other than the co-dock rule; same assertions, and the
  folder refusal it checks is still the co-dock rule's alone.

**Amended 2026-12-24** (`/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`, owner): the checks hold
under Stage 23's box-number rule (EC5, R9-14, whose second defect is this stage's own
`.scratch/stage12b-findings/issues/03`, a lost minus sign) — a box number in an LLM reply is kept
only when the user's text holds it, sign included, and otherwise that box (`center` or `box_size`)
is dropped from the reader's result and the front end asks for the box again. One change, in
`tests/acceptance/12b/test_stage12b_front_ends.py`: the five CLI rows whose fake workflow reply
carries `BOX` (A6, A7, A11, A21) now type `BOX`'s own numbers in their request, through the new
`asking(request)` helper (`"dock 6lu7 with two ATP"` → `"dock 6lu7 with two ATP, center 1 2 3, box
20 20 20"`), so the reply's box is the user's and each row still reaches the co-dock rule it is
about. No check was removed, loosened, retargeted or renamed, and no expected value changed: the box
those rows carry is the same `BOX`, and the requests still read as a user's words (the counted "two
ATP" and the co-dock words `request_copies` reads are untouched). Nothing else in
`tests/acceptance/12b/` or `tests/characterization/12b/` feeds a box to an LLM reader: the engine,
orchestrator, sources, results, GUI and Docker checks pass `center`/`box_size` to the runner, the
parser, the Session or the form directly, which the rule does not touch, and the `evals/12b/`
phrasings name no box.

**Amended 2026-12-24** (`/amend-acceptance 3 4 6b 12b 16`, owner): one rule for a request with
nothing in it (Stage 24 EC3, R11-3 with R11-5, this stage's own
`.scratch/stage12b-findings/issues/01`) — `run_docking` with `ligand_paths: []` is refused with
`-32000` and a message naming the empty `ligand_paths`, and starts no process; the dead branch that
promised an empty batch `ok` goes with it. One change, in
`tests/characterization/12b/test_12b_screening_unchanged.py`: the row that pinned today's message
naming nothing (`test_an_empty_ligand_list_raises_today_whatever_the_docstring_says`, asserting
`"Moldina execution failed for all ligands: "`) is re-pinned to that promise and renamed
`test_an_empty_ligand_list_is_refused_by_a_message_naming_ligand_paths`. It now asserts a refusal
the caller reads as `-32000` (`common.mcp_base.REFUSALS`, whose message a reply carries as written,
under `TOOL_EXECUTION_ERROR`), a message naming `ligand_paths`, and no Moldina process — three
assertions where there were two, so nothing is loosened. No other check was removed, loosened or
renamed, and no other expected value changed. A **non-empty** dock whose every ligand fails keeps
`Moldina execution failed for all ligands: <id>: …` (Stage 16's frozen check and Stage 24's own
EC3 row); this stage's `test_a_failed_co_dock_call_fails_once_under_the_assembly_id` reads only the
assembly id in that message and is untouched. No other check here asks a Tool for nothing. The
stand-in receptors (`ATOM\n`, and a path that does not exist in the `docker` rows) also stay exactly
as they are, because Stage 24 EC2 does not refuse a receptor whose coordinates cannot be read.

**Amendment, 2026-12-28** (`/amend-acceptance 12b 13`, owner): the front-end parity check tolerates
the per-run seed. Stage 27 makes every dock reproducible by minting a search seed **per run**
(`context.scratch["docking_seed"]` from `common/docking_seed.new_seed`, sent as the `run_docking`
argument `seed`), so two runs of the same command differ in that one key by design — exactly as they
already differ in `output_dir` and `run_id`, which A21 has always ignored for that reason. One
change, in `tests/acceptance/12b/test_stage12b_front_ends.py`:
`test_the_cli_and_the_gui_send_the_same_run_docking_request` sets `seed` aside beside `output_dir`
and `run_id` before comparing the two requests. The seed is not a Parameter (owner, 2026-12-27: it
stays out of both front ends), so parity cannot be about its value. Nothing else is loosened — every
other key of the two requests must still match exactly — and the check is **stronger** by three
assertions: each front end's request must carry a `seed` key, and each seed must be an `int`
(not a `bool`) greater than zero, the binary's `--seed 0` meaning "choose one". That the seed is
random, recorded and reproduces a dock is Stage 27's own promise, checked there. No other check in
`tests/acceptance/12b/` or `tests/characterization/12b/` compares a whole `run_docking` request:
the orchestrator and characterisation rows read the keys they name (`ligand_paths`, `co_dock`,
`center`, `box_size`, `cpu`, `population`, `exhaustiveness`, `num_modes`, `energy_range`,
`parallel`, `max_workers`, `docking_algorithm`, `run_id`) and never require that no other key
exists, so an additive `seed` leaves them green.

Spec-test folders: `tests/acceptance/12b/` (222 checks: 204 host tier, 6 chemistry, 6 GUI, 3
`docker`, 3 `image`), `tests/characterization/12b/` (25 checks; 24 green on today's code, the
empty-`ligand_paths` row green from Stage 24 EC3 on) and `evals/12b/` (12 phrasings, live tier).
Host tier, about 20 seconds:

```
python3 -m pytest tests/acceptance/12b tests/characterization/12b -p no:cacheprovider
```

Four files in `tests/acceptance/12b/` are not host-tier (two are skipped there, two are deselected)
— run each with its own command, and the eval set with its own:

| File | Tier | Command |
|---|---|---|
| `test_stage12b_pose_conversion.py` | chemistry (RDKit/Meeko/Open Babel) | `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace mcp-ligand-preparer:<tag> python -m pytest tests/acceptance/12b/test_stage12b_pose_conversion.py -p no:cacheprovider --fail-on-skip` |
| `test_stage12b_gui.py` | GUI (NiceGUI, pandas) | `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest -c ui_nice/pytest.ini tests/acceptance/12b/test_stage12b_gui.py -p no:cacheprovider --fail-on-skip` |
| `test_stage12b_real_dock.py` | `image` (the real binary) | `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace -e MOLDINA_PATH=/workspace/Moldina/moldina mcp-ligand-preparer:<tag> python -m pytest tests/acceptance/12b/test_stage12b_real_dock.py -m image -p no:cacheprovider` |
| `test_stage12b_docker.py` | `docker` (throwaway stack) | `DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/12b/test_stage12b_docker.py -m docker -p no:cacheprovider` |
| `evals/12b/` | `integration` (MetaCentrum `gemma4`; token from `METACENTRUM_API_KEY`, or `LLM_API_KEY` with `LLM_PROVIDER=metacentrum`, environment or `.env`) | `python3 -m pytest evals/12b -m integration -p no:cacheprovider`, or `python3 evals/12b/score.py` for the table |

The stage must add `tests/acceptance/12b/test_stage12b_pose_conversion.py` to the CI `chemistry`
job's file list and `tests/acceptance/12b/test_stage12b_gui.py` to the CI `gui-tier` job's list
(and to CLAUDE.md's two commands), or those checks run nowhere.

File names below are in `tests/acceptance/12b/` unless they say otherwise.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 "exactly one Moldina invocation, with both prepared paths on one `--ligand` flag" | `test_stage12b_engine.py::test_two_copies_are_one_invocation_with_both_paths_on_one_ligand_flag` | One invocation; its single `--ligand` flag carries the same prepared path twice; `--out` is `complex_2xATP_out.pdbqt` |
| A2 | EC1 the result entry | same: `test_the_co_dock_result_is_one_assembly_entry` | One entry: `ligand_id: complex_2xATP`, `ligand_ids: ["ATP","ATP"]`, `ligand_paths` twice, no `ligand_path`, `co_dock: true`, `affinity_scope: "assembly"`, one `best_affinity`, modes, checksum, one pose file on disk and `log_path` exactly `complex_2xATP_moldina_output.log` (today's PSO rule with the assembly id as the stem); top level `co_dock: true`, `workers: 1`, `total/successful/failed = 1/1/0`, no errors |
| A3 | EC1 "exactly one `run_docking` call" | `test_stage12b_orchestrator.py::test_two_copies_make_one_run_docking_call_asking_to_co_dock`, `…::test_the_dock_step_records_the_assembly_entry_in_the_results_file` | One `run_docking` call with `co_dock: true` and the prepared path once per copy; `complex_2xATP` in `workflow_results.json` |
| A4 | EC1 one unit of work | `test_stage12b_engine.py::test_a_co_dock_call_counts_one_progress_unit`, `…::test_parallel_and_max_workers_are_ignored_for_a_co_dock_call`, `…::test_a_failed_co_dock_call_fails_once_under_the_assembly_id` | Progress `total/completed = 1/1`, status `completed`; `parallel`/`max_workers` change nothing and report `workers: 1`; a failed call names the assembly id |
| A5 | EC1 with the real binary | `test_stage12b_real_dock.py` (`image` tier) | The committed binary accepts the argument list; one result entry, `affinity_scope: "assembly"`; every `MODEL` of its output holds two `TORSDOF` blocks and one `REMARK VINA RESULT`; no affinity value is asserted (PSO spread) |
| A6 | EC2 "repeated `ligand_ids` are still refused … (parser, Session, Step 1, both front ends), and the message names co-docking" | `test_stage12b_sources.py` ("resolve_sources", "WorkflowParser", "The Session", "Step 1"), `test_stage12b_front_ends.py::test_the_cli_refuses_copies_the_llm_read_without_co_dock`, `…::test_the_form_refuses_copies_while_the_co_dock_box_is_clear`, `test_stage12b_gui.py::test_copies_without_the_box_are_refused_on_the_form` | With `co_dock` absent, false or null: `SourceError("Ligands", …, ("ligand_ids",))` whose text is the design's "switch co-dock on to dock copies together, or give it once."; the parser, `update_parameters`, the Session and Step 1 each refuse, nothing persisted, no tool called (Step 1: the Tool fake's recorded calls stay empty); the CLI prints one `❌ Failed to process workflow: Ligands: …` line naming co-dock and leaves no Job folder; the form raises `FormError` |
| A7 | EC2 "With `co_dock` true they pass all four, and no Revision is written by a refusal" | `test_stage12b_sources.py::test_repeats_pass_when_co_docking_is_asked_for`, `…::test_the_parser_accepts_a_repeat_with_co_dock`, `…::test_update_parameters_accepts_a_repeat_once_co_dock_is_on`, `…::test_the_session_accepts_copies_with_co_dock_and_records_the_parameter`, `…::test_the_session_refuses_a_repeat_without_co_dock_and_writes_no_revision`, `test_stage12b_front_ends.py::test_the_cli_docks_copies_when_the_llm_asks_to_co_dock`, `test_stage12b_orchestrator.py::test_co_dock_travels_with_the_other_parameters` | Copies survive in order through all four, `co_dock` is saved like `parallel` (the Workflow driven as a front end drives it, with a `WorkflowStateManager` for the Job folder, keeps `co_dock: true` and `ligand_ids: ["ATP","ATP"]` in the Job's latest Parameters); a refusal adds no Revision and leaves the draft and latest Parameters as they were; switching `co_dock` off again refuses again |
| A8 | EC2 the runner's own refusal | `test_stage12b_engine.py::test_repeated_paths_are_refused_without_co_dock_and_write_nothing`, `…::test_repeated_paths_pass_for_a_co_dock_call` | `DuplicateLigandStemError` without `co_dock` (nothing written); with `co_dock` the repeat docks as `complex_3xATP_HEM` |
| A9 | EC3 "`co_dock` defaults to false … one invocation per ligand, one result entry each, exactly as before" | `test_stage12b_engine.py::test_co_dock_defaults_to_false`, `test_stage12b_orchestrator.py::test_a_screening_run_sends_no_co_dock_and_one_path_per_ligand`, `test_stage12b_sources.py::test_the_parsers_default_for_co_dock_is_false`, `test_stage12b_front_ends.py::test_the_forms_co_dock_box_is_clear_by_default` | Two distinct ligands: two invocations, one path each, entries with `ligand_path` and `affinity_scope: "ligand"`, no `ligand_paths`; top level `co_dock: false`; the Workflow, the request and the form all default to false |
| A10 | EC3 "characterisation green" | `python3 -m pytest tests/characterization/12b -p no:cacheprovider` (and `tests/characterization` at close) | Green: 25 checks pinning one invocation per ligand, the PSO and Vina argument lists, the per-ligand entry and file names, the run's own keys, the progress count, the duplicate-stem refusal, the worker clamp, the dock request, today's timeouts and the Comparison of per-ligand jobs. One of the 25, the empty-`ligand_paths` refusal, pins Stage 24 EC3's promise instead of today's behaviour (amended 2026-12-24) and is red until that stage is built; screening itself is unchanged by it |
| A11 | EC3 "`co_dock` true beside `ligand_folder` is refused by the one source rule, in the CLI and in the GUI form" | `test_stage12b_sources.py::test_co_dock_beside_a_ligand_folder_is_refused`, `…::test_step_1_refuses_co_dock_beside_a_folder_and_calls_no_tool`, `test_stage12b_front_ends.py::test_the_cli_refuses_co_dock_beside_a_ligand_folder`, `…::test_the_form_refuses_co_dock_with_a_ligand_folder`, `test_stage12b_gui.py::test_a_ligand_folder_with_co_dock_is_refused_on_the_form` | `SourceError("Ligands", "a ligand folder cannot be co-docked; co-dock ligand IDs or files, or switch co-dock off.", ("ligand_folder","co_dock"))`; the CLI's one line and the form's error say *folder* and *co-dock* (not "ligand files"); no tool called (Step 1: the Tool fake's recorded calls stay empty); a folder without `co_dock` still resolves |
| A12 | EC4 "refused as `-32000` before any file is written, naming the count and the limit" | `test_stage12b_engine.py::test_more_copies_than_the_cap_are_refused_before_any_file_is_written`, `…::test_the_cap_itself_is_allowed`, `…::test_the_cap_is_configurable_and_does_not_limit_screening`, `test_stage12b_docker.py::test_the_cap_refusal_crosses_the_envelope_as_32000` | Five copies raise `CoDockLimitError(ValueError)` with exactly `co_dock asked for 5 ligands; at most 4 fit one box (MAX_CO_DOCK_LIGANDS)`, no invocation and no file; four copies (the cap) dock; `MAX_CO_DOCK_LIGANDS=2` moves the limit and leaves a three-ligand screening run alone; over JSON-RPC the same refusal arrives as code `-32000` |
| A13 | EC4 "an out-of-bounds value … stops the service at startup with the variable named" | `test_stage12b_engine.py::test_an_out_of_bounds_cap_stops_the_service_at_startup`, `…::test_the_caps_default_and_bounds_are_checked_in`, `…::test_the_cap_reads_its_environment_variable` | `load_server_settings` raises `ConfigError` naming `MAX_CO_DOCK_LIGANDS` for `1`, `17`, `0`, `-2`, `four`, `""`, `2.5`; the checked-in default is 4 and the bounds `(2, 16)`; `2`, `16` and `" 4 "` are accepted |
| A14 | EC5 "A ligand named twice is downloaded once and prepared once … and the dock call still receives its path once per copy" | `test_stage12b_orchestrator.py::test_a_ligand_named_twice_is_downloaded_once_and_prepared_once`, `…::test_a_copy_of_a_local_file_is_prepared_once_and_docked_twice`, `…::test_two_copies_and_a_third_ligand_are_one_assembly` | `download_structures` asks for each distinct id once; `prepare_ligands` gets one path per distinct input; `run_docking` gets one path per copy, in request order; no "would overwrite the prepared ligand" anywhere in the results; "two ATP and one HEM" is one assembly of three |
| A15 | EC6 "every pose record holds both copies (two fragments, one record per mode)" and the file names | `test_stage12b_pose_conversion.py` (chemistry tier) | `complex_2xATP_poses.{sdf,pdb,mol2}` written and nothing else; three SDF records for three modes, each two fragments and twice one copy's atom count, each carrying its own affinity; each PDB `MODEL` holds both copies' atoms; the Open Babel fallback (no `REMARK SMILES`) still writes both copies; four copies (the cap) convert to four fragments |
| A16 | EC6 "the GUI's pose viewer and pose downloads offer that one entry" | `test_stage12b_results.py::test_the_pose_viewer_offers_the_one_assembly_entry`, `…::test_the_pose_downloads_offer_the_one_assembly_entry`, `test_stage12b_orchestrator.py::test_the_visualize_step_converts_the_one_assembly_pose_file` | `dock_results_by_ligand`, `pose_records` and `pose_download_paths` (pdbqt, sdf, pdb, mol2) each offer exactly `complex_2xATP`, every offered file on disk, read with the output base `tmp_path` holding the Job folder `job_two_atp` (amended 2026-12-16); `convert_docked_poses` is asked for that one entry |
| A17 | EC6 with the real binary | `test_stage12b_real_dock.py::test_the_real_poses_convert_into_one_assembly_entry` (`image` tier) | The file the binary wrote converts with no errors into `complex_<…>_poses.sdf`, every record two fragments |
| A18 | EC7 (Q1) "The Results view labels a co-docked row as the assembly of its copies" | `test_stage12b_results.py::test_the_results_row_of_a_co_docked_entry_names_the_assembly`, `…::test_a_per_ligand_row_is_labelled_as_before`, `test_stage12b_front_ends.py::test_the_dock_step_reads_a_co_docked_entry_as_copies_docked_together` | `dock_entry_label(assembly_entry())` is exactly `"ATP ×2, co-docked"`, built from the entry's `ligand_ids` (an assembly id that hides them, `complex_4ligands` with four ATP, still reads `"ATP ×4, co-docked"`); a per-ligand entry is still just its `ligand_id`; `ui.core.results_view.dock_entry_label is services.llm_orchestrator.step_outcome.dock_entry_label`, so both front ends read it the same way |
| A19 | EC7 (Q1) the Comparison warning "in the GUI and in the CLI" | `test_stage12b_results.py::test_the_comparison_warning_names_the_co_docked_job_and_its_copies`, `…::test_the_comparison_warning_names_every_co_docked_job`, `…::test_no_warning_without_an_assembly`, `…::test_the_warning_survives_a_job_that_cannot_be_read`, `test_stage12b_front_ends.py::test_the_cli_comparison_warns_about_an_assembly_affinity`, `…::test_the_cli_comparison_stays_quiet_for_per_ligand_jobs`, `test_stage12b_gui.py::test_the_comparison_banner_carries_the_scope_warning`, `…::test_a_screening_comparison_carries_no_scope_banner` | `scope_warning` returns exactly `⚠ two ATP reports one affinity for a co-docked assembly (ATP ×2), which is not comparable with per-ligand affinities.` — one plain-text line, naming every assembly-scope job and no others; `None` when no job has assembly scope; the CLI prints exactly that one line; the GUI's comparison HTML carries it in its banner; neither says it for screening jobs |
| A20 | EC7 the per-job scope and copies | `test_stage12b_results.py::test_the_comparison_reports_the_affinity_scope_of_every_job`, `…::test_the_comparison_reports_every_jobs_assemblies_and_their_copies`, `…::test_the_warnings_copies_come_from_the_assemblies_not_from_the_id`, `…::test_an_old_job_without_the_key_reads_as_per_ligand`, `…::test_the_comparison_keeps_the_assembly_as_its_own_row` | `compare_jobs` returns `"affinity_scope"` aligned with `"jobs"`: `assembly`, `ligand`, and both for a job holding each kind; and `"assemblies"`, `{assembly_id: [ligand ids]}` per job (`{}` for a screening job), read from the entries' own `ligand_ids` — an assembly called `complex_4ligands` still warns about `ATP ×4`, so no wording is re-derived by parsing the id; a job written before this stage reads as `ligand`; the assembly keeps its own row (`ATP` and `complex_2xATP`), with its own best job |
| A21 | EC8 (Q3) "the same `co_dock`, the same refusals and the same `run_docking` request" | `test_stage12b_front_ends.py::test_the_cli_and_the_gui_send_the_same_run_docking_request`, `…::test_both_front_ends_agree_on_the_folder_refusal`, `test_stage12b_gui.py::test_ticking_the_box_docks_the_copies` | The CLI's saved Parameters and the GUI form's Parameters agree on `co_dock` and `ligand_ids`; the two `run_docking` requests they produce are identical apart from the per-run values beside the parameters — the job's own `output_dir`, `run_id` and minted `seed` (amended 2026-12-28) — and the paths' folders, with each request carrying a `seed` of its own (an `int` above zero); the folder refusal fires in both front ends exactly when `co_dock` is true; ticking the GUI checkbox runs `co_dock: true` with both copies |
| A22 | EC9 "one invocation's budget with no parallelism credit, scaled as the two searches were measured to scale" | `test_stage12b_orchestrator.py::test_the_one_estimate_function_scales_as_each_search_was_measured`, `…::test_the_dock_timeout_is_that_estimate_whatever_parallel_asks_for`, `…::test_every_measured_co_dock_run_sits_inside_its_budget`, `…::test_todays_per_ligand_rule_would_have_cut_the_two_copy_vina_run_off`, `…::test_the_dock_step_asks_for_the_co_dock_timeout`, `…::test_the_timeouts_basis_is_recorded`, `…::test_screening_timeouts_are_unchanged`, `test_stage12b_documents.py::test_the_measured_growth_is_recorded_where_ec9_says_it_is` | `common/docking_budget.py::co_dock_seconds(n, algorithm, exhaustiveness)` is `max(300, per_ligand × n²)` for `moldina` and `max(300, per_ligand × n³)` for `vina`, hand-computed in a table (2 PSO copies 480 s, 4 PSO 1920 s, 2 Vina 1920 s, 3 Vina 6480 s, 16 PSO 30720 s); `docking_timeout_seconds(…, co_dock=True)` returns exactly that for `workers` 1, 2 and 10 (no parallelism credit); every measured run (PSO 7 s and 28 s, Vina 33.7 s and 1008 s) sits inside its budget, where today's per-ligand rule would cut the two-copy Vina run off at 480 s; the dock step passes exactly that timeout to its `run_docking` Tool call (as the Tool fake records it); the docstring and `docs/MOLDINA_DOCKING.md` record the basis (`1008`); screening's numbers (300, 1200, 960) are unchanged |
| A23 | EC9 "A co-dock budget larger than the service's own `MAX_JOB_RUNTIME_SECONDS` is reported to the caller as the reason the call cannot be made, not discovered as a timeout mid-run" | `test_stage12b_engine.py::test_a_budget_past_the_runtime_limit_is_refused_before_any_file_is_written`, `…::test_a_budget_inside_the_runtime_limit_docks`, `…::test_the_refusal_reads_the_services_own_limit`, `…::test_the_refused_estimate_is_the_one_the_client_uses`, `…::test_screening_is_not_refused_by_the_co_dock_budget`, `…::test_a_call_that_breaks_both_rules_is_refused_by_the_cap_first`, `test_stage12b_documents.py::test_the_contract_states_the_two_refusals` | Three Vina copies raise `CoDockBudgetError(ValueError)` (`-32000`) with exactly `co-docking 3 ligands with the vina search needs about 6480 s, past this service's MAX_JOB_RUNTIME_SECONDS of 3600; co-dock fewer ligands, use the moldina search, or raise the limit`, no invocation and no file; the same call inside the limit docks; the message moves with `MAX_JOB_RUNTIME_SECONDS` (600 refuses four PSO copies, 1920 and 7200 allow them); the refused estimate is `co_dock_seconds(...)` itself, the one function the client timeout also reads; a screening run of the same count is never refused by it; a call breaking the count cap and the budget at once (five Vina copies) is refused by the **cap** -- `CoDockLimitError`, never `CoDockBudgetError`, because the count is the operator's own limit -- and writes nothing |
| A24 | EC10 "all state when ligands are docked together and what the affinity then means" | `test_stage12b_documents.py` | `docs/contracts/moldina-runner.md` (`co_dock`, `affinity_scope`, `ligand_ids`, `ligand_paths`, `complex_`, `MAX_CO_DOCK_LIGANDS`, "assembly"), `docs/contracts/job-folder.md` (`complex_`), `docs/BATCH_DOCKING.md`, `docs/MOLDINA_DOCKING.md`, `docs/LLM_ORCHESTRATION.md`, `GLOSSARY.md` ("Co-dock", assembly, affinity) and `docs/adr/0003-co-docking.md` (Context/Decision/Consequences) each say it; the runner's "never batched" paragraph names the co-dock exception and the cap; `tools/list` and the tool description offer `co_dock` |
| A25 | EC10 "`python3 tools/check_contracts.py` and the CI guard stay green" | `test_stage12b_documents.py::test_the_contract_and_ci_guards_stay_green` | Both exit 0 |
| A26 | EC11 "at least 10 of the 12 committed phrasings yield both the right multiplicity in `ligand_ids` and the right `co_dock`" | `evals/12b/test_12b_co_dock_phrasings.py` (`integration`, MetaCentrum `gemma4` through the e-INFRA CZ gateway `https://llm.ai.e-infra.cz/v1`, with the set's own 180 s read timeout); the scorer's own grading is checked hermetically by `test_stage12b_llm_boundary.py::test_the_eval_scorer_grades_a_reply_on_both_halves` | ≥ 10 of 12 cases pass both halves; at most one of the seven copy/"together" phrasings missed, at most one screening phrasing wrongly co-docked; the report names each miss. Skipped, never passed, when no MetaCentrum token is found, when the gateway is unreachable or does not list the model, **or when any parse never answers**. `gemma4` on MetaCentrum is the model by the owner's decision of 2026-12-09 (amended through `/amend-acceptance 12b`): measured that day with the same parser and scorer, the local Ollama's `gemma3:1b` scored 9/12 (below the threshold) and `gemma4` 12/12 at about 1–2 s a parse; the cases, the threshold and the grading are unchanged. The token is read from `METACENTRUM_API_KEY`, else from `LLM_API_KEY` when `LLM_PROVIDER` is `metacentrum` (process environment first, then the ignored `.env`), and never printed, logged or put into a message. `cases.json` records `read_timeout_seconds: 180` and `score.client_for` applies it (checked hermetically by `…::test_the_eval_client_reads_the_sets_own_timeout_and_refuses_a_paid_endpoint`); any endpoint other than the MetaCentrum gateway or a local model server is refused |
| A27 | EC11's hermetic half: the boundary and the prompts | `test_stage12b_llm_boundary.py` | A boolean `co_dock` survives the workflow parse, a follow-up and a command; anything else (`"true"`, `1`, `0`, `[]`, `{}`, `""`, `None`) is dropped; all four prompts (workflow, follow-up, command extraction, session intent) mention `co_dock`, the command extractor lists it among its fields, the multiplicity rule and the folder rule are still in the workflow prompt |
| A28 | EC4, EC2 over the wire (the contract) | `test_stage12b_docker.py` (`docker` tier; calls through `harness.stack_call`, the raw `tools/list` with `harness.stack_headers`) | A running `moldina-runner` advertises `co_dock` in `tools/list`; the cap refusal is `-32000` naming 5, 4 and the variable; a repeated path is refused as a duplicate stem only when `co_dock` is absent. Every path of one call lies in that call's own work folder under `/app/orchestrator_output` (amended 2026-12-16; the files need not exist) |
| A29 | Q7 cost ceiling | `test_stage12b_llm_boundary.py::test_the_eval_set_is_not_part_of_the_default_suite`; `evals/12b/score.py` | `testpaths = tests` keeps the eval set out of a plain run; every eval test carries the `integration` marker; the scorer refuses every endpoint but the MetaCentrum gateway (free for academic users) and a local model server -- OpenAI, Anthropic and any other host are refused -- and makes one call per case (12) |

## Harness needed

Added by `/amend-acceptance 12b` (2026-12-14). The checks use the functions of
`docs/stages/13/stage.md` ("Harness functions" and "Harness for the migration") as written, and
import nothing Stage 13 adds or removes (no port class, fake, adapter or port error, no
`call_mcp_tool` of either kind, no `call_tool`, no `orchestrator.services`, no direct
`OrchestratorBridge(...)` call). Used, and the behaviour the checks rely on:

- `harness.orchestrator(root: Path, tools: ToolServices, **kwargs) -> WorkflowOrchestrator`, with
  `on_message=` (A3, A7, A9, A14, A16, A21, A22, characterisation's dock-step checks through
  `stage12b_support.run_workflow`; A6, A11 in `test_stage12b_sources.py`). Relied on: the Job folders
  go under `root` (the checks read `root / "job_x"`); `kwargs` reach the constructor; every Tool call of
  every Workflow Step goes to `tools.call(service, tool, arguments, timeout=<the Step's timeout>)` with
  the Step's own arguments dict, and the returned dict is the Tool's result, unchanged. In particular
  the dock Step's timeout (`docking_timeout_seconds(…, co_dock=…)`) reaches `call` as `timeout=` (A22's
  `test_the_dock_step_asks_for_the_co_dock_timeout`), before Stage 13 (the harness routes
  `call_mcp_tool`'s `timeout` through) and after it (`call_tool` passes it to the port).
- `harness.SERVICE_NAMES`: `RecordingTools.healthy()` answers `True` for each name (the port's shape;
  no check calls it today).
- `harness.fake_tools(handlers=None, *, healthy=True)`, with no handlers, for Step 1's refusals (A6,
  A11). Relied on: every call is appended to `calls` before the fake answers, so `tools.calls == []`
  proves no Tool was called.
- `harness.cli_tools(monkeypatch, tools)`, indirectly: `stage12b_support.cli` is Stage 12's
  `stage12_support.cli`, which wires Stage 9's `FakeTools` through it (A6, A7, A11, A19, A21); see
  `docs/stages/12/acceptance.md` "Harness needed".
- `harness.stack_call(stack, service: str, tool: str, arguments: dict, **kwargs) -> dict`, as
  `stack_call(throwaway_stack, "moldina_runner", "run_docking", arguments, timeout=120)` (A12, A28).
  Relied on: it returns the service's raw JSON-RPC reply (with `error.code` and `error.message` when
  the service refuses), returns rather than raises a JSON-RPC error, and accepts `timeout=` (seconds)
  for the read.
- `harness.stack_headers(stack) -> dict[str, str]` (A28's `tools/list`, sent raw to
  `<stack.url("moldina-runner")>/mcp` with `Content-Type: application/json` added by the check).
  Relied on: the headers a raw `/mcp` request needs to be answered (empty before Stage 13, the
  stack's `Authorization: Bearer <secret>` after it).

No function beyond the design's list is needed.

The GUI-tier checks (`test_stage12b_gui.py`: A6, A11, A19, A21) replace
`ui.orchestrator_bridge.OrchestratorBridge` with a recording stand-in; that is the GUI's bridge seam,
not a tool call, and stays in the test. Its factory accepts and ignores any arguments, because Stage 13
has the GUI's composition root pass the tool-call port to the bridge class (`OrchestratorBridge(tools)`).
They rely on `tests.nicegui_harness` (not a spec file; the builder keeps it working) giving a page whose
runs reach `ui.orchestrator_bridge.OrchestratorBridge` at call time, as today.

Not moved: `test_stage12b_documents.py::test_the_tool_schema_offers_co_dock` (A24) builds
`MoldinaRunnerServer` with `__new__` and calls `setup_tools` with `register_mcp_tool` patched; it never
runs the server's constructor and sends no `/mcp` request, so Stage 13's constructor and secret do not
reach it (it breaks only if `setup_tools` starts reading something the constructor sets).

## Real-data run (performed by the owner)

With the local Ollama and the live stack running (the stage file's Real-data
example), in Git Bash at the repository root:

```
python3 nlp_orchestrator.py "Dock 6lu7 with two ATP"
```

Expected:
1. The summary names 6LU7 and two ATP, and says the copies will be docked together in one box;
   answer `y`.
2. The run completes; the dock step reports one result.
3. In the Results view: one row, labelled as the ATP ×2 assembly (co-docked), with one affinity;
   the pose viewer offers that one entry and shows two ATP molecules per pose;
   `complex_2xATP_poses.sdf` is offered for download.
4. Comparing that job with an earlier single-ATP job on 6lu7 shows the warning that the two
   affinities are not comparable, naming the co-docked job; the table has an `ATP` row and a
   `complex_2xATP` row, not one shared row.
5. `python3 -m pytest evals/12b -m integration -p no:cacheprovider` passes (≥ 10 of 12) against
   MetaCentrum's `gemma4`. It needs a MetaCentrum token in `METACENTRUM_API_KEY`, or in `LLM_API_KEY`
   with `LLM_PROVIDER=metacentrum` (process environment or the repository's `.env`); without one the
   session skips, which is not a pass. The token is never printed.

## Negative and edge cases
- `co_dock` with a single ligand → no error, no assembly: the result records `co_dock: false` and
  `affinity_scope: "ligand"`, the entry keeps its `ligand_path` and its own `ligand_id`.
- `co_dock` true with `parallel` true and `max_workers` 8 → one invocation, `workers: 1`.
- Five copies with the default cap of 4 → `CoDockLimitError`, nothing written; four copies → docked.
- Three Vina copies (6480 s against a 3600 s `MAX_JOB_RUNTIME_SECONDS`) → `CoDockBudgetError`, nothing
  written; two Vina copies (1920 s) → docked. Count and budget are two distinct typed refusals.
- A call breaking both (five Vina copies) → `CoDockLimitError` (the cap answers first, naming the one
  number to change), nothing written.
- `MAX_CO_DOCK_LIGANDS` of `1`, `17`, `0`, `-2`, `four`, `""`, `2.5` → the service does not start.
- A screening run of more ligands than the cap → untouched by the cap.
- An assembly id longer than 64 characters → `complex_4ligands`, and the pose file carries it.
- A stem given with its folder (`/a/b/ATP-1.pdbqt` twice) → `complex_2xATP-1`: the folder is dropped and
  a stem of safe characters kept whole (amended 2026-12-16 from `ATP$1` → `complex_2xATP_1`, which
  Stage 17's `sanitize_filename` turns into `ATP%241`).
- `co_dock` as `"true"`, `1`, `0` or `[]` from the LLM → dropped, so the run screens rather than
  guessing.
- `co_dock` true beside `ligand_files` → allowed (files are co-dockable, a folder is not).
- A repeated ligand in another case or with outer spaces (`ATP`, ` Atp `) → one ligand twice, so
  refused without `co_dock` and co-docked with it.
- A Comparison in which one job cannot be read → the warning still names the jobs that were read.
- A job written before this stage (no `affinity_scope`) → reads as per-ligand, no warning.
- An all-failed co-dock call → one `failed_ligands` entry, keyed by the assembly id.
- An empty `ligand_paths` list → refused, with a message naming the empty `ligand_paths`, read by the
  caller as `-32000`, and no Moldina process started (pinned in characterisation; amended 2026-12-24
  from today's message that named nothing).

## Conflicts with frozen checks
None open. Checked 2026-12-24 against Stage 24's contract (not yet built):
- **Stage 24 EC3, one rule for an empty request (R11-3 with R11-5).** It contradicted the
  characterisation row that pinned the message naming nothing and the dead `ok` branch behind it
  (`.scratch/stage12b-findings/issues/01`). Resolved by the 2026-12-24 amendment above: that row now
  pins the refusal Stage 24 promises. Nothing in this stage's checks contradicts
  `tests/acceptance/24/test_stage24_empty_requests.py`: it reads the same `-32000`, the same named
  `ligand_paths` and the same "no process", through the real envelope where this one reads the
  runner directly.
- **Stage 24 EC2, a box holding no receptor atom.** No conflict. This stage's receptors are
  stand-ins whose coordinates cannot be read (`receptor.pdbqt` holding `ATOM\n`, and
  `…/prepared/receptor.pdbqt` paths that do not exist in the `docker` rows), and EC2 deliberately
  lets a receptor whose ATOM coordinates cannot be read through (its gap G1 names this stage).
  A28's `test_a_repeated_path_is_refused_without_co_dock_and_accepted_with_it` therefore still
  reaches the duplicate-stem rule it is about.
- **Stage 24 EC1, EC5, EC6, EC7.** No conflict: every Tool call here passes its declared JSON types
  (`ligand_paths` and `center` as arrays, `co_dock` as a boolean), the result checks read the keys
  they name and never require that no other key exists (so the new `applied` field is additive),
  the faked binary writes a fresh pose file on every invocation and the rows that dock twice use
  their own `output_dir` (so no row counts a stale pose), and nothing here passes `formats` to
  `convert_docked_poses`.

Checked 2026-12-24 against Stage 23's design (not yet built):
- **Stage 23 EC5, the box-number rule (R9-14).** Settled by the owner on 2026-12-24 to cover every
  reader, the initial workflow parse included. It reached the five CLI rows of
  `test_stage12b_front_ends.py` listed in the 2026-12-24 amendment above, which now type their box;
  with the box dropped the CLI would have asked for the centre and their scripted answers would have
  run out. Nothing here contradicts `tests/acceptance/23/test_stage23_parameters.py`'s reading of
  "held by the text": those rows' numbers are the user's, and 12b pins no reply whose box the text
  does not hold (the lost-minus reproduction is Stage 23's own row).
- 12b's empty-ligand-list row, left by that round to this stage's own amendment, is the Stage 24 EC3
  bullet above.

Checked 2026-12-16 against Stages 15–17's designs (not yet built), beyond the four
amended above:
- Checked without conflict: the rest of `tests/acceptance/12b/` and `tests/characterization/12b/`
  (Stage 15 is a refactor of the runner, Stage 16 keeps the `ValueError` refusals' messages and
  `pytest.raises(RuntimeError)` still catches an `MCPToolError`; the engine, real-dock and
  pose-conversion checks call the runner and the preparer directly, below the confinement check;
  the Comparison checks read no file a result names).

## Not covered
- **Whether a co-docked assembly fits the box.** Out of scope by the stage's own words; the
  four-copy measurement (−0.1 kcal/mol) shows a well-formed answer can be meaningless. Nothing here
  judges the science of an assembly, and the `image`-tier dock asserts no affinity value (PSO
  spread, −4.0 to −4.5 across two runs).
- **Per-copy affinities.** Out of scope; one affinity per assembly is the whole contract.
- **Real multiplicity reading by any model but MetaCentrum's `gemma4`**, and anything a model
  invents beyond the 12 committed phrasings. A paid provider is never exercised (Q7). The gateway's
  `gemma4` may change behind the same name; the eval records no model version, so a later score
  measures whatever the gateway serves that day. Scores measured 2026-12-09 with the same parser
  and scorer, outside pytest: `gemma3:1b` on the local Ollama 9/12, `gemma4` on MetaCentrum 12/12.
- **Stage 12's frozen checks.** `tests/acceptance/12/` still pins the old refusal
  (`docs/stages/12/acceptance.md` A13, A16 and its "Not covered" note). Until the owner types
  `/amend-acceptance 12`, A6, A7 and A11 here contradict them; this file does not touch Stage 12's.
- **A real browser.** The GUI checks act through the NiceGUI test harness.
- **The timeout's realism.** A22 checks the rule against the four measured runs on this host, not
  that any particular wall-clock is enough on another one, and nothing here docks long enough to
  reach a budget.
- **How a co-docked row looks.** Rendering is checked for the text it carries, not for layout.
- **The preparer's own behaviour when handed the same path twice.** EC5 is checked where the
  decision is made (the orchestrator sends one path per distinct input and one per copy to the
  dock); `prepare_ligands([p, p])` directly is not checked, because the Workflow never does it.
- **The empty dock over the wire.** The amended characterisation row calls the runner directly and
  ties its refusal to `-32000` through the envelope's own rule (a `REFUSALS` exception answered with
  `TOOL_EXECUTION_ERROR`); the JSON-RPC reply to an empty `ligand_paths`, and what `output_dir`
  holds afterwards, are Stage 24's own acceptance rows.
- **The docking seed itself.** A21 reads only that each front end's request carries a positive
  integer `seed` and that the rest of the request matches; whether the seed is fresh per run,
  recorded in the result, the progress snapshot, `parameters_<run_id>.txt` and a saved bundle, and
  whether equal seeds reproduce a dock, are Stage 27's own checks (amended 2026-12-28).
- **`log_path` for a single-ligand entry** stays exactly as today (pinned in characterisation); A2
  pins the co-dock entry's PSO name, `complex_2xATP_moldina_output.log`. The Vina name
  (`<stem>_out.log`) and `None` for a run that wrote no log follow today's rule and are not
  separately pinned for an assembly.
