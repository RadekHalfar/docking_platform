# Docking platform
## Facts
- Plan: `docs/plan.md` (authoritative; continue from its "Next step")
- Playbook: see `.claude/.playbook-version` or `~/.claude/.playbook-version`; deviations: none
- Stack: Python 3.12, pip + `requirements.txt` (no lock file); Flask + waitress (MCP JSON-RPC tool services), NiceGUI (web GUI), RDKit/Meeko/gemmi (chemistry), Moldina binary (docking); Docker Compose deployment; no database (JSON files in job folders under `OUTPUT_BASE`)
- Architecture level: L3 (Full profile) — `docs/adr/0001-architecture-level.md`; module map `docs/architecture.md`
- Coding standards for review: `CODING_STANDARDS.md` · vocabulary: `GLOSSARY.md`

## Commands
- Full suite, host tier: `python3 -m pytest -m "not integration" -q -p no:cacheprovider`. Bare `python` in Git Bash is Python 2; RDKit/Meeko/gemmi/NiceGUI tests skip on the host
- GUI tier (NiceGUI, pandas, plotly), in the UI image: `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace mcp-docking-ui:latest python -m pytest -c ui_nice/pytest.ini tests/test_nicegui_*.py tests/test_ui_comparison.py tests/test_ui_results_rendering.py -p no:cacheprovider`
- Chemistry tests: the same `docker run`, with image `mcp-ligand-preparer:latest` (RDKit, Meeko, gemmi), on `tests/test_ligand_preparer.py tests/test_protein_preparer.py tests/test_mcp_contract.py`
- Real dock: `docker run ... mcp-moldina-runner:latest python -m pytest tests/test_real_docking.py -p no:cacheprovider`
- Lint and types: none configured yet (R0 finding; pre-commit's `ruff` hook needs ruff on PATH)
- Architecture tests: `lint-imports` (import-linter 2.15, the newest that installs on the pre-commit Python; reads `.importlinter`); runs in pre-commit and the CI `architecture` job. Not installed on the host: run it in a throwaway container with `pip install --user import-linter==2.15`
- Secrets scan: pre-commit runs gitleaks on every commit; whole stage: `gitleaks git --log-opts="stage-<id>-start..HEAD"`
- Live tier (opt-in; talks to the running stack and to RCSB or an LLM): `python3 -m pytest -m integration`. Plain `pytest` without `-m "not integration"` also runs these against any stack listening on localhost
- Spec tests of a stage: `python3 -m pytest tests/acceptance/<id> tests/characterization/<id> tests/contract/<id>`
- Mutation testing on given files: mutmut (`paths_to_mutate`); not installed yet

## Project-specific notes
- A live compose stack (containers `mcp-*`) usually runs on this machine. Never stop, recreate or send work to it from tests or reviews; use `-m "not integration"`.
- The shared output volume is mounted at different paths per container (`/app/orchestrator_output`, `/workspace/orchestrator_output`); `common/path_utils` maps between them.
- `nlp_orchestrator.py` is a top-level module, so import-linter cannot check it; review its imports by hand.

## Agent skills

### Issue tracker

Issues are local markdown files under `.scratch/<feature>/`; open defects go there instead of the plan's Known issues table. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
