# Stage R4 - Review: Stages 9-11 (Tier 2)

Status: NOT STARTED

Tier: 2 - Covers: Stages 9, 10, 11 - Target range: R3's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the run record, the unified Session module and the LLM port: did the CLI and GUI drift really end, does the port earn its interface (A7 deletion test), and do job
folders written before Stage 9 still load.

## Scope
- In:
  - the exit criteria and spec tests of Stages 9-11
  - the swappable fitness test run by the reviewer (swap the whole app to the fake, end to end), not quoted from the stage
  - the deletion test on the port and the fake
  - old job folders from before Stage 9 confirmed still loadable
  - the ratchet list and the LLM common-denominator ADR
- Out: the tool-call port and the contracts (R5).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - the LLM contract suite against the fake and against the local Ollama; a paid provider only if the owner asks (Q7)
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
