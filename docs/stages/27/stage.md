# Stage 27 - a dock can be reproduced (defect)

Status: IN PROGRESS
Batch: 26 27 28 → review R14
Design approved 2026-12-28 (`/approve-stage 26 27 28`; no owner notes, no stop-after)
Acceptance amended 2026-12-28: EC7's file (A30-A32) named paths in two work folders, which path
confinement refuses, so all four of its checks errored in their fixture; its calls now keep one
work folder per run. Nothing loosened, and EC7 is measured: 4 passed with the real binary.
Acceptance re-frozen 2026-12-28

## Goal
Every dock records the seed it ran with, so the same inputs give the same Poses and a saved bundle
can be re-docked from its metadata.

## Scope
- In:
  - R10-14: docking is unseeded and no seed is recorded. The orchestrator mints a seed per run, the
    runner passes it to the binary, and the result, `docking_progress_<run_id>.json`,
    `parameters_<run_id>.txt` and the saved bundle's `metadata.json` record it (owner, 2026-12-27).
  - `.scratch/stage17-findings/issues/02`: `tools/redocking_run.py` catches only
    `MeasurementFailed`, `RedockingSetupError`, `LookupError` and `OSError` per complex
    (`:268-273`), so a complex that fails any other way ends the run with a report that has no
    `errors` key at all; and the validation fixture prints the container's output only when no
    report exists (`tests/validation/test_redocking.py:96-99,112-116`). Cheap in files this stage
    opens. A hung call is **not** the hole: the launcher calls `call_mcp_tool` without
    `wrap_connection_errors`, so a read timeout arrives as a `requests.RequestException`, which
    subclasses `OSError` and is already caught. The hole is a JSON-RPC error reply
    (`ToolRefusedError`) and the tool port's other typed errors.
- Out: a caller-supplied seed in the GUI form and the CLI parameters (rejected, owner 2026-12-27:
  the seed is minted, not a Parameter, so it stays out of `workflow_definition.PARAMETERS`,
  `DEFAULT_PARAMETERS` and both front ends); the other Vina-only options (`--scoring`,
  `--min_rmsd`, `--max_evals`), which stay Future Work; the WSL launcher split (R11-8).

## The fork, settled by measurement
**Both searches honour `--seed`, and the binary never reveals the seed it chose itself**, so the
seed must be minted by us and passed in. Measured on 2026-12-27 against the committed binary
(`Moldina/moldina`, which reports `AutoDock Vina aea4fd5-mod`) in `mcp-ligand-preparer-test:r13`,
docking the committed `tests/fixtures/benzene.sdf` into `tests/fixtures/mini_protein.pdb` at centre
(6, 12, 18), box 40x40x40, three modes, comparing the SHA-256 of the output PDBQT's coordinate
lines:

| Run | Mode | cpu / exhaustiveness | Seed | Affinities (kcal/mol) | Poses digest |
|---|---|---|---|---|---|
| a | PSO | 2 / 1 | 42 | -0.403, -0.402, -0.394 | `849c5bd6ea79ebc8` |
| b | PSO | 2 / 1 | 42 | -0.403, -0.402, -0.394 | `849c5bd6ea79ebc8` |
| c | PSO | 2 / 1 | 7 | -0.406, -0.402, -0.400 | `bcc3a908700ea754` |
| d | PSO | 2 / 1 | 0 | -0.404, -0.396, -0.370 | `e418050f931b491d` |
| e | PSO | 2 / 1 | 0 | -0.400, -0.399, -0.399 | `6147639f4446b1a3` |
| f, g | PSO, population 50 | 8 / 8 | 42 | -0.432, -0.405, -0.403 | `756c73e472cb33a7` (both) |
| h, i | Vina | 8 / 8 | 42 | -0.456, -0.456, -0.456 | `b97b8485ef4b913f` (both) |

- `--seed` is a global `Misc` option of the binary (`--seed arg (=0)`), not a Vina-only one;
  `--search_alg_PSO` with `--population arg (=50)` selects the product default. So the plan's
  "Vina-only options" row never covered it.
- Equal seeds reproduce the poses exactly (a = b, f = g, h = i) and a different seed changes them
  (c), in **both** searches and at a real cpu count and exhaustiveness, so thread scheduling does
  not break determinism.
