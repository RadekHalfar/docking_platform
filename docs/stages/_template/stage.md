# Stage <id> — <what it delivers>

Status: NOT STARTED
<!-- NOT STARTED · DESIGNING · AWAITING APPROVAL · APPROVED (a batch stage waiting for its turn) · IN PROGRESS · CLOSED (a batch stage, closed; accepted at the batch's review) · AWAITING ACCEPTANCE · BLOCKED (reason) · DONE (YYYY-MM-DD) -->
<!-- In a batch only (written by /plan-stage and /approve-stage; the hooks read the Batch line):
Batch: <stage ids, e.g. 8 N9a N9b> → review <review id>
Stop after close: yes (approved YYYY-MM-DD)
-->
<!-- Pilot (ADR 0017 §5), written by /approve-stage when the owner's note says slice-agents:
Build: slice-agents (pilot, ADR 0017)
-->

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
### Public interface (used by the acceptance checks; name the `tests/harness/` functions they build it with)
### Slices, ports and adapters touched (A4 category for each dependency)
### Level check (does this stage fire an A0 trigger?)
### Data shapes and contract changes
### Files
### Build order (slices in the order they are built: what each does, its files, the slices it depends on)
### Test seams (unit, contract/integration, live, evals; functions to triage at close besides the ones the stage changes: names, or "none")
### Dependencies added (with reasons)
### Risks and open questions
### Open defects and triggers (Known issues or tracker issues in this stage's code, Future Work triggers it fires: fold in or leave, why; or "none")

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/<id>/`
- Characterisation: <needed? `tests/characterization/<id>/`>
- Port contract suite: <needed? `tests/contract/<id>/`>
- Eval set: <needed? `evals/<id>/`, pass threshold: …>

## Working notes
<!-- Kept current while building, so a new session or a slice subagent can continue from here:
owner decisions made in chat (date, decision); approaches that failed (what, why; two at one fix
is a G8 stop); the current slice and the next action. -->

## Close report
<!-- Written by /close-stage. -->

## Acceptance findings
<!-- Added by /accept-stage when the owner sends findings back. -->

## Delivered
<!-- Past-tense account, written at close. Ends with: Accepted YYYY-MM-DD. -->
