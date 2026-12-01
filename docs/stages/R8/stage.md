# Stage R8 - Review: Stages 20-22 (Tier 2)

Status: NOT STARTED

Tier: 2 - Covers: Stages 20, 21, 22 - Target range: R7's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the last structural stages - one Intent module, one Pose table parser, one RCSB port - and the import ratchet at zero.

## Scope
- In:
  - the exit criteria and spec tests of Stages 20-22
  - `.importlinter` confirmed at 0 exceptions, with the architecture pass run against the contracts as they now stand
  - the message-to-Intent table re-run by the reviewer against both front ends
  - the pose parser's golden fixtures read for a rule the old code applied and the new one drops
  - ADR 0001's note on the flat-module decision (CF-11)
- Out: the module gates themselves (R9-R12).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - host tier, GUI tier, chemistry tier, contract tier, `lint-imports`, ruff, mypy, and mutation testing on the changed files
- Method: `development_process_rules.md` section 4.

## Real-data example
none: review stage, no new behaviour.

## Design
### Approach
### Risks and open questions

## Spec tests
None: a review stage has no acceptance folder.

## Close report

## Acceptance findings

## Delivered
