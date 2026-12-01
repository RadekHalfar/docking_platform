# Stage R1 - Review: Stages 1-3 (Tier 2)

Status: NOT STARTED

Tier: 2 - Covers: Stages 1, 2, 3 - Target range: `stage-1-start` to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the foundations and the two preparation stages before the docking runner is touched: are the chemistry fixes real, is the suite now evidence, and did
`preparation_version` land everywhere a result is written.

## Scope
- In:
  - the exit criteria and spec tests of Stages 1-3
  - correctness, exceptions and test quality over their diff
  - the architecture pass (A7), including the ratchet list
  - the chemistry tier and the GUI tier
  - the new dependencies' licence, maintenance and per-image cost (CF-5), checked against the recorded sizes rather than the stage's claim
  - whether Stage 1's socket guard and throwaway-stack harness really hold: the reviewer runs the default suite with the owner's stack up and inspects the stack afterwards
- Out: redocking quality (Stage 5 measures it); anything Stages 4 onward will change.

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - host tier, GUI tier, chemistry tier, `lint-imports`, ruff, the mypy baseline, and one proven `mutmut` run
- Method: `development_process_rules.md` section 4, with a second-model pass on the chemistry diff.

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
