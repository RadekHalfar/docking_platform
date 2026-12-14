# Stage 14 — C4: interchange contracts

Status: IN PROGRESS
Batch: 13 14 → review R5
Design approved 2026-12-14 (`/approve-stage 13 14`; Stage 13 re-approved after its amendment the same day)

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

## Close report

## Acceptance findings

## Delivered
