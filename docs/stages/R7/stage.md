# Stage R7 - Review: Stages 18-19b (Tier 2)

Status: NOT STARTED

Tier: 2 - Covers: Stages 18, 19, 19b - Target range: R6's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check that the build, the installer and the docs work: does a clean checkout really build and install, and do the documents now match the code.

## Scope
- In:
  - the exit criteria and spec tests of Stages 18, 19 and 19b
  - a clean-checkout build reproducing the pinned versions and digests
  - the installer branches exercised as far as this host allows, with everything skipped named rather than covered by a blanket note
  - an independent `docs-auditor` pass over the whole repo
- Out: the last structural stages (R8).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - a clean-checkout build of every image, then the chemistry, GUI and real-docking jobs on those images
  - host tier, ruff, mypy, and mutation testing on the changed files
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
