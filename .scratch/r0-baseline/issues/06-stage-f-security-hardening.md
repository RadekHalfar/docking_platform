# Stage F — security hardening

Status: ready-for-human (needs a planned stage: `/plan-project`, then `/plan-stage`)
Source: `docs/reviews/R0-baseline-2026-12-01.md` · 12 findings (9 low, 3 medium)

| ID | Sev | Finding (file:line) | Recommendation |
|---|---|---|---|
| SEC-01 | medium | The GUI has no authentication and loads the stored LLM API key into the Settings password field (with a reveal toggle) for every browser client; any client can also change the global provider settings. `ui/settings.py:49-62`, `ui_nice/settings_dialog.py:121,172` | Never send a stored key to the client; auth or documented proxy before non-loopback use |
| SEC-02 | medium | `/mcp` is unauthenticated and path arguments (`save_dir`, `output_dir`, `receptor_path`, `ligand_paths`) are not confined: a caller that reaches ports 8001-8004 can write fixed-name files anywhere uid 1000 can write, including other Jobs. `common/mcp_base.py:122-212`, `services/*/__init__.py` | One path-confinement helper in `MCPServer`; shared-secret header |
| SEC-03 | medium | No Host-header check on Flask/waitress or NiceGUI, so a hostile web page can reach the 127.0.0.1 ports by DNS rebinding (SEC-02 writes, `/files` reads). `common/mcp_base.py:122`, `ui_nice/app.py:59` | `TRUSTED_HOSTS` / `TrustedHostMiddleware` |
| R0-56 | low | `sanitize_filename` is lossy (`a/b` and `a_b` collide), keeps `:`/NUL, and mishandles `.`/empty; `validate_pdb_id` accepts non-ASCII alphanumerics. No exploit found (SEC-12). `common/utils.py:116-140` | Allow-list; `^[0-9A-Za-z]{4}$` |
| R0-57 | low | `from_container_path` does not collapse `..` and passes paths outside the root through; the results viewer then reads whatever a result JSON names (SEC-06). `common/path_utils.py:66-71`, `ui/core/results_view.py:103-200` | Resolve and return None outside `local_root` |
| R0-93 | low | PyInstaller unpinned (`build.sh`, `build-installer.yml`); `Dockerfile.ui` base unpinned and nicegui transitive deps unconstrained; runtime images carry pytest/pytest-asyncio and compilers; two preparer Dockerfiles are identical apart from names; `moldina_runner.Dockerfile` comments describe compiling from source. | Pin; slim images; fix comments |
| SEC-05 | low | LLM-extracted IDs, upload names, exception text and `first_error` (which can carry RCSB response bodies) go into markdown unescaped. The Opus ui_nice reviewer read NiceGUI 3.17.1's `ui.markdown` as sanitising by default; the security pass could not verify it. `ui/core/chat.py:277-309`, `uploads.py:53,83`, `sessions.py:121-124` | `escape_markdown` everywhere; pin sanitising with a test |
| SEC-07 | low | The UI container mounts the whole repo (including `.env`) read-only; the remembered API key lives in `cache/`, which is also mounted into all four unauthenticated tool services. `docker-compose.yml:216,252,262` | Mount code dirs only; ui-only settings volume |
| SEC-08 | low | `ligand_folder` from chat or the form can be any directory and is globbed recursively; matching files are copied into the Job folder and served by `/files`. `orchestrator.py:390-396`, `common/file_utils.py:16-24` | Allowed roots; file-count cap |
| SEC-09 | low | `--llm-api-key` puts the key in argv and shell history. `nlp_orchestrator.py:1199-1203` | Deprecate in favour of `LLM_API_KEY` |
| SEC-10 | low | Full tool arguments logged at INFO; `str(e)` returned to callers. `common/mcp_base.py:151-154,190,209-212` | Log keys only; generic messages |
| SEC-11 | low | Supply chain: base images and `ollama/ollama:latest` not pinned by digest; `requirements.txt` uses `>=` only, no lock; actions pinned by tag with no `permissions:`; 3Dmol without version/checksum. | Digests, lock with hashes, SHA-pinned actions, `contents: read` |

## Comments

- 2026-12-16, Stage 16: SEC-01 (`8ea06f4`, `1764480`), SEC-03 (`96461d7`, `1764480`), SEC-07
  (`5010e1f`), SEC-09 (`a479f9f`) and SEC-10 (`2a73330`) are closed; `docs/security.md` lists
  them under Closed. Still open here: SEC-02, SEC-05, SEC-06, SEC-08 and SEC-12 (Stage 17),
  SEC-11 and R0-93 (Stage 18), SEC-04 (Stage 19).
- 2026-12-17, Stage 17: SEC-02's confinement half (`0a4cc50`, `25f0ca6`, `9bd4b30`, `519fa3c`),
  SEC-05 (`0d9b4fa`, `cb839c9`), SEC-06 / R0-57 (`63af2e7`), SEC-08 (`d378fc2`) and SEC-12 / R0-56
  (`4f1bc06`) are closed, with R5-24's body limit (`39e743a`). Still open here: SEC-11 and R0-93
  (Stage 18), SEC-04 (Stage 19).
