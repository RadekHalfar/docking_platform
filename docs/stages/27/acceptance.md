# Stage 27 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 27`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 27`).

Criteria are the stage design's exit criteria EC1–EC8 and its public interface. Run (host):

```
python3 -m pytest tests/acceptance/27 -p no:cacheprovider
```

EC7 needs the real binary, so its file runs in the ligand-preparer test image (its header has
the command); everything else is hermetic. No check here needs a stack, a network or Docker.

**Amendment, 2026-12-28 (`/amend-acceptance 27`).** `test_stage27_reproducible_poses.py` (A30-A32)
asked for paths in two work folders, which path confinement (`common/path_confinement.py`, frozen
since Stage 13) refuses: all path arguments of one call must resolve into one work folder, a
first-level folder under a path root. Its `prepared` fixture read from `<tmp>/stage27*/inputs` and
wrote to `<tmp>/stage27*/prepared` (two work folders of servers built with path roots `<tmp>`), and
each dock named a receptor in the module folder with an `output_dir` under the test's own
`tmp_path` (two disjoint trees, which no path root makes one work folder), so every call came back
`-32602 … "must lie in the same work folder as the call's other paths"` and all four checks errored
in the fixture. The file now puts the inputs, the prepared files and every dock's `output_dir`
inside **one** work folder, `<tmp>/stage27*/job`, with the three servers' path root its parent
`<tmp>/stage27*` and each server's cache in a sibling folder of `job`; the docks keep a folder each
(`job/dock_<run>`), so no run reads another's poses. Nothing was loosened: the same four checks,
the same digests, affinities, seeds and recorded files, the same single self-skip ("no Moldina
binary"). Measured after the amendment in `mcp-ligand-preparer-test:s25`: 4 passed.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1: "for both algorithms the built command contains `--seed <n>` with the request's seed" | `test_stage27_seeded_run.py::test_the_binary_is_run_with_the_seed_the_request_names` (2 algorithms) | the one recorded invocation carries `--seed 4242`, and the run is `ok` (today: `run_moldina_docking` has no `seed` keyword) |
| A2 | EC1: "`--energy_range` stays its last flag in Vina mode" | `::test_the_energy_range_stays_the_last_flag_in_vina_mode` | `cmd[-2:] == ["--energy_range", "100.0"]` with `--seed` somewhere before it — the tail `tests/characterization/4` reads |
| A3 | EC1: the same for PSO mode (`tests/test_moldina_runner.py:1426`) | `::test_the_pso_search_flags_stay_the_last_two_in_moldina_mode` | `cmd[-3:] == ["--population", "500", "--search_alg_PSO"]`, `--seed` before them |
| A4 | EC1: "One seed per run reaches every invocation … through `_DockSettings`" | `::test_every_invocation_of_one_run_carries_that_runs_seed` | a two-ligand batch is two invocations, both with the one seed; `successful == 2` |
| A5 | EC1: "co-docked assemblies included, because a co-dock run is a batch of one `_DockUnit`" | `::test_a_co_docked_assembly_is_run_with_the_seed_too` | one invocation, `--seed 4242`, `co_dock: true`, one result entry |
| A6 | EC2: "Every successful run names the seed it used in its result, its progress snapshot and its `parameters_<run_id>.txt`" | `::test_a_run_names_its_seed_in_its_result_its_progress_file_and_its_parameters_file` (2 algorithms) | `result["seed"] == 4242`, the progress file's `seed` is 4242, and the parameters file has `seed = 4242` |
| A7 | The design's risk: "A seed recorded but not honoured would be worse than none" | `::test_the_recorded_seed_is_the_one_the_binary_was_given` | the number in the result, the progress file and the parameters file is the `--seed` value of **every** invocation of that run |
| A8a | EC3: "the runner mints one for any other caller"; EC2: "No run records an absent, null or zero seed" | `::test_a_run_asked_for_without_a_seed_is_given_one_by_the_runner` (2 algorithms) | a dock that names no seed is `ok` and records an integer seed of 1 or above in its result, its progress file and its parameters file, and that is the number on the command line |
| A8b | EC3: the runner mints **per run** | `::test_two_runs_that_name_no_seed_get_different_ones` | two docks that name no seed get different seeds, and those are the two seeds the invocations were given (a constant, or one seed per process or per output folder, fails here) |
| A8c | EC3: "`--seed 0` is never passed"; EC2: no run records a zero seed | `::test_the_binary_is_never_given_the_seed_that_means_choose_one` | a request naming `seed: 0` is either refused naming `seed` or minted over (a recorded seed of 1 or above, in the parameters file too); no recorded invocation carries `--seed 0` — the value the stage measured as not reproducible (runs d and e) |
| A9 | EC2: the seed is "a top-level `seed`, **not** inside `applied`" (which `tests/acceptance/24/test_stage24_applied_values.py` pins by set equality) | `::test_the_seed_is_recorded_beside_the_applied_values_not_inside_them` | `set(result["applied"])` is exactly Stage 24's four names; `result["seed"]` is the seed |
| A10 | EC2: "`center_<run_id>.txt` is byte-unchanged" | `::test_the_box_file_is_byte_for_byte_what_it_was` | the file equals the six `center_*`/`size_*` lines byte for byte (the text `tests/characterization/4` compares) and holds no seed |
| A11 | EC2: the parameters summary changes additively | `::test_the_parameters_file_still_names_what_it_named_before` | `run_id`, `docking_algorithm`, `population` as before, plus `seed` |
| A12 | EC4: "A request may name a seed, and that seed is the one used and recorded" | `::test_a_request_may_name_a_seed_and_that_seed_is_used_and_recorded` (over the real server's `/mcp`) | HTTP 200, no error, `result["seed"] == 4242`, `--seed 4242` on the invocation, and the number in both run files (today: `-32602 Unknown parameter(s): seed`) |
| A13 | EC4 / public interface 1: the argument is optional, and "A request that names none gets one minted by the runner, so every dock of the Tool is reproducible whoever called it" | `::test_a_request_without_a_seed_is_accepted_and_given_a_minted_one` (over `/mcp`, the way any caller but the orchestrator asks) | `ok` with one result for `LIG`, a minted integer seed of 1 or above in the result, the progress file and the parameters file, and that number on the command line |
| A14 | EC2's guard: the seed changes nothing else about the run | `::test_the_box_the_seed_was_docked_in_is_still_the_box_that_was_asked_for` | the invocation's `--receptor` and the box file are the request's receptor and box |
| A15 | EC3: "A request without a seed still gets one: the orchestrator mints it per run" | `test_stage27_minted_seed.py::test_every_dock_the_orchestrator_sends_names_a_seed` | each of three successive Workflow runs of one Job sends a `run_docking` request carrying an integer `seed`, with no seed in the Parameters |
| A16 | EC3: "two runs of one Job get different seeds" | `::test_two_runs_of_one_job_get_different_seeds` | the three runs' seeds are all different |
| A17 | EC3: "no run is sent `seed: 0`" (the stage measured that `--seed 0` is not reproducible) | `::test_no_run_is_sent_the_seed_that_means_the_binary_chooses` | every minted seed is 1 or above |
| A18 | Scope (owner, 2026-12-27): "the seed is minted, not a Parameter … stays out of `workflow_definition.PARAMETERS`, `DEFAULT_PARAMETERS` and both front ends" | `::test_the_seed_is_not_a_parameter_of_the_job` | the dock request carries `seed` while neither `PARAMETERS` nor `DEFAULT_PARAMETERS` names it (so `tests/acceptance/23`'s and `tests/acceptance/26`'s "an LLM reader drops `seed`" checks stand) |
| A19 | EC5: "A saved bundle's `metadata.json` carries the seed of the run it saved" | `::test_a_saved_bundle_records_the_seed_of_the_run_it_saved` | `metadata["seed"] == 4242`, beside an `applied` that still holds exactly Stage 24's four names |
| A20 | EC5's other half: a dock that recorded no seed | `::test_a_bundle_of_a_run_that_recorded_no_seed_claims_none` | the metadata names no seed rather than inventing one |
| A21 | EC6: "The three contracts declare `seed` optional" | `test_stage27_contracts.py::test_each_definition_declares_seed_as_an_optional_number` (`run_docking_request`, `run_docking`, `docking_progress`, `metadata`) | each definition declares `seed` as `integer`/`number`, in no `required` list, and its committed example still validates |
| A22 | EC6: "their examples validate" | `::test_a_document_that_names_a_seed_validates` (same four) | the committed example with `seed` added validates — for `run_docking_request` (the one closed definition) this is exactly what an undeclared `seed` fails |
| A23 | The design: "`$defs.run_docking_request` is the only closed definition" | `::test_the_request_definition_is_still_the_closed_one` | the request keeps `additionalProperties: false`; the result definition stays open |
| A24 | Public interface 1: "integer, 0 or above" | `::test_a_request_seed_below_zero_or_not_whole_is_refused_by_the_schema` | `seed: 0` validates; `-5` and `2.5` do not |
| A25 | Public interface 6: "`moldina-runner` 1.4.0 → 1.5.0, `job-folder` 1.3.0 → 1.4.0, `saved-bundle` 1.2.0 → 1.3.0, each with a changelog row" | `::test_each_changed_contract_publishes_its_new_version_with_a_changelog_row` (3 pages) | each page's Version row is the new version and has a changelog row at it that names the seed |
| A26 | EC6: a reader of the page finds the field | `::test_each_changed_page_states_what_the_seed_is` (3 pages) | each page names `seed` |
| A27 | EC6: "`tools/check_contracts.py` passes" | `::test_the_contract_checker_stays_green` | exit code 0 |
| A28 | Public interface 1: "Declared in `services/moldina_runner/server.py`'s `build_tool_parameters` row" | `::test_run_docking_declares_seed_as_an_optional_argument` | `tools/list` offers `seed`, numeric, not required, with a description |
| A29 | EC6: "every Tool's `tools/list` `returns` still equals its schema's result properties" | `::test_the_returns_map_still_equals_the_contracts_result_properties` | for `run_docking` the two sets are equal and both hold `seed` (Stage 14 checks all six Tools) |
| A30 | EC7: "two runs of identical inputs with one seed produce identical pose files" | `test_stage27_reproducible_poses.py::test_two_runs_of_one_seed_produce_identical_poses` (2 algorithms, `-m image`; both runs dock the module's prepared pair over `/mcp`, each into its own `dock_<run>` folder of the module's one work folder) | both runs are `ok` and record `seed == 42`; the SHA-256 of the two pose files' coordinate lines is equal, and so are their mode affinities (the stage measured a = b and h = i) |
| A31 | EC7: "with different seeds they do not" | `::test_another_seed_searches_differently` (`-m image`, two docks in the same work folder, separate output folders) | both runs are `ok`, the second records `seed == 7`, and seed 42 and seed 7 give different pose digests in the product-default PSO search (the stage measured run c) |
| A32 | EC2 with the real binary | `::test_the_real_run_records_the_seed_in_its_files_too` (`-m image`, one dock in its own folder of the work folder) | `parameters_<run_id>.txt` holds `seed = 42`, the progress file ends `completed` with `seed: 42` |
| A33 | EC8: "A complex whose measurement raises anything is named in the validation report's `errors` with its exception type" | `test_stage27_validation_report.py::test_a_complex_whose_measurement_raises_is_named_in_the_reports_errors` (5 failure types: `ToolCallError`, `ToolUnreachableError`, `ToolRefusedError`, `ReadTimeout`, `ConnectionError`) | nothing escapes `main()`, a report exists, its `errors` name every complex and the exception type, and `main()` returns 1 (today a port error ends the run with no report at all, and a `requests` error — already caught as `OSError` — is recorded without naming its complex) |
| A34 | EC8 with Stage 5's frozen `test_every_complex_was_measured`, which reads each entry's `error` | `::test_each_complex_entry_says_why_it_was_not_measured` (5 types) | the report still covers every complex of the baseline, each entry carrying its own reason |
| A35 | EC8: "the report must always have an `errors` key" | `::test_the_report_always_has_an_errors_key` | a measurement that raises something nobody predicted still leaves the report written so far, and it has an `errors` list (today the key is written only after the last complex) |
| A36 | EC8: the key is there whether or not anything failed | `::test_a_run_in_which_nothing_failed_still_reports_an_empty_errors_list` | `errors == []` and `main()` returns 0 |
| A37 | EC8: "the fixture's 'does not cover' failure shows the container's output tail" | `::test_the_tier_shows_the_containers_output_when_the_report_does_not_cover_a_complex` | the `AssertionError` names the complex **and** carries the measuring container's output (today it holds the report only) |
| A38 | EC8: "`tools/redocking_run.py` keeps zero broad handlers" | Already frozen: `tests/acceptance/6b/test_stage6b_throughout.py::test_no_new_broad_catch_in_a_file_this_stage_changes[tools/redocking_run.py]` | `CEILINGS["tools/redocking_run.py"] = 0`; not duplicated here, and no check above is satisfiable only by `except Exception` |
| A39 | Public interface 5: "The launcher also sends the seed with each repeat and records it per repeat" | Manual, with the real-data run: `DOCKING_IMAGE_TAG=<tag> DOCKING_VALIDATION_REPORT=/tmp/s27-report.json python3 -m pytest tests/validation -m validation`, then `python3 -c "import json;print(json.load(open('/tmp/s27-report.json'))['complexes'][0]['runs'])"` | every complex's `runs.<algorithm>` names one seed per repeat, all different, none 0 |
| A40 | EC7 / the stage's real-data example, through the CLI on a throwaway stack | Manual (below) | the two runs re-docked with one seed leave byte-identical `*_out.pdbqt`, their bundles' `metadata.json` names that seed, and the third run's poses differ |
| A41 | EC7's check has to run somewhere | Manual at close: `python3 tools/tiers.py files real-dock` | the new image file is listed in the `real-dock` tier (`tools/tiers.py`, CI and `docs/DOCKER_DEPLOYMENT.md` together, which `tests/test_tiers_manifest.py` keeps in step), so CI runs the reproducibility check |

## Real-data run (performed by the owner)

The stage's own real-data example, on a throwaway stack built from this stage's images:

```
./docker_build.sh --tag s27 --test
python3 tools/stack_harness.py up --tag s27          # prints dockingtest-<id>
# three CLI runs of the 1HSG + MK1 workflow: run 1 as it comes, runs 2 and 3 re-docked
# with run 1's seed, run 4 with another seed; save a bundle of each
DOCKING_IMAGE_TAG=s27 python3 -m pytest tests/validation -m validation
MOLDINA_PATH=/workspace/Moldina/moldina ... mcp-ligand-preparer-test:s27 \
  python -m pytest tests/acceptance/27/test_stage27_reproducible_poses.py -m image
python3 tools/stack_harness.py down --project dockingtest-<id>
```

Expected: the two runs that were given one seed have byte-identical `*_out.pdbqt` files and
`metadata.json` naming that seed; the run with another seed differs; the validation report names
the seed of every repeat and stays inside the 2.0 Å gate.

## Negative and edge cases

- A request with a seed and one without, in both searches (A1, A8a, A12, A13).
- Two ligands in one batch, and a co-docked assembly: one seed, every invocation (A4, A5).
- `seed: 0` (the binary's own "choose one"): accepted by the schema, never minted, never passed
  (A8c, A17, A24).
- Two docks of the Tool that name no seed, one after the other (A8b).
- A seed below zero and a non-integer seed: refused by the schema (A24).
- A measurement that raises a port error, a refusal, a timeout, a connection error, and
  something nobody predicted (A33–A35).
- A validation run in which nothing failed, and one in which every complex failed (A33, A36).
- A report that covers no complex at all (A37).
- A bundle of a dock that recorded no seed (A20).

## Harness needed

Functions in `tests/harness/` these checks call that do not exist yet; the builder adds them in
the first slice. The stage design names only `fake_tools`, `orchestrator`, `bridge` and the
`tests/service_stubs.py` moldina stub, which do not reach the argv, the minting or the bundle.

- `moldina_recording(root, *, stdout=None, poses=None) -> MoldinaRecording`: as
  `moldina_runner_printing(root, stdout, poses=poses)` (the real runner, its process step the
  stand-in that writes poses and prints the mode table; the defaults the stand-in's own), with
  two more fields:
  - `runner`: that `MoldinaRunner`;
  - `server`: the real `MoldinaRunnerServer` serving it, Tools registered, `TEST_SECRET`, path
    roots `(root.parent,)`, as `stubbed_tool_server` builds one;
  - `commands`: the full argv of each invocation, in call order (EC1 is about the flag the
    binary is given, and nothing on disk records it).
- `dock_requests(root, *, runs=2, parameters=None) -> list[dict]`: the `run_docking` arguments
  of each of *runs* successive Workflow runs of one Job under *root*, driven through
  `harness.orchestrator` on `harness.fake_tools` with contract-shaped replies (the `World` of
  `tests/characterization/15/char15_support.py` does this already), *parameters* over the
  defaults. One entry per run, in run order.
- `saved_bundle_metadata(root, *, parameters, applied, seed=None)`: the existing function gains
  `seed`, the top-level seed the dock Step's result reported (absent from the result when
  `None`), so EC5 can be read off a bundle of a seeded run. The default keeps Stage 24's A32
  calling as it does.

EC7 needs no new function, after the 2026-12-28 amendment either: it builds the two preparers and
the runner with `harness.tool_server(service, <cache folder>, path_roots=(str(root),))` — the
existing keyword — and calls their Tools over `/mcp`, every path argument inside the one work
folder `root / "job"`. No harness change could have made the frozen layout pass: the two trees it
named share no work folder whatever path roots are given.

## Conflicts with frozen checks

Earlier stages' frozen spec tests this stage's promise contradicts; the owner decides each at
approval (amend the earlier stage, or change this design).

Confirmed, as the stage file lists them (each follows from an owner decision):

1. `tests/characterization/4/test_moldina_runner_unchanged.py::test_the_pso_command_carries_population_and_the_search_flag`
   asserts the **whole argv list**, so A1–A3's `--seed` breaks it. `/amend-acceptance 4`.
2. `tests/acceptance/24/test_stage24_records.py` pins `moldina-runner` at `1.4.0` in its
   `VERSIONS` table; A25 requires 1.5.0. `/amend-acceptance 24`.
3. `tests/acceptance/10/test_stage10_front_ends.py::test_the_same_commands_leave_the_same_files_in_both_front_ends`
   compares a CLI bundle's whole `metadata.json` with a GUI one, popping only `job_id` and
   `timestamp`; A19's minted seed differs between them. `/amend-acceptance 10` (owner,
   2026-12-27: the check ignores the seed as it already ignores those two).

Found while writing these checks:

4. `tests/acceptance/23/test_stage23_structure.py::test_the_plan_has_a_future_work_row_for_a_recorded_docking_seed`
   requires the plan's Future Work to keep a row naming the seed (`seed` with `R10-14` or
   `record`). Stage 27 **is** R10-14. The row had left Future Work with the batch's planning
   commit `06ca9a6`, so the check was red on `main` before this stage built anything; the row has
   since been restored, pointing at Stage 27, and the suite is green again. The conflict returns
   when the stage closes and the row goes for good: `/amend-acceptance 23` is deferred to this
   stage's close, the owner's call then.

Checked and **not** in conflict, recorded so the builder keeps them that way:

- `tests/acceptance/23/test_stage23_parameters.py::…[seed]` and
  `tests/acceptance/26/test_stage26_clarification.py` both require an LLM reader to **drop** a
  `seed` key and `PARAMETERS` not to hold one. The seed is minted, never a Parameter, so both
  stand (pinned here by A18).
- `tests/acceptance/5/test_stage5_baseline_and_harness.py::test_the_benchmark_note_explains_the_two_measured_properties_the_gates_rest_on`
  requires the words `repeat`, `stochastic`, `6w63`, `rank` in `docs/benchmarks/redocking.md`.
  The stage corrects that page's "stochastic and seedless": the search is still stochastic, so
  the corrected prose must keep the word `stochastic`.
- `tests/characterization/12b/test_12b_screening_unchanged.py` and
  `tests/acceptance/12b/stage12b_support.py` read the command line by flag (`"--x" in command`,
  the values after `--ligand` up to the next `--`), so a flag inserted before `--energy_range`
  leaves them green.
- `tests/characterization/10/test_10_session_rules_unchanged.py:314` and
  `tests/acceptance/4/test_stage4_per_run_files.py:396` read the bundle metadata's and the
  progress file's keys as a **superset**, so both take the new field.
- `tests/characterization/4/test_moldina_runner_unchanged.py::test_vina_mode_leaves_the_pso_lines_out_of_the_parameter_summary`
  asserts `"population" not in params`: the folded-in `cpu` guard and the new `seed` line must
  not introduce that word in Vina mode.
- `tests/contract/14/test_14_producers.py` validates each Tool's real reply against its schema
  and refuses a top-level field the schema does not declare, so the result's `seed` has to be
  declared (A21) in the same slice that adds it.

## Gaps in the stage design (reported with a proposed rewording)

G1 (what a run with no seed records) was closed in the stage file after these checks were
written — the runner mints one for any caller — and the checks it covers are now A8a–A8c, A13
and the tightened EC2 row. G2–G8 were answered in the stage file too, in the words each row
proposes; they are kept here as the record of what these checks assume, and no check contradicts
the answers.

- **G2 — EC8's "raises anything" cannot be met with zero broad handlers.** EC8 and the ceiling
  of 0 in `tests/acceptance/6b` pull against each other: only `except Exception` catches
  *anything*. A33 therefore names the five types a Tool call really raises
  (`common/tool_port`'s three and `requests`' two), and A35 pins the weaker guarantee for
  everything else: whatever escapes, the report on disk still has its `errors` key. Proposed:
  "A complex whose measurement raises any error of the Tool-call layer (`ToolCallError` and its
  subclasses, `requests.RequestException`) or of the measurement itself is named in the report's
  `errors` with its exception type and its PDB id; the report always has an `errors` key, so a
  reader of a run that died another way still reads it."
