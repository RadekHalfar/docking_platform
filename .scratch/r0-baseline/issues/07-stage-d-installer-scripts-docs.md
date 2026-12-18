# Stage D — installer, scripts, docs

Status: fixed (Stages 19 and 19b, re-verified by review R7 2026-12-18)
Source: `docs/reviews/R0-baseline-2026-12-01.md` · 12 findings (5 low, 7 medium)

| ID | Sev | Finding (file:line) | Recommendation |
|---|---|---|---|
| R0-37 | medium | Installer: the macOS Docker URL is hard-coded to arm64 (Intel Macs get an unrunnable app); on Linux the user is not in the `docker` group and on Windows `docker` is not on PATH yet, so both report "daemon did not start" after 60 s. `installer/install.py:32,118,131-145,255-268` | Pick arch from `platform.machine()`; inspect stderr |
| R0-38 | medium | `docker_build.ps1 -Parallel` counts a failed `docker build` job as success and does not stop on a failed base image. `docker_build.ps1:155-169` | Return and check `$LASTEXITCODE` |
| R0-39 | medium | `example_prepare_ligand.py` expects an old result schema (`status: success`, `ligand_files`) and always reports failure; both example scripts catch every exception and exit 0. `example_prepare_ligand.py:17-64,275-283`, `example_complete_workflow.py:290-301` | Update or delete; exit 1 on failure |
| R0-50 | medium | `formats` is documented as the pose output formats; in the Workflow it is the RCSB download format dict, and visualize always writes all three. `docs/LLM_ORCHESTRATION.md:630-631` | Rewrite the bullet |
| R0-51 | medium | Four links point at a root `CHANGELOG.md` that now lives in `docs/archive/`. `README.md:496`, `docs/DOCKER_DEPLOYMENT.md:244,552`, `docs/GETTING_STARTED.md:422` | Restore a root CHANGELOG (the memory rule sends history there) or relink |
| R0-52 | medium | The hermetic suite is documented as always passing; one test fails on Windows (R0-80). Env vars `MCP_SERVER_THREADS`, `MCP_HEALTH_RESERVE_THREADS`, `MOLDINA_WSL_DISTRO`, `MOLDINA_PATH` and the `MCP_*_URL` set for native runs are undocumented. `README.md:433`, `.env.example` | Fix the test; add a "Native runs" block |
| SEC-04 | medium | Linux installer downloads to the fixed `/tmp/get-docker.sh`, checks it, re-opens it and runs it (with sudo inside): another local user can pre-create or swap the file. No hash pin. `installer/install.py:113-128` | `mkdtemp()` 0700; run the checked bytes |
| R0-90 | low | `docker_build.sh` under `set -e` exits before its summary; `--service ui` does not build `base` first. `docker_build.sh:5,45-114` | `if build_image …; then` |
| R0-91 | low | Installer: errors from `install_docker` surface as raw tracebacks; the Windows launcher is written with `\r\r\n`; the launcher omits `-f <compose file>`. `installer/install.py:194-214,255-257,291` | Boundary catch; `write_bytes`; embed `-f` |
| R0-94 | low | Docs against code (docs-auditor D-05, D-07, D-09–D-14, D-16–D-18, D-20): stale test counts, `installer/dist/` vs `dist/`, error strings that don't exist, `basicConfig` location, README tree missing six modules, `script-runner` starts the stack despite "no services", `SERVICE_HOST` ignored by script-runner URLs, stale help/comments (`--llm-endpoint` default, "Register the X tool", Moldina "compiled from source", `config.py:31` history comment, `docker-compose` v1), `compare` usage, missing `triage-labels.md`, `CACHE_DIR` ignored by the Moldina runner, undocumented service CLI flags. | One docs pass |
| R0-95 | low | `docs/install.md` and `docs/security.md` are unfilled playbook templates; the real content is in `docs/INSTALLATION.md` and the DOCKER_DEPLOYMENT "Security Model". | Point or merge |
| R0-96 | low | Open items recorded only as code comments ("NOTE (known limitation)", "known design debt", the stale-lock gap in `FileLock`), and history wording in comments, against G4 and the no-history rule. `ui/core/run_control.py:57-67`, `form.py:459-462`, `box_picker.py:228-234`, `nlp_orchestrator.py:192,551`, `common/file_io.py:99-104`, `common/config.py:31` | Move items to Future Work / issues; reword comments |

## Comments

- 2026-12-01: R0-95 closed by Stage 1 (`docs/install.md` and `docs/security.md` written); the rest stay with Stages 19 and 19b.
- 2026-12-17, Stage 17: R0-39's half for `example_prepare_ligand.py` is done (`e6976bb`: v1
  result shapes, exit 1 on a failed example); `example_complete_workflow.py`'s exit code stays open.
- 2026-12-17, Stage 19 (CLOSED): R0-37, R0-91 and SEC-04 (`1129019`), R0-38 (`d0bde4f`), R0-90
  (`f6dd028`), R0-39's `example_complete_workflow.py` half (`0858326`), and R0-83's installer and
  script half (`d13d6e8`, `9380af0`, `035dbed`) are closed. R0-50, R0-51, R0-52, R0-94 and R0-96
  stay with Stage 19b.
- 2026-12-18, review R7: R0-50, R0-51, R0-52, R0-94 and R0-96 closed by Stage 19b (`ee70c30`,
  `7c5fe23`, `23c5708`, `f35a60b`, `92da2b3`; the R0-94 map is in its close report). Every finding
  of this issue is closed; R7 re-verified them and fixed what it found left (`bbef773`, `3091560`,
  `ab5d82d`, `e3d4a06`, `1c2d217`).
