# Stage R9 - Review: M2 orchestrator and state (Tier 3)

Status: DONE (2026-12-22)
Accepted 2026-12-22 (`/accept-stage R9 accepted`; M2 not declared done: its remaining gaps are Stage 23)

Tier: 3 - Module gate for M2 orchestrator and state:
`services/llm_orchestrator/`, `common/file_io`, `common/job_log`, `common/param_diff`,
`common/config`, `common/path_utils`, `common/utils`, `common/file_utils`,
`common/http_retry`, `common/mcp_tooling`.
Covers every stage that touched it: 4, 6, 6b, 7, 8, 9, 10, 11, 12, 12b, 13, 15, 16, 17, 19b, 20. Target: the module's whole path at `stage-R9-start` (`b05619f`); the review's commits `b05619f..HEAD`.

## Goal
The module's acceptance gate: re-verify that every earlier review's findings about this module
still hold against the finished code, and that the module works end to end as a whole.


## Scope
- In:
  - M2's public interface, its ports (LLM, tool-call) with their fakes and contract suites
  - the state manager's concurrency and corruption behaviour
  - the step-table runner and the Session module as M2 exposes them
  - every R1-R8 and X1 finding that named these files, re-checked
- Out: the tool services' internals (R11), the front ends' views (R10) and the tooling (R12).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner; a clean pass is
  reported as clean (G5).
- Every earlier finding touching this module re-verified against the finished module, each marked
  holds / fixed / superseded.
- Q2 and Q4 demonstrated by the reviewer: a corruption and a concurrency scenario run end to end, and the whole app run on fakes with no network access.
- Mutation testing on this module's changed files, with surviving mutants listed.
- The module declared done, or the remaining gaps named as stages in the plan.
- Method: `development_process_rules.md` section 4, Tier 3, with a second-model pass.

## Real-data example
A full real Workflow plus a Redock, an Undo and a save, run end to end against a throwaway stack, then the same scenarios with every external dependency faked.

## Design
### Approach
### Risks and open questions

## Spec tests
None: a review stage has no acceptance folder.

## Close report
The review report is the close report: `docs/reviews/R9-2026-12-22.md` (summary, findings, owner decisions, results by pass, mechanical runs).
- Full suite: the run at `1be8437` gave 8217 passed, 1 failed, 168 skipped. The failure was Stage 10's check that Undo and `restore_revision` fail alike; the R9-19 fix had broken it, and `8ce738f` fixed it. The final run at `6fb23f5` gave 8223 passed, 168 skipped, 0 failed. Its exit code was 1 only because the repo-write guard saw `docs/stages/23/stage.md` appear mid-run; that file was written by hand during the close, not by a test.
- Spec tests: R9 has none. `git diff stage-R9-start..HEAD -- tests/acceptance tests/characterization tests/contract` is empty: no spec file changed, no rewires. Harness: unchanged.
- Lint, types, architecture: pre-commit passed on every R9 commit (ruff, import-linter, mypy). Ratchet: 106 → 106, import-linter exceptions 0 → 0. Contracts: valid. CI guard: clean.
- Mutation: R9-38 in the report. 7654 mutants: 5482 killed, 967 survived, 1178 not checked. Four survivor gaps were fixed with tests (`98fb5c5`, `38c1f94`); the rest are classed and deferred to Stage 23.
- Run sheet: a review stage has no `acceptance.md`. The exit criteria are checked in the report.
- Real-data example: the report's "Real-data example". On a throwaway stack and on fakes: a full Workflow, a Redock, an Undo and a save, all ok. The stack and its volumes were removed.
- Secrets: gitleaks over `stage-R9-start..HEAD` found no leaks in 23 commits. The pattern grep matched only parameter "key" wording. `.env` is ignored.
- Unfixed: the owner decisions and the deferred rows in the report. Defects are in `.scratch/` (new: `.scratch/r9-findings/issues/01`); improvements are in the plan's Future Work (R9 rows); the remaining gaps make up Stage 23.

## Acceptance findings

## Delivered
Review R9 checked M2 as a whole.
- It found 40 findings (3 high, 11 medium, 26 low).
- It fixed the three highs and 13 more findings, test-first, plus a follow-up to R9-19 and four mutation test gaps.
- It re-verified every earlier M2 finding.
- It demonstrated Q2 (corruption, concurrency) and Q4 (the whole app on fakes; a sixth LLM provider in three files).
- It ran the real-data example on a throwaway stack and on fakes.
- It did not declare M2 done. The remaining gaps are Stage 23 (M2 hardening), whose scope waits on the owner's decisions R9-1 (rest), R9-4, R9-7, R9-8, R9-10 and R9-14.
