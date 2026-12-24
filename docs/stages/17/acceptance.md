# Stage 17 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 17`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 17`).

Amended 2026-12-22 (`/amend-acceptance 13 17`, owner, R9-1): A27's ligand-folder Workflow check
copies its receptor under the output base first, since local input files must sit under the
allowed roots.

Amended 2026-12-24 (`/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`, owner decision of
2026-12-24 for Stage 23's R9-14): a box number in an LLM reply is kept only when the user's text
holds it, sign included, and that rule covers every reader, the initial workflow parse included.
A18's three CLI rows gave their fake reply the box `center [1, 2, 3]` / `box_size [20, 20, 20]`
with Stage 12's `REQUEST` ("Download 6lu7 and ATP, prepare and dock"), which names no number, so
both boxes would be dropped and the CLI would ask for the box instead of docking the folder. The
fixture's request text now holds those numbers (`tests/acceptance/17/test_stage17_ligand_folder.py`
defines its own `REQUEST`); no check is removed, retargeted or loosened, and the rows still pass
on today's code. Nothing else in Stage 17 feeds an LLM reader a box: EC6's orchestrator rows and
the docker Workflow pass Parameters directly, the GUI replies (A19) carry no box, and the Stage 9
`CliDriver` of A12 parses its Parameters without an LLM. Stage 23's second rule, component ids of
1-5 characters in the CLI (R10-17), needs no amendment here: EC5 and A15 are already written as
1-5, and no Stage 17 check pins a four-character cap or uses a five-character id as an invalid
one (the defect `.scratch/stage17-findings/issues/01` is in the CLI's chooser, which Stages 8, 22
and 23 check).

Spec-test folders: `tests/characterization/17/` (60 checks, host tier, green on today's code),
`tests/contract/17/` (64: 62 host tier, 2 `docker`) and `tests/acceptance/17/` (343: 322 host
tier, 10 GUI tier, 11 `docker`). The spec gate skips them until `stage-17-start` exists; before
that, `PLAYBOOK_RUN_ALL_SPECS=1` runs them. On 2026-12-16, before the build (and before Stages
15 and 16 are built), the host tier collected and failed for the stage's reasons: no
`common.path_confinement`; `MCPTool` without `path_arguments`; `ServerSettings` without
`path_roots` or `max_request_body_bytes`; escapes answered by the handlers (or by -32000) instead
of -32602; `from_container_path` passing `..` and outside paths through; the viewer reading other
Jobs' files; the lossy `sanitize_filename`; non-ASCII PDB ids; `A1I98` and `taxol` refused; the
unbounded `ligand_folder`; the scripts' relative and `_benchmark_` paths; the docs. Guards that
pass today: the same calls inside one work folder run (5), `from_container_path` maps under its
root and keeps a path already under the local root, the Job's own receptor is read (and its
files named by local paths), a folder under the output base or the CLI's working directory runs, the GUI's exception text is
already escaped, NiceGUI's `sanitize=True`, Stage 13's unreachable checks and the fake's health
checks. The contract suite's `http-wire` implementation raises Stage 16's `MCPToolError` for a
scripted failure (under Stage 16 a plain `RuntimeError` loses its reason), so it also fails until
Stage 16 is built.
Symbolic-link cases skip on the Windows host (no privilege) and run on CI's Linux runners.

Host tier (no socket, no Docker; about 30 s, most of it `test_the_default_cap_is_1000`):

```
python3 -m pytest tests/characterization/17 tests/contract/17 tests/acceptance/17 -p no:cacheprovider
```

