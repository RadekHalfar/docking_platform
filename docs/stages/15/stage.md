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

### Detailed design (2026-12-16, against `ce20a8a`)

**Modules.**
- `services/llm_orchestrator/step_table.py` (new): `Step`, `StepContext`, `StepIncomplete`,
  `ServicesListError`, `check_services_list`, the five rows' work functions and `DEFAULT_STEPS`.
- `services/llm_orchestrator/ligand_inputs.py` (new): `LigandAllocation`, `allocate_ligand_inputs`,
  `distinct_ligand_ids`, `downloaded_per_copy`, and `input_renames(allocations) -> list[dict]` (the
  only place `renamed_from` is spelled as a key, EC5). `orchestrator.py` re-imports the names the
  frozen tests import from it (6b, 12b, 13), so no rewire is needed; if ruff's F401 objects, the
  re-imports go in `__all__`.
- `services/llm_orchestrator/workflow_results.py`: gains `merge_results(job_dir, results, services,
  step_names) -> dict` (the locked read-merge-write that is now inline at the end of
  `execute_workflow`; `services_executed` ordered by the table, not `WORKFLOW_STEPS`) and
  `earlier_steps(job_dir) -> set[str]` (a missing, corrupt or unreadable file → empty; Stage 9's
  folder case included).
- `orchestrator.py`: keeps `docking_timeout_seconds`, `_after_failed_dock_call`, `prepared_per_copy`,
  `dock_summary`, `call_tool` (timeout `float`), `normalize_path`, `_copy_local_input`,
  `_copy_allocated`, `_step_print`, `current_job_id`, `workflow_state`. `execute_workflow` becomes:
  check the list (EC3) → make the Job folder → begin the run record → the loop → the end line →
  `merge_results` → end the run record. The loop and the per-Step duties (Stop guard, reload,
  header, report, job-log line, checkpoint, recording) are one private method `_run_steps`; the run
  start and end lines one `_announce_end`.

**Seams.**
- `Step(name, run, upstream=frozenset(), title=None, before_guard=None)`: `title` is the header
  line (`"\n📥 STEP 1: Getting input files..."`), `before_guard(context)` runs when the row is listed
  and the run is not yet cancelled, before the Stop check (the dock row mints the run id and writes
  `current_docking_run.json` there, as today: pinned by A2).
