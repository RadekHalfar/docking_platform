# D3 → D1 — one Session module for both Front ends

Status: ready-for-human (needs a planned stage: `/plan-project`, then `/plan-stage`)
Source: `docs/reviews/R0-baseline-2026-12-01.md` · 1 findings (1 medium)

| ID | Sev | Finding (file:line) | Recommendation |
|---|---|---|---|
| R0-47 | medium | The CLI holds use-case logic that has twins in `ui/core` (rerun planning, save gate, parameter persistence + `docking_box.json` sync, results merge); they already differ (R0-8). `nlp_orchestrator.py:134-176,486-575,672-761` | One Session module for both Front ends |

## Comments
