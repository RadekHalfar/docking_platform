# Stage R13 - Review: Stages 23-25 (Tier 2), with the compatibility checks of Stage 24's contract changes

Status: AWAITING ACCEPTANCE (2026-12-26)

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

## Close report (2026-12-26)
In the review report: `docs/reviews/R13-2026-12-26.md`, sections "Results by owning pass" and
"Owner decisions". The findings, their triage and their one home are in the same file; the open
ones are `.scratch/r13-findings/issues/01-07` and `.scratch/stage25-findings/issues/01`.

## Delivered
- A full Tier-2 review of the batch 23 24 25: the main reviewer, the spec and standards axes,
  /security-review, the docs audit and the mechanical runs, with each stage's detailed design
  listed and checked against the code (the owner saw only the contracts at approval).
- 32 findings: 2 high, 9 medium, 21 low. Both high ones are fixed: the suite's docker guard was
  blind to a quoted Windows path (a regression of Stage 25's own work, and the hole R12-18 asked
  it to close), and `convert_docked_poses`' two new error entries failed the Tool's own schema.
- 16 findings fixed and three more in part, among them the ratchet's unread suppression kinds, the LLM
  adapters' last four inline timeouts, four security findings (the mutation copy's secrets and
  git credentials, a saved bundle's provenance, the CI token) and the docs audit's 35 items.
- R9-38 measured: M2's eleven changed files are 5249 mutants in one run; the 15-minute-per-file
  budget still is not met. The logic survivors in changed functions and in the runner were read
  one by one; the gaps they showed are covered by `tests/test_session_planning_gaps.py`,
  `tests/test_run_record.py` and, for the ligand preparer, `tests/test_ligand_preparer.py`.
- Seven issues filed, four Future Work rows added, and three trigger comments written where the
  deferred findings live.

## Owner decisions (the first three are about frozen spec files)
1. **R13-5**: the batch's push turns the CI ratchet red over 13 `noqa`s in frozen spec files.
   Recommended: `/amend-acceptance 10 23 24`. (`.scratch/r13-findings/issues/01`)
2. **R13-6**: Stage 4's A35 requires the words "Stage 14" on two contract pages.
   Recommended: `/amend-acceptance 4`. (`.scratch/stage25-findings/issues/01`)
3. **R13-7**: four frozen spec files tell history in their docstrings. Recommended: fold into
   decision 1's amendment. (`.scratch/r13-findings/issues/02`)
4. **R13-8**: a number the LLM gives as text is refused as "must be a number". Recommended: a
   small fix after this review, which changes one test's expectation.
   (`.scratch/r13-findings/issues/03`)

Whether M1-M4 are declared done is the owner's call; nothing in this review blocks it beyond
these four.