- `StepContext`: `job_dir`, `parameters`, `results`, `tools` (public interface), plus `state` (the
  run's `workflow_state`, mutable), `call_tool`, `normalize_path`, `copy_local_input`,
  `copy_allocated`, `say` (a step-level message), `scratch` (per-run dict for `before_guard` →
  `run`), and `summarise(summary, log_detail=None)` (the ✅/⚠️ line's text; default `"<name>
  completed"`).
- `StepIncomplete(Exception)`: `result`, `stopped: bool`, `message`. A stopped dock raises it with
  `stopped=True` (result kept, not executed, no checkpoint, run cancelled); a preparation naming no
  receptor raises it with `stopped=False` (result kept, run failed with the message). Pinned by A3
  and A4.
- The loop reports each Step from `interpret_step(name, result)` (moved from `_report_step`, EC5);
  the RCSB-skip failure is built from `interpret_step("get_input_files", …).notes` minus the
  `" -- not docked"` suffix, restricted to `failed_ligands` notes, so it reads as A5 pins.

**Build order** (one commit each, `Stage: 15`).
1. `check_services_list` and `ServicesListError`, pure (A10, A11's pure half, A12's pure half,
   A13's pure half), with `Step`/`DEFAULT_STEPS` as placeholders whose work is the current inline
   code's shape. Files: `step_table.py`, `tests/test_step_table.py`. Depends on: nothing.
2. `ligand_inputs.py`: move the allocation helpers and derive `input_renames`; retire
   `_copy_local_inputs` and `_skipped_ligand_lines`. Characterisation 15, 6b, 12b, 13 green.
   Depends on: nothing.
3. The loop and the five rows: `execute_workflow` rewritten over `self.steps`; the merge moved to
   `merge_results`. Characterisation 15 green unchanged; A7–A9, A15, A16. Files: `orchestrator.py`,
   `step_table.py`, `workflow_results.py`, `tests/test_step_table.py`. Depends on: 1, 2.
4. EC3 in `execute_workflow`: `check_services_list(services, earlier_steps(job_dir), self.steps)`
   before anything is made; the merge's NOTE replaced by the check (A11, A13a, A14). Depends on: 3.
5. Types (EC6): fix the 18 mypy errors, `timeout: float`, mypy in pre-commit, CI `types` job
   blocking, baseline 0. Files: as mypy names them, `pyproject.toml`, `.pre-commit-config.yaml`,
   `.github/workflows/ci.yml`. Depends on: 3 (so the new code is typed once).
6. Harness `real_workflow_runs` and its script under `tests/` (A19); `docs/architecture.md`
   names `step_table` and `ligand_inputs`. Depends on: 3.

**Risks.**
- Characterisation pins oddities the loop must reproduce, not tidy: the pointer written before
  the dock's Stop check; a failed protein preparation's result kept but not executed; Step 1's
  status copied from the download (R5-22, left). `before_guard` and `StepIncomplete` carry them.
- The `prepared/` folder is made today whenever either preparation Step is listed, even after a
  Stop. The rows make it themselves, so a run stopped before Step 2 leaves no empty `prepared/`;
  no check pins the folder, and nothing reads an empty one. Recorded as a difference, not hidden.
- `tests/acceptance/6b/test_stage6b_throughout.py` caps broad `except` in `orchestrator.py` at 4;
  the dock row's clean-up `except Exception: …; raise` moves to `step_table.py`, outside that check.
- mypy's 18 errors may include ones outside the orchestrator (`common/`): all are in scope (EC6).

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

## Working notes
- 2026-12-16: approved with the batch; detailed design written.
- Slice 1 done: `check_services_list` takes the table explicitly; the download's exemption is a
  row flag, `Step.rerun_keeps_dependents` (the preparation rows still list `get_input_files`
  upstream, because they do consume it). `DEFAULT_STEPS`, `StepContext` and the default `steps`
  argument come with slice 3.
- Slice 2 done: `ligand_inputs.py` holds the allocation helpers and `input_renames`;
  `orchestrator.py` re-imports them (`noqa: F401`, the frozen tests import them from there);
  `_skipped_ligand_lines` and `_copy_local_inputs` are gone, the RCSB-skip message is built from
  `interpret_step`'s notes.
- Slice 3 done, with slice 4 folded in (the check sits at the top of `execute_workflow`, one line,
  so the loop and the refusal landed together): the five rows' work and the helpers they use
  (`docking_timeout_seconds`, `_after_failed_dock_call`, `prepared_per_copy`, `dock_summary`) live
  in `step_table.py`; `orchestrator.py` re-imports the ones tests import from it. The merge is
  `workflow_results.merge_results`, ordered by the table. `StepContext.results` is a snapshot of
  this run's results when the Step starts (A9). `tests/test_orchestrator_dock_failure.py` patches
  `request_docking_stop` in `step_table` now (my unit test, following the code).
  `execute_workflow` is 87 lines; `orchestrator.py` 399 (was 1017).
- Known differences, not pinned by any check: a run stopped before Step 2 no longer leaves an empty
  `prepared/`; at `VERBOSITY_NORMAL` the logger's per-Step "✅" line is the Step's summary.
- Full host suite run before the commit: everything green except EC6's three config checks (slice 5).
- Slice 5 done: after slice 3, mypy (container, full `requirements.txt`) counted 8 errors, not
  18 (the rewrite removed the rest): `parsed_workflow` untyped (4), two `var-annotated`, the
  protein row's `reasons`, and `MCPTool.to_definition` passing dumps where the model takes
  `MCPToolParameter`s (now the instances: same pydantic class, same `tools/list` output).
  pre-commit's `mypy` hook runs on Python 3.12 (`language_version`; pre-commit's default here is
  3.10) with mypy, the two stub packages and pydantic pinned as in `requirements/`.
- Slice 6 done: `harness.real_workflow_runs` writes the runs to
  `root/real_workflow_runs_input.json` and runs `tests/real_workflow_runs_job.py` in the stack's
  `script-runner`; the script's loop (`run_all`) is host-tested through the fake.
  `docs/architecture.md` names `step_table` and `ligand_inputs`.
- All six slices built. Next action: /close-stage 15 (full host suite, the docker-tier spec
  checks with a stage image tag, the real-data run A19, mutation testing on `step_table.py`).

## Close report

## Acceptance findings

## Delivered
