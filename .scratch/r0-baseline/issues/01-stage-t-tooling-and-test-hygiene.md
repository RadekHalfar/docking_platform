# Stage T — tooling and test hygiene

Status: fixed in Stage 1, awaiting the owner's acceptance (2026-12-01)
Source: `docs/reviews/R0-baseline-2026-12-01.md` · 8 findings (1 high, 4 low, 3 medium)

| ID | Sev | Finding (file:line) | Recommendation |
|---|---|---|---|
| R0-10 | high | Plain `pytest` (without `-m "not integration"`) runs the integration tests against any stack on localhost. During this review a reviewer did that by mistake: one 6LU7 + 8-ligand Workflow ran on the owner's live stack (downloaded, prepared, docking started, then stopped; the test deleted its job folder). `pytest.ini:9-11` | Deselect `integration` by default in `addopts`; opt in with `-m integration` |
| R0-40 | medium | Two unit tests build `WorkflowOrchestrator()` with the default `output_base`, creating and chmodding the real `./orchestrator_output` to 0777 (persistent state). `tests/test_llm_orchestrator.py:639,647` | `output_base=str(tmp_path)` |
| R0-42 | medium | `test_http_retry.py` asserts only `Retry` attributes; nothing checks `allowed_methods` includes POST for the LLM session, or exercises a retry. `tests/test_http_retry.py:20-66` | Assert methods; one behavioural test on a stub server |
| R0-49 | medium | No lint or type checking runs: pre-commit's `ruff` hook is `language: system` and ruff is not installed (any Python commit fails the hook on this host); there is no ruff/mypy config; INSTALLATION.md describes black/flake8/mypy. `.pre-commit-config.yaml`, `docs/INSTALLATION.md:383-399` | Add ruff (pinned via pre-commit's own repo) with a baseline; decide on mypy |
| R0-80 | low | `test_read_results_data_reads_receptor_poses_and_download_lists` writes CRLF on Windows and compares to `\n`: fails on the Windows host, passes on Linux. `tests/test_ui_core_results_view.py:180-188` | `write_bytes` |
| R0-81 | low | `test_llm_env_wiring_health_smoke` has no assertion. `tests/test_llm_adapters.py:443-455` | Assert or delete |
| R0-82 | low | `importorskip("nicegui")` turns a broken UI image into a green, empty GUI tier. `tests/test_nicegui_*.py:13` | Fail the CI job on skips in that tier |
| R0-84 | low | `pytest.ini` has `--disable-warnings`, and its `[coverage:*]` sections are never read by coverage.py. CI runs tests on ubuntu only, and the installer binaries are published without a smoke run. `pytest.ini:12-25`, `.github/workflows/*.yml` | `.coveragerc`; `--dry-run` step per OS |

## Comments

- 2026-12-01: all eight findings closed by Stage 1 (`docs/stages/1/stage.md`, close report); awaiting `/accept-stage 1`.
