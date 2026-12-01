# Stage R9 - Review: M2 orchestrator and state (Tier 3)

Status: NOT STARTED

Tier: 3 - Module gate for M2 orchestrator and state:
`services/llm_orchestrator/`, `common/file_io`, `common/job_log`, `common/param_diff`,
`common/config`, `common/path_utils`, `common/utils`, `common/file_utils`,
`common/http_retry`, `common/mcp_tooling`.
Covers every stage that touched it: 6, 6b, 9, 11, 12, 13, 15. Target range: recorded when it runs.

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

## Acceptance findings

## Delivered