- `--seed 0`, which is what the binary uses when nothing is passed — today's behaviour — is *not*
  reproducible (d != e): 0 means "choose one".
- The binary prints no seed at `--verbosity 1`, which is what the runner uses. Stage 3's design note
  that Moldina "logs a fresh random seed each run" does not hold for this invocation, so recording
  the binary's own choice was never an option; minting is the only route to R10-14, which is what
  the owner decided on 2026-12-27.
- The probe ran on the fallback receptor (the ligand-preparer image has no pdb2pqr), which does not
  affect the comparison: every run docked the same receptor file.

## Public interface
1. **The `run_docking` request gains an optional `seed`** (integer, 0 or above). A request that
   names none gets one minted by the runner, so every dock of the Tool is reproducible whoever
   called it, and `--seed 0` — the binary's "choose one" — is never sent. Declared in
   `services/moldina_runner/server.py`'s `build_tool_parameters` row and forwarded by the handler.

2. **`_build_docking_command` gains a keyword with a default**
   (`services/moldina_runner/__init__.py:157-195`):

   ```python
   def _build_docking_command(..., energy_range: float, seed: Optional[int] = None) -> List[str]:
   ```

   `--seed <n>` is inserted **before** `--energy_range`, not appended: the tail assertions
   `cmd[-2:] == ["--energy_range", "100.0"]` (characterisation 4, Vina) and
   `cmd[-3:] == ["--population", "300", "--search_alg_PSO"]` (`tests/test_moldina_runner.py:1426`)
   then stay green. One seed per run reaches every invocation through `_DockSettings`, co-docked
   assemblies included, because a co-dock run is a batch of one `_DockUnit`.

3. **The seed is recorded in four places**, each additive:
   - the batch result (`_run_claimed`, `:1136-1156`) — a top-level `seed`, **not** inside `applied`,
     which `tests/acceptance/24/test_stage24_applied_values.py:67` pins by set equality;
   - `docking_progress_<run_id>.json` (`_DockingProgress._write_snapshot`, `:447-464`);
   - `parameters_<run_id>.txt` as a `seed = <n>` line (`:1007-1025`) — the box file
     `center_<run_id>.txt` is **not** touched (characterisation 4 compares it byte-exactly);
   - the saved bundle's `metadata.json` (`interactive_session._write_bundle_contents:453-471`),
     beside `applied` (owner, 2026-12-27).

4. **`step_table.mint_docking_run` mints it** beside the run id
   (`services/llm_orchestrator/step_table.py:412-420`): `context.scratch["docking_seed"]`, sent in
   the dock request at `:460-476`. The seed is therefore not a Parameter and does not enter
   `workflow_definition.PARAMETERS`, the GUI form or the CLI prompts.

5. **`tools/redocking_run.py`** records every complex's failure: the `except` tuple at `:270` gains
   `ToolCallError` and the other types a hung or malformed call raises, `report["errors"]` is
   seeded empty at `:256-262` so it exists in every written report, and
   `tests/validation/test_redocking.py:112-116` includes `measured["output"]`'s tail when the report
   does not cover a complex. **Not** `except Exception`:
   `tests/acceptance/6b/test_stage6b_throughout.py` pins `CEILINGS["tools/redocking_run.py"] = 0`
   broad handlers. The launcher also sends the seed with each repeat and records it per repeat.

6. **Contract versions**: `moldina-runner` 1.4.0 → 1.5.0, `job-folder` 1.3.0 → 1.4.0,
   `saved-bundle` 1.2.0 → 1.3.0, each with a changelog row. The schema properties are **optional**:
   `$defs.run_docking_request` is the only closed definition (`additionalProperties: false`), so
   `seed` must be declared there or a request example naming it fails validation.

### Harness functions the spec tests use
- `tests/harness/__init__.py::fake_tools`, `orchestrator`, `bridge` for the orchestrator-side rows.
- `tests/service_stubs.py`'s moldina stub overrides `_run_process` only, so a minted seed flows
  through the stubbed runner into the result and the bundle unchanged.
