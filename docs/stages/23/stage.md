# Stage 23 - M2 hardening (structural and defect)

Status: NOT PLANNED (R9's decisions taken 2026-12-23; R10's still open)

## Goal
Close the gaps review R9 found in M2 (orchestrator and state) that need a planned stage, so that
M2 can be declared done (`docs/reviews/R9-2026-12-22.md`, verdict).

## Scope
- In (R9's owner decisions, all decided (a) 2026-12-23):
  - R9-7: refuse a second run on a Job while one is going.
  - R9-8: one module owns a Job's run rules (the begin / merge / end order, what has not run, the save gate).
  - R9-4: drop parameter keys outside `DEFAULT_PARAMETERS` and `CORE_PARAMS` (needs `/amend-acceptance 12`, typed when Stage 23 is planned).
  - R9-14: check the box numbers of an LLM reply against the numbers in the request (`.scratch/stage12b-findings/issues/03`, `.scratch/stage13-findings/issues/04`).
  - Folded in: R9-11 and R9-27 (one parameter table, with R6-A1); R9-30, R9-33 and R9-36 (smells and deepening candidates); R9-38 (mutation run per file, with the hermetic spec tests).
- Out: the front ends (R10), the tool services (R11), tooling and images (R12).

## Exit criteria
Set by /plan-stage 23.
