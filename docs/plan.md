# Docking platform — Workplan

**Next step:** owner: run the acceptance checks in docs/stages/R0/stage.md (exit criteria; run sheet in the R0 report's close report), then /accept-stage R0 accepted or /accept-stage R0 findings: …. After acceptance: `/plan-project refactor docs/reviews/R0-baseline-2026-12-01.md`.

# Context
A molecular-docking platform: a chat request, form or CLI command becomes a docking Workflow
(get input files, prepare ligands, prepare protein, dock, visualize). The Workflow runs against
separately deployed MCP tool services, with Sessions that support Reruns, Undo and Saved results.
The codebase was built before the engineering playbook (Stage 0, legacy). The R0 baseline review
recorded its state and the refactor plan follows from that review.

**Decisions already made**
- 2026-12-01 — Architecture level L3 with the Full process profile (owner, during R0; ADR 0001).
- 2026-12-01 — R0 triage accepted as proposed; refactor order is correctness first:
  T → A → B → D3/D1 → C → D2 → F → D → D5 → D7 → D8 (owner, during R0).

**Quality attributes:** to be set by `/plan-project`.

**Architecture level:** L3 — evidence: four tool services and the GUI each run in their own container and runtime, talking MCP JSON-RPC over HTTP; plus long-running services, external RCSB and LLM APIs, and CLI, GUI and MCP inbound adapters. ADR: `docs/adr/0001-architecture-level.md`.
**Process profile:** Full (follows the level; workplan guide §10)
**Process:** follows playbook v2.4.8; deviations: none.

# Part 1 — Critical findings
Filled by `/plan-project`. Input: the 10 high findings in `docs/reviews/R0-baseline-2026-12-01.md`.

# Part 2 — Interchange contracts
None yet. The MCP tool interfaces need contracts (R0-46); `/plan-project` schedules `/define-contract` per tool service.

# Part 3 — Tooling and architecture
- Tests: host tier `python3 -m pytest -m "not integration"`; GUI tier and chemistry tests in their Docker images (commands in `CLAUDE.md`); live tier `-m integration` (opt-in).
- Architecture: contracts in `.importlinter` (7, ratchet of 7 exceptions), run by pre-commit and CI job `architecture`. Module map: `docs/architecture.md`.
- Lint and types: none yet (R0-49).
- Docs tree: README, docs/install.md, docs/architecture.md, docs/security.md, GLOSSARY.md, docs/contracts/, docs/adr/, docs/reviews/, docs/stages/, docs/devlog.md

# Stages
| ID | Delivers | Status | File |
|---|---|---|---|
| 0 | Legacy: the platform as built before the playbook | DONE (2026-12-01) | [stage](stages/0/stage.md) |
| R0 | Baseline review: as-is architecture, glossary, level ADR, import-contract ratchet, triaged report | AWAITING ACCEPTANCE | [stage](stages/R0/stage.md) |

Fixes between stages: [devlog](devlog.md).

# Known issues
Open defects live in the issue tracker: `.scratch/r0-baseline/issues/` (one file per stage group).

# Future Work
| Item | Reason deferred | Trigger to revisit | Links |
|---|---|---|---|
| R0-A1: `ui_nice` reaches `services.llm_orchestrator` directly (6 imports) | Small payoff alone; the views would not concentrate complexity | When a `ui_nice` view with a ratchet line is next changed: re-export through `ui.core`, delete its line | `.importlinter`, R0 report |
| R0-66: job-history cache prunes by string prefix | Low impact (needless re-parses) | Next change to `ui/job_history.py` | R0 report |
| R0-72: rename does not hold `controller.busy` | Small race window | Next change to `ui_nice/sessions_tab.py` | R0 report |
| R0-73: `ui_nice` task boundaries without handlers; off-loop read of mutable Session | Rare, recoverable on next sync | Next change to sessions/settings/results views | R0 report |
| R0-74: cancelled Job labelled "failed" | Cosmetic | Next change to `ui_nice/results_tab.py` | R0 report |
| R0-75: settings load and LLM client build on the event loop | Unverified whether the build does I/O | A slow page open is observed, or `app.py` changes | R0 report |
| R0-79: RCSB search candidate `name` equals the component ID | Cosmetic | Next change to ligand search | R0 report |
| R0-83: missing direct tests (job_log, param_diff, mcp_tooling, form, mol_viewer.js, installer OS branches, scripts) | Covered indirectly | When the file is next changed | R0 report |
| R0-87: vendored 3Dmol in `ui/`, no version or checksum | No functional impact | Next 3Dmol upgrade, or Stage F supply-chain work | R0 report |
| R0-92: benchmark baseline row and probe timeouts | Benchmark-only | Next benchmark run | R0 report |
| Earlier Future Work (Phases 11–19) | Not yet re-triaged | `/plan-project` carries the open items over | `docs/archive/workplan-v1.md` § Future Work |
