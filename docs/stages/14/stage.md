# Stage 14 — C4: interchange contracts

Status: DONE (2026-12-15)
Accepted 2026-12-15 (with review R5)
Batch: 13 14 → review R5
Design approved 2026-12-14 (`/approve-stage 13 14`; Stage 13 re-approved after its amendment the same day)
Acceptance amended 2026-12-15: the unknown ligand in the partial-download checks (A8, A9) is `00Z`, which RCSB lacks; `ZZZ` is a real component (6-formyltetrahydropterin)
Re-approved 2026-12-15 (`/approve-stage 14`)
Acceptance amended 2026-12-24: the characterisation row `test_cli_rereads_the_results_after_a_failed_run_and_falls_back_to_an_empty_failed_result` types the box its fake reply holds ("dock MK1 into 1HSG at 1 2 3 with a box of 20 20 20"), because Stage 23 drops a box the user did not type (A25); its assertions are unchanged (`.scratch/stage23-findings/issues/01`, owner, /amend-acceptance 14 12 6b). Status stays DONE.
Acceptance re-frozen 2026-12-24 (`/approve-stage 14 12 6b`)

Kind: **structural** · Module: M1 · Closes: R0-46, CF-6, CF-7, R2-48 · Built as a batch stage with
`/define-contract`'s method (P-5)

## Goal
Assemble the contracts an L3 system owes — the six MCP tools, the authenticated JSON-RPC envelope,
the job-folder tree and the saved bundle — each with a schema, examples and a compatibility policy,
from the result-field sections Stages 2, 3, 4, 9 and 13 already wrote.

## Scope
- In: all seven contract files in Part 2 — `mcp-envelope.md` (including the shared-secret header
  Stage 13 added), `rcsb-downloader.md`, `ligand-preparer.md`, `protein-preparer.md`,
  `moldina-runner.md`, `job-folder.md` and `saved-bundle.md`; executable examples each producer and
  consumer is checked against; completing the `tools/list` `returns` declarations (D-15); the
  required result fields earlier stages added (`preparation_version`, `charges`, `ph_applied`, the
  terminal progress state, the run record).
- Carried in from R3 (R3-20, owner 2026-12-06): one Workflow-results reader
  (`read_results(job_dir, *, strict)` plus typed accessors) that the comparator, the Sessions
  listing, the Step-outcome reader, the save gate, Load and the CLI use, written with
  `job-folder.md`; today seven modules spell `workflow_results.json` with three tolerance policies.
- Carried in at planning: R5's open question R2-20 is answered here: `job-folder.md` takes the
  live-run protocol (`current_docking_run.json`, `STOP_REQUESTED_<run_id>` and the other per-run
  names), which the orchestrator, the GUI and `moldina-runner` share; R2-48 (`note` and the
  multi-molecule fields `ligand-preparer` emits are declared in its schema).
- Out: changing tool behaviour (earlier stages); the compatibility review itself (X1).

## Exit criteria
Sharpened at planning (2026-12-11).
1. **Seven contracts.** `docs/contracts/` holds `mcp-envelope.md`, `rcsb-downloader.md`,
   `ligand-preparer.md`, `protein-preparer.md`, `moldina-runner.md`, `job-folder.md` and
   `saved-bundle.md`, each naming producer, consumers, format, version, location and compatibility
   policy, with no `_template.md` placeholder left. Each has a machine-readable folder
   `contracts/<name>/` with `<name>.v1.schema.json` and at least one request and one response (or,
   for the two file contracts, one file) example under `examples/`, and `python3
   tools/check_contracts.py` passes. The existing pages, schemas and example files keep their paths
   and names; earlier sections change only additively.
2. **Producers checked against their schemas.** On the host tier, every Tool's reply built by its
   real handler with its chemistry or network stubbed validates against its contract; in a
   throwaway stack (`-m docker`), the real reply of each of the six Tools in a real Workflow
   validates.
3. **Consumers checked with the examples.** Each consumer code path (the orchestrator's Step
   readers, `step_outcome`, the comparator, the Results view, Load, the save gate) runs on its
   contract's example payloads without error and reads the values the example holds.
4. **`tools/list` is complete.** All six Tools declare a `returns` map whose top-level field names
   equal the result properties of their contract schema (asserted per Tool through
   `tools/list`).