- **G3 — the design's "a `ToolCallError` from a hung call" is not what a hung call raises.**
  `tools/redocking_run.py` calls `call_mcp_tool` without `wrap_connection_errors`, so a timeout
  is a `requests.exceptions.ReadTimeout`, which the current `except (…, OSError)` already
  catches (`requests.RequestException` subclasses `OSError`). The real gap is a JSON-RPC error
  reply (`ToolRefusedError`) and the port's other errors. A33 covers both families, and the
  builder may close it either by widening the tuple or by passing
  `wrap_connection_errors=True`.
- **G4 — EC8 does not say that `errors` names the complex.** "named in the validation report's
  `errors`" is read here as: the entry holds the PDB id as well as the type (today the launcher
  appends the exception's own message, which for a port error names no complex). A33 asserts
  both.
- **G5 — EC7 does not name the pose comparison.** A30 and A31 compare the SHA-256 of the pose
  file's `ATOM`/`HETATM` lines, as the stage's own fork table did, and the mode affinities; not
  the measured numbers, which are this machine's.
- **G6 — EC7's different-seed half is asserted for PSO only.** The stage measured a different
  seed changing the poses in the product-default PSO search (run c); it measured no
  different-seed Vina pair, and a tiny receptor at exhaustiveness 1 could plausibly converge to
  one pose from several seeds. A31 therefore covers PSO. Proposed: add "in the product-default
  PSO search" to EC7's second clause, or have the stage measure a Vina pair too.
