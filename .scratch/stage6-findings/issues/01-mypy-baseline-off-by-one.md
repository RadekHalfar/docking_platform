# The mypy baseline says 69 errors; CI has printed 71 since before Stage 6

Status: fixed in R2 (R2-21), baseline set to 71
Found in: Stage 6 close, 2026-12-04. Pre-existing, not introduced by Stage 6.
Severity: low. mypy only reports until Stage 15, so nothing fails, but a baseline one below the
real count hides one new error.

## Evidence
`mypy` 2.4.1 (with `types-requests`) in a `python:3.12-slim` container prints
`Found 70 errors in 8 files` on both `stage-6-start` and Stage 6's HEAD. The per-file counts
are identical: `orchestrator.py` 52, `llm_adapters.py` 5, `workflow_parser.py` 4,
`workflow_llm_parser.py` 3, `interactive_session.py` 2, `workflow_state_manager.py` 2,
`llm_base.py` 1, `common/mcp_base.py` 1. `pyproject.toml` `[tool.stage-baselines]` says
`mypy_errors = 69`.

Unverified: whether the CI `types` job also prints 70. The difference could come from the stub
packages it installs (`requirements.txt`) rather than from a code change.

## Recommendation
Read the CI `types` job's last count. If it says 70, set the baseline to 70 and record when the
count rose. If it says 69, record which stub package makes the difference.

## Comments
- 2026-12-04, after the Stage 6 push: the CI `types` job prints `Found 71 errors in 8 files` on
  both `docs(plan): accept 5` (run 47321209194) and `docs(plan): accept 6` (run 47346745051), next
  to `baseline: 69 errors`. So the gap is two errors, it predates Stage 6, and the container count
  (70) differs from CI only because CI installs the full `requirements.txt` stubs. Recommendation
  unchanged: set the baseline to CI's 71 and find which commit raised it from 69.
- 2026-12-04, R2 (finding R2-21, triaged with the owner): R1's `15b2a91` set the baseline to 69,
  measured in a container without CI's stubs. In CI's environment (`python:3.12-slim` with
  `requirements.txt`) `stage-R2-start` and R2's end both count 71. The baseline is now 71, with a
  comment naming the environment it is counted in.
