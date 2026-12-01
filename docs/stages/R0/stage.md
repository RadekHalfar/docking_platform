# Stage R0 — Baseline review of the existing codebase

Status: IN PROGRESS

## Goal
Record the codebase as it really is (architecture, glossary, level ADR), review every module once
with fresh eyes, ratchet the architecture contracts, and hand the owner a triaged report to plan
refactoring stages from.

## Scope
- In: every tracked module (`common/`, `services/*`, `ui/`, `ui_nice/`, `nlp_orchestrator.py`,
  `installer/`, top-level scripts), docs against code, tests map, security review.
- Out: code changes. Findings are triaged here; fixes belong to later stages or /approve-fix.

## Exit criteria
- `docs/architecture.md` describes the as-is modules, inbound adapters, external dependencies
  (A4 category) and the real import graph.
- `GLOSSARY.md` built from the code.
- `docs/adr/0001-architecture-level.md` names the A0 evidence and the target level.
- `.importlinter` holds the target-level contracts; `lint-imports` passes with today's violations
  listed as commented `ignore_imports`.
- `docs/reviews/R0-baseline-<date>.md` written, every finding triaged with the owner.

## Real-data example
none: review stage, no new behaviour.

## Design
Follows the assess-codebase skill (development_process_rules §4, §4a; architecture_rules A0, A6, A7).

## Close report

## Acceptance findings

## Delivered
