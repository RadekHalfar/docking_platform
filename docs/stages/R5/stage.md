# Stage R5 - Review: Stages 12-14 (Tier 2)

Status: NOT STARTED

Tier: 2, with X1's compatibility checks - Covers: Stages 12, 12b, 13, 14, and X1's seven contracts - Target range: R4's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the LLM boundary, the tool-call port and the contracts: do the contracts describe what the code really sends, and is the shared secret wired everywhere the documented
setup needs it. It also carries X1, the cross-module compatibility review (owner, 2026-12-11): X1's scope and exit
criteria (`docs/stages/X1/stage.md`) run here, after Stage 14, and their findings are triaged in
the same pass.

## Scope
- In:
  - the exit criteria and spec tests of Stages 12-14
  - X1's findings re-verified against the code
  - the contract examples checked against a real run's files
  - where the run-id / live-run file protocol lives (R2-20): `current_docking_run.json`,
    `STOP_REQUESTED_<run_id>` and the per-run names are shared by the orchestrator, the GUI and
    moldina-runner but documented only in the moldina-runner contract; decide whether Stage 14's
    job-folder contract takes them
  - the shared secret's effect on the documented local setup, compose, `.env.example` and the installer
  - the architecture pass
- Out: the Workflow runner and the security stages (R6).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - the contract tier against the real services and against the fake
  - host tier, `lint-imports`, ruff, mypy, and mutation testing on the changed files
- Method: `development_process_rules.md` section 4.

## Compatibility (X1, carried here)
- Method: the `/compat-review` steps (`development_process_rules.md` §5) without its own work item
  or start tag: the review's range is R5's.
- Scope and exit criteria: X1's, unchanged: all seven contracts checked in both directions and
  recorded per contract; the authentication requirement consistent across the services, the port's
  adapter, compose, `.env.example`, the installer and `docs/API.md`; one real Workflow's job folder
  read by the GUI and the CLI containers through their own mounts; unknown-key tolerance in every
  reader; a disagreement fixed on the producing side or scheduled, never a quietly relaxed contract.
- Report: `docs/reviews/compat-orchestrator-services-<YYYY-MM-DD>.md`, from the review report
  template, beside R5's own report; both are accepted with `/accept-stage R5`.
- The close report states which later stages make a breaking contract change and so need their own
  `/compat-review` (Stage 21's log format is the one known now).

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
