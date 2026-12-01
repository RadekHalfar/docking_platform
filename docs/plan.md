# <Project name> — Workplan

**Next step:** <the single next action, e.g. "owner: review the plan; then /plan-stage 1">

# Context
<What is being built and why, in 2–4 sentences.>

**Decisions already made**
- YYYY-MM-DD — <decision>

**Quality attributes** (each checkable, each mapped to a stage or review)
| ID | Attribute | Target | Proven by |
|---|---|---|---|
| Q1 | <e.g. portability> | <adding an LLM provider touches only adapters + config> | <Stage 3 exit criterion; every Tier-2 review> |

**Architecture level:** <L0 / L1 / L2 / L3> — evidence: <facts meeting the A0 trigger>. ADR: `docs/adr/0001-architecture-level.md`.
**Process profile:** <Lite / Standard / Full> (follows the level; workplan guide §10)
**Process:** follows playbook vX.Y.Z; deviations: none.

# Part 1 — Critical findings
| # | Finding | Why it matters | Resolution |
|---|---|---|---|

# Part 2 — Interchange contracts   (Full profile only)
| Contract | Producer | Consumers | Format | Version | Location | Compatibility policy |
|---|---|---|---|---|---|---|

# Part 3 — Tooling and architecture   (Standard and Full; decided at Stage 0)
- Local dev: <…> · CI: <…> · Runtime: <…>
- Stack: dependencies <…>, lint <…>, types <…>, tests <…>
- Test tiers: unit · contract/integration (hermetic, CI) · acceptance (`tests/acceptance/<id>/`) · live (opt-in: `<command>`) · evals (if any)
- Architecture: slices <…>; ports <name — category — adapters>; composition root <path>; enforcement <tool, command>
- Docs tree: README, docs/install.md, docs/architecture.md, docs/security.md, GLOSSARY.md, docs/contracts/, docs/adr/, docs/reviews/, docs/stages/, docs/devlog.md

# Stages
| ID | Delivers | Status | File |
|---|---|---|---|
| 0 | Foundations: tooling, test tiers, docs tree, architecture checks | NOT STARTED | [stage](stages/0/stage.md) |
| 1 | <what it delivers> | NOT STARTED | [stage](stages/1/stage.md) |
| R1 | Review: Stages 0–2 (Tier 2) | NOT STARTED | [stage](stages/R1/stage.md) |
| R-final | Review: <module> (Tier 3, the module's acceptance gate) | NOT STARTED | [stage](stages/R-final/stage.md) |

Fixes between stages: [devlog](devlog.md). Ids are unique in the repo; in multi-module plans (Full profile) they carry the module: `ingest.3`, `ingest.R1`.

# Known issues   (open defects; use the issue tracker instead when the project has one)
| Issue | Where | Found in | Recommendation |
|---|---|---|---|

# Future Work
| Item | Reason deferred | Trigger to revisit | Links |
|---|---|---|---|
