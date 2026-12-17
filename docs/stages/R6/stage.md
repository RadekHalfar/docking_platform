# Stage R6 - Review: Stages 15-17 (Tier 2)

Status: DONE (2026-12-17)
Accepted 2026-12-17 (`/accept-stage R6 accepted`, which accepts the batch 15 16 17 too)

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

## Close report (2026-12-17)

**Delivered:** R6 reviewed Stages 15, 16 and 17 over `3fe7082..ac495a7` in full mode, with fixes
through `26b1a5b`. Six passes ran: stage-reviewer, code-review's Spec and Standards axes, the
architecture pass (R5-25's candidates), a whole-repo security pass, docs-auditor, and the mechanical
runs. They produced 32 findings: 4 high, 7 medium and 21 low. Sixteen were fixed here, two of them
in part (R6-3, R6-8); thirteen are deferred or accepted, each with its one home; three are left for
the owner. The report is [R6-2026-12-17.md](../../reviews/R6-2026-12-17.md).

**1. Full suite and checks** (the review report's "Mechanical runs" has the detail):
- Host tier at `4f42212`: 7211 passed, 157 skipped, 184 deselected. The one failure was this
  review's own assertion-free test, fixed in `26b1a5b`, after which the guard passed.
- GUI tier: 289 passed. Chemistry tier on `r6`: 233 passed.
- Docker tier on images rebuilt as `r6`: 30 passed. This includes the real Workflow plus a Redock.
- pre-commit (ruff, gitleaks, import-linter, blocking mypy), contracts, CI guard: all passed.
- Ratchet: ruff 106 → 106; import-linter ignores 3 → 3.
- Spec files of the covered stages: unchanged since approval except the recorded 6b amendment
  (`1b53060`, re-frozen `07cd5be`). No rewires.
- Mutation over the plan's R6 targets:
  - `step_table`, `orchestrator`, `mcp_base`, `llm_settings`: 1687/1989 killed (84.8%).
  - `ligand_inputs`: 80/86 killed (93.0%) before its two new kills.
  - Stage 17's four files: 870/914 at its close.
  - Triaged in the report; the runner survivors left are in `.scratch/r6-findings/issues/04`.

**2. Unfixed:** defects in `.scratch/r6-findings/issues/01`–`08`. Improvements are Future Work
rows R6-A1, A2, A3, A4, A6, R6-5, R6-9, R6-D9 and R6-S. `.scratch/stage17-findings/issues/01`
stays open, with an R6 comment.

**3. Docs sweep:** the docs audit's fifteen items: thirteen fixed in `e52d57e` and `ce879ba`, D8
is an owner decision, and D9 is Future Work. The plan's Future Work, stage table and Next step
are updated.

**4. Run sheet:** none (a review has no acceptance rows).

**5. Real-data example:** none (review stage). The real Workflow plus Redock ran in a throwaway
stack on `r6`.

**6. Secrets:** `gitleaks detect --log-opts="stage-R6-start..HEAD"`: no leaks. `.gitignore` still
covers `.env` and `ui_settings/`.

**7. Planned ahead:** Stages 18, 19 and 19b, as batch `18 19 19b → review R7`. Their contracts
and spec tests are committed, AWAITING APPROVAL.

## Acceptance findings

## Delivered
R6 reviewed Stages 15–17 and fixed sixteen of its 32 findings in the review. Fixes: the API key going to a
destination it was not entered for, exception text reaching markdown, NUL and null path arguments, the allowed-hosts
semantics, a startup check of each service's path table, the RCSB id strip, thirteen docs items, and the
mutation-triage tests. The rest has its one home, and the next batch (18 19 19b → R7) was planned with its spec tests.
