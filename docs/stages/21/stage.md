# Stage 21 — D7: one Pose table parser

Status: NOT STARTED

Kind: **structural** · Module: M1 · Covers the pose-table parsing in
`services/moldina_runner/__init__.py:816-924` (the R0 report's refactoring-candidate table, row 10:
"one Pose table parser — one Affinity rule with golden fixtures")

## Goal
One parser for Moldina's pose table, with golden fixtures, so one Affinity rule decides what a
mode line means instead of several near-copies.

## Scope
- In: the pose/mode table parsing paths in `moldina_runner` merged into one parser with golden
  fixtures (normal output, zero modes, truncated table, Vina-mode output, locale oddities);
  `convert_docked_poses`' reading of the same table where it duplicates the rule.
- Out: the docking run flow and its terminal states (Stage 4); result schema changes (Stage 14's
  contract stays as written).

## Exit criteria
- One parser function is the only place a mode line becomes an Affinity; the near-copies are gone.
- Golden fixtures cover normal output, zero modes, a truncated table and Vina-mode output; each
  fixture's expected parse is committed.
- Characterisation tests over the current parsing results on real logs stay green byte for byte.
- `run_docking` and `convert_docked_poses` agree on every fixture (asserted).
- The log format stays within `docs/contracts/job-folder.md`'s description of
  `docking_results/*_moldina_output.log`, or the contract is updated in this stage and the change is
  listed for the next compatibility check.

## Real-data example
The owner's existing `*_moldina_output.log` files from a real batch parse to the same affinities
as before this stage, compared row by row against the pre-stage output.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/21/`
- Characterisation: needed — `tests/characterization/21/`, real Moldina logs with their current
  parsed output
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
