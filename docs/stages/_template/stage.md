# Stage <id> — <what it delivers>

Status: NOT STARTED
<!-- NOT STARTED · DESIGNING · AWAITING APPROVAL · IN PROGRESS · AWAITING ACCEPTANCE · BLOCKED (reason) · DONE (YYYY-MM-DD) -->

## Goal
<one or two sentences>

## Scope
- In: <…>
- Out: <…>

## Exit criteria
- <checkable condition>

## Real-data example
<the real command against the real system the stage makes possible, or "none: reason">

## Design
<!-- Written by /plan-stage. Ends with: Design approved YYYY-MM-DD (by /approve-stage). -->
### Approach
### Public interface (used by the acceptance checks)
### Slices, ports and adapters touched (A4 category for each dependency)
### Level check (does this stage fire an A0 trigger?)
### Data shapes and contract changes
### Files
### Test seams (unit, contract/integration, live, evals)
### Dependencies added (with reasons)
### Risks and open questions

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/<id>/`
- Characterisation: <needed? `tests/characterization/<id>/`>
- Port contract suite: <needed? `tests/contract/<id>/`>
- Eval set: <needed? `evals/<id>/`, pass threshold: …>

## Close report
<!-- Written by /close-stage. -->

## Acceptance findings
<!-- Added by /accept-stage when the owner sends findings back. -->

## Delivered
<!-- Past-tense account, written at close. Ends with: Accepted YYYY-MM-DD. -->
