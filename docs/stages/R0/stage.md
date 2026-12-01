# Stage R0 — Baseline review of the existing codebase

Status: DONE (2026-12-01)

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
In the review report: `docs/reviews/R0-baseline-2026-12-01.md` § Close report (2026-12-01).

## Acceptance findings

## Delivered
R0 reviewed the whole codebase module by module on Opus 5.5 and Sonnet 5.5, with deepening,
security, docs-audit and mechanical passes. It wrote `docs/architecture.md` as the code is, built
`GLOSSARY.md` from the code, and recorded L3 / Full in ADR 0001 (owner decision). It replaced the
template `.importlinter` with 7 contracts (7 ratchet exceptions) and the template `ci.yml` with
jobs that run them. The owner triaged 114 findings: 6 fixed in R0, 1 accepted, the rest deferred to
stage groups T, A–F (`.scratch/r0-baseline/issues/`) or Future Work, fixing correctness first.
Accepted 2026-12-01.
