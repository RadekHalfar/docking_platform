# Stage 4 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 4`.

Spec-test folders: `tests/acceptance/4/` (88 host checks, 2 image-tier, 2 live-tier) and
`tests/characterization/4/` (42 host checks, green on today's code).

Run them:

```sh
python3 -m pytest tests/acceptance/4 tests/characterization/4 -p no:cacheprovider
```

The seams are the ones the design's test-seam table names: the Moldina binary is a stand-in
for `subprocess.Popen` inside `services.moldina_runner` (a *missing* binary is the real
`Popen` on a path that does not exist, so the `FileNotFoundError` is the operating system's
own); the RCSB file and search APIs are a `requests`-shaped stand-in that the downloader
receives through its own seam, `RCSBDownloader(cache_dir=..., http=<stand-in>)`, whose good
bodies are the real files committed under `tests/golden/`; the shared output volume is
`tmp_path`; the MCP servers are built by the harness and driven through Flask's test client
with the shared secret, so no socket is opened; the orchestrator and the GUI bridge are built
by the harness on a Tool fake (see "Harness needed").

Amended 2026-12-18 (`/amend-acceptance 4`, for Stage 22's `StructureSource` port; construction
only): the RCSB helpers (`fake_rcsb` and the downloader builders in
`tests/acceptance/4/stage4_support.py`, `test_stage4_rcsb_integrity.py` and
`tests/characterization/4/char4_support.py`) no longer patch `services.rcsb_downloader.requests`;
the downloader is built with `http=` a stand-in whose `get`/`post` go to the open `fake_rcsb`
block's `FakeRCSB`. No check was removed or changed, and every assertion is as it was.

Amended 2026-12-24 (`/amend-acceptance 4`, for Stage 24's exit criterion 2, "`run_docking`
refuses a box that contains no receptor atom"): the Docking boxes of the docking rows moved onto
the receptor they dock. These rows dock the real `tests/golden/2/6LU7.receptor.pdbqt`, whose
2918 `ATOM` records span x −51.1..−0.2, y −20.6..46.2, z 28.0..88.0, at a box centred (1, 2, 3),
which holds none of them; once Stage 24 lands, each such call would be refused before reaching
the per-run files, terminal states, stems and timeouts the row is about. The new boxes:

- `tests/acceptance/4/stage4_support.py` and `tests/characterization/4/char4_support.py`:
  `BOX_CENTRE = (-26.0, 13.0, 59.0)`, `BOX_SIZE` unchanged at 20³ — 467 of the receptor's `ATOM`
  records (counted against the file on 2026-12-24). This is the box of every docking row of
  `test_stage4_per_run_files.py`, `test_stage4_stems_and_live_runs.py`,
  `test_stage4_terminal_states.py`, `test_stage4_timeouts.py` (the host-tier rows) and
  `tests/characterization/4/test_moldina_runner_unchanged.py`.
- A19's two boxes, which must differ from each other: `(-26.0, 13.0, 59.0)` at 20³ (467 atoms)
  and `(-40.5, 12.25, 47.0)` at `(30.0, 25.0, 24.0)` (517 atoms). The two assertions on the
  written `center_<run_id>.txt` files read the new `center_x` values (`-26.0` and `-40.5`); what
  they assert — that each run's file holds *its own* centre and size — is unchanged.

Unchanged, and why:

- A38/A39 (`test_stage4_real_dock.py`) already dock at (−10, 12, 68), 20³, over the 6LU7
  binding site: 299 `ATOM` records, so that box is not refused.
- A13's Tool call (`test_stage4_timeouts.py`) names a receptor path inside the call's work
  folder that holds no file, so no receptor coordinates can be read and Stage 24's check does
  not weigh the box (its stated rule: a receptor whose ATOM coordinates cannot be read is not
  refused). Its box stays (1, 2, 3); pointing the call at the golden receptor instead would
  leave the work folder, which path confinement refuses.
- A16/A17's workflow parameters carry `center: [0, 0, 0]`, and their dock step's call reaches
  the Tool fake, never a `MoldinaRunner`, so no box is weighed against a receptor.
- A22/A23's `center*.txt` fixtures are files the GUI and benchmark readers read; no docking call
  is made from them.

No check was removed, loosened or retargeted; every assertion is as it was apart from the two
`center_x` values that follow from the new box. The amended rows pass on today's code too: the
runner does not read the receptor's coordinates at all today, so the box numbers are only
written to `center_<run_id>.txt` and passed to the (stand-in) engine.

Amended 2026-12-27 (`/amend-acceptance 4`, for review finding R13-6): A35 no longer asks for the
words "Stage 14" on the two contract pages. It checks that the `Machine-readable definition` row
names the contract's v1 schema file, that the file exists, and that it defines the page's Tools.
Docstrings, comments and one assertion message that told history were reworded in
`tests/acceptance/4/` and `tests/characterization/4/`; no other check changed.

Amended 2026-12-28 (`/amend-acceptance 4`, for Stage 27's "Conflicts with frozen checks" item 1:
every dock gains a `--seed <n>` flag). The two command-line checks of
`tests/characterization/4/test_moldina_runner_unchanged.py` now state their promise as flags and
their values instead of as one argument sequence:

- `::test_the_pso_command_carries_population_and_the_search_flag` asserted the **whole argv list**
  by equality. It now asserts that `cmd[0]` is the engine's path, that `--population` carries
  `500`, that `--search_alg_PSO` is present as a switch with no value, and that each shared flag
  (`--receptor`, `--ligand`, `--config`, `--out`, `--cpu`, `--exhaustiveness`, `--num_modes`,
  `--energy_range`) carries the value the caller asked for — read through the new
  `char4_support.flag_values(cmd)`, which maps each `--flag` to the values that follow it.
- `::test_the_vina_command_omits_the_pso_flags` kept its `--population`/`--search_alg_PSO`
  absence assertions and replaced the tail assertion `cmd[-2:] == ["--energy_range", "100.0"]`
  with the same flag-and-value reading, `--energy_range: 100.0` among them.

**Dropped, and it is the only thing dropped:** the order the flags are emitted in, and that the
line holds no flag beyond those named. Both are structure, not a promise of this stage (the same
class of finding as R6-9 and R11-23), and the PSO row's equality was the one assertion Stage 27
could not satisfy. Every promise the two names state is still asserted, and each is still red when
broken: checked on 2026-12-28 against synthetic command lines with `--search_alg_PSO` removed,
`--population` removed or revalued, `--num_modes` or `--energy_range` changed or dropped, the PSO
flags added in Vina mode, `--out` dropped, receptor and ligand swapped, and the engine path no
longer first — all nine fail. Nothing was widened, retargeted or given a longer timeout, and no
check was removed; `tests/characterization/4` is 42 checks before and after (A34's expected result
is unchanged).

Both amended checks are **green on today's unseeded code and on a seeded command line**: verified
green against today's `_build_docking_command` (42 passed) and against synthetic argv with
`--seed 4242` inserted before `--energy_range`, as Stage 27's public interface describes, and also
with the flag elsewhere in the line. So this amendment needs no open work item and goes red at no
point between now and Stage 27. (Stage 27's design asks for the flag to be inserted *before*
`--energy_range` to keep positional assertions green. After this amendment no check in
`tests/characterization/4` depends on that position; `tests/test_moldina_runner.py`'s
`test_pso_command_has_population_and_pso_flag` (`cmd[-3:]`) and
`test_shared_flags_identical_in_both_modes` (`pso[:len(vina)] == vina`) still do, and those are
the builder's own tests, outside this folder.)

No other check in `tests/acceptance/4/` or `tests/characterization/4/` needs anything for the
seed, because each reads additively: the batch result's and each ligand entry's key sets are
asserted as subsets (`RESULT_KEYS <= set(result)`), so a top-level `seed` is invisible to them;
`test_the_box_file_and_the_parameter_summary_keep_their_contents` compares `center_<run_id>.txt`
byte-exactly, and Stage 27 leaves that file untouched, while its assertions on
`parameters_<run_id>.txt` are substring checks that a `seed = <n>` line does not disturb (and
`"seed"` contains neither `population` nor `search_alg_PSO`, so
`::test_vina_mode_leaves_the_pso_lines_out_of_the_parameter_summary` stays true);
A24 asserts the progress snapshot's fields with `set(progress) >= {...}`; and no check here pins a
contract version (the `moldina-runner` 1.4.0 → 1.5.0 bump belongs to `/amend-acceptance 24`).

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 "A missing Moldina binary fails every ligand with a named per-ligand error, the call fails listing them all, and the run's progress file ends `failed`" (sequential and parallel) | `tests/acceptance/4/test_stage4_terminal_states.py::test_a_missing_binary_fails_every_ligand_by_name_and_ends_the_progress_file_failed` (2 cases) | `RuntimeError("Moldina execution failed for all ligands: ...")` naming `lig_a` and `lig_b`; `docking_progress_<run_id>.json` ends `status: "failed"`, `in_progress: []` |
| A2 | EC1 "A log-write `PermissionError` on one ligand fails that ligand only: the others are docked, the result is `status: "partial"` with the failure in `failed_ligands`, and the progress file ends `completed` with `failed: 1`" (sequential and parallel) | `…test_stage4_terminal_states.py::test_a_blocked_log_path_fails_that_ligand_only_and_the_run_is_partial` (2 cases) | `status: "partial"`, `successful: 1`, `failed: 1`, one `failed_ligands` entry `{ligand_id, ligand_path, error}` for `lig_b`, one `errors` string starting `lig_b`; progress ends `completed` with `failed: 1`; in the parallel case `workers == 2` |
| A3 | EC1 "any other exception raised inside the batch ends the progress file `failed`" | `…test_stage4_terminal_states.py::test_any_other_exception_inside_the_batch_ends_the_progress_file_failed` (2 cases) | the exception propagates; progress ends `failed` with the exception text in `error`, `in_progress: []` |
| A4 | EC1 "Nothing stays at `running`" for an ordinary run | `…test_stage4_terminal_states.py::test_a_successful_run_ends_completed_with_no_failures` (2 cases) | result `ok`, `failed_ligands: []`, `progress_file` named `docking_progress_<run_id>.json`; progress ends `completed` with `failed: 0` |
| A5 | EC2 "Moldina exiting 0 with no parseable mode, or with no non-empty output PDBQT, is a per-ligand "no poses produced" error, never a success with `best_affinity: None`" | `…test_stage4_terminal_states.py::test_exit_zero_without_poses_is_a_named_per_ligand_failure` (no mode table / no output file / empty output file) | `status: "partial"`; the ligand is in `failed_ligands` with `errors == ["<stem>: no poses produced (<reason>)"]`; every entry in `results` has a non-null `best_affinity` and an `output_path` |
| A6 | EC2 with EC1's "the call fails listing them all" | `…test_stage4_terminal_states.py::test_a_run_where_no_ligand_produced_poses_fails_the_call` | the call raises, naming both ligands' "no poses produced"; progress ends `failed` |
| A7 | EC3 "Two ligand paths with the same stem (from different folders, or the same path twice) make `run_docking` refuse the whole call before any file is written, naming the stem and both paths, in sequential and in parallel mode" | `tests/acceptance/4/test_stage4_stems_and_live_runs.py::test_duplicate_ligand_stems_refuse_the_whole_call_before_anything_is_written` (4 cases) | `DuplicateLigandStemError(ValueError)` naming `'x'` and both paths; the engine was never started; the output folder holds no file |
| A8 | EC3, negative: only a shared stem is refused | `…test_stage4_stems_and_live_runs.py::test_distinct_stems_in_different_folders_still_dock` | `status: "ok"`, `successful: 2` |
| A9 | EC4 "A second `run_docking` into an `output_dir` whose run is still live is refused with a message naming the live run id" | `…test_stage4_stems_and_live_runs.py::test_a_second_run_into_a_live_folder_is_refused_naming_the_live_run` | `DockingRunInProgressError(RuntimeError)` naming `liverun`; no file of the refused run; after the live run ends, a third run into the same folder succeeds |
| A10 | EC4, the registry's key (`os.path.realpath`) and its scope | `…test_stage4_stems_and_live_runs.py::test_the_same_folder_spelled_differently_is_still_one_folder`, `::test_a_live_run_in_another_folder_does_not_block_this_one` | `<dir>/../<dir-name>` is refused; another folder docks side by side |
| A11 | EC4 through `MoldinaRunner.stop_live_run(output_dir)` | `…test_stage4_stems_and_live_runs.py::test_stop_live_run_stops_the_run_registered_for_that_folder` | returns `None` with no live run; with one, returns its id, writes `STOP_REQUESTED_<id>`, the engine process is ended, the run returns `status: "stopped"` and the progress file ends `stopped` |
| A12 | The design's "`ValueError` for … an invalid `run_id`" (`^[A-Za-z0-9_-]{1,64}$`) | `…test_stage4_stems_and_live_runs.py::test_an_invalid_run_id_is_refused_before_anything_is_written` (5 cases) | `ValueError`; the engine was never started; no file written |
| A13 | EC4 "A `run_docking` call that hits the server's tool timeout writes the stop flag of the run it started, and that run then stops" | `tests/acceptance/4/test_stage4_timeouts.py::test_a_run_docking_call_that_hits_the_tool_timeout_stops_its_own_run` | JSON-RPC error `-32003` whose message ends `"; stop requested"`; `STOP_REQUESTED_timedout` exists; the run's progress file reaches `stopped` and its engine process was ended |
| A14 | EC4 at `common/mcp_base`: the `on_timeout` hook | `…test_stage4_timeouts.py::test_the_on_timeout_hook_gets_the_call_arguments_and_cannot_break_the_timeout_reply` | the hook is called once with the call's arguments; a hook that raises still leaves a `-32003` timeout response |
| A15 | The design's public interface: `run_docking`'s optional `run_id` parameter | `…test_stage4_timeouts.py::test_run_docking_declares_the_optional_run_id_parameter` | `tools/list` shows `run_id`, type `string`, `required: false` |
| A16 | EC4 "When the orchestrator's own `run_docking` call raises (HTTP timeout or any other failure), it writes the stop flag of the run id it passed" | `…test_stage4_timeouts.py::test_the_orchestrator_stops_its_run_when_its_run_docking_call_raises` (read timeout: `ToolUnreachableError` caused by `requests.Timeout` / tool failure: `ToolRefusedError` -32000) | `STOP_REQUESTED_<the run id in the call's arguments>` exists; the workflow is `failed` and `dock` is not in `services_executed` |
| A17 | EC5 "The orchestrator mints the run id, writes `current_docking_run.json` … **before** the call … and passes `run_id`" | `…test_stage4_timeouts.py::test_the_orchestrator_mints_a_run_id_and_writes_the_pointer_before_the_call` | the pointer is on disk when the call is made, holds that `run_id` and an ISO-8601 `started_at`; the id matches `^[A-Za-z0-9_-]{1,64}$`; a successful run leaves no stop flag |
| A18 | EC5 "Every per-run file carries the run id in its name (`center_<run_id>.txt`, `parameters_<run_id>.txt`, `docking_progress_<run_id>.json`, `STOP_REQUESTED_<run_id>`)" | `tests/acceptance/4/test_stage4_per_run_files.py::test_every_per_run_file_carries_the_run_id_in_its_name`, `::test_a_run_without_a_run_id_mints_one` | the three written files carry the id and the fixed names are absent; `config_file`, `parameters_file`, `progress_file` and `run_id` in the result agree; an absent `run_id` is minted and used |
| A19 | EC5 "two runs into one folder, one after the other, leave both runs' Docking boxes intact" | `…test_stage4_per_run_files.py::test_two_runs_into_one_folder_leave_both_docking_boxes_intact` | both `center_<run_id>.txt` files exist, each holding its own centre and size; both progress files end `completed` |
| A20 | EC5 "a stop flag written for one run never stops another" | `…test_stage4_per_run_files.py::test_a_stop_flag_written_for_one_run_never_stops_another`, `::test_this_runs_own_stop_flag_still_stops_it` | a flag for `earlierrun` leaves the later run `ok` with both ligands docked and the other flag untouched; a flag for the run's own id gives `status: "stopped"`, `skipped: 2`, no engine start |
| A21 | EC5 at `common/docking_stop` (the design's signatures) | `…test_stage4_per_run_files.py::test_docking_stop_names_every_per_run_file_and_validates_the_run_id`, `::test_the_pointer_round_trips_and_a_stop_without_a_run_id_uses_it` | `run_file_path` names all four kinds; `validate_run_id` refuses `../escape`; the pointer round-trips and an unreadable pointer reads as `None`; a stop with no run id writes the pointed run's flag; `docking_stop_requested` is run-id specific |
| A22 | EC5 "and still read a job folder written before this stage (fixed names, no pointer)" | `…test_stage4_per_run_files.py::test_a_stop_with_neither_a_run_id_nor_a_pointer_writes_the_legacy_flag`, `::test_the_gui_progress_view_still_reads_a_job_folder_from_before_this_stage`, `::test_the_gui_stop_button_falls_back_to_the_legacy_flag_for_an_old_job`, `::test_benchmark_job_still_reads_a_job_folder_from_before_this_stage` | with no pointer: the legacy `STOP_REQUESTED` is written, `read_docking_progress` returns the fixed-name snapshot (`status: "done"` tolerated), `load_center_box` reads `center.txt`; an empty folder is still `None` |
| A23 | EC5 "The GUI progress view, the GUI stop button and `benchmark_docking.py --job` find the current run through `current_docking_run.json`" | `…test_stage4_per_run_files.py::test_the_gui_progress_view_reads_the_pointers_progress_file`, `::test_the_gui_stop_button_writes_the_pointed_runs_flag`, `::test_benchmark_job_reads_the_box_of_the_pointed_run`, `::test_a_mixed_folder_prefers_the_pointer` | each reader uses the pointed run and not another run's file; a folder holding both old and new files reads the pointer's |
| A24 | The design's progress-file shape (job-folder contract, Stage 14's v1) | `…test_stage4_per_run_files.py::test_the_progress_snapshot_has_the_fields_the_contract_promises` | the snapshot has `run_id`, `total`, `completed`, `failed`, `status`, `in_progress`, with `status` in `running / completed / failed / stopped` |
| A25 | EC6 "An empty, HTML, or truncated body (an SDF without `M  END`, a PDB without its final `END` record, an mmCIF that does not start with `data_` or end with `#`) is a download failure" | `tests/acceptance/4/test_stage4_rcsb_integrity.py::test_validate_structure_body_names_the_reason_a_body_is_not_a_structure` (7 cases), `::test_an_mmcif_without_its_data_header_is_also_refused`, `::test_validate_structure_body_accepts_todays_real_rcsb_bodies` (3 formats) | `InvalidStructureBody(RuntimeError)` whose message carries the reason (`empty`, `html`, `truncated`); the committed real `HEM_ideal.sdf`, `6LU7.cif` and a complete PDB all pass |
| A26 | EC6 "is never written to `save_dir` or the cache; after a simulated truncation the next call downloads again" | `…test_stage4_rcsb_integrity.py::test_a_bad_ligand_body_is_never_written_to_save_dir_or_the_cache` (3 cases), `::test_a_bad_protein_body_is_never_written_to_save_dir_or_the_cache` | the call raises, `save_dir` and the cache hold nothing, and the next call makes a second request and returns the good bytes |
| A27 | EC6 "A file already in the cache that fails the same check is not served and is replaced by a fresh download" | `…test_stage4_rcsb_integrity.py::test_a_cached_file_that_fails_the_check_is_not_served_and_is_replaced`, `::test_a_good_cached_file_is_still_served_without_a_download` | a truncated cache entry gives `cached: false`, the good body on disk and the cache entry replaced; a sound entry is still a hit with no request |
| A28 | EC6 "A write interrupted mid-file leaves neither a partial file at the final path nor a temporary file behind" | `…test_stage4_rcsb_integrity.py::test_a_save_dir_write_interrupted_mid_file_leaves_nothing_and_fails_the_call`, `::test_a_cache_write_interrupted_mid_file_leaves_nothing_in_the_cache` | with `os.replace` failing for that folder: the save-dir case raises and leaves nothing; the cache case leaves nothing in the cache |
| A29 | EC7 "`search_ligands(name, max_results=5.0)` returns the same five candidates on the first call and on the identical cached call; a non-numeric `max_results` is a `ValueError` on both" | `…test_stage4_rcsb_integrity.py::test_a_float_max_results_returns_the_same_five_candidates_fresh_and_cached`, `::test_other_numeric_max_results_values_are_coerced_the_same_way` (3 cases), `::test_a_non_numeric_max_results_is_a_value_error_fresh_and_cached` (3 cases), `::test_max_results_none_means_ten` | five identical candidates fresh and cached; `"5"`, `5` and `5.9` all mean five; a non-numeric value raises on the fresh and on the cached path; `None` means ten on both |
| A30 | EC8 "With `enable_name_resolution: true`, `"urea"` downloads `URE` … and the result's `name_resolutions` lists `{"query": "urea", "component_id": "URE", "via": "search_after_not_found"}`" | `…test_stage4_rcsb_integrity.py::test_urea_resolves_to_ure_through_the_search_after_a_not_found` | `ligand_paths` holds `URE.sdf`, `failed_ligands` is empty, `name_resolutions` is exactly that one entry |
| A31 | EC8 "With name resolution off, `"urea"` still fails as not found, and the error says that name resolution is off" | `…test_stage4_rcsb_integrity.py::test_with_name_resolution_off_urea_fails_and_the_error_says_so` | no ligand path; one `failed_ligands` entry for `UREA` whose error names `enable_name_resolution` and says name resolution is off; no search call made; `name_resolutions: []` |
| A32 | EC8's two routes and the field's default | `…test_stage4_rcsb_integrity.py::test_a_name_resolved_up_front_is_recorded_as_via_search`, `::test_a_plain_component_id_download_records_no_resolution`, `::test_an_unresolvable_name_still_fails_as_not_found`, `::test_a_404_on_a_plain_component_id_raises_ligand_not_found` | `via: "search"` for a name resolved up front; `[]` for a plain id; an unresolvable name still fails as not found; `LigandNotFound(RuntimeError)` on a 404 with nothing written |
| A33 | The design's Files table: `download_structures`' declared result fields | `…test_stage4_rcsb_integrity.py::test_download_structures_declares_its_new_result_field` | `tools/list` shows `name_resolutions` and `failed_ligands` in `returns` |
| A34 | EC9 "Characterisation tests over the rest of both services stay green" | `python3 -m pytest tests/characterization/4 -p no:cacheprovider` | 42 passed (green on today's code, so any red is a behaviour change this stage did not promise) |
| A35 | EC10 the two contract pages | `tests/acceptance/4/test_stage4_docs_and_contracts.py::test_the_moldina_runner_contract_documents_the_new_result_fields_and_states`, `::test_the_moldina_runner_contract_names_every_terminal_progress_state`, `::test_the_rcsb_downloader_contract_documents_the_body_rule_and_resolutions` | both pages exist, hold no `_template.md` placeholder, name the new fields, the per-run file names and the pointer, the four progress states (and the tolerated `done`), the body-validation rules, and carry a JSON example with `run_id`/`failed_ligands` and one with `name_resolutions`; each page's `Machine-readable definition` row names `contracts/<name>/<name>.v1.schema.json`, that file exists, and its `$defs` hold the result and `_request` definitions of the page's Tools |
| A36 | EC10 "and `docs/API.md` matches them"; the design's GLOSSARY entry | `…test_stage4_docs_and_contracts.py::test_the_api_doc_matches_the_contracts`, `::test_the_glossary_defines_the_docking_run_id` | `docs/API.md` documents `run_id`, `failed_ligands`, `name_resolutions`, the three `*_<run_id>` file names and the pointer, and no longer tells callers to create a fixed `STOP_REQUESTED`; `GLOSSARY.md` defines **Docking run id** |
| A37 | Q6 suite trustworthiness: contract tooling stays green | `…test_stage4_docs_and_contracts.py::test_the_contract_checker_passes_on_this_repository` | `python3 tools/check_contracts.py` exits 0 |
| A38 | Q1 scientific integrity, on the real engine (the stage's real-data example, first half) | `tests/acceptance/4/test_stage4_real_dock.py::test_the_real_binary_run_with_one_blocked_log_is_partial_and_ends_completed` (`-m image`, `mcp-moldina-runner`) | one ligand really docks (at least one pose, a finite negative affinity, a `MODEL` in its output PDBQT), the blocked one is named in `failed_ligands`, result `partial`, progress `completed` with `failed: 1`, `center_<run_id>.txt` present |
| A39 | EC1 on the real engine (the real-data example, second half) | `…test_stage4_real_dock.py::test_a_missing_real_binary_fails_both_ligands_and_ends_failed` (`-m image`) | the call raises naming both ligands; the progress file ends `failed`, never `running` |
| A40 | EC8 and EC6 against the real RCSB (the real-data example) | `tests/acceptance/4/test_stage4_rcsb_live.py` (`-m integration`, two tests) | `download_structures(ligand_ids=["urea"], enable_name_resolution=true)` returns `URE.sdf` with the `search_after_not_found` resolution; today's real `HEM_ideal.sdf` validates, caches, and is served from the cache on the second call |
| A41 | Q2 state integrity across containers: stop by run id through the real stack | Manual, at close: `python3 tools/stack_harness.py` tier — `DOCKING_IMAGE_TAG=stage4 python3 -m pytest tests/test_docking_stop_integration.py -m docker -p no:cacheprovider` | the GUI's Stop still halts a live multi-container dock within `MAX_STOP_LATENCY_S` (20 s), with the run-id-suffixed flag and progress file; this is the builder's own test, updated for the new names (design, Files) |

## Harness needed

Added by `/amend-acceptance 4` (2026-12-11): construction moved into `tests/harness/` so these
checks survive Stage 13 with only the harness changed. They use the functions of
`docs/stages/13/stage.md` ("Harness functions" and "Harness for the migration") as written, and
import nothing Stage 13 adds or removes. Used, and the behaviour the checks rely on:

- `harness.TEST_SECRET: str` and `harness.auth_headers(secret: str = TEST_SECRET) -> dict[str, str]`:
  every `/mcp` request (A13, A14, A15, A33) carries `auth_headers()`; before Stage 13 the servers
  ignore the header.
- `harness.tool_server(service: str, root: Path, **settings) -> MCPServer`: for
  `"moldina_runner"` (A13, A15) and `"rcsb_downloader"` (A33). The checks rely on: the Tools are
  not yet registered (the check calls `setup_tools()` itself, as the Stage 13 checks do);
  `root` is an existing directory (`tmp_path`) the server may use for its cache; the returned
  object is the real `MoldinaRunnerServer`, whose `runner` attribute the check sets to a
  `MoldinaRunner` built by `stage4_support.make_runner` before the call (A13; the handler and
  its `on_timeout` hook read `self.runner` at call time); `tool_runtime_seconds=1` takes effect
  as the server's tool timeout (A13).
- `harness.probe_server(tools: Sequence[MCPTool], **settings) -> MCPServer`: called with `[]`
  and `tool_runtime_seconds=1` (A14); the check then registers its two Tools on the returned
  server with `common.mcp_tooling.register_mcp_tool(server, ..., on_timeout=...)`, so the probe
  server must accept `register_tool` after construction and the one-second tool timeout must
  take effect. (Today's check used 0.5 s; the setting is an integer, so it is 1 s now; the
  handler still blocks for up to 10 s, so the timeout path is still the one exercised.)
- `harness.fake_tools(handlers: Mapping[str, Callable[[dict], dict]] | None = None, *,
  healthy: bool = True)`: with `{"run_docking": handler}` (A16, A17) and with no handlers (A23's
  bridge, never called). The checks rely on: the handler receives the call's arguments (the
  dict the orchestrator passed, `run_id` included) and its return value is the Tool's result;
  an exception the handler raises (`harness.ToolUnreachableError`,
  `harness.ToolRefusedError`) reaches the orchestrator's dock step unchanged; `healthy()`
  reports every service healthy.
- `harness.ToolUnreachableError(*, service, tool, message)` and
  `harness.ToolRefusedError(*, service, tool, code, message, http_status)`: both
  `RuntimeError` subclasses (through `ToolCallError`); A16 sets `__cause__` on the first.
- `harness.orchestrator(root: Path, tools: ToolServices, **kwargs) -> WorkflowOrchestrator`:
  `root` (`tmp_path`) is the orchestrator's `output_base`, so the dock step writes under
  `<root>/<job_id>/docking_results` (A16, A17); its `run_docking` call reaches `tools.call(
  "moldina_runner", "run_docking", arguments, timeout=...)`, which for `fake_tools` calls the
  `run_docking` handler.
- `harness.bridge(tools: ToolServices) -> OrchestratorBridge`: A23 and A22's GUI stop checks
  keep patching `services.llm_orchestrator.orchestrator.WorkflowOrchestrator` themselves
  (as the design says), so the bridge must still build its orchestrator through that module
  attribute when `start_workflow` runs, and still expose `start_workflow`, `_thread`,
  `request_stop()` and `stop_requested()`.

No function beyond the design's list is needed.

## Real-data run (performed by the owner)

Build the images for this stage, then run the two real-data tiers.

```sh
./docker_build.sh --tag stage4

# 1) The real Moldina binary, in its own image (EC1, EC2, EC5; A38, A39)
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-moldina-runner:stage4 \
  python -m pytest tests/acceptance/4/test_stage4_real_dock.py -m image -p no:cacheprovider

# 2) The real RCSB (EC6, EC8; A40) — two calls' worth of traffic, no LLM
python3 -m pytest tests/acceptance/4/test_stage4_rcsb_live.py -m integration -p no:cacheprovider

# 3) Stop across containers, in a throwaway stack (A41)
DOCKING_IMAGE_TAG=stage4 python3 -m pytest tests/test_docking_stop_integration.py -m docker -p no:cacheprovider
```

Expected: (1) two passed — a two-ligand run against `tests/golden/2/6LU7.receptor.pdbqt` where
one ligand's log path is blocked finishes with one docked pose and one named per-ligand
failure, `status: "partial"`, `docking_progress_<run_id>.json` ending `completed` with
`failed: 1`; the same run with a non-existent binary raises with both ligands named and the
progress file ends `failed`. (2) two passed — `"urea"` comes back as `URE`. (3) one passed —
Stop halts the live dock within 20 seconds.

The acceptance author measured the first run's shape on 2026-12-03 in
`mcp-moldina-runner:r1close`: the benzene ligand this test writes docks against that receptor
at box centre (−10, 12, 68), size 20³, exhaustiveness 1, in about a second, two modes, best
−3.324 kcal/mol. The checks assert at least one pose and a finite negative affinity, not that
number: it depends on the box and the random seed.

## Negative and edge cases

- An ordinary, fully successful run → `status: "ok"`, `failed_ligands: []`, progress
  `completed` with `failed: 0` (A4): the terminal-state fix must not turn clean runs into
  `partial`.
- Two ligands with *different* stems in two folders → still docked (A8): only a shared stem is
  refused.
- A live run in another `output_dir` → no refusal (A10): the one-live-run rule is per folder.
- `run_id` given as `../escape`, `has space`, `""`, 65 characters, `a/b` → `ValueError` before
  any write (A12): the id becomes a file name.
- The same folder spelled `<dir>/../<dir-name>` → still one folder (A10).
- A stop flag of *another* run id → ignored; of the run's own id → honoured (A20).
- A job folder with no pointer (written before this stage) → every reader falls back to the
  fixed names, and an empty folder still reads as "no progress" (A22).
- A job folder with both a fixed-name file and a pointer → the pointer wins (A23).
- A sound cache entry → still a cache hit with no request (A27): the integrity fix must not
  disable the cache.
- `max_results` as `"5"`, `5`, `5.9`, `None` → 5, 5, 5, 10, fresh and cached (A29).
- A plain component id with name resolution on → no resolution recorded (A32).
- An unresolvable name with resolution on → still fails as not found; no invented component id
  (A32).
- A hook that raises inside `on_timeout` → the timeout response is unchanged (A14).

## Not covered

- **A killed container.** A progress file left at `running` by SIGKILL is out of reach of
  `finally`; the design records it in Risks and the plan's Known issues. No check here can
  fail for it.
- **Cross-process live runs.** The one-live-run registry is per process (design, slice 5), so
  two `moldina-runner` processes sharing one volume are not covered. The checks run in one
  process, like the deployment.
- **A real read timeout over HTTP.** A16's Tool fake raises the tool call's no-reply error
  (`harness.ToolUnreachableError`, a `RuntimeError` whose cause is `requests.Timeout`); no
  check drives a real 300-second HTTP timeout. A13 covers the server-side timeout path end to
  end instead.
- **A real process kill.** A11 and A13 assert the stand-in process was terminated; that a real
  Moldina process dies on SIGTERM/SIGKILL is covered only by the docker-tier stop test (A41).
- **The pose-table parser and the `<stem>_out.log` fallback** (Stage 21) and the
  `StructureSource` port (Stage 22): out of scope here. The characterisation tests pin today's
  parser so this stage does not change it.
- **The two RCSB defects found while designing** (`formats.ligand = "mol"` can never work;
  five-character component ids are rejected) are filed under
  `.scratch/stage4-findings/issues/` and out of scope, so nothing here checks them. The
  characterisation tests deliberately do not pin the 1–4 character id rule, so fixing it later
  needs no amendment.
- **The content of the two contracts' schemas.** A35 checks the written pages and their
  examples, that each page names its v1 schema file, and that the file defines the page's Tools;
  it does not validate a result against the schema.
- **A consumer's pinned copy** of these two contracts: none exists under
  `tests/fixtures/contracts/`, so A35 does not ask for one. `tools/check_contracts.py` (run by
  `::test_the_contract_checker_passes_on_this_repository`) validates a copy once one is added.
- **The box against the receptor.** Nothing here checks that a box holding no receptor atom is
  refused; that promise, and the refusal's shape, belong to Stage 24's exit criterion 2. These
  rows only keep their boxes over the receptor so that they reach what they do check.
- **Mutation testing** of the new code is the close checklist's, not an acceptance check.
