# Docking platform
## Facts
- Plan: `docs/plan.md` (authoritative; continue from its "Next step")
- Playbook: see `.claude/.playbook-version` or `~/.claude/.playbook-version`; deviations: none
- Stack: Python 3.12, pip with hashed per-image locks (`requirements/*.txt` compiled from `.in` by `tools/lock_requirements.sh`; host: `requirements.txt` = base + dev + test); Flask + waitress (MCP JSON-RPC tool services), NiceGUI (web GUI), RDKit/Meeko/gemmi (chemistry), Moldina binary (docking); Docker Compose deployment; no database (JSON files in job folders under `OUTPUT_BASE`)
- Architecture level: L3 (Full profile) — `docs/adr/0001-architecture-level.md`; module map `docs/architecture.md`
- Coding standards for review: `CODING_STANDARDS.md` · vocabulary: `GLOSSARY.md`

## Commands
- Host tier: `python3 -m pytest -q -p no:cacheprovider`. Plain `pytest` selects no opt-in tier, and the run fails on any socket connect, `docker` process or new file in the repo (`tests/suite_plugin.py`). Bare `python` in Git Bash is Python 2; RDKit/Meeko/gemmi/NiceGUI tests skip on the host. Run one pytest session per working tree at a time: the repo-write guard fails a session when another session's probe files appear. `DOCKING_REPO_WRITE_GUARD=off` switches the repo-write check off (only `tools/mutate.sh` needs it)
- Host tier on Linux, as CI's `test (ubuntu-latest)` job runs it (a Windows run does not show what only Linux refuses): the `docker run` in `docs/DOCKER_DEPLOYMENT.md` "Host tier on Linux"; it tests the last commit, about 8 min. Run it and the real dock below before a stage or review closes
- Opt-in tiers, each run only when `-m` names it: `-m integration` (live: RCSB or an LLM; local Ollama unless the owner asks, a paid provider needs `ALLOW_PAID_LLM=1`), `-m validation` (redocking validation), `-m docker` (drives Docker from the host: throwaway stack, image checks; images from `DOCKING_IMAGE_TAG`, default `latest`), `-m image` (inside a service image)
- Redocking validation: `DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/validation -m validation` (three complexes re-docked in a throwaway stack, ~6 min; `-m validation` over the whole repo also selects the stage-5 acceptance launcher and docks twice). Gates, budget and what a miss means: `docs/benchmarks/redocking.md`; the numbers: `docs/benchmarks/redocking_baseline.json`
- Throwaway stack: `python3 tools/stack_harness.py up --tag <tag>` prints a `dockingtest-<id>` project; then `health --project <name>` and `down --project <name>`. `docker`-tier tests use the `throwaway_stack` fixture
- GUI tier (NiceGUI, pandas, plotly), in the UI test image (`./docker_build.sh --test` builds each image's `-test` image: the image plus pytest): `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace mcp-docking-ui-test:latest python -m pytest -c ui_nice/pytest.ini --confcutdir /workspace tests/test_nicegui_*.py tests/test_ui_comparison.py tests/test_ui_results_rendering.py tests/acceptance/2/test_stage2_comparison_warning.py tests/acceptance/3/test_stage3_comparison_warning.py tests/acceptance/6/test_stage6_gui_load.py tests/acceptance/6b/test_stage6b_gui.py tests/acceptance/7/test_stage7_gui.py tests/acceptance/12b/test_stage12b_gui.py tests/acceptance/16/test_stage16_gui.py tests/acceptance/17/test_stage17_gui.py tests/acceptance/23/test_stage23_gui.py -p no:cacheprovider --fail-on-skip` (the same files as the CI `gui-tier` job)
- Chemistry tier: the same `docker run`, with image `mcp-ligand-preparer-test:latest` (RDKit, Meeko, gemmi, dimorphite-dl), on `tests/test_ligand_preparer.py tests/test_protein_preparer.py tests/test_mcp_contract.py tests/test_integration.py tests/test_ligand_chemistry.py tests/acceptance/3/test_stage3_ligand_chemistry.py tests/acceptance/3/test_stage3_pose_conversion.py tests/characterization/3 tests/test_redocking_chemistry.py tests/acceptance/5/test_stage5_rmsd_chemistry.py tests/acceptance/12b/test_stage12b_pose_conversion.py tests/acceptance/21/test_stage21_pose_tags_chemistry.py tests/acceptance/24/test_stage24_sdf_records_chemistry.py --fail-on-skip` (the CI `chemistry` job)
- Receptor tier: the same `docker run`, with image `mcp-protein-preparer-test:latest` (the only image with pdb2pqr and PROPKA), on `tests/acceptance/2/test_stage2_receptor_chemistry.py tests/characterization/2 tests/test_protein_preparer.py --fail-on-skip` (the CI `receptor-chemistry` job)
- Real dock (needs the binary and RDKit, so the ligand-preparer image with the repo's binary): `docker run ... -e MOLDINA_PATH=/workspace/Moldina/moldina mcp-ligand-preparer-test:latest python -m pytest tests/test_real_docking.py -m image -p no:cacheprovider`
- Tier manifest: `python3 tools/tiers.py files <tier>`, `image <tier> [--tag <tag>]`, `command <tier> --tag <tag>` (`gui`, `chemistry`, `receptor`, `real-dock`) is the one home of those four tier commands; a test fails when this file, CI or `docs/DOCKER_DEPLOYMENT.md` lists something else
- Images: `./docker_build.sh --tag <tag> [--test]` (or `.\docker_build.ps1 -Tag <tag> [-Test]`; `--test` adds each image's `mcp-<image>-test:<tag>`, which the image tiers, `script-runner` and `tools/mutate.sh` need); a tag other than `latest` never replaces the owner's images
- Lint: `pre-commit run --all-files` (ruff 0.17.6 installed by the hook; rules and baseline in `ruff.toml`). Types: mypy on `common/` and `services/llm_orchestrator/` (`pyproject.toml`), blocking in pre-commit (the `mypy` hook) and the CI `types` job; baseline 0 in `[tool.stage-baselines]`
- Ratchet: `python3 tools/ratchet.py count` or `check --base <ref>`; after fixing violations in a baselined file, `ruff check --output-format json --exit-zero --config 'lint.per-file-ignores = {}' . | python3 tools/ratchet.py baseline` (the `--config` switches the table off, so ruff reports the baselined pairs too)
- Architecture tests: `lint-imports` (import-linter 2.15, the newest that installs on the pre-commit Python; reads `.importlinter`); runs in pre-commit and the CI `architecture` job. Not installed on the host: run it in a throwaway container: `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/w:ro" -w /w python:3.12-slim sh -c "pip install -q import-linter==2.15 && lint-imports --no-cache"` (`--no-cache` on the read-only mount)
- Secrets scan: pre-commit runs gitleaks on every commit; whole stage: `gitleaks detect --log-opts="stage-<id>-start..HEAD"` (pre-commit pins gitleaks 8.18, which has `detect`, not `git`; when gitleaks is not on PATH, the binary is under `~/.cache/pre-commit/*/golangenv-system/bin/`)
- Contracts: `python3 tools/check_contracts.py` (schemas in `contracts/`, consumer copies in `tests/fixtures/contracts/`). CI guard (Q7): `python3 tools/ci_guard.py`
- Spec tests of a stage: `python3 -m pytest tests/acceptance/<id>`, plus `tests/characterization/<id>` and `tests/contract/<id>` when the stage has them (pytest fails on a folder that does not exist); add `-m docker` for their Docker checks
- Mutation testing: `tools/mutate.sh --tag <tag> [--tier gui|chemistry|receptor] [--acceptance <id>]... <file>...` (mutmut 3.9.0 in a container from `mcp-docking-base-test:<tag>`, or with `--tier` in that tier's test image on its files; `--acceptance` adds a stage's spec folders and copies the whole repository, `.git` included, into the run; writes nothing to the working tree)

## Project-specific notes
- A live compose stack (containers `mcp-*`) usually runs on this machine. Never stop, recreate or send work to it from tests or reviews; tests that need services use a throwaway stack (`-m docker`).
- The shared output volume is mounted at different paths per container (`/app/orchestrator_output`, `/workspace/orchestrator_output`); `common/path_utils` maps between them.
- `nlp_orchestrator.py` is a top-level module, so import-linter cannot check it; review its imports by hand.
- Status page (`docs/status/`, plain-language progress report for non-developers): after you update `status.json` and run `python3 tools/build_status_page.py`, commit the `docs/status/` changes right away (`docs(status): <what changed>`), so the working tree is clean for the next `/plan-stage`. `status.html` is ignored; don't commit it. The commit is docs-only, so it needs no open work item.

## Agent skills

### Issue tracker

Issues are local markdown files under `.scratch/<feature>/`; open defects go there instead of the plan's Known issues table. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