- **G7 — EC6 does not name which definitions gain `seed`.** A21 reads them from the places the
  public interface records the seed: `run_docking_request`, `run_docking`, `docking_progress`
  and `metadata`.
- **G8 — nothing in the stage says where EC7's image check runs.** The `real-dock` tier
  (`tools/tiers.py`) lists `tests/test_real_docking.py` only, so a new `image`-marked file is
  never run by CI until it is added there, in CI and in `docs/DOCKER_DEPLOYMENT.md` together
  (A41).

## Not covered

- The real binary outside EC7: every hermetic check runs against the stand-in process step. A
  real seeded dock is A30–A32, the redocking validation (A39) and the owner's real-data run.
- The seed over the wire: there is no Docker-tier check here. The deployed service's `seed`
  argument is the owner's real-data run (A40) and R14's compatibility review of
  `moldina-runner` 1.5.0.
- Re-docking a saved bundle from its metadata (the goal's "can be re-docked from its metadata"):
  the stage records the seed; nothing reads a bundle back (the `saved-bundle` page's Consumers
  row), so this is the owner's manual run (A40).
- The launcher's per-repeat seed (public interface 5): no hermetic check reaches it —
  `measure()` needs RDKit and the four services — so A39 is a manual row on the validation run.
- Whether the GUI or the CLI shows the seed: out of scope (the seed is not a Parameter, A18).
- Whether a request that names `seed: 0` is refused or minted over: the exit criteria require
  only that nothing passes `--seed 0` and that no run records a zero seed, and A8c asserts both
  whichever way the builder answers it.
- The exact wording of the contract pages' seed prose and of the launcher's error entries: A26
  and A33 match the field name, the PDB id and the exception type only.
- `_PROGRESS_REPLACE_RETRY_SECONDS` and the `cpu` line of the parameters summary (the stage's
  folded-in Future Work rows): no exit criterion names them; A11 pins only that the summary
  keeps the lines earlier stages read.
