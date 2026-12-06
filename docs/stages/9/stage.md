# Stage 9 — D3: persisted Job run record

Status: NOT STARTED

Kind: **structural** · Module: M2 · Enables Stage 10; absorbs the archive's
`pending_changed_params` vs `parameters_ran()` item (two sources of truth for "have these
parameters run")

## Goal
Record, per Job, the Revision each completed run actually used, so "which parameters produced
these Poses" is a stored fact instead of a `CORE_PARAMS` over-approximation derived in two places.

## Goal check
Behaviour unchanged: the same Sessions, Reruns, Undos and saves behave as before; only the source
of the "pending changes" answer moves.

## Scope
- In: a run record written by `WorkflowStateManager` at the end of each completed run (job id,
  revision, services executed, outcome, `preparation_version`); `parameters_ran()` and
  `pending_changed_params` derived from it; the Load path seeding from the record instead of the
  over-approximation; a migration-tolerant read for job folders written before this stage.
- Carried in from R3 (`docs/reviews/R3-2026-12-06.md`, owner 2026-12-06), for this stage's design:
  - R3-3 and R3-5: the run record is also written when a run *starts*, and the shared save gate
    (`save_block`) refuses while the latest record has not ended. That closes an interrupted
    Rerun (Ctrl+C, a killed process) leaving the previous `completed` on disk, and a save from
    the other front end during a run. Proposed exit criterion; the Revisit comment is on
    `save_block`.
  - R3-19: `WorkflowStateManager` gains a read-only open (`open_existing`) and
    `discard_if_unstarted`, so `job_cleanup` and `ui/core/sessions` stop re-spelling the Revision
    file layout before the run record becomes a fourth module that knows it.
- Out: unifying the CLI and GUI Session logic (Stage 10); the Workflow runner loop (Stage 15).

## Exit criteria
- Characterisation tests of both front ends (rerun after a change, after a stop, after a failure,
  after a cancel; undo then rerun; the save gate; Load; chained commands) are green before and
  after, unchanged.
- `parameters_ran()` has one implementation reading the run record, and the
  `CORE_PARAMS` over-approximation is deleted.
- An old job folder with no run record still loads: pending changes fall back to today's answer
  and the fallback is covered by a test.
- A Load no longer triggers a full rerun when nothing changed (the archive's symptom), shown on a
  real saved Session.
- `lint-imports` unchanged; no new ratchet exception.
- The run record's shape is written into `docs/contracts/job-folder.md` as a new file in the job
  tree, with its writer, readers and one example (Part 2, CF-7).
- Rollback (P-5.6): the run record is additive — deleting it restores the `CORE_PARAMS` fallback
  path, which this stage keeps and tests, so an old build still reads a folder written by a new one.

## Real-data example
Load one of the owner's existing Sessions (written before this stage) and one created after it:
both list the same Revisions, and the newly created one reports no pending changes right after a
completed run, so Rerun offers nothing to redo.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/9/`
- Characterisation: needed — `tests/characterization/9/`, the both-front-ends Session table on
  temp Jobs (this suite is reused by Stage 10)
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
