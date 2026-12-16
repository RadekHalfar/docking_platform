# Stage 15 — D2: step-table Workflow runner

Status: IN PROGRESS
Batch: 15 16 17 → review R6
Design approved 2026-12-16 (`/approve-stage 15 16 17`; the planning decisions in "Open defects and triggers" as proposed)

Kind: **structural** · Module: M2 · Absorbs the archive's `execute_workflow()` cancellation-guard
duplication and its `workflow_results.json` merge-staleness item; makes mypy blocking (Q6)

## Goal
Replace the 636-line `execute_workflow` method with a step table driven by one loop, so the Stop
guard, reload, checkpoint and results merge exist once and a sixth Step cannot skip the Stop check.

## Scope
- In: a step table (name, upstream Steps, the Step's work) and one loop that applies the Stop guard,
  the reload, the Step report, the checkpoint and the merge per Step; the five existing Steps
  expressed as table rows; the merge's staleness assumption replaced by a check the code makes.
- Carried in from R3 (R3-23, owner 2026-12-06): `_report_step` becomes a duty of the loop; input
  renames are derived beside the allocation code (`LigandAllocation`, `allocate_ligand_inputs`) and
  not inline in Step 1; the RCSB-skip message is built from `interpret_step` instead of
  `_skipped_ligand_lines`; `_copy_local_inputs` (no production caller) is retired with its
  characterisation rows through /amend-acceptance 6b.
- Folded in at planning: R5-26's type half (`call_tool`'s `timeout` is a `float`, as the port's is).
- Out: new Steps; behaviour changes to any Step (this stage is structural: characterisation stays
  green); Intent recognition (Stage 20).

## Exit criteria
Sharpened at planning (2026-12-16); the numbers are the acceptance checks.
1. **Characterisation first.** `tests/characterization/15/` is written before the refactor and stays
   green unchanged, through `FakeToolServices` with scripted replies shaped like the v1 contract
   examples: a full run; a Stop before each of the five Steps; a stopped dock; a missing receptor;
   mixed local and RCSB inputs with Skipped ligands; a Redock (Rerun of `dock` and `visualize`)
   merged into the first run's results. Each scenario pins the `workflow_results.json` content
   (`services_executed`, the `results` keys and which run each came from, `status`, `errors`), the
   checkpoints written, the run record's `services_executed`, the messages sent to `on_message`, and
   the Tool calls made, in order.
2. **One Stop guard.** A test builds the orchestrator with the default table plus a sixth row whose
   work only records that it ran, and no other code. With the Stop requested during the fifth Step,
   the sixth row's work is not called and the run ends `cancelled`; with no Stop, the sixth row runs
   after `visualize`, its result appears under its name in `workflow_results.json`, its name is in
   `services_executed`, and a checkpoint for it is written.
3. **The merge refuses a stale list.** Over a Job that already has results, `execute_workflow` raises `ServicesListError` (before any Step runs and before
   anything in the Job folder changes) for a services list that names a Step but leaves out a later
   Step that depends on it and holds an earlier result; the message names the list and the Steps
   that would go stale. Dependency for this rule: `prepare_ligands` → `dock`, `prepare_protein` →
   `dock`, `dock` → `visualize`, transitively. The download Step is exempt, because a re-download
   keeps the files of the input kind that did not change (`compute_rerun_steps` leaves
   `prepare_ligands` out of a `protein_id` change by design). A name not in the table is refused
   over any Job, with or without earlier results. Every list that `compute_rerun_steps` returns, for every non-empty subset of the keys
   of `PARAM_INVALIDATION_MAP`, is accepted, and so is any list over a Job with no earlier results
   (the GUI's first run, the box picker's preparation run, an LLM-chosen list) whose names are all
   in the table. A missing or corrupt `workflow_results.json` counts as no earlier results.
   (Reviewer-checked, not testable from outside: the merge is reached from one place.)
4. **Small runner.** `execute_workflow` (signature unchanged) is under 100 lines (counted by `ast`),
   and contains no Step name as a string literal; the five rows of `DEFAULT_STEPS` carry the Steps'
   work.
5. **R3-23's moves.** `_report_step`, `_skipped_ligand_lines` and `_copy_local_inputs` no longer
   exist in `orchestrator.py`; the skipped-ligand message reads as it does today (characterisation);
   the `renamed_from` key is written only beside `allocate_ligand_inputs`. (Reviewer-checked: the
   message is built from `interpret_step`'s notes.)
6. **Types.** mypy over `common/` and `services/llm_orchestrator/` reports 0 errors;
   `[tool.stage-baselines] mypy_errors` is 0; `.pre-commit-config.yaml` runs mypy over those two
   packages; the CI `types` job has no `continue-on-error` and no `|| true`, so an error fails it.
   `WorkflowOrchestrator.call_tool` types `timeout` as `float`.
7. **Architecture.** `lint-imports` passes with the `.importlinter` exception count unchanged or
   smaller.

## Real-data example
A real 6LU7 + 8-ligand Workflow in a throwaway stack: a full run, then a Redock after a Docking box
change (a Redock docks every prepared ligand; nothing selects two of eight), and
the job folder still validates against `job-folder.md` (Stage 14's validator) with both runs'
results present.

Docking is stochastic and seed control is Future Work, so the *merge semantics* (which Steps, rows
and revisions appear, and which run each came from) are compared against the pre-stage behaviour
offline, through the fake, where the comparison can be exact (EC1). The stage text asked for
*recorded* replies; none exist in the repo (checked 2026-12-16), so the characterisation scripts
replies shaped like the v1 contract examples instead. Affinities from the live run are not
expected to match run to run.

## Design
Batch stage: this is the stage's contract (scope, exit criteria, public interface, real-data
example). Its detailed design (slices, seams, files, risks) is written when the stage starts,
against the code as it then is (`/approve-stage` step 4).

### Public interface (used by the acceptance checks)
- `services/llm_orchestrator/step_table.py`
  - `@dataclass(frozen=True) class Step`: `name: str`, `run: Callable[[StepContext], Mapping[str,
    Any]]` (the Step's work; returns its result), `upstream: frozenset[str] = frozenset()` (the Steps
    whose earlier result it consumes, for EC3's rule).
  - `class StepContext`: what a Step's work receives; at least `job_dir: Path`,
    `parameters: Mapping[str, Any]` (reloaded before the Step), `results: Mapping[str, Mapping[str,
    Any]]` (the results of this run so far, by Step name) and `tools: ToolServices`. Further fields
    are the detailed design's.
  - `DEFAULT_STEPS: tuple[Step, ...]`: five rows whose names equal `WORKFLOW_STEPS`, in that order.
  - `class ServicesListError(ValueError)`, with `services: tuple[str, ...]` and
    `stale: tuple[str, ...]`.
  - `check_services_list(services: Sequence[str], earlier: Collection[str], steps: Sequence[Step] =
    DEFAULT_STEPS) -> None`: EC3's rule, raising `ServicesListError`; `earlier` is the names of the
    Steps with a result already in the Job.
- `WorkflowOrchestrator(output_base="./orchestrator_output", *, tools, verbosity=…, on_message=print,
  steps: Sequence[Step] = DEFAULT_STEPS)`: `steps` is new; everything else unchanged.
- `WorkflowOrchestrator.execute_workflow(workflow, job_id=None, state_manager=None, job_name="",
  cancel_event=None) -> dict`: unchanged signature and result; raises `ServicesListError` per EC3.
- Harness: `harness.orchestrator(root, tools, **kwargs)` passes `steps=` through (no change needed);
  new `harness.real_workflow_runs(stack, root, runs) -> Path` runs several `{"services",
  "parameters"}` entries in turn on one Job in the stack's `script-runner`, saving each entry's
  Parameters as the Job's next Revision first, copies the Job folder under `root` and writes each
  call's returned results to `root/real_workflow_runs.json` (signature in `acceptance.md`);
  `harness.fake_tools(handlers)`; Stage 14's job-folder validator in
  `tests/acceptance/14/stage14_support.py` (`problems`, `def_for_job_file`, `json_files`) for the
  real-data check.
- Config files read by EC6: `pyproject.toml`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml`.

### Level check
No A0 trigger: a restructuring inside M2.

### Contract changes
None: `workflow_results.json`, the run record and the checkpoints keep their shape; the refusal in
EC3 is a new exception from an in-process call, not a file or wire change.

### Open defects and triggers
- R5-26 (fires: this stage changes `call_tool`'s signature): **fold in** the `timeout: float` half
  (EC6). Leave the `__init__` export: the frozen acceptance tests of Stages 10, 11 and 12 import
  `_llm_split_command_sequence` from the package.
- R5-20 (fires: this stage touches the orchestrator's tests): **leave**, but new and rewritten tests
  use `FakeToolServices`, not `mock_tools`. Converting all 82 `mock_tools` call sites is its own
  piece of work and would bury the refactor's diff.
- R5-22, Step 1 copies the download's status (fires: the Step's status moves into a table row):
  **leave**. It is a behaviour change that needs a decision about what `partial` means, and this
  stage is characterisation-green.
- R5-23, broad `except Exception` in `call_tool` (`orchestrator.py:315`; the plan's `:307` has
  drifted): **leave**. It logs and re-raises, and narrowing it changes nothing a caller sees.
- R4-13, a Rerun reports an earlier run's preparation warnings as its own (trigger: "Stage 15
  reshapes the runner"): **leave**, re-pointed to an `/approve-fix` after R6. It is a behaviour
  change, and the step table makes the fix a one-row change.
- "The four over-long modules" standards row: `orchestrator.py` shrinks here; no action beyond EC4.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/15/`
- Characterisation: needed — `tests/characterization/15/`, the scenarios of EC1 against the
  tool-call fake
- Port contract suite: not needed (Stage 13's suite applies)
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