5. **The job folder, whole.** `job-folder.md` covers `workflow_manifest.json`, `checkpoints/`,
   `workflow_results.json`, `job.log`, `run_record.json`, `docking_box.json` (Jobs from before
   Stage 10), the per-run files (`center_<run_id>.txt`, `parameters_<run_id>.txt`,
   `docking_progress_<run_id>.json`, `STOP_REQUESTED_<run_id>`, the pointer
   `docking_results/current_docking_run.json`, and the fixed-name fallbacks older Jobs have) and
   `docking_results/*_moldina_output.log`, and every other JSON file a Job folder holds
   (`workflow_parameters.json`, `draft_parameters.json`, `workflow_state.json`,
   `downloads/*_download_meta.json`, `prepared/preparation_meta.json`), each with its writer, its readers, its mount-path mapping
   and a schema (JSON files) or a format statement (text files). `saved-bundle.md` covers
   `metadata.json`, `docking_box.json`, the poses and the results snapshot.
6. **Unknown keys are tolerated**, per file: each JSON file of both file contracts with an unknown
   top-level key added is read by every reader named for it exactly as without the key.
7. **One results reader.** The file name `workflow_results.json` is spelled only in
   `services/llm_orchestrator/workflow_results.py` (asserted over product code); every reader calls
   `read_results(job_dir, *, strict)` and every writer names the file through that module; each
   of today's seven readers keeps its current answer on a valid, a missing, a corrupt and an
   unknown-key file (characterisation).
8. **Authentication is a major change.** `mcp-envelope.md` states the `Authorization: Bearer`
   requirement, `/health` being open, every error code with its HTTP status, and that adding or
   removing the authentication requirement is a major version needing a compatibility review.
9. **The docs agree.** `docs/architecture.md` links all seven contracts; `docs/API.md`'s method
   name, header and error table equal `mcp-envelope.md`'s; plan Part 2 names the method `tool_call`.

## Real-data example
A real Workflow in a throwaway stack (1HSG with MK1, prepared and docked): every JSON file in its
job folder validates against `job-folder.md`'s schemas unchanged, a saved bundle from it validates
against `saved-bundle.md`'s, and each Tool's real reply validates against its own contract.

## Design
Batch stage: this is the stage's contract. Its detailed design is written when the stage starts,
against the code Stage 13 leaves (`/approve-stage` step 4).

### Public interface (used by the acceptance checks)
- **Contract files**: `docs/contracts/<name>.md` and `contracts/<name>/<name>.v1.schema.json` plus
  `contracts/<name>/examples/*.json`, for the seven names in EC1. The two file contracts hold one
  schema per file in `$defs`, keyed by the file's name (`$defs.workflow_results`,
  `$defs.run_record`, `$defs.metadata`, …). The Tool contracts use the same layout:
  `$defs.<tool>` for a result and `$defs.<tool>_request` for its arguments; the envelope uses
  `$defs.request` and `$defs.response`. Each example is named `<def>.<case>.json` and the checker
  (`tools/check_contracts.py` learns the naming) validates it against that definition. Every
  schema's root also accepts each of its examples (an `anyOf` over its definitions), because Stages
  2 and 3 validate every example in their folders against the root schema.
- **`returns` maps** list a Tool's top-level result fields only; per-entry fields are described
  inside their list field's value. The names Stages 2 and 3 look for in the service sources
  (`charges`, `ph_applied`, `ph_method`, `repairs`, `preparation_version`) stay in those sources,
  nested, and each preparer keeps exactly its two `returns=` keyword arguments.
- **The results reader**: `services/llm_orchestrator/workflow_results.py`
  - `read_results(job_dir: Path | str, *, strict: bool) -> WorkflowResults | None`: `None` when
    the file is missing; a corrupt file raises `file_io`'s corrupt-file error when `strict`, and
    is logged and read as `None` when not.
  - `WorkflowResults` (frozen): `raw: Mapping[str, Any]`, `job_id: str | None`,
    `status: str | None`, `services_executed: tuple[str, ...]`,
    `step_result(step: str) -> Mapping[str, Any] | None`. Unknown keys stay in `raw`.
  - Today's public readers (`ui.core.sessions.load_workflow_results`,
    `job_comparator.load_job_affinities`, the session readers in `interactive_session`) keep their
    names and answers and call it.