- `tests/acceptance/5/stage5_support.py::read_report`, `report_run` for the launcher's report shape.
- **Three the builder adds** (nothing on disk records the command line, so EC1 is otherwise
  unreachable): `moldina_recording(root, *, stdout=None, poses=None)`, returning the stand-in
  runner, the real server over it and the argv of every invocation; `dock_requests(root, *, runs=2,
  parameters=None)`, the `run_docking` arguments of successive Workflow runs of one Job; and a
  `seed=` keyword on the existing `saved_bundle_metadata`, defaulted so Stage 24's rows stay green.

## Exit criteria
1. **EC1** The binary is run with the seed: for both algorithms the built command contains
   `--seed <n>` with the request's seed, and `--energy_range` stays its last flag in Vina mode.
2. **EC2** Every successful run names the seed it used in its result, its progress snapshot and its
   `parameters_<run_id>.txt`, and the recorded seed is the one the binary was given;
   `center_<run_id>.txt` is byte-unchanged. No run records an absent, null or zero seed.
3. **EC3** A request without a seed still gets one: the orchestrator mints it per run and the runner
   mints one for any other caller, two runs of one Job get different seeds, and `--seed 0` is never
   passed.
4. **EC4** A request may name a seed, and that seed is the one used and recorded.
5. **EC5** A saved bundle's `metadata.json` carries the seed of the run it saved.
6. **EC6** `seed` is declared optional in the four definitions that carry it
   (`run_docking_request`, `run_docking`, the job folder's `docking_progress`, the bundle's
   `metadata`), their examples validate, `tools/check_contracts.py` passes, and every Tool's
   `tools/list` `returns` still equals its schema's result properties.
7. **EC7** Reproducibility, measured with the real binary: two runs of identical inputs with one
   seed produce pose files whose `ATOM`/`HETATM` lines have the same SHA-256, in both searches; with
   a different seed the PSO digest changes.
8. **EC8** A complex that fails is named in the validation report's `errors` **with its PDB id and
   its exception type**, for each of the failure types a Tool call really raises (the port's typed
   errors included); the report on disk always has an `errors` key, whatever escapes; and the
   fixture's "does not cover" failure shows the container's output tail.
   `tools/redocking_run.py` keeps its zero broad handlers, so "anything" is the named set, not
   `except Exception`.

## Real-data example
A throwaway stack (`tools/stack_harness.py up`), the 1HSG + MK1 workflow docked three times from
the CLI: twice with the seed of the first run passed back in, once with another seed. The two
seeded runs' `*_out.pdbqt` files are byte-identical and their `metadata.json` names that seed; the
third differs. Then one `-m validation` run, whose report names the seed of every repeat.

## Open defects and triggers
| Item | Where | Recommendation |
|---|---|---|
| Future Work: `parameters_<run_id>.txt` records a `cpu` that PSO ignores | `services/moldina_runner/__init__.py:1018` (unconditional, while `population` and `search_alg_PSO` are already guarded) | **Fold in** (1 line + ~3 of doc). The stage writes the `seed` line into this exact block |
| Future Work: `_PROGRESS_REPLACE_RETRY_SECONDS = 2.0` duplicates `common/file_io`'s default | `services/moldina_runner/__init__.py:347-349,358`; `tests/test_moldina_runner.py:1546` patches it | **Fold in** (~5 lines). `_write_docking_progress` is where the seed joins the payload |
| Future Work: a progress file left at `running` by a killed container | `services/moldina_runner/__init__.py:450-460` | **Leave**. The field is cheap but the reader-side staleness rule is not, and a half-fix (a pid nobody reads) is worse than the documented gap |
| `.scratch/stage12b-findings/issues/04`: an assembly names a log file where a single ligand names None | `services/moldina_runner/__init__.py:1184-1187`; `docs/contracts/moldina-runner.md:73` | **Leave**. `_build_unit_result` is open, but both branches collide with a frozen assertion (characterisation 4:118 and 12b:97 require `log_path is None` for a single ligand), and the contract calls the field optional |
| R12-35: the validation gate's `BOX_TOLERANCE_A` and `ECHO_FLOOR_A` live in code | `tools/redocking_run.py:57`, `tools/redocking.py:149` | **Leave**. Moving them needs the Stage 5 gates re-run, which the plan row already names as its cost |
| R12-41: `tools/redocking_run.py` has its own URL table and re-reads the secret per call | `tools/redocking_run.py:50-55,134-208` | **Leave** (30-50 lines, every call site in `measure()`); the stage touches only the exception handling and the seed argument |
| R11-8: the Windows/WSL launcher split | `services/moldina_runner/__init__.py:533-701,813-815` | **Leave**. `_run_process` is open, but the row's own caveat holds: it needs the runner's tests rewritten and an owner decision on WSL mode's future |

