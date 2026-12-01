# Stage 6 — B1: file I/O and Revision allocation

Status: NOT STARTED

Kind: **defect** · Module: M2 · Closes: R0-4, R0-11, R0-12, R0-15, R0-19
(`.scratch/r0-baseline/issues/03-stage-b-session-and-state-integrity.md`)

## Goal
A corrupt, concurrent or interrupted write must never lose Revision history: tell "missing" apart
from "corrupt", make the lock and the atomic write actually safe, and allocate a Revision and write
its files in one locked section.

## Scope
- In: `common/file_io` — `load_json_dict`'s three cases (missing → `None`, unreadable and corrupt →
  typed error), `FileLock`'s stale-lock busy loop, its ownership token and break-by-rename,
  `atomic_write_json`'s fixed temp name and leaked descriptor;
  `services/llm_orchestrator/workflow_state_manager` — refusing to overwrite an unreadable manifest,
  and one locked section covering the diff, the manifest update and both writes; coordinate and
  box-size validation at both ends (parser and moldina runner).
- Out: the orchestrator's input copying, config bounds and tolerant readers (Stage 6b); GUI guards
  (Stage 7); CLI gates (Stage 8); the Job run record (Stage 9).

## Exit criteria
- A corrupt manifest raises a typed error and the existing checkpoint and history survive: after the
  attempt, `workflow_manifest.json` and `checkpoints/` are byte-identical to before.
- A missing file still reads as `None`, distinguishably from corrupt and from unreadable (three
  separate tests).
- `FileLock` honours its `timeout` when unlinking a stale lock fails (no busy loop; the attempt
  count is bounded in the test), and two waiters that both see one stale lock cannot both hold it —
  the break is by rename and `release()` checks its token before unlinking.
- Two concurrent writers cannot leave "latest" and the manifest disagreeing (a threaded test over a
  real temp job folder, repeated enough times to be meaningful), and no `*.tmp` file survives a
  failed dump.
- `[-5, 0, 1]`, NaN, inf, a bool and a 2-element list are refused by the parser *and* by the moldina
  runner, before any `output_dir` is created.
- Characterisation tests over `file_io` and `workflow_state_manager` stay green.

## Real-data example
On a real job folder with three Revisions: truncate `workflow_manifest.json`, then open the Session
— both front ends report a corrupt manifest, nothing is overwritten, and after the file is restored
all three Revisions are still listed.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/6/`
- Characterisation: needed — `tests/characterization/6/` over `common/file_io` and
  `workflow_state_manager`, excluding the named defects
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
