# Stage R6 - Review: Stages 15-17 (Tier 2)

Status: NOT STARTED

Tier: 2 - Covers: Stages 15, 16, 17 - Target range: R5's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the step-table runner and the security stages: did the rewrite preserve every Stop, checkpoint and merge, and can a credential or a path still escape (Q5).

## Scope
- In:
  - the exit criteria and spec tests of Stages 15-17
  - the reviewer's own probes: a foreign Host header, crafted `tools/call` paths with and without a valid secret, a scan of the rendered Settings page and its websocket frames, hostile markdown in an id, an upload name and an error body
  - the sixth-row test (a new Step inherits the Stop guard) re-run by the reviewer
  - a security pass over the whole repo, not only the diff, since these stages changed paths and mounts
  - mypy now blocking on `common/` and `services/llm_orchestrator/` (Q6)
- Out: supply chain, the installer and the docs (R7).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - one full real Workflow plus a Redock in a throwaway stack
  - host tier, GUI tier, contract tier, `lint-imports`, ruff, blocking mypy, and mutation testing on the changed files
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
