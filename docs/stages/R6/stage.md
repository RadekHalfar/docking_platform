# Stage R6 - Review: Stages 15-17 (Tier 2)

Status: IN PROGRESS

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
Planned with the batch (2026-12-16); the method is section 4, plus:
- Both sides of the v1 contract rules the batch adds, by the compatibility-review method (§5), as
  R5 carried X1: the Host rule and the internal-error message (`mcp-envelope.md`, Stage 16), the
  body limit and the path-confinement refusal (the envelope and the four Tool contracts, Stage 17).
  Every client (orchestrator, GUI, the scripts, the redocking harness) against every service.
- The architecture pass takes R5-25 (the duplicated ligand-identity normalisation, parameter lists,
  service-name tables and post-and-map sequence) as its deepening candidates.
- Mutation testing on the modules the batch adds or rewrites only (`step_table.py`, the rewritten
  `orchestrator.py` runner, `common/path_confinement.py`, the changed `common/mcp_base.py`,
  `path_utils.py`, `utils.py`, `file_utils.py`, `ui/core/llm_settings.py`), since R5's pass over 14
  modules did not finish inside the review.
### Risks and open questions

## Spec tests
None: a review stage has no acceptance folder.

## Close report

## Acceptance findings

## Delivered