GUI tier, in the UI image (`test_stage17_gui.py` must be added to the CI `gui-tier` job's file
list and to CLAUDE.md's GUI-tier command; the stage adds it there). Before the build: 8 fail for
the stage's reasons, 2 pass (the exception text, the sanitising pin):

```
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest -c ui_nice/pytest.ini tests/acceptance/17/test_stage17_gui.py -p no:cacheprovider --fail-on-skip
```

Docker tier (a throwaway stack of the four tool services and `script-runner`; images built from
the stage's code):

```
DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/17/test_stage17_docker.py tests/contract/17 -m docker -p no:cacheprovider
```

File names below are in `tests/acceptance/17/` unless they say otherwise; `C/` is
`tests/characterization/17/`, `K/` is `tests/contract/17/`. Counts in brackets are parametrised
cases. The shared world (`stage17_support.py`): a path root `roots/`, the call's work folder
`roots/job_s17_a/` (the folder handed to the harness, so its `path_roots` is `(roots/,)`), a second
work folder `roots/job_s17_b/` and a folder `outside/`, each holding the same inputs, so a refusal
is never a missing file.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 — the rule, as a function | `test_stage17_confinement.py::test_path_refused_is_a_value_error_naming_its_argument`, `::test_paths_inside_one_work_folder_pass` (2), `::test_the_work_folder_itself_passes`, `::test_a_missing_path_inside_the_work_folder_passes`, `::test_an_argument_the_call_does_not_give_is_not_refused`, `::test_each_escape_is_refused_naming_the_argument` (15), `::test_a_path_root_itself_is_not_inside_a_work_folder`, `::test_a_sibling_folder_sharing_the_roots_name_prefix_is_outside`, `::test_a_link_inside_the_work_folder_to_inside_it_is_allowed`, `::test_two_roots_each_hold_work_folders_but_one_call_stays_in_one`, `::test_a_path_argument_that_is_not_a_string_is_refused` (3) | `PathRefused` subclasses `ValueError` and carries `.argument`; `confine(arguments, ("output_dir", "inputs", "items[].path"), roots)` returns for paths in one work folder (roots as `str` or `Path`), for the work folder itself, for paths that do not exist yet inside it, and for an omitted argument or empty list (whether an omitted one is allowed is the Tool's `required`, A5); raises `PathRefused` naming the argument for a path outside every root, a `..` escape, a symlink escape, a relative path and a path in a second work folder, for each of the three argument forms; the root itself, `roots_evil/…`, a call spanning work folders of two roots and a number, an object or a list holding a number are refused; a link that stays inside passes |
| A2 | EC1 — the rule in the envelope | `test_stage17_confinement.py::test_a_call_inside_one_work_folder_runs`, `::test_an_escape_is_answered_32602_naming_the_argument_before_the_handler_runs` (15), `::test_a_missing_input_inside_the_work_folder_reaches_the_handler`, `::test_the_argument_name_check_comes_first`, `::test_without_the_secret_the_call_is_401_and_runs_nothing`, `::test_a_tool_without_path_arguments_is_not_confined`, `::test_an_mcp_tool_declares_no_path_arguments_by_default` | a probe Tool (`harness.probe_server`, `MCPTool(..., path_arguments=…)`, `path_roots=(roots,)`): inside one work folder it runs; each escape → HTTP 200, `error.code` -32602, the message names the argument, the handler did not run, the whole temp tree is unchanged; a missing input file inside the work folder (with the work folder itself as `output_dir`) reaches the handler; an unknown argument name is reported (`bogus`) before any path; no secret → 401/-32004 and nothing runs; a Tool with no path arguments is not confined; `MCPTool.path_arguments` defaults to `()` |
| A3 | EC1 — the setting | `test_stage17_confinement.py::test_the_default_path_roots`, `::test_a_service_reads_its_path_roots_from_mcp_path_roots`, `::test_without_mcp_path_roots_a_service_uses_the_defaults` | `ServerSettings().path_roots == ("/app/orchestrator_output", "/app/demo_output", "/app/cache/validation")`; `MCP_PATH_ROOTS="<a><os.pathsep><b>"` → `load_server_config()`'s settings carry `(a, b)`; unset → the defaults |
| A4 | EC2 — every Tool, every path argument | `test_stage17_confinement.py::test_every_path_argument_of_every_tool_is_confined` (49), `::test_the_same_call_inside_one_work_folder_runs` (5), `::test_a_tools_path_arguments_are_visible_on_it` (5), `::test_search_ligands_has_no_path_arguments` | through each real service (`harness.stubbed_tool_server`), with the shared secret: each of the eleven path arguments of the five Tools × the five escapes (the symlink one skipped on Windows) → -32602 naming the argument, and nothing under the temp folder changed; the same call with every path inside the work folder is not refused; each Tool's `MCPTool.path_arguments` is exactly its set (`pose_results[].output_path` for the poses), `search_ligands`' is empty |
| A5 | EC1 / EC8 — the formerly defaulted paths are required | `test_stage17_confinement.py::test_an_omitted_formerly_defaulted_path_is_refused_and_nothing_is_written` (2), `::test_a_formerly_defaulted_path_is_declared_required` (2) | through the stubbed services, `download_structures` without `save_dir` and `prepare_ligands` without `output_dir` (the service's working directory an empty temp folder) → -32602 naming the argument, the working directory still empty, the temp tree unchanged; `tools/list` declares both `required: true` |
| A6 | EC1/EC2 through the port | `K/test_17_confinement_contract.py::test_an_escaping_path_is_refused_with_32602_naming_the_argument` (30), `::test_a_path_that_is_not_a_string_is_refused_with_32602` (2), `::test_a_call_inside_one_work_folder_is_answered_as_it_was` (2) | for `FakeToolServices` behind `confine` and for `HttpToolServices` over the scripted wire to confined `MCPServer` envelopes: `ToolRefusedError`, code -32602, `service`/`tool` set, the message naming the argument, not a `ToolAuthError`, the Tool not run; a call inside one work folder answers unchanged |
| A7 | Stage 13's port contract still holds with confinement on | `K/test_17_confinement_contract.py::test_stage_13s_contract_holds_on_confined_tools` (18), `::test_a_service_outside_the_four_is_still_a_value_error` (6), `::test_a_reply_that_is_not_an_object_is_still_a_reply_error` (4) | Stage 13's frozen checks (reply, arguments as given, any mapping, the four services, -32601, -32000 with its reason, unreachable, healthy, unhealthy, `ValueError`, `ToolReplyError`) pass on both confined implementations; implementations listed in `tests/contract/implementations.py` as `CONFINED_TOOL_SERVICES_IMPLEMENTATIONS` join |
| A8 | EC3 — the body limit, host side | `test_stage17_body_limit.py::test_the_default_limit_is_8_mib`, `::test_run_passes_the_limit_to_waitress`, `::test_run_passes_the_default_limit_too`, `::test_a_service_reads_the_limit_from_the_environment`, `::test_without_the_variable_a_service_uses_the_default`, `::test_a_value_that_is_not_a_number_stops_the_service_naming_the_variable` | `ServerSettings().max_request_body_bytes == 8388608`; `probe_server([], max_request_body_bytes=4096).run()` calls `waitress.serve(..., max_request_body_size=4096)` (8388608 by default); `MCP_MAX_REQUEST_BODY_BYTES` is read by `load_server_config()`; `"lots"` → `ConfigError` with `variable == "MCP_MAX_REQUEST_BODY_BYTES"` |
| A9 | EC3 — over the wire | docker: `test_stage17_docker.py::test_a_9_mib_post_without_the_secret_is_answered_413_unread` (4), `::test_a_body_under_the_limit_still_reaches_the_auth_check` (4) | per service, a POST to `/mcp` declaring `Content-Length: 9437184`, no secret, no body sent → 413; a 1 MiB JSON body without the secret → 401 with -32004 |
| A10 | EC4 — `from_container_path` | `test_stage17_path_mapping.py::test_a_path_under_the_container_root_maps_onto_the_local_root` (3), `::test_a_path_that_climbs_out_of_the_root_is_none` (4), `::test_a_path_outside_the_root_altogether_is_none` (4), `::test_a_climb_that_stays_inside_the_root_still_maps`, `::test_a_path_already_under_the_local_root_is_returned_as_it_is`, `::test_a_local_path_that_climbs_out_of_the_local_root_is_none` (3), `::test_another_container_root_is_honoured` | under the root → `local_root/<rest>`; a path already under `local_root` → that path; `..` climbing out of the container root or of the local root → `None`; `/etc/passwd`, `/app/demo_output/…`, `/app/orchestrator_output_evil/…`, `/app` → `None`; `job/../job2/x` → the mapped path; a custom `container_root` is used |
| A11 | EC4 — the results viewer | `test_stage17_path_mapping.py::test_pose_records_read_only_the_jobs_own_files` (4), `::test_pose_downloads_offer_only_the_jobs_own_files` (16), `::test_read_results_data_keeps_to_the_jobs_own_folder` (4), `::test_read_results_data_still_reads_the_jobs_own_receptor`, `::test_the_jobs_own_files_named_by_local_paths_are_still_offered`, `::test_a_result_without_job_id_offers_no_file` (2) | a result of Job `J` (`job_id`, Job folder `<output base>/J`) naming an existing ligand file in another Job, through `J/../other`, climbing out of the root, or at a local path outside the base: `pose_records` and `pose_download_paths` (each format) give only the Job's own ligand, inside `J`; `read_results_data` reads no receptor or pose outside `J`; `J`'s own receptor is still read, and so are its files named by local paths; without `job_id` nothing is offered |
| A12 | EC4 — every caller handles `None` | `test_stage17_path_mapping.py::test_the_gui_finds_no_receptor_outside_the_output_base` (3), `::test_the_cli_geometry_command_ignores_a_receptor_outside_the_output_base` | `ui.core.box_picker.find_receptor_pdb` → `None` for a receptor outside the base (no exception); the CLI's `set_protein_geometry` with `pdb_path` `/app/orchestrator_output/../secret.pdb` leaves the center unchanged |
| A13 | EC5 — `sanitize_filename` | `test_stage17_names.py::test_a_name_of_allowed_characters_is_unchanged` (7), `::test_every_other_character_is_percent_encoded_as_utf8_bytes` (12), `::test_the_mapping_is_injective`, `::test_a_result_decodes_back_to_its_name` (~30), `::test_no_result_contains_a_separator_a_colon_or_nul` (~30), `::test_nul_empty_dot_and_dotdot_raise_value_error` (4) | `[A-Za-z0-9._-]` names unchanged; `a/b` → `a%2Fb`, `%` → `%25`, `é` → `%C3%A9`, `ATP$1` → `ATP%241` (hex case free); distinct names give distinct results and `unquote` gives the name back; no `/`, `\`, `:` or NUL; `""`, `.`, `..` and a NUL raise `ValueError` |
| A14 | EC5 — `validate_pdb_id` | `test_stage17_names.py::test_four_ascii_alphanumerics_are_a_pdb_id`, `::test_anything_else_is_not` | `1HSG`, `1hsg`, `6LU7`, `0000` → True; Arabic-Indic and full-width digits, `ÄTP1`, `1HSG\n`, 3 or 5 characters, `-`, `_` → False |
| A15 | EC5 — five-character component ids | `test_stage17_names.py::test_a_five_character_component_id_is_downloaded`, `::test_anything_else_is_still_refused_before_rcsb_is_asked` (5), `::test_a_five_letter_word_that_is_no_component_reaches_name_search_after_its_404` | through the stubbed `rcsb-downloader`: `A1I98` downloads as `A1I98.sdf`; `A1I98X`, `ÄTP`, `A1/98`, `AT P`, `ATP?x` → a failed ligand with `Invalid ligand ID`; `taxol` with name resolution → MK1 with `via: search_after_not_found` |
| A16 | EC6 — the Workflow's ligand folder | `test_stage17_ligand_folder.py::test_a_folder_under_the_output_base_still_runs`, `::test_a_folder_outside_the_roots_fails_the_step_naming_it_before_anything_is_copied` (4), `::test_a_folder_under_a_named_root_runs`, `::test_named_roots_replace_the_output_base`, `::test_more_files_than_the_cap_fails_naming_the_count_and_the_cap`, `::test_the_cap_counts_ligand_files_only_and_is_inclusive`, `::test_the_default_cap_is_1000` | the real orchestrator on fake Tools: 8 files under the output base dock; a folder outside, a `..` climb out, a symlink out and `orchestrator_output_evil/` → status `failed`, an error naming the folder, no `prepare_ligands` call, nothing copied; `ligand_folder_roots=[r]` admits `r` and no longer the base; 7 files with `max_ligand_files=5` → failed naming `7` and `5`, nothing copied; 5 ligands plus 3 other files with cap 5 run; 1001 files with the default cap → failed naming `1001` and `1000`, 1000 run |
| A17 | EC6 — the scanner and the roots setting | `test_stage17_ligand_folder.py::test_scan_finds_the_ligand_files_inside_its_roots`, `::test_scan_refuses_a_folder_outside_its_roots_with_a_ligand_folder_error`, `::test_scan_refuses_a_folder_over_the_cap_naming_both_numbers`, `::test_the_roots_default_to_the_output_base`, `::test_docking_ligand_folder_roots_adds_comma_separated_roots`, `::test_the_roots_read_the_process_environment_by_default` | `scan_ligand_folder(folder, roots=…, max_files=…)` lists the files; outside → `LigandFolderError` (a `ValueError`) naming the folder; over the cap → naming both numbers; `load_ligand_folder_roots(base, {})` → `(base,)`; `DOCKING_LIGAND_FOLDER_ROOTS="a,b"` adds both; `environ=None` reads `os.environ` |
| A18 | EC6 — the CLI | `test_stage17_ligand_folder.py::test_the_cli_takes_a_folder_under_its_working_directory`, `::test_the_cli_refuses_a_folder_outside_its_roots`, `::test_the_cli_takes_a_folder_under_docking_ligand_folder_roots` | the CLI's `main()` (Stage 12's driver, fake Tools; the request text holds the fake reply's box numbers, amended 2026-12-24, so R9-14's rule keeps the box and the rows stay about the folder): a folder under its working directory docks; a folder elsewhere → the run fails and stdout names the folder; the same folder named in `DOCKING_LIGAND_FOLDER_ROOTS` docks |
| A19 | EC7 — markdown in the GUI | GUI: `test_stage17_gui.py::test_an_llm_extracted_protein_id_is_shown_as_text`, `::test_llm_extracted_ligand_ids_are_shown_as_text`, `::test_an_llm_extracted_ligand_folder_is_shown_as_text`, `::test_an_exception_text_is_shown_as_text`, `::test_a_protein_upload_name_is_shown_as_text`, `::test_ligand_upload_names_are_shown_as_text`, `::test_a_failed_sessions_first_error_is_shown_as_text`, `::test_a_sessions_folder_name_and_protein_are_shown_as_text`, `::test_the_results_tabs_failed_session_line_shows_the_job_id_as_text` | a payload holding a link, an image, a `<script>`, `**…**` and a code span (a slash-free variant for file and folder names), arriving as the LLM's `protein_id` / `ligand_ids` / `ligand_folder` (with a backtick that closes the chat summary's code span), an `LLMTransportError` text, a protein or ligand upload name, a failed Session's `errors[0]`, its folder name (`job_id`: the Sessions tab and the Results tab's "Session … failed." line) and its protein; the chat, `ui/core/form.py`'s parameter summary and both tabs are all on the page: every `ui.markdown` on the page whose rendering carries the payload has no `<a`, `<img` or `<script` element in its server-rendered `innerHTML`, and one of them shows the payload's characters as typed |
| A20 | EC7 — NiceGUI's sanitising pinned | GUI: `test_stage17_gui.py::test_niceguis_sanitising_stays_on_for_the_guis_markdown` | `ui_nice.widgets.markdown("x").props["sanitize"] is True`, and so is `ui.markdown("x")`'s (NiceGUI 3.17.1's default) |
| A21 | EC8 — `docs/security.md` | `test_stage17_docs.py::test_the_finding_left_the_open_table` (3), `::test_no_open_row_is_about_the_r0_finding` (2), `::test_the_finding_is_listed_as_closed` (5), `::test_security_records_the_confinement_rule_and_its_settings`, `::test_security_says_what_confinement_does_not_do` | no SEC-02, SEC-05 or SEC-08 row, and no row naming R0-56 or R0-57, under "Open findings"; each of the five named under "Closed" (R0-56 may appear as SEC-12, R0-57 as SEC-06); the page names `MCP_PATH_ROOTS`, "work folder", `MCP_MAX_REQUEST_BODY_BYTES` and `DOCKING_LIGAND_FOLDER_ROOTS`, and one sentence says a caller with the secret can still write inside any (one) work folder |
| A22 | EC8 — contracts and docs | `test_stage17_docs.py::test_each_tool_contracts_security_section_describes_the_refusal` (4), `::test_each_tool_contracts_changelog_records_it_and_stays_v1` (4), `::test_the_envelope_contract_describes_the_body_limit`, `::test_the_relative_defaults_are_gone` (~10), `::test_no_schema_or_example_holds_a_relative_path_default` (4) | each Tool contract's Security section names -32602 and `MCP_PATH_ROOTS` or "work folder", and no stage number; each changelog has a row about confinement and only 1.x versions; `mcp-envelope.md` names 413, `MCP_MAX_REQUEST_BODY_BYTES`, 8 MiB (or 8388608) and has a 1.x changelog row for it; `./data` appears in none of `docs/API.md`, `DOCKING_PARAMETERS.md`, `DOCKER_DEPLOYMENT.md`, `INSTALLATION.md`, `README.md`, the four Tool contract pages or the four schemas |
| A23 | EC8 — the posture is described well | Reviewer-checked at close: read `docs/security.md` and the four contract pages | they say what confinement guarantees (one work folder per call, -32602 before the handler, nothing written), what it does not (a caller with the secret writes inside any one work folder; reads are confined only where a Tool reads), the body limit, the ligand-folder roots and cap, and the markdown escaping |
| A24 | EC9 — the scripts | `test_stage17_scripts.py::test_example_complete_workflow_writes_under_one_work_folder_in_demo_output`, `::test_example_prepare_ligand_writes_under_one_work_folder_in_demo_output`, `::test_the_benchmark_writes_its_runs_inside_the_source_jobs_folder` | each script run in process, its HTTP calls through Stage 13's scripted wire to probe services answering in v1 shapes: every path argument it sends is absolute POSIX, has no `..`, and lies below `/app/demo_output/<W>/` with one `W` per script (the two examples), or below `/app/orchestrator_output/<source Job>/` (the benchmark, two configurations) |
| A25 | EC9 — redocking validation still runs | Manual at close: `DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/validation -m validation -p no:cacheprovider` | passes inside the budget of `docs/benchmarks/redocking.md` (its paths are `/app/cache/validation/<pdb>/…`, a default root) |
| A26 | EC10 — characterisation | `C/test_17_helpers_unchanged.py` (49), `C/test_17_services_unchanged.py` (11) | green before and after: `normalize_path_for_docker`; `to_container_path` inside and outside the workspace; `from_container_path` under its root (slash, backslash, custom root); `sanitize_filename` on allow-list names; `validate_pdb_id` on ASCII ids and non-strings; `whole_number`; `ensure_directory`; `ensure_shared_directory` (0777 on POSIX); `compute_file_checksum` (md5 default, sha256); `generate_job_id`'s shape; the ligand folder: recursive, case-insensitive `.sdf/.mol2/.pdbqt/.mol`, sorted, other files ignored, an empty folder fails naming it. Per service, calls inside one work folder: files land in `save_dir`/`output_dir` with today's names, a 4-character unknown id is a failed ligand, `indinavir` resolves to MK1, docking and conversion write inside their folders, `tools/list` keeps each path parameter's type (and `required` where it is required today) |
| A27 | The real-data example | docker: `test_stage17_docker.py::test_a_call_writing_into_another_job_folder_is_refused_and_leaves_it_untouched`, `::test_the_same_call_inside_its_own_job_folder_runs`, `::test_a_real_workflow_with_a_ligand_folder_of_8_files_runs`; `K/test_17_confinement_contract.py::test_live_an_output_dir_outside_the_roots_is_refused_with_32602`, `::test_live_an_output_dir_in_a_work_folder_is_answered` | `prepare_ligands` with the input in Job A and `output_dir` in Job B → -32602 naming `output_dir`, B's listing still `["marker.txt"]`; with `output_dir` in A → one ligand prepared; a Workflow in `script-runner` whose `ligand_folder` holds 8 SDF files under the output base, with its `protein_file` a copy of `mini_protein.pdb` under the output base too (outside the folder) → `completed`, 8 docked; `/tmp/…` as `output_dir` → `ToolRefusedError` -32602 |
| A28 | Q5 — no caller writes outside the work folder it was given | A2, A4, A6, A9, A27 | as those rows |
| A29 | Q6 — the host tier opens no socket and writes no repo state | every host-tier check (Flask's test client, the scripted wire, `waitress.serve` replaced, temp folders, `monkeypatch.chdir` into temp folders) | the suite plugin's guards stay quiet |

## Real-data run (performed by the owner)

```
DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/17/test_stage17_docker.py tests/contract/17 -m docker -p no:cacheprovider
python3 tools/stack_harness.py up --tag <tag>
docker ps --filter "label=com.docker.compose.project=<project>" --format "{{.Names}} {{.Ports}}"
head -c 9437184 /dev/zero | curl -s -o /dev/null -w "%{http_code}\n" -H "Content-Type: application/json" --data-binary @- http://127.0.0.1:<ligand-preparer port>/mcp
python3 tools/stack_harness.py down --project <project>
DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/validation -m validation -p no:cacheprovider
```

Then, in the owner's GUI on the stage's images: Batch Processing with a ligand folder of 8 files
under `orchestrator_output/`, Run; and in the chat, `dock [x](http://e.t) with **ATP**`.

Expected: the pytest run passes (13 checks); the 9 MiB `curl` prints `413`; the validation
passes; the 8-file Workflow completes with 8 docked ligands; the chat summary shows the brackets,
the URL and the asterisks as typed, with no link.

## Negative and edge cases
- A path argument that is absent or an empty list is not refused (A1); a number, an object or a
  list holding a number is (A1, A6).
- A path root itself, and a sibling folder sharing the root's name prefix (`roots_evil`) → refused (A1).
- A symlink inside the work folder pointing inside it passes; one pointing out is refused (A1, A4, A6).
- A relative path, even with the working directory inside the work folder → refused (A1, A4, A6).
- Paths in two work folders of two different roots → refused (A1).
- An escape in a list's second element, and in a `pose_results` second entry (A4, A6).
- The argument-name check (-32602 for unknown names) comes before the path check (A2); no
  secret → 401 before either (A2).
- The work folder itself as `output_dir`, and an input that does not exist inside it, are not
  refused (A1, A2); an omitted `save_dir` / `prepare_ligands.output_dir` is, and writes nothing
  in the service's working directory (A5).
- A local path under the local root, and one climbing out of it (A10); a result without `job_id` (A11).
- A backtick inside a `ligand_folder` that closes the summary's code span (A19).
- A body declared over the limit is refused without being sent (A9); one under it reaches the
  auth check (A9).
- `from_container_path` on `/app` itself, on `/app/orchestrator_output_evil/…` and on a climb that
  stays inside (A10).
- Percent-encoding case and the `%` character itself (A13); `ÄTP` and `1HSG\n` (A14, A15).
- A ligand folder reached by `..` or a symlink, or named by a sibling prefix (A16); exactly the
  cap is allowed, non-ligand files do not count (A16).
- Hostile names without `/` for files and folders (A19); a Session with no `job_name`, whose label
  is its raw folder name (A19).

## Harness needed
These harness changes are in the stage's public interface (its Harness bullet); the builder adds
them, and the checks fail on them until then.
- `tests/harness.tool_server(service, root, **settings)` and `stubbed_tool_server(service, root)`
  pass `path_roots=(str(Path(root).parent),)` to `ServerSettings` unless *settings* name
  `path_roots`, so `root` is the call's one work folder (A4, A15, A26, and every earlier stage's
  service checks that write under their `root`).
- `tests/service_stubs.py` — the stand-in world gains component `A1I98`
  (`STRUCTURES["A1I98_ideal.sdf"] = "benzene.sdf"`) and a search for `taxol` that finds MK1
  (`SEARCHES["taxol"] = ["MK1"]`) (A15).
- `tests/contract/implementations.py` (the builder's file, not in the interface) may list
  `CONFINED_TOOL_SERVICES_IMPLEMENTATIONS`; not needed for the suite to run.
- `tests/acceptance/17/test_stage17_gui.py` joins the CI `gui-tier` job's file list and
  CLAUDE.md's GUI-tier command.
- `tests/nicegui_harness.py` — Stage 16's `nice_env` sets `DOCKING_ALLOWED_HOSTS=test`; this file
  also sets it itself.

Design constraints the frozen checks of earlier stages put on the build (not conflicts):
- Stage 7's `test_the_summary_shows_a_ligand_folder` reads the folder `ligs_batch7` in the chat
  summary; escaping it must keep `_` readable (a code span or `plain_text` both do).
- Stage 14's `test_the_api_page_matches_the_envelope_contract` keeps `docs/API.md`'s and
  `mcp-envelope.md`'s error tables equal: put 413 in both tables or in prose only.
- The test-client `Host` is `localhost` and the scripted wire's URLs are `*.test`: Stage 16's
  allowed hosts must still admit them (Stage 16's own constraint).
- Stand-ins for `waitress.serve` in the 6b checks take `**kwargs` since the 2026-12-16
  amendment, so `MCPServer.run` may pass `max_request_body_size` by keyword.
- On macOS `tmp_path` lies under a symlinked `/var`; the rule must resolve the roots as well as
  the paths, or every check whose roots are temp folders refuses everything.

## Conflicts with frozen checks
Earlier frozen spec tests this stage's promise contradicted, and later promises that reached
these checks. None is open.

Later promise, resolved by the 2026-12-24 amendment above:
- **Stage 23's EC5 (R9-14), the box-number rule over every reader:** A18's `_cli` fixture gave its
  fake workflow reply a box the request text did not hold, so the rule would drop both boxes and
  the CLI would ask for the box rather than dock the folder. The fixture's request text now holds
  the numbers; the three rows' assertions are unchanged. Stage 23's EC6 (component ids of 1-5
  characters) contradicts nothing here.

Earlier frozen spec tests: each was either resolved by the owner's
`/amend-acceptance 1 6 6b 12b 13` on 2026-12-16 or holds under the reworded exit criteria.
- 12b: `tests/acceptance/12b/test_stage12b_engine.py::test_the_assembly_id_names_every_distinct_stem_with_its_count[paths6-complex_2xATP_1]`
  expected the stem `ATP$1` to appear as `ATP_1`, against EC5's percent-encoding. Resolved by
  amendment 2026-12-16 (the assembly id's stem is now `ATP-1`).
- 12b: `tests/acceptance/12b/test_stage12b_results.py::test_the_pose_viewer_offers_the_one_assembly_entry`
  and `::test_the_pose_downloads_offer_the_one_assembly_entry` (4) passed the Job folder itself as
  the output base, so EC4's Job folder would have been `job_two_atp/job_two_atp`. Resolved by
  amendment 2026-12-16 (`tmp_path` is the output base).
- 12b: `tests/acceptance/12b/test_stage12b_docker.py::test_the_cap_refusal_crosses_the_envelope_as_32000`
  and `::test_a_repeated_path_is_refused_without_co_dock_and_accepted_with_it` sent
  `/app/prepared/…` paths, outside every default root. Resolved by amendment 2026-12-16 (the
  paths are in the call's own work folder).
- 12b: `tests/acceptance/12b/test_stage12b_front_ends.py::test_both_front_ends_agree_on_the_folder_refusal`
  named a ligand folder outside the CLI's roots (EC6). Resolved by amendment 2026-12-16 (the
  folder is under the CLI's output base). This one was missing from the list before.
- 13 (port contract suite): `tests/contract/13/test_13_tool_port_contract.py::test_live_a_failing_tool_reaches_the_caller_with_32000`
  sent `/app/prepared/…` paths. Resolved by amendment 2026-12-16 (paths under `contract13_<id>`).
- 6: `tests/acceptance/6/test_stage6_docking_box.py::test_the_run_docking_tool_answers_a_bad_box_with_a_tool_error`
  put the receptor, the ligands and `docking_results` in different first-level folders. Resolved
  by amendment 2026-12-16 (the call lies under `tmp_path/job`).
- 6b (characterisation): `tests/characterization/6b/test_6b_inputs_and_config_unchanged.py::test_the_server_with_default_settings_serves_with_twelve_waitress_threads`
  replaced `waitress.serve` with `lambda app, host, port, threads: …`, which EC3's
  `max_request_body_size` breaks. Resolved by amendment 2026-12-16 (the stand-in takes `**kwargs`).
- 6b (acceptance): `tests/acceptance/6b/test_stage6b_config.py`'s two `waitress.serve` stand-ins
  had the same fixed signature. Resolved by amendment 2026-12-16 (`**kwargs`). This one was
  missing from the list before.
- Resolved by the reworded EC1 (the work folder itself is accepted, a missing input reaches the
  handler): `tests/contract/13/test_13_tool_port_contract.py::test_live_a_tool_reply_reaches_the_caller`
  and `tests/acceptance/13/test_stage13_docker.py::test_an_unauthenticated_tool_call_runs_nothing`
  (`output_dir` is the work folder `/app/orchestrator_output/<x>`),
  `tests/contract/14/test_14_producers.py::test_failure_shaped_replies_validate_too` (paths below
  `tmp_path`, the work folder under roots `(tmp_path.parent,)`) and
  `tests/characterization/16/test_16_requests_unchanged.py::test_a_conversion_of_no_poses_is_a_failed_result`
  hold.
- Resolved by the reworded EC4 (a path already under `local_root` is returned as it is):
  `tests/acceptance/10/test_stage10_front_ends.py::test_the_cli_centres_the_box_on_the_receptor`
  holds. Its fake Tools answer with local paths under the CLI's output base (checked
  2026-12-16: `…/cli/job_20261207_000001_sess09/prepared/receptor/6LU7_prepared.pdb` under
  `…/cli`), so `from_container_path` returns them unchanged.
- Resolved by Stage 16's moved paths (same batch): `tests/acceptance/16/test_stage16_docker.py::test_a_full_tool_call_still_crosses_the_stack_by_compose_name`
  (every path under `/app/orchestrator_output/stage16_hosts/`),
  `tests/acceptance/16/test_stage16_errors_and_logs.py::test_the_real_moldina_runner_refusal_keeps_its_message`
  (every path below `tmp_path`, the server's one work folder; the missing receptor reaches the
  handler, which refuses the box) and
  `tests/characterization/16/test_16_requests_unchanged.py::test_a_missing_input_file_is_a_failed_result_not_an_error`
  (the missing input and `output_dir` below the server's work folder) hold under EC1.
- The newly required `save_dir` / `prepare_ligands.output_dir`: no frozen check calls a real
  service without them (Stage 13's calls that omit them go to scripted wire answers or are
  refused first by the unknown-argument check).
- Checked without conflict: `tests/acceptance/{2,3,4,7,8,11,12,14}`, the rest of
  `tests/acceptance/{6,6b,10,12b,13}`, `tests/characterization/{2,3,4,7,9,12,12b,13}`, the rest of
  `tests/contract/{13,14}` (Stage 4's timeouts and Stage 14's producer chain stay in one work
  folder; Stage 13's envelope checks hit the argument-name check first; Stage 7's upload and
  summary messages use plain names).

## Gaps in the stage design
None open. The four raised at planning (the work folder itself, the viewer's Job folder and a
result without `job_id`, omitted `save_dir`/`output_dir`, and the missing markdown sinks) are
settled by the reworded EC1, EC4 and EC7, and the checks follow them (A1, A2, A5, A10, A11, A19).

## Not covered
- A real browser's DOMPurify: the GUI tier checks the server-rendered HTML and pins
  `sanitize=True`; what the browser strips is NiceGUI's.
- The GUI's own ligand-folder roots (what `WorkflowOrchestrator` gets from the GUI's composition
  root): A16–A18 check the orchestrator and the CLI.
- `box_picker_panel` and `process_box_picker_bridge` with a `None` from `from_container_path`:
  A12 checks `find_receptor_pdb` and the CLI; the other GUI callers are left to the builder's
  tests.
- Symbolic-link escapes on the Windows host (skipped there; CI runs them).
- The 413 path on the host: waitress is replaced there; only the docker tier sends a large body.
- Reads a Tool makes of paths it is not given (it reads only its arguments today).

## Noticed
- `common.utils.sanitize_filename` today removes `..` from inside a name, so `...` becomes `.`;
  the characterisation avoids such names.
- On Windows `Path("/app/x").is_absolute()` is False, so the rule's "absolute" check for container
  paths cannot be exercised on the Windows host; the script checks read the sent paths as POSIX
  text instead.
- The local `latest` images predate the stage, so the docker checks fail until the stage's images
  are built with a new tag.