## Risks
- The seed makes two runs of one Job differ only by a number that is now recorded; anything that
  compares two runs' artefacts byte-for-byte will see it. The known case is the GUI-vs-CLI bundle
  parity check, handled by the amendment below; the acceptance author looks for others.
- `docs/benchmarks/redocking.md:76` and `tests/validation/test_redocking.py:15-18` both state that
  the search is "stochastic and seedless". Both become false; the stage corrects the prose, and the
  gate itself stays a best-of-three of **unseeded-equivalent** runs (each repeat gets its own minted
  seed), so the recorded miss rate keeps its meaning.
- A seed recorded but not honoured would be worse than none. EC1 pins the flag and EC7 measures the
  poses, in both modes.

## Conflicts with frozen checks
1. `tests/characterization/4/test_moldina_runner_unchanged.py::test_the_pso_command_carries_population_and_the_search_flag`
   asserts the **whole argv list**, so any new flag breaks it → `/amend-acceptance 4`.
2. `tests/acceptance/24/test_stage24_records.py` pins `moldina-runner` at `1.4.0` in its `VERSIONS`
   table; an additive change makes it 1.5.0 → `/amend-acceptance 24`.
3. `tests/acceptance/10/test_stage10_front_ends.py::test_the_same_commands_leave_the_same_files_in_both_front_ends`
   compares a CLI bundle's whole `metadata.json` with a GUI one, popping only `job_id` and
   `timestamp`; a minted seed differs between them → `/amend-acceptance 10` (owner, 2026-12-27:
   the seed goes into `metadata.json`, and the check ignores it as it already ignores those two).
4. `tests/acceptance/23/test_stage23_structure.py::test_the_plan_has_a_future_work_row_for_a_recorded_docking_seed`
   requires the plan's Future Work to keep a row naming the seed and R10-14. Stage 27 **is** R10-14,
   so that row is restored for now, pointing at this stage, and goes when the stage closes →
   `/amend-acceptance 23` then (or the row stays and the check keeps its meaning).

### Build obligations outside the spec folders
`tests/acceptance/27/test_stage27_reproducible_poses.py` is `image`-marked, and the `real-dock`
tier lists `tests/test_real_docking.py` alone, so CI never runs it until the builder adds it to
`tools/tiers.py`, the CI job and `docs/DOCKER_DEPLOYMENT.md` in one change — three places that
frozen Stage 25 checks compare.

## Spec tests this stage needs
- **Acceptance** `tests/acceptance/27/`: EC1-EC8, with EC7's reproducibility check marked `image`
  (it needs the real binary) and the launcher rows hermetic.
- **Characterisation**: none of its own; the runner's current behaviour is recorded in
  characterisation 4 and 12b, and amendment 1 above updates the one row the new flag changes.

## Detailed design (2026-12-28)
Written against the code at `stage-27-start`. Nothing this stage opens has moved since the batch's
design commit: Stage 26 changed `nlp_orchestrator.py`, `box_numbers.py` and a new config file only,
so every line reference above still points where it did.

### What the code does today
- `_build_docking_command` (`services/moldina_runner/__init__.py:157-195`) takes keyword-only
  `algorithm, cpu, population, exhaustiveness, num_modes, energy_range` and ends with
  `--energy_range <n>`, plus `--population <n> --search_alg_PSO` in PSO mode. No seed.
- `run_moldina_docking` (`:826-966`) validates, clamps, builds `_DockSettings` (`:262-276`,
  frozen, ten fields) and calls `_run_claimed`; the one invocation per `_DockUnit` is built at
  `:751-756` from `settings`.
- The run's three records: the batch result (`:1135-1156`, with `applied` built from
  `APPLIED_PARAMS`), the progress snapshot (`_DockingProgress._write_snapshot:447-464`, a fixed
  payload of six keys plus an optional `error`) and `parameters_<run_id>.txt` (`:1005-1025`,
  `key = value` lines; `cpu` written unconditionally, `population` and `search_alg_PSO` guarded by
  the algorithm).
