# Stage 14 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 14`.

Spec-test folders: `tests/acceptance/14/` (78 checks: 71 host tier, 7 `docker`+`integration`),
`tests/contract/14/` (38: 31 host tier, 7 `docker`+`integration`) and
`tests/characterization/14/` (45, host tier). Host tier (no socket, no Docker; seconds):

```
python3 -m pytest tests/acceptance/14 tests/contract/14 tests/characterization/14 -p no:cacheprovider
```

Opt-in tier (one throwaway stack for the session, images from `DOCKING_IMAGE_TAG`; the
downloads reach RCSB, so each of these checks carries both `docker` and `integration`):

```
DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/14 tests/contract/14 -m "docker or integration" -p no:cacheprovider
```

The contracts' layout the checks read (`tests/acceptance/14/stage14_support.py` names it in one
place): every example is `contracts/<name>/examples/<def>.<case>.json`, valid against
`$defs[<def>]`; a Tool contract has `$defs[<tool>]` (the result) and `$defs[<tool>_request]`
(its arguments); the envelope has `$defs.request` and `$defs.response`; the file contracts have
one definition per file (table under "Interface details"). The stage design states this rule for
the two file contracts; the checks apply it to all seven.

File names below are in `tests/acceptance/14/` unless they say otherwise.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 — seven pages, each naming producer, consumers, format, version, location and compatibility policy, no template placeholder | `test_stage14_contracts.py::test_each_contract_page_names_producer_consumers_format_version_location_and_policy` (7) | header rows `Version` (semver), `Status` active, `Producer (owner)`, `Consumers`, `Format`, `Machine-readable definition` = `contracts/<name>/<name>.v1.schema.json`, `Examples` = `contracts/<name>/examples/`; a `## Compatibility policy` section of more than 20 words; none of the template's placeholders |
| A2 | EC1 — `contracts/<name>/<name>.v1.schema.json` per contract; each example valid against its definition | `::test_each_contract_has_a_v1_schema_whose_examples_validate_against_their_definition` (7) | a valid Draft 2020-12 schema; at least one example; each example's `<def>` is in `$defs` and the example validates against it |
| A3 | EC1 — at least one request and one response example | `::test_each_tool_has_a_request_example_and_an_ok_reply_example` (4), `::test_the_envelope_has_request_and_response_examples_including_an_error`, `::test_each_file_of_the_file_contracts_has_a_definition_and_an_example` (2) | per Tool: `<tool>_request.*.json` and `<tool>.ok.json`; envelope: a `tool_call` request, a `result` reply and a -32004 reply; file contracts: a definition and an example for each of EC5's JSON files and for the bundle's `metadata` and `docking_box` |
| A4 | EC1 — `python3 tools/check_contracts.py` passes, and learns the `<def>.<case>.json` naming | `::test_the_contract_checker_passes_on_this_repository`, `::test_the_checker_validates_an_example_against_the_definition_its_name_names` | exit 0 on the repository; on a probe contract whose root is `anyOf` two definitions, `alpha.wrong.json` (valid for `beta` only) fails naming that file, and the good examples are not named |
| A5 | EC1 — existing pages, schemas and examples keep their paths and names; earlier sections change only additively | `::test_earlier_pages_schemas_and_examples_keep_their_paths_names_and_sections` | the 11 files of 2026-12-11 exist; every heading the five pages had is still there, in the same order |
| A6 | Scope — R2-48: `note` and the multi-molecule fields declared | `::test_r2_48_the_note_and_multi_molecule_fields_are_declared` | `prepared_ligands` items declare `note`, `source_file`, `molecule_index`, `molecule_count`, `sdf_title` |
| A7 | Scope — the required result fields earlier stages added | `::test_the_required_result_fields_of_earlier_stages_are_required` | `preparation_version` required on both preparers' results; `charges`, `ph_applied`, `preparation_version` required on their entries; `status`, `run_id` on `run_docking`; `version`, `job_id`, `runs` on `run_record`; the progress schema names `completed`, `failed`, `stopped` |
| A8 | EC2 — host tier: every Tool's reply, built by its real handler with chemistry or network stubbed, validates | `tests/contract/14/test_14_producers.py::test_each_tools_successful_reply_validates_against_its_contract` (6), `::test_the_chain_carries_real_values`, `::test_failure_shaped_replies_validate_too` | a chained run (search "indinavir"; download 1HSG + MK1; prepare both; dock; convert to SDF) through the real envelope: each result valid against `$defs[<tool>]`, every top-level field declared, status `ok`; the chain carries real files and MK1; a `partial` download naming `00Z` in `failed_ligands`, a `failed` preparation of no ligands (`tool: request`) and an empty search also validate |
| A9 | EC2 — docker tier: each of the six Tools' real reply validates | `tests/contract/14/test_14_producers_live.py` (7) | in a throwaway stack, through `HttpToolServices`: the same chain on real 1HSG/MK1 (Vina, exhaustiveness 1), each reply valid with every field declared and status `ok`; a real `partial` download validates |
| A10 | EC1 (executable examples) — each request example is accepted by its Tool | `tests/contract/14/test_14_producers.py::test_each_request_example_is_accepted_by_its_tool` (6) | every absolute path in a request example is under `/app/orchestrator_output/`; sent (paths moved under the test's temp folder) to the stubbed server, no -32600/-32601/-32602 |
| A11 | EC3 — the orchestrator's Step readers run on the examples and read their values | `tests/contract/14/test_14_consumers.py::test_a_workflow_on_the_ok_examples_completes_and_stores_what_they_hold` | a five-Step Workflow whose Tools answer with the `<tool>.ok.json` examples completes; each Step sends the previous example's paths on (ligand and protein paths, receptor and ligand PDBQTs, the docked ligand ids); each stored Step result holds every field of its example; `workflow_results.json` equals the returned results |
| A12 | EC3 — `step_outcome` | `::test_step_outcome_reads_every_result_example` (5) | for every result example of the five Workflow Tools: the outcome's status is the example's; `partial`/`failed` are not ok and have notes; each `errors[].error` text appears in the notes |
| A13 | EC3 — the comparator, the Results view, Load, the save gate | `::test_the_comparator_reads_the_affinities_and_preparation_each_example_holds`, `::test_the_results_view_reads_each_example`, `::test_load_and_the_sessions_listing_read_each_example`, `::test_the_save_gate_reads_each_example` | for every `workflow_results.<case>.json`: affinities = the dock entries' `best_affinity` per ligand (duplicates as `#2`); preparation versions = the steps' `preparation_version`; the Results view maps every docked ligand and captions a dock; Load returns the example; the Sessions listing shows the Job with its name and protein, completed iff `status` is `completed`; `save_block` is None iff `completed`, else carries the status; a bundle's `preparation_version` is the receptor's |
| A14 | EC3 — run record and the live-run protocol (R2-20) | `::test_the_state_manager_reads_each_run_record_example`, `::test_the_progress_reader_follows_the_pointer_example_to_the_progress_example` | `list_runs()` equals each example's `runs`, not damaged; the progress reader follows the `current_docking_run` example to `docking_progress_<run_id>.json` and returns the example |
| A15 | EC4 — `returns` top-level names equal the schema's result properties, per Tool through `tools/list` | `test_stage14_tools_list.py::test_each_tool_declares_returns_equal_to_its_contracts_result_properties` (6), `::test_every_service_lists_exactly_its_contracts_tools`; docker: `::test_the_stacks_services_declare_the_same_returns` (4) | `set(returns) == set($defs[<tool>].properties)` for all six (host: stubbed servers; docker: the stack); the four services offer exactly the six Tools |
| A16 | EC5 — `job-folder.md` covers the whole tree, each file with writer, readers, mount mapping, schema or format | `test_stage14_contracts.py::test_the_job_folder_page_gives_each_file_its_writer_and_readers` (12), `::test_the_job_folder_page_names_the_fixed_name_fallbacks_and_the_mount_paths`, `::test_the_job_folder_page_names_each_schema_definition` | for each of `workflow_manifest.json`, `checkpoints/`, `workflow_results.json`, `run_record.json`, `docking_box.json`, `docking_progress_<run_id>.json`, `current_docking_run.json` (JSON: "schema") and `job.log`, `center_<run_id>.txt`, `parameters_<run_id>.txt`, `STOP_REQUESTED_<run_id>`, `_moldina_output.log` (text: "format"): a section names it with "writer" and "reader"; the fallbacks `center.txt`, `parameters.txt`, `docking_progress.json`, `STOP_REQUESTED`; `common/path_utils` and both mount paths; `docking_box.json` marked as older Jobs'; each definition named |
| A17 | EC5 — `saved-bundle.md` covers `metadata.json`, `docking_box.json`, the poses, the results snapshot | `::test_the_saved_bundle_page_covers_metadata_box_poses_and_the_results_snapshot` | the names, `saved_results/`, `docking_results/`, `visualization/`, "results snapshot", `preparation_version`, and that readers warn on an older bundle |
| A18 | EC6 — unknown keys tolerated, per file, by every reader named for it | `tests/contract/14/test_14_unknown_keys.py` (5); `test_stage14_results_reader.py::test_unknown_keys_stay_in_raw_and_change_no_typed_field`; `test_stage14_contracts.py::test_the_file_contract_pages_state_that_readers_tolerate_unknown_keys` (2) | `workflow_results.json`: `read_results`, Load, the Sessions listing, the comparator (three readers), `save_block`, `save_results_bundle`, the benchmark's reader answer the same with an unknown key (raw readers: the same object plus the key); `rename_job` keeps the key; each file `WorkflowStateManager` writes (manifest, `rev_*_parameters`, `rev_*_state`, `workflow_parameters.json`, `run_record.json`), the pointer, the progress snapshot and an older Job's `docking_box.json`, one at a time: the same answers |
| A19 | EC7 — `read_results` | `test_stage14_results_reader.py` (missing, corrupt strict/not strict, valid, `str` path, unknown key, missing optional keys, frozen, keyword-only `strict`) | `None` for a missing file or folder; `CorruptJsonError` naming the file for truncated, `[1, 2]`, empty and `"completed"` when strict; `None` and a WARNING naming the file when not; typed fields and `step_result` as the design lists; `{}` gives `None`, `None`, `()` |
| A20 | EC7 — the only code that opens the file for reading (grep asserted) | `::test_only_the_results_module_spells_the_results_file_name`, `::test_the_public_readers_delegate_to_read_results` | no string constant (outside docstrings) equal to or ending in `/workflow_results.json` outside `workflow_results.py` and `tests/` (10 places in seven modules on 2026-12-11); each of the seven modules imports from `workflow_results` |
| A21 | EC7 — each of today's seven readers keeps its answer on a valid, missing, corrupt and unknown-key file | `tests/characterization/14/` | see below |
| A22 | EC8 — Bearer requirement, `/health` open, every code with its HTTP status, authentication change is major | `test_stage14_contracts.py::test_the_envelope_page_states_the_bearer_requirement_and_the_open_health_endpoint`, `::test_the_envelope_page_lists_every_error_code_with_its_http_status`, `::test_the_envelope_page_agrees_with_what_a_server_answers`, `::test_adding_or_removing_authentication_is_a_major_version_needing_a_compatibility_review` | the page has `Authorization: Bearer`, `MCP_SHARED_SECRET`, a `/health` line saying it is open; table rows -32004 401, -32700 400, -32600 400, -32601 404 and 200, -32602 200, -32603 500, -32000 200, -32003 200; the (code, status) pairs a probe server really answers (no secret, bad JSON, array, unknown method, unknown Tool, missing argument, raising Tool, timeout) are all in the table; a sentence of the policy names authentication, "major" and "compatibility review" |
| A23 | EC9 — architecture links all seven; API.md equals the envelope; plan Part 2 says `tool_call` | `::test_the_architecture_page_links_all_seven_contracts`, `::test_the_api_page_matches_the_envelope_contract`, `::test_plan_part_2_names_the_method_tool_call` | a `](contracts/<name>.md)` link for each; API.md has `"method": "tool_call"`, no `tools/call`, `Authorization: Bearer`, links the envelope page, and its error rows (code → HTTP statuses) equal the envelope page's; Part 2's envelope row says `tool_call`, not `tools/call`, and Part 2 names all seven pages |
| A24 | Real-data example | `test_stage14_real_data.py` (3) | a real Workflow (1HSG + MK1) in a throwaway stack completes; every JSON file of its Job folder is described by a `job-folder` definition and validates against it; a bundle saved from it validates (`metadata`, `docking_box`) and holds a docked and a converted pose |
| A25 | Q4 Portability — faking the tool services is an adapter, a passing suite and a config entry | A11 (a Workflow on `FakeToolServices` answering with the contracts' examples) beside A9 (the same Tools through the real adapter) | the orchestrator's code is the same in both |
| A26 | Q6 Suite trustworthiness — the host tier opens no socket | every host-tier check (Flask's test client, stubbed servers, files) | the suite plugin's guards stay quiet |

### Characterisation (`tests/characterization/14/`)

Pinned from the code before Stage 14 (2026-12-11) by running each reader on four files: a
valid one, none, a truncated one and the valid one plus `zz_future_field`. 41 of the 45 pass on
today's code; the four orchestrator checks are written against Stage 13's port
(`harness.orchestrator`, `FakeToolServices`) and were pinned through today's `call_mcp_tool`
with the same answers.

- Orchestrator merge (`execute_workflow` of `get_input_files` only): a readable file is merged
  (five Steps executed, the old `dock` kept, `job_name` carried); a missing or corrupt one is
  overwritten as if absent (odd, pinned); the unknown key is not carried into the merged file.
- `load_workflow_results`: the file's object, `None` for missing and corrupt.
- `load_job_affinities`: `{"MK1": -9.1, "XK2": -7.5}`; `FileNotFoundError("No results found
  in …")`; `CorruptJsonError` (a `JsonFileError` and `ValueError`) naming the file.
  `preparation_of_job`: the receptor/ligand provenance, `None` for missing and corrupt.
  `compare_jobs`: an unreadable Job left out with one warning `<dir>: results could not be read,
  left out (…`; alone, `ValueError("No readable results in any of …")`.
- `list_completed_and_failed_jobs`: a completed entry (`protein_id` 1HSG, `ligand_count` 2); none
  for a missing file; a corrupt file is a failed entry with `damaged: True`, `protein_id` `?`
  and `first_error` "Results file is damaged: is not valid JSON …" (odd, pinned).
  `rename_job`: rewrites the name and keeps every other key (the unknown one too);
  `FileNotFoundError("No results file in …")`; `CorruptJsonError` with the file left as it was.
- `save_block` / `save_session_results(recheck=True)` after a completed run: None and saved for a
  readable file; `SaveBlock(last_run_not_completed, status=None)` and the "changed while the
  save was waiting" refusal for missing and corrupt; `status="failed"` for a failed file.
  `save_results_bundle`: copies only the docked ligands' files and the converted Poses of the
  docked ones, and records preparation version 2; for a missing or corrupt file, every ligand's
  files and `null` preparation (odd, pinned).
- `process_workflow` after a run that started and raised: exit 1, the Job active, the Session's
  last results the file's object, or `{"status": "failed", "services_executed": [], "results":
  {}}` for missing and corrupt.
- `benchmark_docking.load_job_files`: the receptor and ligand PDBQT paths; `SystemExit` naming
  the job for a missing file; a `ValueError` for a corrupt one (today `JSONDecodeError`).

## Harness needed

From the design, used as written: `harness.contract_schema(name)`, `harness.real_workflow(stack,
root)`, and Stage 13's `harness.orchestrator`, `harness.probe_server`, `harness.auth_headers`,
`harness.stack_tool_services`. The checks rely on these details:

- `harness.real_workflow(stack, root) -> Path` returns a folder on the host, under `root`, holding
  every file of the Job folder as the stack wrote it (a copy out of the stack's volume), after a
  completed five-Step Workflow on 1HSG and MK1.
- `harness.orchestrator(root, tools, **kwargs)` passes `on_message` through (Stage 13 says so).

One function the design does not list:

```python
def stubbed_tool_server(service: str, root: Path) -> MCPServer:
    """The real server class of *service* ("rcsb_downloader", "ligand_preparer",
    "protein_preparer", "moldina_runner"), built like `tool_server` (TEST_SECRET, ServerSettings
    defaults, cache under *root*) and with its Tools registered (as `run()` registers them),
    whose real handlers run with only the outside world replaced, so it builds and answers on a
    host without RDKit, pdb2pqr, the Moldina binary or a network:
    - rcsb_downloader: RCSB's HTTP API answers 1HSG with a PDB file and MK1 with an SDF file (any
      small valid structures, e.g. tests/fixtures), any other id with 404, and the search for
      "indinavir" with MK1 as a candidate (any other text: no candidates);
    - ligand_preparer and protein_preparer: the chemistry stack (RDKit/Meeko/dimorphite-dl,
      pdb2pqr/PROPKA/gemmi) writes a non-empty PDBQT and PDB and reports a Meeko-prepared result
      (`meeko` / `meeko_polymer`) with its tool versions; the pose conversion writes the
      requested formats;
    - moldina_runner: the Moldina binary writes the `--out` PDBQT and prints a mode table.
    Opens no socket and writes only under *root* and the paths a request names."""
```

## Interface details the checks assume (not in the design's text)

- Schema layout, applied to all seven contracts: `$defs[<def>]` for each example prefix; Tool
  contracts `$defs[<tool>]` (an object schema with `properties` directly, or a local `$ref` to
  one) and `$defs[<tool>_request]`; envelope `$defs.request`, `$defs.response`; definition names
  contain no dot.
- Job-folder definitions and the files they describe (`stage14_support.JOB_FOLDER_FILES`):
  `workflow_manifest`, `checkpoint_parameters` (`checkpoints/rev_*_parameters.json`),
  `checkpoint_state` (`checkpoints/rev_*_state.json`), `workflow_results`, `run_record`,
  `docking_box`, `docking_progress` (`docking_results/docking_progress_*.json` and the fixed
  name), `current_docking_run`, and — for the real-data check only — `workflow_parameters`,
  `draft_parameters`, `workflow_state`, `download_meta` (`downloads/*_download_meta.json`) and
  `preparation_meta` (`prepared/preparation_meta.json`). Saved bundle: `metadata`,
  `docking_box`.
- `job-folder.md` spells the per-run names as EC5 does (`center_<run_id>.txt`, …).
- `<tool>.ok.json` examples of the five Workflow Tools form one coherent run: the download
  example's file stems are the Workflow's `protein_id` and `ligand_ids`, and each later example
  names the earlier one's files (A11).
- The live check's MK1 box centre (13.0, 22.5, 5.6) is approximate (unverified against the
  structure); a 22 Å box is generous, and the check does not judge the pose.

## Real-data run (performed by the owner)

```
DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/14/test_stage14_real_data.py tests/contract/14/test_14_producers_live.py -m "docker or integration" -p no:cacheprovider
python3 tools/check_contracts.py
```

Then, in the GUI on the live stack: run 1HSG with MK1 to the end, save the results as `s14`,
and open `orchestrator_output/<job>/saved_results/s14/metadata.json` and the Job's
`workflow_results.json` beside `docs/contracts/saved-bundle.md` and `job-folder.md`.

Expected: both pytest runs pass (10 checks); the checker prints `contracts: all valid under …`;
every key in the two files is described on its page.

## Negative and edge cases

- Corrupt results file: truncated, `[1, 2]`, empty, a bare string → `CorruptJsonError` when
  strict, `None` with a warning when not.
- Results file absent, and Job folder absent → `None`.
- `{}` as results → every typed field empty, nothing raised.
- `read_results(job_dir, True)` and `read_results(job_dir)` → `TypeError`.
- An example valid against the root schema but not its own definition → the checker fails.
- A request example with a path outside `/app/orchestrator_output/` → fails A10.
- A Job-folder JSON file no definition describes → fails A24.
- A reply field the schema does not declare → fails A8/A9.
- Unknown top-level key in each Job-folder file, one at a time.
- Envelope refusals: no secret, invalid JSON, array body, unknown method, unknown Tool, missing
  argument, raising Tool, timeout.
- Download with an unknown ligand id; preparation of no ligands; a search with no match.

## Not covered

- The saved bundle's `metadata.json` and `docking_box.json` have no reader in the code today
  (the save writes them; nothing reads them back), so EC6 for those two files is the page's
  policy (A18's page check) and their schema (A24), not a reader run.
- `-32603` (internal error) is checked on the page only: no request makes a healthy server
  answer it.
- `job.log`, `center_<run_id>.txt`, `parameters_<run_id>.txt`, the stop flag and the per-ligand
  logs are text: EC5 asks for a format statement, which A16 finds by name only; their content
  is not parsed against it.
- The GUI's Results tab and Load in NiceGUI: the checks call `ui/core` (what both front ends
  show), not the NiceGUI page.
- A per-file mount-path mapping: A16 checks the page names `common/path_utils` and both mount
  paths once, not beside every file.
- Whether the examples come from real runs: A24 shows a real run's files validate, A11 that the
  examples drive the consumers; that the example files were copied from a real run is the
  reviewer's to see.
- Wrong-typed known keys in `workflow_results.json` (`status: 5`, `services_executed: "x"`):
  the stage does not say what `WorkflowResults` makes of them.
