# Stage R10 - Review: M3 front ends (Tier 3)

Status: IN PROGRESS (opened 2026-12-22)

Tier: 3 - Module gate for M3 front ends:
`ui/`, `ui/core/`, `ui_nice/`, `nlp_orchestrator.py`.
Covers every stage that touched it: 7, 8, 10, 16, 20. Target: the module's whole path at `stage-R10-start` (`14ee781`); the review's commits `14ee781..HEAD`.

## Goal
The module's acceptance gate: re-verify that every earlier review's findings about this module
still hold against the finished code, and that the module works end to end as a whole.

It also carries the hand review that import-linter cannot do for `nlp_orchestrator.py` (CF-9).

## Scope
- In:
  - M3's views and core, the Session and Intent modules as the front ends use them
  - the save and run gates, the Comparison cross-version warning, the settings surface after Stage 16
  - a hand review of `nlp_orchestrator.py`'s imports and remaining responsibilities, on top of Stage 10's allow-list proxy
  - every R1-R8 finding that named these files, re-checked
  - a headless browser pass over the real GUI
- Out: orchestrator internals (R9), tool services (R11), installer and tooling (R12).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner; a clean pass is
  reported as clean (G5).
- Every earlier finding touching this module re-verified against the finished module, each marked
  holds / fixed / superseded.
- Q3 demonstrated by the reviewer: the shared command table run against both front ends with identical outcomes and identical files on disk.
- `nlp_orchestrator.py`'s remaining responsibilities listed, with anything that is still a Session rule reported as a finding.
- Mutation testing on this module's changed files, with surviving mutants listed.
- The module declared done, or the remaining gaps named as stages in the plan.
- Method: `development_process_rules.md` section 4, Tier 3, with a second-model pass.

## Real-data example
One real Session driven through the GUI in a headless browser and the same Session driven through the CLI: identical Revisions and identical saved bundle contents.

## Design
### Approach
### Risks and open questions

## Spec tests
None: a review stage has no acceptance folder.

## Close report

## Acceptance findings

## Delivered