- The Tool declares fifteen arguments (`server.py:137-152`, `build_tool_parameters` rows) and its
  handler repeats them as keywords (`:51-67`); the request definition is the only closed one.
- `step_table.mint_docking_run` (`:412-420`) mints `docking_run_id` into `context.scratch`; the
  dock request is built at `:454-476` and names fifteen arguments.
- `interactive_session._write_bundle_contents` (`:453-471`) writes `metadata.json` with `applied`
  taken from `_applied_parameters`.
- `tools/redocking_run.py`: `measure` sends one `run_docking` per repeat (`:186-194`) and records
  `rmsd`, `rmsd_best_mode`, `affinities`, `seconds`, `settings` per algorithm (`:220-226`);
  `main` catches four exception types per complex (`:270`) and writes `report["errors"]` only
  after the loop (`:276`).

### Build order
Each slice is one commit, test-first, footer `Stage: 27`. The order is: the harness the checks
need, then the seed down the runner (command line, then records), then its callers, then the
contracts, then the validation launcher. Slices 2-4 are what EC1-EC3 measure, so they come before
anything that reads the recorded seed.

1. **The three harness additions** (`tests/harness/__init__.py`; the spec's 19 errors are all the
   missing fixture). `moldina_recording(root, *, stdout=None, poses=None)` returning
   `.runner`, `.server` and `.commands`: the stand-in runner of `service_stubs.stub_moldina_runner`
   (which overrides `_run_process` only, so everything else is the real runner) with the argv of
   every invocation recorded, and a real `MoldinaRunnerServer` built over that runner
   (`runner=` is already a constructor argument, `server.py:37`). `dock_requests(root, *, runs=2,
   parameters=None)`: the `run_docking` arguments of successive Workflow runs of one Job, through
   `fake_tools`. A `seed=` keyword on `saved_bundle_metadata`, defaulted so Stage 24's rows stay
   green. Harness rules (P-1.10): no assertions, no branches on test state; anything kept needs
   `# harness-ok: <reason>`.
   Files: `tests/harness/__init__.py`, `tests/service_stubs.py` (only if the stand-in needs the
   argv hook). Depends on: nothing.
2. **`--seed` on the command line** (EC1; A1-A5). `_build_docking_command` gains
   `seed: Optional[int] = None`, inserted **before** `--energy_range` so both tails stay as the
   frozen checks read them (`cmd[-2:]` in Vina, `cmd[-3:]` in PSO); `_DockSettings` gains `seed:
   int`; the invocation at `:751` passes `seed=settings.seed`. One seed per run therefore reaches
   every unit, co-docked assemblies included (a co-dock run is a batch of one `_DockUnit`).
   Files: `services/moldina_runner/__init__.py`, `tests/test_moldina_runner.py`. Depends on: 1.
3. **Minting, and the three records** (EC2, EC3, EC4; A6-A11, A14). `run_moldina_docking` gains
   `seed: Optional[int] = None` and mints one when the caller names none or names 0 — `--seed 0`
   is the binary's "choose one", which the stage measured as not reproducible, so it is never
   passed on. The minted value comes from `secrets.randbelow` over a checked-in range, so two runs
   of one process differ (A8b). The seed is written to: the batch result as a top-level `seed`
   (never into `applied`, which Stage 24 pins by set equality), the progress payload, and
   `parameters_<run_id>.txt` as a `seed = <n>` line inside the same block; `center_<run_id>.txt` is
   not touched. Fold-in here: the `cpu` line becomes guarded by the algorithm, as `population` and
   `search_alg_PSO` already are (Future Work: PSO ignores `cpu`).
   Files: `services/moldina_runner/__init__.py`, `tests/test_moldina_runner.py`. Depends on: 2.
4. **The Tool argument** (EC4; A12, A13, A24, A28, A29). A `("seed", "number", "...")` row in
   `build_tool_parameters` and a `seed: int | None = None` keyword on the handler, forwarded. The
   schema's `minimum: 0` and `type: integer` do the refusing of `-5` and `2.5` (A24), so the
   handler needs no check of its own.
   Files: `services/moldina_runner/server.py`, `tests/test_mcp_contract.py`. Depends on: 3.