- **`tools/list`**: each Tool's `returns` map, as served.
- **Harness functions**: from Stage 13 (`tool_server`, `orchestrator`, `stack_tool_services`,
  `auth_headers`), plus `harness.contract_schema(name: str) -> dict` (the parsed v1 schema),
  `harness.stubbed_tool_server(service: str, root: Path) -> MCPServer` (the real server class and
  handlers with RCSB HTTP, the chemistry stack and the Moldina binary replaced, Tools registered)
  and `harness.real_workflow(stack, root: Path) -> Path` (runs the real-data Workflow through the
  stack's `HttpToolServices` and returns a host copy of its job folder under `root`).
- Nothing in the code reads a saved bundle's `metadata.json` or `docking_box.json` today, so EC6
  holds for those two through the page's policy and the schema, not a reader.

### Level check
No A0 trigger.

### Contract changes
Authors the seven v1 contracts. Every field the services emit today is declared; none is
removed or retyped, so no producer or consumer changes behaviour. X1 reviews both sides.

### Done stages whose spec tests this stage breaks
None, provided the constraints in EC1 and the reader bullet above hold: Stages 2, 3, 4, 6b, 9, 10
and 12b read the contract pages, schemas and examples by their current paths and phrases (kept);
Stages 6, 6b and 9 call today's results readers (kept, delegating); Stages 3 and 12b count
`returns=` in the service sources (kept as keyword arguments).

### Detailed design (2026-12-14, against the code at `stage-14-start`)
Drift since the design: Stage 13's changes only (the port, the secret, injected settings), which
the design expected; the seven results readers and the `returns=` declarations are where it said.
At start the spec set is 85 failed, 55 passed, 7 errors.

**Slices** (one commit each, footer `Stage: 14`):
1. **Results reader.** `services/llm_orchestrator/workflow_results.py`: `RESULTS_FILE`,
   `results_path(job_dir)`, `read_results(job_dir, *, strict)` over `common.file_io`'s JSON reader,
   and the frozen `WorkflowResults`. The seven modules (`orchestrator.py` (writer),
   `interactive_session.py`, `job_comparator.py`, `ui/core/sessions.py`, `ui/job_history.py`,
   `nlp_orchestrator.py`, `benchmark_docking.py`) name the file through it and keep their
   answers (characterisation 14). A19–A21.
2. **Tool contracts.** Pages, `v1` schemas (`$defs.<tool>`, `$defs.<tool>_request`, root `anyOf`)
   and examples for the four services, written from the handlers' real replies; the
   `<tool>.ok.json` examples form one coherent 1HSG/MK1 run. Each Tool's `returns=` names exactly
   its schema's result properties (nested names stay nested). `tools/check_contracts.py` validates
   `<def>.<case>.json` against `$defs[<def>]`. A1–A7, A10, A15, A4.
3. **Stubbed servers.** Each service object takes its outside world as an optional constructor
   argument, defaulting to today's: `RCSBDownloader(http=…)` (a `requests`-shaped session),
   the preparers' chemistry backend, `MoldinaRunner`'s process runner.
   `harness.stubbed_tool_server(service, root)` builds the real server with fakes for those, and
   `harness.contract_schema(name)` reads a schema; no patching in the harness. A8, A10, A15.
4. **Envelope contract.** `docs/contracts/mcp-envelope.md` with schema and examples (request,
   result, -32004), the error table (code → HTTP statuses) Stage 13's server answers, the
   authentication-is-major policy; `docs/API.md`'s table equal to it; plan Part 2 says `tool_call`
   and names the seven pages; `docs/architecture.md` links them. A22, A23.
5. **File contracts.** `job-folder.md` extended (every file of EC5 with writer, readers, mount
   mapping, schema or format; the live-run protocol and the fixed-name fallbacks) and
   `saved-bundle.md` new, with one `$defs` entry per JSON file and an example each; readers
   tolerate unknown keys (checked per file). A16–A18.
6. **Consumers.** Whatever the consumer checks still need once the examples exist (the Step
   readers, `step_outcome`, the comparator, the Results view, Load, the save gate, the run record,
   the progress reader). A11–A14.
7. **Docker tier.** `harness.real_workflow(stack, root)` (runs 1HSG + MK1 through
   `stack_tool_services`, copies the Job folder out of the stack's volume); the live producer
   checks and the real-data example. A9, A24.

**Seams**: `read_results` and the seven public readers; the stubbed servers through the real
envelope (Flask test client); `tools/list`; `FakeToolServices` answering with the examples; the
checker's CLI; a throwaway stack for the docker tier.

**Risks**: the preparers' chemistry is deep inside their modules, so slice 3's backend seam may
need a small refactor of `LigandPreparer`/`ProteinPreparer` (no behaviour change; the chemistry
tier proves it); Stages 2 and 3 validate every example against the root schema, so each root
stays an `anyOf` of its definitions; a `returns` map that grows changes `tools/list`, which Stages
3 and 12b count by keyword (kept as two `returns=` per preparer); the examples must be real-run
shaped, so they are copied from the stubbed chain and checked against a real run (A24).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/14/`
- Characterisation: needed — `tests/characterization/14/`: each of today's seven
  `workflow_results.json` readers on a valid, missing, corrupt and unknown-key file (EC7)
- Port contract suite: the contract examples in `tests/contract/14/`, run against producers and
  consumers
- Eval set: not needed

## Close report (2026-12-14)

**Delivered:** the platform's seven interchange contracts became complete and checked. Each page in
`docs/contracts/` has a v1 schema and examples under `contracts/<name>/`:
- the four Tool services (all six Tools, requests and results);
- the JSON-RPC envelope (`tools/list`, `tool_call`, the shared secret, every error code with its
  HTTP status);
- the whole Job folder (14 JSON definitions, plus format statements for the text files);
- the saved bundle.

`tools/check_contracts.py` validates each example against the `$defs` entry its file name
names. Every Tool's `tools/list` `returns` map now equals its schema. One reader,
`read_results(job_dir, *, strict)` in `services/llm_orchestrator/workflow_results.py`, replaced
the seven readers of `workflow_results.json`. The servers take their collaborator
(downloader, preparer or runner) as an optional constructor argument, so the host tier runs each
real handler with its network, chemistry or binary stubbed (`tests/service_stubs.py`,
`harness.stubbed_tool_server`). `harness.real_workflow` runs 1HSG with MK1 in a throwaway stack and
copies its Job folder out. `download_structures` now reports `partial` or `failed` when ligands
fail; it used to report `ok`.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `1 failed, 6315 passed, 128 skipped, 153 deselected in 1088.51s`. The one failure is the known Windows save-bundle rename flake (`[WinError 5]` in `job.log`), and the file passes on rerun (57 passed). The two earlier full runs today each failed once the same way, in other save tests: see 2.
- Spec tests, host tier: `tests/acceptance/14 tests/contract/14 tests/characterization/14` → 147
  passed, 14 deselected. Docker and integration tier (`DOCKING_IMAGE_TAG=stage14 … -m "docker or
  integration"`) → 14 passed, 102 deselected (after the amendment). The first run failed
  `test_14_producers_live.py::test_a_real_partial_download_validates`, because its "unknown" ligand
  `ZZZ` is a real chemical component (6-formyltetrahydropterin; chemcomp → 200), so the real
  download was rightly `ok`. The acceptance was amended on 2026-12-15 to `00Z`, which RCSB lacks
  (404). The host tier after the amendment: 102 passed in `tests/contract/14 tests/acceptance/14`.
- Image tiers on `stage14` images: GUI 246 passed · chemistry 231 passed · receptor 108 passed ·
  real dock 2 passed.
- Lint: pre-commit (ruff, gitleaks, import-linter) passed on every commit. Architecture:
  `lint-imports` 8 kept, 0 broken. Types: mypy 18 errors, equal to the baseline (18).
- `python3 tools/check_contracts.py` → `contracts: all valid`.

**Spec files unchanged since approval:** `git diff --stat stage-14-start..HEAD -- tests/acceptance/14 tests/contract/14 tests/characterization/14 docs/stages/14/acceptance.md` → only the recorded amendment `18d2759` (`ZZZ` → `00Z` in `test_14_producers.py`, `test_14_producers_live.py` and row A8).

**Rewires:** none.

**Harness:** `tests/harness/__init__.py` (+38): `stubbed_tool_server`, `contract_schema`,
`real_workflow`. No `harness-ok` line was added; the file keeps Stage 13's three
(`cli_tools`, lines 102, 109, 110).

**Mutation testing:** `tools/mutate.sh --tag stage14` on the design's named seams
(`services/llm_orchestrator/workflow_results.py`: `read_results`, `WorkflowResults.of`,
`step_result`; `tools/check_contracts.py`: `_validator_for`, `_validate`).
- First run: 24 killed, 18 survived in `workflow_results.py`. 233 checker mutants had no tests,
  because the checker's tests loaded it by file path under another module name.
- Killed by new tests: all 18 in `tests/test_workflow_results.py`. Six in
  `tests/test_check_contracts.py`, now imported as `tools.check_contracts`: `$id` kept (2),
  `continue` vs `break` (1), errors sorted by path (3).
- Final: `workflow_results.py` 0 survivors. The named checker functions have 2 survivors, both
  equivalent: dropping `"$schema"` from the kept keys (mutants 14 and 15) changes nothing,
  because the validator class is fixed to Draft 2020-12.
- The checker's older functions (`check`, `main`, `_load`, `_pointer`, `_schemas`; not changed
  by this stage) keep 45 survivors, 186/233 killed over the file. They are left for R5's mutation
  pass.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| The save-bundle rename fails with `WinError 5` now and then on Windows, on overwrite and on a first save | `services/llm_orchestrator/interactive_session.py:202` | 2 failures in the full host runs (`test_save_bundle_overwrite_allowed`, `test_chat_save_needs_a_name_and_defaults_to_all`), both pass on rerun; `job.log` shows the exception | retry the rename on `PermissionError` with a short back-off, as an `/approve-fix` | `.scratch/stage12b-findings/issues/02` (updated) |
| `download_structures` now reports `partial` or `failed`, so the orchestrator's step line reads "(partial)" where it read "(with warnings)" | `services/rcsb_downloader/__init__.py` | spec A-rows; unit tests updated | keep (the contract requires it); mention in the release notes | this report |
| The stub world's search finds MK1 for "indinavir"; real RCSB finds nothing for it (and nothing for "aspirin" today) | `tests/service_stubs.py` `RcsbHttp` | real capture, 2026-12-14 | leave: the stub serves the shape, the real search's recall is RCSB's | this report |
| The preparers' "backend seam" is overridable chemistry methods, with a test subclass in `tests/service_stubs.py`, not a separate backend object | `services/ligand_preparer`, `services/protein_preparer` | design vs build | leave; R5 judges whether a port is worth it (A4: in-process, so no port) | this report |
| `ok` examples are built from the real code with its I/O stubbed, not from a captured live run | `contracts/*/examples/*.ok.json` | slices 2–5 | the live checks (A9, A24) now validate real replies and a real Job folder, so the shapes are proven; leave | this report |
| The checker's older functions keep 45 mutation survivors | `tools/check_contracts.py` | mutation run above | R5 mutation pass | R5 |
| files.rcsb.org served an incomplete TLS chain earlier on 2026-12-14; fixed upstream the same evening | — | `openssl s_client`, `requests` | none (closed) | `.scratch/stage14-findings/issues/01` (closed) |

Slices 2 and 3 were committed together (`7d3bbfe`), because each server file holds both slices'
changes.

**3. Docs updated:** the seven `docs/contracts/*.md` pages (two new, five rewritten or extended),
`docs/API.md` (error table → the envelope's), `docs/architecture.md` (Interchange contracts
section), `docs/plan.md` (Part 2: method `tool_call`; the saved bundle's consumers are people, no
code). Pre-existing drift fixed: plan Part 2's bundle consumers. GLOSSARY: **Interchange
contract**, **Job folder**.

**4. Acceptance run sheet:** every row of `acceptance.md` is executable except the owner's GUI
step in "Real-data run". Agent observations:

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A1–A23 (host tier) | as written per row | 147 passed (acceptance, contract and characterisation, host tier) |
| A9 live producers | each Tool's real reply validates; a partial download names its unknown ligand 8 passed (after the amendment; see 1)
| A24 real data | a real Workflow (1HSG + MK1) in a throwaway stack completes; every JSON file of its Job folder is described by a `job-folder` definition and validates against it; a bundle saved from it validates (`metadata`, `docking_box`) and holds a docked and a converted pose | 3 passed |
| tools/list against the stack | the stack's services declare the same `returns` | 4 passed |
| Owner GUI step | save `s14` from a 1HSG + MK1 run on the live stack; every key in `metadata.json` and `workflow_results.json` is described on its page | not run by the agent (the live stack is the owner's); the same files from the throwaway run validated in A24 |

**5. Real-data example:** `DOCKING_IMAGE_TAG=stage14 python3 -m pytest tests/acceptance/14/test_stage14_real_data.py -m "docker or integration"` (stack `dockingtest-0ae00b8d`, removed afterwards)
```
workflow completed []
status completed  steps ['get_input_files', 'prepare_ligands', 'prepare_protein', 'dock', 'visualize']
MK1 affinities (kcal/mol), best five modes: -8.8, -8.5, -8.5, -8.4, -8.2
Job folder: workflow_manifest.json, workflow_parameters.json, workflow_state.json,
  workflow_results.json, run_record.json, job.log, checkpoints/rev_000001..6,
  downloads/{1HSG.pdb, MK1.sdf, 1HSG_download_meta.json}, prepared/{MK1.pdbqt, MK1_prepared.pdb,
  preparation_meta.json, receptor/1HSG.pdbqt, receptor/1HSG_prepared.pdb},
  docking_results/{current_docking_run.json, docking_progress_4186bcd430d7.json,
  center_/parameters_4186bcd430d7.txt, MK1_out.pdbqt, MK1_moldina_output.log},
  visualization/MK1_poses.{sdf,pdb,mol2}, saved_results/s14_real/{metadata.json, docking_box.json, …}
3 passed
```

**6. Secrets scan:** `gitleaks detect --log-opts="stage-14-start..HEAD"` → no leaks found. The
keyword grep over the diff hits only contract text about the shared secret's header and the
test secret's name; no values. `.gitignore` covers `.env`.

**7. Commits in this stage:**
```
4ec7dd9 docs(issues): the flake's rate, stated as observed
cdfcbf0 docs(issues): the save-bundle rename flake, a third time; severity medium
24196e7 test: read_results' fields and the checker's per-definition validation, by mutation
d01dc88 docs(issues): files.rcsb.org's certificate chain is whole again
695d2b6 docs(glossary): Interchange contract and Job folder
fb338bb fix(contracts): the download examples' unknown ligand is one RCSB lacks
6d1e8eb test(harness): real_workflow runs 1HSG with MK1 in a throwaway stack
290d2f3 docs(issues): the save-bundle rename flake also hits a first save
fe87741 docs(issues): the save-bundle overwrite flake's exception, captured
4cc2b38 docs(contracts): the Job folder and the saved bundle, whole
8f37ef0 docs(contracts): the JSON-RPC envelope contract
2aa5252 docs(issues): files.rcsb.org serves an incomplete certificate chain
7d3bbfe feat(contracts): the four Tool contracts, their returns maps and stubbed servers
d97c003 feat(results): one reader of workflow_results.json
6b96bbb docs(14): detailed design
(plus the close-report commit)
```

## Acceptance findings

## Delivered
the platform's seven interchange contracts became complete and checked. Each page in
`docs/contracts/` has a v1 schema and examples under `contracts/<name>/`:
- the four Tool services (all six Tools, requests and results);
- the JSON-RPC envelope (`tools/list`, `tool_call`, the shared secret, every error code with its
  HTTP status);
- the whole Job folder (14 JSON definitions, plus format statements for the text files);
- the saved bundle.

`tools/check_contracts.py` validates each example against the `$defs` entry its file name
names. Every Tool's `tools/list` `returns` map now equals its schema. One reader,
`read_results(job_dir, *, strict)` in `services/llm_orchestrator/workflow_results.py`, replaced
the seven readers of `workflow_results.json`. The servers take their collaborator
(downloader, preparer or runner) as an optional constructor argument, so the host tier runs each
real handler with its network, chemistry or binary stubbed (`tests/service_stubs.py`,
`harness.stubbed_tool_server`). `harness.real_workflow` runs 1HSG with MK1 in a throwaway stack and
copies its Job folder out. `download_structures` now reports `partial` or `failed` when ligands
fail; it used to report `ok`.
