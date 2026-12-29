# Stage 24 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 24`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 24`).

Criteria are the stage design's exit criteria EC1–EC8, its three forks and its public
interface. Run (host):

```
python3 -m pytest tests/acceptance/24 -p no:cacheprovider
```

The chemistry-tier file runs in the ligand-preparer test image (its header has the command) and
the Docker-tier file against a throwaway stack (`-m docker`). Rows marked **fork** hold under
the recommended option of the fork they name; a different choice needs `/amend-acceptance 24`.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1: "A Tool call whose argument has the wrong JSON type gets `-32602`, with a message that names the argument and its declared type. The Tool's handler is not called." | `tests/acceptance/24/test_stage24_declared_types.py::test_a_wrong_argument_type_is_32602_naming_the_argument_and_its_declared_type` (5 cases: string for `array`, list for `string`, string for `number`, bool for `number`, list for `object`), `::test_a_bool_is_not_an_integer_either` | `-32602`, the message holds the argument name and the declared type, the handler recorded no call, no HTTP 500 |
| A2 | EC1: "Checked through the real `MCPServer` on every `array` and `object` parameter of the six Tools" | `::test_every_array_and_object_argument_of_every_tool_is_type_checked` (one case per Tool), `::test_the_six_tools_together_declare_an_array_and_an_object_parameter` | every `array` parameter of the Tool refuses a bare string and every `object` parameter refuses a list, each named with its type, and nothing else answers; the work folder stays empty. A Tool that declares no `array` or `object` parameter has nothing to refuse and passes with its declaration read and non-empty: `search_ligands` declares only `name: "string"` and `max_results: "number"`. So that the per-Tool cases cannot all pass with the check never reached, the second test requires the six Tools together to declare at least one `array` and at least one `object` parameter |
| A3 | EC1: "including `ligand_ids: "MK1"` and `ligand_paths: "a.sdf"`" | `::test_the_two_named_bare_strings_are_refused` | `-32602` naming the argument and `array`; nothing written (today: M, K and 1 are fetched, and the path check wraps the bare path in a list) |
| A4 | EC1: "Both of these still pass: an integer where `number` is declared, and a call whose arguments match their declarations." | `::test_an_integer_where_number_is_declared_still_runs`, `::test_arguments_that_match_their_declarations_still_run` | the handler runs with the arguments as sent |
| A5 | EC1 / Q3: the `any` declaration and a null optional argument keep working — every spec-test probe of Stages 13, 16, 17 and 19, both port contract suites, and the orchestrator's own `protein_id: None` depend on it | `::test_a_parameter_declared_any_takes_any_shape` (6 shapes), `::test_an_optional_argument_sent_as_null_is_taken_as_absent` | the handler runs; no `-32602` |
| A6 | EC1: "The two existing messages stay byte for byte, as Stage 13's characterisation pins them" | `::test_a_missing_required_argument_keeps_its_message`, `::test_unknown_argument_names_keep_their_message`, `::test_a_missing_required_argument_is_named_before_a_wrong_type`, `::test_every_tool_still_names_a_missing_required_argument_the_same_way` (6 Tools) | `Missing required parameter: text` and `Unknown parameter(s): zz_first, qq_second` exactly; a request that breaks both rules keeps the missing-parameter message |
| A7 | EC1: "The code set is unchanged." | `::test_the_error_code_set_is_unchanged` | `JSONRPCErrorCodes` holds exactly today's ten names and values |
| A8 | EC1: "`docs/contracts/mcp-envelope.md` (Version 1.3.0, a changelog row) and `docs/API.md` list the new `-32602` case identically." | `test_stage24_records.py::test_the_envelope_page_and_the_api_page_state_the_declared_type_case_the_same_way`, `::test_each_tightened_contract_publishes_its_new_version_with_a_changelog_row[mcp-envelope-1.3.0]` | page version at least 1.3.0, with a 1.3.0 changelog row naming the declared-type case; `docs/API.md`'s `-32602` row names it too |
| A9 | EC1 live: "a live envelope call per Tool on a throwaway stack" | `test_stage24_docker.py::test_live_every_array_and_object_argument_is_refused_with_32602` (6 Tools), `::test_live_the_six_tools_together_declare_an_array_and_an_object_parameter`, `::test_live_a_bare_ligand_id_string_is_refused_instead_of_fetched` (`-m docker`) | the deployed services answer `-32602` naming the argument and its declared type, for every `array` and `object` parameter the Tool declares over `tools/list`; as in A2, a Tool with none of them (`search_ligands`) has nothing to refuse and passes, and the six Tools together must declare at least one of each |
| A10 | EC2 (**fork 2a**): "`run_docking` refuses a request whose box contains no ATOM of the receptor: `-32000`, a message naming the box and the receptor, and nothing written into `output_dir` (no pose, no run file)." | `test_stage24_box.py::test_a_box_with_no_receptor_atom_is_refused_before_anything_is_written`, `::test_the_refusal_names_the_receptor_file_and_the_box_it_was_given`, `::test_a_refused_box_leaves_the_work_folder_exactly_as_it_found_it` | `-32000`; the message names `receptor.pdbqt` and the box numbers; the work folder is byte-identical to before the call, with no `docking_results` |
| A11 | EC2: "A box that holds at least one receptor atom docks as before." | `::test_a_box_holding_one_receptor_atom_docks_as_before`, `::test_a_box_touching_one_atom_at_its_face_still_docks` | `status: "ok"`, one result, `best_affinity -9.1`, `LIG_out.pdbqt` written; an atom exactly on the box face counts as inside |
| A12 | EC2: "The receptor is read from the prepared `<base>_prepared.pdb` beside `receptor_path`, or from the PDBQT itself when there is none." | `::test_the_receptors_atoms_come_from_the_prepared_pdb_beside_it`, `::test_without_a_prepared_pdb_the_pdbqt_itself_decides` | with a far PDBQT and a near prepared PDB the call docks; with the PDB removed the PDBQT decides, both ways round |
| A13 | EC2: "The contract page gains the Errors row and the Semantics sentence, as a minor version (1.4.0)." | `test_stage24_records.py::test_the_dock_contract_states_the_box_refusal`, `::test_each_tightened_contract_publishes_its_new_version_with_a_changelog_row[moldina-runner-1.4.0]` | page version at least 1.4.0, with its own 1.4.0 changelog row (A37 pins what that row still has to name); the Errors section names the box and `-32000`; Semantics ties the box to the receptor's atoms |
| A14 | EC3: the four Tools "each answer `status: "failed"`", with "one entry naming the missing input, shaped as `prepare_ligands` does today (`tool: "request"`)" | `test_stage24_empty_requests.py::test_a_request_with_nothing_in_it_is_failed_with_one_entry_naming_what_is_missing` (4 Tools), `::test_an_empty_request_reports_exactly_one_reason` (4 Tools), `::test_one_rule_shows_in_every_services_wording` | each: `failed`, exactly one entry, `tool: "request"`, a reason naming the missing input (today the dock raises with an empty list, the conversion and the download name nothing) |
| A15 | EC3: "The downloader writes no `ligands_download_meta.json`." | `::test_an_empty_download_writes_no_metadata_file`, `::test_a_download_of_blank_ligand_tokens_only_is_the_same_refusal` | `failed` with one named entry and no `*_meta.json` in `save_dir`, for an empty list and for blank tokens |
| A16 | EC3 (**fork 3a**): "`run_docking` with `ligand_paths: []` is refused with `-32000` and a message naming the empty `ligand_paths`, and starts no process. The dead branch is gone." | `::test_a_dock_with_no_ligands_is_refused_and_starts_no_process` | `-32000` naming `ligand_paths`; `output_dir` holds nothing (today: `RuntimeError` listing nothing, and the `ok` branch below it is unreachable) |
| A17 | EC3: "A non-empty dock where every ligand fails keeps its message (`Moldina execution failed for all ligands: <id>: …`, Stage 16's frozen check)." | `::test_a_dock_whose_every_ligand_fails_keeps_its_message` | `MCPToolError` starting `Moldina execution failed for all ligands: LIG: ` |
| A18 | EC3: "The docstrings, `common/batch_status.py`, GLOSSARY's **Partial** entry and the four contract pages state one rule." | `test_stage24_records.py::test_every_service_contract_states_the_empty_request_rule` (4 pages), `::test_the_glossary_no_longer_makes_the_empty_dock_an_exception`, `::test_the_shared_batch_rule_states_the_one_rule`, `::test_the_runners_docstring_states_the_empty_request_rule` | every page states the rule and the `tool: "request"` entry; GLOSSARY's Partial entry no longer excepts the empty dock; `run_docking`'s docstring states the refusal |
| A19 | EC3 live: the empty-request rule through the deployed services | `test_stage24_docker.py::test_live_an_empty_request_is_failed_with_one_named_entry` (3 Tools), `::test_live_a_dock_with_no_ligands_is_refused`, `::test_live_a_download_with_nothing_to_download_writes_no_metadata` (`-m docker`) | as A14–A16, over the wire; the probe finds no `ligands_download_meta.json` on the shared volume |
| A20 | EC3 / Stage 13's frozen Docker check: an empty preparer call still creates `output_dir` | `test_stage24_empty_requests.py::test_an_empty_preparer_call_still_creates_its_output_dir` (2 Tools) | the folder exists after the refusal, so `tests/acceptance/13/test_stage13_docker.py::test_an_unauthenticated_tool_call_runs_nothing` stands |
| A21 | EC4 (**fork 1a**): a three-record SDF whose second record RDKit cannot read gives "two prepared ligands with ids `<stem>_1` and `<stem>_3`", "one `errors` entry naming the file and record 2", "`status: "partial"`", and "`molecule_index` and `molecule_count` are file positions and the file's record count" | `test_stage24_sdf_records.py::test_the_record_after_an_unreadable_one_keeps_its_file_position` (host) and `test_stage24_sdf_records_chemistry.py::test_rdkit_drops_the_second_record_and_the_third_keeps_its_position` (chemistry tier) | ids `three_1`, `three_3`; `molecule_index` 1 and 3; `molecule_count` 3; one error naming the file and record 2; `partial` (today: ids `_1`/`_2`, `errors: []`, `ok`) |
| A22 | EC4, fork 1(a)'s promise "A file with no bad record reads the same as before" | `test_stage24_sdf_records.py::test_a_file_with_no_bad_record_reads_exactly_as_before`, chemistry `::test_a_clean_file_reads_as_it_did_before` | ids `_1.._3`, indexes 1..3, `errors: []`, `ok` |
| A23 | EC4, the other shapes in `.scratch/r11-findings/issues/08` | `::test_a_bad_first_record_leaves_the_others_at_positions_two_and_three`, `::test_two_records_one_of_them_unreadable_keep_the_position_in_the_id` | a bad first record leaves ids `_2`, `_3`; a two-record file with one bad record keeps `two_1` and `molecule_count: 2` rather than becoming a single-molecule file named by the stem |
| A24 | EC4: "An SDF whose every record is unreadable still fails as today (`No valid molecules in …`)." | `::test_a_file_whose_every_record_is_unreadable_still_fails_as_today`, chemistry `::test_a_file_of_only_unreadable_records_still_fails_with_its_message` | nothing prepared, `failed`, an error carrying `No valid molecules in <path>` |
| A25 | EC4 / Q1: the reply's counts agree with what it lists | `::test_the_counts_in_the_reply_match_the_entries` | `successful` 2, `failed` 1, `total_ligands` 2 |
| A26 | EC4: the fixture itself is unreadable to RDKit (so A21 is about the preparer) | `test_stage24_sdf_records_chemistry.py::test_the_builders_bad_record_really_is_unreadable_to_rdkit` | `SDMolSupplier` yields three records, the middle one `None` |
| A27 | EC4: "Contract `ligand-preparer` 1.3.0 documents it." | `test_stage24_records.py::test_each_tightened_contract_publishes_its_new_version_with_a_changelog_row[ligand-preparer-1.3.0]`, `::test_the_ligand_contract_documents_the_record_positions_and_the_unwritten_format` | page version at least 1.3.0, with the 1.3.0 changelog row still naming `molecule_index`; the page says a record RDKit cannot read is reported, that `molecule_index` is a file position, and that a format it cannot write is reported |
| A28 | EC5: "`run_docking`'s result carries the values the dock ran with, after clamping: `exhaustiveness`, `population`, `num_modes` and `energy_range`." | `test_stage24_applied_values.py::test_the_result_carries_the_four_values_after_clamping`, `::test_a_request_inside_the_bounds_is_reported_as_it_was_asked_for`, `::test_a_request_below_the_lower_bound_is_reported_at_the_bound`, `::test_the_applied_values_are_the_ones_written_into_the_runs_parameters_file` | `result["applied"]` holds exactly the four names; far above the bounds it equals the config's maxima, far below its minima, inside the bounds the request; the same numbers appear in `parameters_<run_id>.txt` |
| A29 | EC5: "The bounds (those four and pH) are read from one checked-in config file under `common/`." | `::test_the_bounds_live_in_one_checked_in_config_file_under_common`, `::test_the_runner_keeps_no_copy_of_the_numbers` | `common/docking_bounds.json` is checked in, parses, and names all five parameters; `load_bounds()` carries exactly those five with `low < high`; the runner's four bound constants are gone |
| A30 | EC5's public interface: `DockingBounds.issue(name, value)` | `::test_a_value_inside_the_bounds_is_no_issue_and_one_outside_names_the_bounds` (5 parameters) | `None` at each bound; outside, a message carrying both numbers |
| A31 | EC5: "The GUI form and the CLI refuse an out-of-range pH or exhaustiveness and name the bounds." | `::test_the_form_refuses_an_out_of_range_value_and_names_the_bounds`, `::test_the_form_takes_a_value_at_the_bound`, `::test_the_cli_refuses_an_out_of_range_value_and_names_the_bounds`, `::test_the_cli_accepts_a_value_inside_the_bounds` | the form raises `FormError` on field `pH` / `Exhaustiveness` naming both bounds and takes the limit itself; the CLI's validation refuses the same parameter naming both bounds and accepts a value inside them |
| A32 | EC5: "The saved bundle's metadata records the applied values from the result: `exhaustiveness: 1000` cannot be saved as 1000 for a dock that ran at 64." | `::test_the_saved_bundle_records_the_applied_values`, `::test_a_bundle_of_a_dock_inside_the_bounds_records_the_same_number` | every `exhaustiveness` the metadata carries is the applied value; the requested 1000 appears nowhere; an unclamped run records its own number |
| A33 | EC6: "A dock into an `output_dir` that already holds `<id>_out.pdbqt` from an earlier run, in which Moldina writes no new file, reports that ligand as failed, not with the old poses." | `test_stage24_poses_and_formats.py::test_a_stale_pose_file_is_not_reported_as_this_runs_poses`, `::test_the_same_run_without_a_stale_file_fails_the_same_way` | the ligand fails (`Moldina execution failed for all ligands: LIG: `), the progress file ends `failed`, the old `-1.000` appears in neither, and the stale file is no longer there for the next reader; the same run without the stale file fails identically |
| A34 | EC6: a second dock into a used folder still works | `::test_a_run_that_does_write_poses_reports_its_own` | `ok`, `best_affinity -9.1`, and the pose file no longer holds the earlier run's `-1.000` |
| A35 | EC7: "`convert_docked_poses` with `formats: ["pdbqt"]` reports in its reply that the format was not written. It does not silently write the other three." | `::test_a_request_for_pdbqt_only_is_reported_and_writes_nothing`, `::test_a_mixed_request_writes_what_it_can_and_names_what_it_cannot`, `::test_an_unknown_format_is_named_too` | no `*_poses.*` file for a `pdbqt`-only call, `status` not `ok`, and `pdbqt` named in the reply; a mixed request writes the sdf and names the pdbqt; an unknown name is reported the same way (today all three formats are written silently) |
| A36 | EC7: the formats it can write are unaffected | `::test_the_three_formats_it_can_write_are_unaffected` | `LIG_poses.sdf` written, `status: "ok"`, `sdf_path` in the entry |
| A37 | EC8: "Each contract change … has its changelog row" (envelope 1.3.0, moldina-runner 1.4.0, ligand-preparer 1.3.0, and minor rows for protein-preparer and rcsb-downloader) | `test_stage24_records.py::test_each_tightened_contract_publishes_its_new_version_with_a_changelog_row` (3), `::test_the_two_remaining_pages_get_their_minor_row_for_the_empty_request_rule` (2) | each page stands at the version this stage published it at or above, and that version's own changelog row is there and still describes this stage's change (`declared type`, `applied`, `molecule_index`); the two remaining pages stand at 1.3.0 or above, the version they publish has a changelog row, and the row of 1.3.0, the version that introduced the empty-request rule on both, names it. A later stage's additive change publishes a higher minor version on one of the five pages, which leaves this stage's row — and this promise — intact |
| A38 | EC8: "`python3 tools/check_contracts.py` is clean." | `::test_the_contract_and_ci_guards_stay_green` (and the CI guard) | exit code 0 |
| A39 | EC8: "`docs/adr/0004-contract-tightening-as-a-minor-version.md` records the rule." | `::test_the_contract_tightening_adr_records_the_rule` | the file exists and states the rule (minor version, tightening, a Decision and Consequences) |
| A40 | EC5: `applied` is documented as an additive field | `::test_the_dock_contract_documents_the_applied_values` | the moldina-runner page names `applied` and the four fields |
| A41 | EC8: "the 'no documented client is affected' judgement for each consumer the page lists" | Manual, at the batch's review: read each changed page's Consumers row against its new changelog row (R13 runs the compatibility checks; `/compat-review` for the envelope, as the stage's scope says) | each consumer the page lists is named in the judgement, with the reason it is unaffected |
| A42 | EC2 and EC5's guard: the redocking gate | Manual: `DOCKING_IMAGE_TAG=s24 python3 -m pytest tests/validation -m validation` | the three complexes stay inside the 2.0 Å gate (`docs/benchmarks/redocking.md`), so neither the box check nor the bounds config changed what a real dock does |

## Real-data run (performed by the owner)
On a throwaway stack built from this stage's images, with 1HSG and MK1 fetched through the
stack (the stage's own real-data example):

```
./docker_build.sh --tag s24 --test
python3 tools/stack_harness.py up --tag s24          # prints dockingtest-<id>
DOCKING_IMAGE_TAG=s24 python3 -m pytest tests/acceptance/24 -m docker -p no:cacheprovider
DOCKING_IMAGE_TAG=s24 python3 -m pytest tests/validation -m validation
python3 tools/stack_harness.py down --project dockingtest-<id>
```

Then, in the live GUI against the owner's own stack:
- a dock whose Docking Box is centred 60 Å away from 1HSG is refused before any file appears in
  the Job folder, and the message names the box and the receptor;
- the 1HSG crystal box docks as before, and the result page shows the applied exhaustiveness;
- a saved bundle of a run asked for with `exhaustiveness: 1000` records 64;
- an SDF with one broken record prepares the other records, with their file-position ids, and
  the reply names the broken record.

Expected: the Docker tier is green, the redocking validation stays inside its 2.0 Å gate, and
every refusal above names what is wrong.

## Negative and edge cases
- Wrong types: a string for an `array`, a list for a `string`, a string and a bool for a
  `number`, a bool for an `integer`, a list for an `object` (A1).
- Still accepted: an integer for a `number`, the `any` declaration with every JSON shape, a
  null optional argument, and a fully valid call (A4, A5).
- Both existing `-32602` messages, and a request that breaks the missing-argument rule and the
  type rule at once (A6).
- A box with no receptor atom, a box touching one atom at its face, a receptor whose prepared
  PDB and PDBQT disagree, and a receptor with no prepared PDB beside it (A10–A12).
- An empty request to each of the four Tools; a download of blank tokens only; a dock with no
  ligands; a non-empty dock in which every ligand fails (A14–A17).
- An unreadable record at position 2, at position 1, in a two-record file, and in every record
  of the file (A21–A24).
- A parameter far above its bound, far below it, exactly at it, and inside it (A28–A31).
- A stale pose file with and without a run that writes poses (A33, A34).
- `formats: ["pdbqt"]`, `["pdbqt", "sdf"]`, `["xyz"]` and `["sdf"]` (A35, A36).

## Harness needed
Functions in `tests/harness/` these checks call that do not exist yet; the builder adds them in
the first slice (the first four are named in the stage's public interface).

- `receptor_with_atoms_at(path, coords) -> NamedTuple(pdbqt: str, pdb: str)`: a prepared
  receptor pair — `path` (a PDBQT) and the prepared PDB beside it
  (`services/protein_preparer/naming.prepared_pdb_path`) — each holding one `ATOM` record per
  `(x, y, z)` of *coords*, parent folders created; returns both paths.
- `sdf_with_unreadable_record(path, *, records=3, bad=2) -> Path`: an SDF of *records* records
  at *path*; *bad* is the 1-based position of the record RDKit's `SDMolSupplier` yields `None`
  for (`0`: no bad record, `"all"`: every record). The stand-in reader of
  `tests/service_stubs.py` reports the same record as unreadable, so the host tier and the
  chemistry tier read one file the same way.
- `moldina_runner_writing_nothing(root, stdout) -> MoldinaRunner`: as
  `moldina_runner_printing`, but its process step exits 0 printing *stdout* and writes no pose
  file at all (EC6's "Moldina writes no new file").
- `docking_bounds() -> dict[str, tuple[float, float]]`: the checked-in bounds, read through
  `common/docking_bounds.py`, as `{name: (low, high)}` for the five bounded parameters.
- `form_params(**fields) -> dict`: the Parameters `ui/core/form.collect_form_params` reads from
  a plain `GuiSession` whose form holds *fields* over the defaults (its Docking Box filled, so
  only the field under test can refuse the form); a `FormError` propagates to the caller.
- `cli_parameter_issues(parameters) -> tuple[list[str], str]`: the CLI's own parameter
  validation of a dock Workflow carrying *parameters* — the parameter names it refuses and the
  prompt it shows for them.
- `saved_bundle_metadata(root, *, parameters, applied) -> dict`: a Job folder under *root*
  whose dock Step reported a result carrying *applied* and whose Parameters are *parameters*,
  saved as a results bundle; returns the bundle's `metadata.json` as a document.

## Conflicts with frozen checks
Earlier stages' frozen spec tests this stage's promise contradicts; the owner decides each at
approval (amend the earlier stage, or change this design). A later stage whose promise collides
with *these* checks is recorded under "Amended for a later stage" below.

### Amended for a later stage
- **Stage 27's `seed` bumps `moldina-runner` to 1.5.0** (its "Conflicts with frozen checks"
  item 2). `::test_each_tightened_contract_publishes_its_new_version_with_a_changelog_row`
  asserted the page's header version *equalled* the version this stage published, so every
  later additive change to one of the three pages would need another `/amend-acceptance 24` —
  the fragility R11-23 records. The rows now read the version as "at least" and pin the
  changelog row of **this stage's own** version together with the words that describe this
  stage's change, so the promise ("each contract this stage tightened published a new version
  with a changelog row describing it") is unchanged and the check is green both before and
  after the bump.
- **Stage 28 publishes `protein-preparer` 1.4.0** (finding R14-D5b).
  `::test_the_two_remaining_pages_get_their_minor_row_for_the_empty_request_rule` reads the
  empty-request rule in the row of the version that introduced it (1.3.0 on both pages), not in
  the row of the version the page publishes, so a later version's row need not repeat it. The
  page still has to stand at that version or above, and the version it publishes still has to
  have its own row.
- **Not in conflict, checked** (recorded so Stage 27 keeps it that way): Stage 27 records the
  seed as a top-level result key and not inside `applied`, so
  `test_stage24_applied_values.py::test_the_result_carries_the_four_values_after_clamping`
  keeps its `set(applied) == {exhaustiveness, population, num_modes, energy_range}` as written
  — that set *is* EC5's promise, and a fifth name in `applied` would be a change the owner
  should see. The seed's other three homes are equally safe:
  `parameters_<run_id>.txt` is read for a substring (A28), the progress snapshot only for the
  absence of a stale `-1.000` (A33), and the bundle's metadata only for the numbers under
  `exhaustiveness` (A32).

Confirmed, as the stage file lists them (each follows from an owner decision):
- 12b: `tests/characterization/12b/test_12b_screening_unchanged.py::test_an_empty_ligand_list_raises_today_whatever_the_docstring_says`
  pins `RuntimeError("Moldina execution failed for all ligands: ")` for an empty dock; EC3
  answers `-32000` naming `ligand_paths`. `/amend-acceptance 12b`.
- 3: `tests/characterization/3/test_ligand_preparer_unchanged.py::test_an_unparseable_record_inside_an_sdf_is_skipped_during_parsing`
  pins `errors == []` and the shifted ids; EC4 reports the record and keeps the positions.
  `/amend-acceptance 3`.
- 16: `tests/characterization/16/test_16_requests_unchanged.py::test_a_conversion_of_no_poses_is_a_failed_result`
  pins `{"converted": [], "errors": [], "status": "failed"}`; EC3 adds the one named entry.
  `/amend-acceptance 16`.

Found while writing these checks — all of them are EC2's box check, and the owner has not seen
them yet:
- 16: `tests/acceptance/16/test_stage16_errors_and_logs.py::test_moldina_failing_for_every_ligand_keeps_its_message`
  docks against a receptor file whose whole text is `X\n` (no `ATOM` record). Under EC2 as
  written ("the box contains no ATOM of the receptor") this call is refused with the box
  message instead of `Moldina execution failed for all ligands: L:`. `/amend-acceptance 16`,
  or the narrower rule in gap G1.
- 12b: `tests/acceptance/12b/stage12b_support.py::receptor` (used by `dock`, so by most of
  `tests/acceptance/12b/test_stage12b_engine.py`, `test_stage12b_results.py` and
  `tests/characterization/12b/test_12b_screening_unchanged.py`) writes `ATOM\n` — an `ATOM`
  line with no coordinates, which `common/pdb_geometry` cannot parse. Same question; needs
  `/amend-acceptance 12b` under the strict reading.
- 21: `tests/acceptance/21/stage21_support.py::dock` passes a `receptor.pdbqt` that does not
  exist at all. Same question; `/amend-acceptance 21` under the strict reading.
- 4 and 6b (**a conflict under either reading**): `tests/acceptance/4/stage4_support.py::dock`
  and `tests/characterization/4/char4_support.py` dock the real receptor
  `tests/golden/2/6LU7.receptor.pdbqt` with `center=(1, 2, 3)`, `box_size=(20, 20, 20)`. I
  counted its `ATOM` records inside that box: **zero** (the receptor spans x −51.1…−0.2,
  y −20.6…46.2, z 28.0…88.0). Every docking check of `tests/acceptance/4/`
  (`test_stage4_per_run_files.py`, `test_stage4_stems_and_live_runs.py`,
  `test_stage4_terminal_states.py`, `test_stage4_timeouts.py`),
  `tests/characterization/4/test_moldina_runner_unchanged.py` and
  `tests/characterization/6b/test_6b_status_unchanged.py` would be refused by EC2 before they
  reach what they check. They need `/amend-acceptance 4`, `/amend-acceptance 6b` (a box drawn
  around the receptor would do, but only the owner may move a frozen check).

Checked and **not** in conflict, recorded so the builder keeps them that way:
- `tests/acceptance/13/test_stage13_docker.py::test_an_unauthenticated_tool_call_runs_nothing`
  reads an empty `prepare_ligands` call by the folder it leaves behind, so EC3's refusal still
  creates `output_dir` (pinned here by A20).
- The spec-test probes of Stages 13, 16, 17 and 19 and the port contract suites
  (`tests/contract/13`, `tests/contract/17`) declare every argument `type="any"` and send
  numbers, objects and nulls through them; the orchestrator sends `protein_id: None` with a
  `string` declaration (`services/llm_orchestrator/step_table.py`). EC1 must leave both alone
  (pinned here by A5).

## Gaps in the stage design (reported with a proposed rewording)
- **G1 — EC2 does not say what an unreadable receptor does.** As written it refuses a box that
  holds no `ATOM` of the receptor, which includes a receptor file that is missing, empty or
  holds no parseable `ATOM` record. Proposed: "A receptor whose `ATOM` coordinates cannot be
  read — no file, or no parseable `ATOM` record — is not refused by this check; the call goes
  on as it does today." That keeps Stages 12b, 16 and 21's stand-in receptors (above); Stage 4,
  characterisation 4 and 6b conflict either way. No check here depends on the answer.
- **G2 — EC1 does not say what `null`, and a non-integer `number`, mean.** A5 pins null as
  "absent" for an optional argument, because the orchestrator sends one today. Proposed
  sentence: "A null argument is taken as absent; `3.5` where `integer` is declared is
  `-32602`." The second half is not checked here.
- **G3 — EC3 does not say which list field carries the downloader's one entry** (`errors`, a
  new field, or `failed_ligands`). A14 reads any list field, so either choice passes; the
  contract page must name one.
- **G4 — EC5's "no copy of the numbers is left in code" cannot be checked as written.** A29
  checks it as "the runner's four bound constants are gone, and the clamp, the form and the CLI
  all follow the config file's numbers".
- **G5 — EC8's "no documented client is affected" judgement is prose.** A41 is a manual row at
  the batch's review; nothing executable can judge it.
- **G6 — EC7 does not name the reply field** that reports the format. A35 asserts only that
  some string in the reply names the format and that `status` is not `ok`.
- **G7 — EC5 does not name the metadata field** that carries the applied values. A32 searches
  the metadata for every `exhaustiveness` it holds.

## Not covered
- The real binary: every check here runs against the harness's stand-in process. A real dock is
  the redocking validation (A42) and the owner's real-data run.
- EC2 over the wire: the Docker tier would need a prepared receptor in the stack, so the live
  half of the box refusal is the owner's real-data run, as the stage's "Exit criteria checked
  where" says (`-m docker` covers EC1 and EC3).
- The exact wording of the `-32602` type message ("fixed at approval"): the checks match the
  argument name and the declared type only.
- `integer` against `3.5`, and a numeric string against `number` beyond the one case in A1
  (G2).
- The compatibility review of the five tightened contracts (R13, A41) and the ADR's reasoning
  (A39 checks that it exists and states the rule).
- Whether the GUI page shows the applied values: the GUI tier is out of this stage's scope
  (EC5 stops at the form's bounds and the bundle's metadata).