5. **The orchestrator mints per run** (EC3; A15-A18). `mint_docking_run` mints
   `context.scratch["docking_seed"]` beside the run id; `dock` sends it. The seed stays out of
   `workflow_definition.PARAMETERS` and `DEFAULT_PARAMETERS` (owner, 2026-12-27), so the LLM
   readers still drop it (Stage 23's and Stage 26's rows).
   Files: `services/llm_orchestrator/step_table.py`, `tests/test_step_table.py`. Depends on: 4.
6. **The saved bundle** (EC5; A19, A20). `_write_bundle_contents` reads the dock result's `seed`
   and writes it beside `applied`; a run that recorded none claims none.
   Files: `services/llm_orchestrator/interactive_session.py`, `tests/test_interactive_session.py`
   (or the bundle's own unit file). Depends on: 3.
7. **The three contracts** (EC6; A21-A23, A25-A27). `seed` declared in
   `$defs.run_docking_request`, `$defs.run_docking`, the job folder's `docking_progress` and the
   bundle's `metadata`, each `integer`, `minimum: 0`, in no `required` list; the committed examples
   gain it; the pages go to 1.5.0 / 1.4.0 / 1.3.0 with a changelog row each; `server.py`'s nested
   `returns` map gains it.
   Files: `contracts/moldina-runner/*.schema.json`, `contracts/job-folder/*`,
   `contracts/saved-bundle/*`, their `examples/`, `docs/contracts/*.md`,
   `services/moldina_runner/server.py`, `tests/fixtures/contracts/` (consumer copies, through
   `tools/check_contracts.py`). Depends on: 3, 4, 6.
8. **The validation launcher** (EC8; A33-A37). `report["errors"] = []` seeded before the loop and
   updated per complex, so a report on disk always has the key; the `except` tuple gains the tool
   port's typed errors (`ToolCallError`, `ToolUnreachableError`, `ToolRefusedError`) beside the
   four it has, each recorded with the complex's PDB id and the exception type; the fixture's "does
   not cover" assertion carries `measured["output"]`'s tail. **Not** `except Exception`: Stage 6b
   freezes `CEILINGS["tools/redocking_run.py"] = 0`. The launcher also sends a seed per repeat and
   records them in `runs.<algorithm>.seeds` (A39).
   Files: `tools/redocking_run.py`, `tests/validation/test_redocking.py`,
   `docs/benchmarks/redocking.md` (its "stochastic and seedless" prose becomes false).
   Depends on: 4.
9. **The reproducibility check reaches CI** (A41). `tests/acceptance/27/test_stage27_reproducible_poses.py`
   is `image`-marked and the `real-dock` tier lists `tests/test_real_docking.py` alone, so the file
   joins `tools/tiers.py`, the CI job and `docs/DOCKER_DEPLOYMENT.md` in one change — three places
   frozen Stage 25 checks compare.
   Files: `tools/tiers.py`, `.github/workflows/ci.yml`, `docs/DOCKER_DEPLOYMENT.md`, `CLAUDE.md`.
   Depends on: 2 (the flag must exist before the image tier runs).

### Seams the checks drive
- `harness.moldina_recording(...).commands` — the argv of every invocation; nothing on disk records
  a command line, so EC1 is unreachable without it.
- `run_moldina_docking(..., seed=)` and the `/mcp` envelope (`dock_over_the_envelope`), for a
  caller that names a seed and one that does not.
- The three files a run leaves: `result["seed"]`, `progress_file`, `parameters_file`,
  `config_file` (byte-compared).
- `harness.dock_requests` — the `run_docking` arguments the orchestrator sends, per run.
- `redocking_run.main()` over a stand-in `measure` (`run_launcher`), the launcher's only hermetic
  seam.

## Working notes
- 2026-12-28 — Stage 26 CLOSED; batch continues. Drift check for 27: clean.
- Baseline at `stage-27-start`: `tests/acceptance/27` → 30 failed, 8 passed, 4 deselected
  (`-m image`), 19 errors (every error is the missing `harness.moldina_recording`).
- 2026-12-28 — all nine slices built, one commit each, host tier green after slice 1 (9135 passed).
  `tests/acceptance/27` on the host: 53 passed, 4 deselected (`-m image`).
- Decided while building (no owner call needed): the minting rule has one home,
  `common/docking_seed.new_seed` (never 0, a signed 32-bit integer), which both the runner and the
  orchestrator mint from; the runner cannot be imported by the orchestrator, and the design's
  "checked-in range" is that module's `MAX_SEED`. `_DockSettings.seed` is `Optional[int]` rather
  than `int`: `_build_docking_command` keeps the same option for a caller with no seed to pass,
  and the runner always sets one.
- Slice 7 (the contracts) was split: moldina-runner's two definitions landed with slice 4, because
  the result's new field reddens `tests/contract/14` until the schema declares it; job-folder and
  saved-bundle landed with slice 6.
- `harness.saved_bundle_metadata` writes one bundle per call under one root, and a second save of
  the same name does not rewrite the first bundle's metadata: a check of several seeds needs one
  `tmp_path` per case (`tests/test_saved_bundle_applied.py` is parametrized for that reason).
- 2026-12-28 — tiers measured at tag `s25`: chemistry 254 passed, receptor 108 passed, GUI 297
  passed. Real dock: `tests/test_real_docking.py` 2 passed, EC7's own file 4 errors (below).
- 2026-12-28 — **EC7 is blocked by a frozen check that cannot pass as written.**
  `tests/acceptance/27/test_stage27_reproducible_poses.py` breaks path confinement
  (`common/path_confinement.py`, frozen since Stage 13): its `prepared` fixture reads from
  `<tmp>/stage27X/inputs` and writes to `<tmp>/stage27X/prepared`, which are two work folders of
  the preparer servers the harness builds, and `_dock` names a receptor under the module folder
  with an `output_dir` under the test's own `tmp_path`, so no single work folder holds both. Both
  calls are refused with `-32602 "must lie in the same work folder as the call's other paths"`.
  No harness change can fix it: `_dock` passes its own `path_roots`, and the two trees share no
  work folder whatever the roots are. Owner, 2026-12-28: amend the acceptance (chosen over a
  rewire and over closing with EC7 unmeasured), so the file's calls keep one work folder per run.
- 2026-12-28 — full host tier: 4 failed, 9210 passed. One was mine and is fixed in the working
  tree (two runner files had been rewritten with CRLF while `.gitattributes` marks them
  `text eol=lf`; re-checked out, the committed content was already LF, and
  `tests/acceptance/18` is green again). The other three are **two frozen checks the design did
  not list**, both of the same family as the Stage 10 conflict the owner already decided — a
  minted number now differs where a whole request or call dict is compared:
  `tests/acceptance/12b/test_stage12b_front_ends.py::test_the_cli_and_the_gui_send_the_same_run_docking_request`
  (it already pops `output_dir` and `run_id`) and
  `tests/characterization/13/test_13_step_calls_unchanged.py`'s two whole-call checks (their
  `_without_run_id` already strips the run id). Both need `/amend-acceptance 12b 13`.
