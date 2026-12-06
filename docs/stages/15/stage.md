# Stage 15 — D2: step-table Workflow runner

Status: NOT STARTED

Kind: **structural** · Module: M2 · Absorbs the archive's `execute_workflow()` cancellation-guard
duplication and its `workflow_results.json` merge-staleness item; makes mypy blocking (Q6)

## Goal
Replace the 550-line `execute_workflow` method with a step table driven by one loop, so the Stop
guard, reload, checkpoint and results merge exist once and a sixth Step cannot skip the Stop check.

## Scope
- In: a step table (name, service, inputs, outputs, invalidation) and one loop that applies the
  Stop guard, the checkpoint, the reload and the merge per Step; the five existing Steps expressed
  as table rows; the merge's staleness assumption made explicit now that a services list can come
  from somewhere other than `compute_rerun_steps`.
- Carried in from R3 (R3-23, owner 2026-12-06): `_report_step` becomes a duty of the step table;
  input renames are derived on the allocation module; the RCSB-skip message is built from
  `interpret_step` instead of `_skipped_ligand_lines`; `_copy_local_inputs` (no production
  caller) is retired with its characterisation row through /amend-acceptance 6b.
- Out: new Steps; the tool-call port (Stage 13, a prerequisite); Intent recognition (Stage 20).

## Exit criteria
- Characterisation tests written first and green unchanged: a full run; Stop before each of the
  five Steps; a stopped dock; a missing receptor; mixed local and RCSB inputs with Skipped
  ligands; a Redock merge.
- The Stop check exists once: a test adds a sixth table row with no extra code and the Stop still
  applies to it.
- The results merge is reached from one place. A services list not produced by
  `compute_rerun_steps` is refused with a message naming the unexpected list, rather than merging on
  an assumption the code cannot check (the branch is chosen, not left as "either/or").
- `execute_workflow` is under 100 lines and its per-Step duties are visible in the table.
- `lint-imports` unchanged or smaller; mypy on `common/` and `services/llm_orchestrator/` becomes
  **blocking** in pre-commit and CI, with the Stage 1 baseline reduced to zero on those two
  packages (Q6; the stage's design says how much of that is mechanical annotation).

## Real-data example
A real 6LU7 + 8-ligand Workflow in a throwaway stack: a full run, then a Redock of two ligands, and
the job folder still validates against `job-folder.md` with both runs' results present.

Docking is stochastic and seed control is Future Work, so the *merge semantics* — which steps,
rows and revisions appear and which run each came from — are compared against the pre-stage
behaviour by replaying a **recorded** Moldina log and recorded tool replies through the fake, where
the comparison can be exact. Affinities from the live run are not expected to match run to run.

## Design
### Approach
### Public interface (used by the acceptance checks)
### Slices, ports and adapters touched (A4 category for each dependency)
### Level check (does this stage fire an A0 trigger?)
### Data shapes and contract changes
### Files
### Test seams (unit, contract/integration, live, evals)
### Dependencies added (with reasons)
### Risks and open questions

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/15/`
- Characterisation: needed — `tests/characterization/15/`, the seven scenarios above against the
  tool-call fake
- Port contract suite: not needed (Stage 13's suite applies)
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
