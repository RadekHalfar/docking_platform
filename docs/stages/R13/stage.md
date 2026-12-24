# Stage R13 - Review: Stages 23-25 (Tier 2), with the compatibility checks of Stage 24's contract changes

Status: NOT STARTED

Tier: 2 - Covers: Stages 23, 24, 25 - Target range: R12's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the three hardening stages that close the module gates' gaps (R9 and R10 for M2 and M3, R11
for M1, R12 for M4). Then say for each module whether the gaps its gate named are closed, so that
M1-M4 can be declared done or the rest is named.

## Scope
- In:
  - the exit criteria and spec tests of Stages 23, 24 and 25
  - the compatibility checks for Stage 24's contract changes (`contracts/mcp-envelope`'s declared-type
    check, `run_docking`'s refusal of a box with no receptor atom, the empty-request rule, the
    conversion's per-record errors): both sides against the contracts, as X1 did, carried by this
    review as R5 carried X1
  - the one rerun rule re-run by the reviewer against both front ends (Q3)
  - Q6 re-checked against Stage 25's guards: each route R12-18 demonstrated is tried again; the
    ratchet raised by each suppression kind R12-19 listed
  - per module (M1-M4): each gap its Tier-3 gate named, closed or still open
  - R9-38 (moved from Stage 23): M2's mutation run per file inside its 15-minute budget, with the
    hermetic spec tests included (Stage 25's `--acceptance`), and the orchestrator runner's
    survivors read one by one (`.scratch/r6-findings/issues/04`)
- Out: new scope; the compose hardening (R12-22, R11-20, r6-08), which stays a Future Work row.

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- The compatibility verdict for every contract Stage 24 changed, with the consumer copies under
  `tests/fixtures/contracts/` checked (`tools/check_contracts.py`).
- Mechanical runs recorded:
  - host tier, GUI tier, chemistry tier, receptor tier, contract tier, `lint-imports`, ruff, mypy,
    the ratchet, and mutation testing on the changed files, run over the image tiers now that Stage 25's
    tier manifest lets `tools/mutate.sh` reach them
  - the redocking validation on the batch's images (Stage 24 changes the dock path)
- Method: `development_process_rules.md` section 4.

## Real-data example
none: review stage, no new behaviour.

## Design
### Approach
### Risks and open questions

## Spec tests
None: a review stage has no acceptance folder.