- 2026-12-28 — the amendment landed (`/amend-acceptance 27`): the `acceptance-author` rewrote
  `test_stage27_reproducible_poses.py` so the inputs, the prepared files and every dock's
  `output_dir` sit in one work folder, `<tmp>/stage27*/job`, with the three servers' path root its
  parent. The four checks are unchanged in strictness and one assertion was added (a dock's output
  folder must not exist yet). **EC7 measured** in `mcp-ligand-preparer-test:s25`: 4 passed, both
  searches reproducing on one seed and PSO differing on another. `tests/acceptance/27` on the
  host: 57 passed, 4 deselected.
- 2026-12-28 — Stages 12b and 13 amended as well (`/amend-acceptance 12b 13`), both done stages,
  both committed: the front-end parity check sets the minted seed aside beside `output_dir` and
  `run_id`, and the two whole-call characterisation checks take it out beside `run_id` and assert
  its shape. Nothing loosened beyond the seed's value in each, and both gained assertions. Measured
  together: 559 passed, 2 skipped (stages 12b, 13 and 18's folders). They need no code of their
  own — Stage 27's slices are what they test — and wait for `/approve-stage 12b 13`.
- 2026-12-28 — `/approve-stage 27`: the amended checks are frozen again and the stage is back to
  IN PROGRESS. The build is complete.
- Current slice: none. Next action: /close-stage 27.
