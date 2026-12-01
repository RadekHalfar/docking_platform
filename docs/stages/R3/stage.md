# Stage R3 - Review: Stages 6b-8 (Tier 2)

Status: NOT STARTED

Tier: 2 - Covers: Stages 6b, 7, 8 - Target range: R2's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the input, GUI and CLI guards before the Session logic is unified: is there any remaining path where what runs differs from what is shown or saved (Q2).

## Scope
- In:
  - the exit criteria and spec tests of Stages 6b-8
  - the CLI and GUI save-gate table read for the real sequences it does not cover
  - a hand review of `nlp_orchestrator.py`, which import-linter cannot see (CF-9)
  - the architecture pass
- Out: the unified Session module itself (R4 covers Stage 10).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - one real Session sequence driven through both front ends by the reviewer, comparing the outcome and the files on disk
  - host tier, GUI tier, `lint-imports`, ruff, mypy, and mutation testing on the changed files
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
