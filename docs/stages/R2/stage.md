# Stage R2 - Review: Stages 4-6 (Tier 2)

Status: NOT STARTED

Tier: 2 - Covers: Stages 4, 5, 6 - Target range: R1's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the docking runner, the validation harness and the file-I/O layer together: can any run still end without a terminal state, is the 2.0 A criterion honestly measured,
and does the locking hold under real concurrency.

## Scope
- In:
  - the exit criteria and spec tests of Stages 4-6
  - the concurrency claims re-tested independently: the reviewer writes its own threaded case rather than trusting the stage's
  - the validation harness read for ways it could pass without proving anything (fixture poses, a silently skipped complex, a tolerance that swallows every drift)
  - the architecture pass
- Out: the front ends (R3); ports and contracts (R4, R5).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - one `-m validation` run, with its RMSD and affinity numbers and its wall-clock time quoted (Q1, Q7)
  - host tier, chemistry tier, `lint-imports`, ruff, mypy, and mutation testing on the changed files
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
