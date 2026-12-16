# Security

Kept current. The findings are from the R0 baseline review
([report](reviews/R0-baseline-2026-12-01.md), "Security"); each open one names the plan stage
that closes it. When a stage closes one, it moves to "Closed" with the commit.

## Threat model
A single user runs the platform on their own desktop. The GUI and the four tool services listen on
127.0.0.1 only (`docker-compose.yml`). What is valuable: the stored LLM API key, the user's job
folders and saved results, and the host files the containers can write. Who could attack: another
local user on a shared machine, and a hostile web page the user opens. A page cannot reach the
127.0.0.1 ports through a rebound DNS name: the GUI and the four services refuse a request whose
`Host` header names no allowed host (`localhost`, `127.0.0.1`, `::1`, a service's Compose name,
and the comma-separated names in `DOCKING_ALLOWED_HOSTS`) with HTTP 400. The posture is acceptable
for single-user localhost use, as README and DOCKER_DEPLOYMENT state; it is not for a network
deployment (Future Work: multi-user authentication). Everyone who can open the GUI shares one set
of LLM settings, and the Settings dialog says so.

## Untrusted input
- Uploaded ligand and protein files, RCSB downloads and LLM output enter through the GUI, the CLI
  and the orchestrator; RDKit, gemmi, Meeko and dimorphite-dl parse them in process, and
  pdb2pqr/PROPKA and Open Babel as subprocesses, inside the preparer containers.
- LLM-extracted ids, upload names and error text reach markdown unescaped (SEC-05).
- MCP tool arguments carry file paths that are not confined to the caller's job folder (SEC-02).

## Agent and tool surfaces
Every request to an MCP JSON-RPC endpoint (`/mcp` on ports 8001–8004) carries the shared secret
as `Authorization: Bearer <MCP_SHARED_SECRET>`, compared in constant time; a request without it is
refused with -32004 and runs nothing. `/health` is open and answers only the service's name. A
Tool call is logged by its Tool and argument names, never the values. A deliberate refusal
(`ValueError`, `MCPToolError`) answers with its message; any other failure answers `Tool execution
failed: internal error (ref <8 hex>)`, and the exception and its traceback are logged under that
ref, so file paths and library errors stay in the service log. The path arguments of an authenticated call can still write anywhere uid 1000 can (SEC-02). The LLM only
proposes Workflow parameters; every write runs through the orchestrator's validated steps.

## Credentials
The LLM API key and the shared secret `MCP_SHARED_SECRET` live in `.env` (git-ignored;
`.env.example` is tracked). The installer generates a secret of 32 random bytes when `.env` has
none. A key remembered in the GUI sits in `ui_settings/.docking_platform_settings.json` (mode
0600, git-ignored); only the `ui` container mounts `ui_settings/`, and it mounts nothing else but
its code and `orchestrator_output/`, so no container reads `.env` or another's key through a mount.
The installer moves a settings file left in `cache/` there. The key never goes to the browser: the
Settings dialog shows whether one is configured, takes a new one, and forgets the remembered one.
The CLI takes the key from `LLM_API_KEY`; `--llm-api-key` still works but is deprecated and warns,
since a command line is visible in the process list. gitleaks runs in pre-commit and in CI.

## Cost and resource ceilings
The live LLM tier uses the local Ollama unless the owner asks otherwise; CI never configures a paid
provider or an LLM key (`tools/ci_guard.py`, plan Q7). Compose sets CPU and memory limits per
service (`docker-compose.yml`, `deploy.resources`).

## Open findings
| Finding | Severity | Surface | Closed by |
|---|---|---|---|
| SEC-02 | medium | The path arguments of a `/mcp` call (`save_dir`, `output_dir`, `receptor_path`, `ligand_paths`) are not confined to the caller's job folder. Its other half, that `/mcp` was unauthenticated, is closed: every request carries the shared secret | Stage 17 (path confinement); authentication done |
| SEC-04 | medium | The Linux installer writes its Docker install script to a fixed `/tmp` path, re-opens it and runs it with sudo; no hash pin | Stage 19 |
| SEC-05 | low | LLM-extracted ids, upload names and error text go into markdown unescaped | Stage 17 |
| SEC-06 | low | `from_container_path` passes `..` and outside-root paths through, and the results viewer reads whatever a result JSON names (R0-57) | Stage 17 |
| SEC-08 | low | `ligand_folder` can name any directory; it is globbed recursively and the files are served by `/files` | Stage 17 |
| SEC-11 | low | Base images and `ollama/ollama:latest` not pinned by digest; actions pinned by tag with no `permissions:`; 3Dmol without version or checksum (Python requirements are hashed locks since Stage 1) | Stage 18 |
| SEC-12 | low | `sanitize_filename` is lossy and keeps `:` and NUL; `validate_pdb_id` accepts non-ASCII alphanumerics (R0-56) | Stage 17 |

## Closed
| Finding | Severity | Surface | Closed by |
|---|---|---|---|
| SEC-01 | medium | The GUI loaded the stored LLM API key into the Settings field for every browser client | Stage 16: the key stays on the server, the dialog shows "configured" and can replace or forget it, and a notice says the settings are shared (`8ea06f4`, `1764480`) |
| SEC-03 | medium | No Host-header check, so a web page could reach the 127.0.0.1 ports by DNS rebinding | Stage 16: the four services (`96461d7`) and the GUI (`1764480`) refuse a foreign `Host` |
| SEC-07 | low | The UI container mounted the whole repository (including `.env`), and the remembered key in `cache/` was mounted into all four tool services | Stage 16: the GUI mounts its code and `ui_settings/` only (`5010e1f`) |
| SEC-09 | low | `--llm-api-key` put the key in argv and shell history | Stage 16: deprecated with a warning; `LLM_API_KEY` is the documented way (`a479f9f`) |
| SEC-10 | low | Full tool arguments logged at INFO; `str(e)` returned to callers | Stage 16: argument names only; an unexpected failure answers with a ref (`2a73330`) |
