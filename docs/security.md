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
- LLM-extracted ids, upload names, Session ids, error text and the user's own chat messages reach
  the GUI's markdown as text: they go through `plain_text` or `code_span` (`ui/job_history.py`), so
  a link, an image or HTML in them is shown as typed, and NiceGUI's own sanitising (`sanitize=True`) stays on.
- A file or folder named after outside text (a ligand id) is percent-encoded outside
  `[A-Za-z0-9._-]` (`common.utils.sanitize_filename`), so two names never meet and no name holds a
  path separator, `:` or NUL; a PDB id is exactly four ASCII letters or digits, a component id one
  to five.
- A Workflow's Ligand folder, local protein file and local ligand files must lie under the output
  base (uploads included) or a folder named in the comma-separated `DOCKING_LIGAND_FOLDER_ROOTS`
  (the CLI adds its working directory), followed through symbolic links and `..`; a Ligand folder
  may hold at most 1000 ligand files. Anything else fails the Step before a file is copied.
- The results viewer reads and offers only files inside the result's own Job folder
  (`<output base>/<job_id>`); `common.path_utils.from_container_path` gives `None` for a path
  outside both its roots.

## Path confinement
A Tool's path arguments (`save_dir`, `output_dir`, `receptor_path`, `ligand_paths`,
`protein_paths`, `pose_results[].output_path`) are confined by the service before its handler
runs (`common/path_confinement.py`). A service's *path roots* are `/app/orchestrator_output`,
`/app/demo_output` and `/app/cache/validation`, or the `os.pathsep`-separated folders in
`MCP_PATH_ROOTS`; a *work folder* is any first-level folder under a path root -- a Job folder, and also a
shared folder such as `uploads/`, which is not tied to one Job. Each
path must be absolute and resolve, with symbolic links followed and `..` collapsed, to a work
folder or a path below one, and all paths of one call must lie in the same work folder. A path that
does not exist yet is judged by where it would be. Otherwise the call is answered -32602 naming the
argument, before anything is written or created.

What confinement does not do: a caller with the shared secret can still read and write inside
any one work folder, including another Job's; the rule keeps a call from spanning folders or
leaving the roots, not from choosing its folder. Reads are confined only where a Tool reads its own path
arguments.

A service reads a request body of at most `MCP_MAX_REQUEST_BODY_BYTES` (default 8 MiB); waitress
answers a larger one with HTTP 413 without reading it, before the secret is checked.

## Agent and tool surfaces
Every request to an MCP JSON-RPC endpoint (`/mcp` on ports 8001–8004) carries the shared secret
as `Authorization: Bearer <MCP_SHARED_SECRET>`, compared in constant time; a request without it is
refused with -32004 and runs nothing. `/health` is open and answers only the service's name. A
Tool call is logged by its Tool and argument names, never the values. A deliberate refusal
(`ValueError`, `MCPToolError`) answers with its message; any other failure answers `Tool execution
failed: internal error (ref <8 hex>)`, and the exception and its traceback are logged under that
ref, so file paths and library errors stay in the service log. Its path arguments stay inside one
work folder ("Path confinement" above). The LLM only
proposes Workflow parameters; every write runs through the orchestrator's validated steps.

## Credentials
The LLM API key and the shared secret `MCP_SHARED_SECRET` live in `.env` (git-ignored;
`.env.example` is tracked). The installer generates a secret of 32 random bytes when `.env` has
none. A key remembered in the GUI sits in `ui_settings/.docking_platform_settings.json` (mode
0600, git-ignored); only the `ui` container mounts `ui_settings/`, and it mounts nothing else but
its code and `orchestrator_output/`, so no default-profile container reads `.env` or another's key
through a mount. The `dev` profile's `script-runner` and `chem-runner` mount the whole repository,
`.env` included (`chem-runner` read-only); they run only when started by name. `script-runner`
runs as root with the repository writable, `.git/` included, so code run there can change the
host's git hooks: start it only for code you trust.
The installer moves a settings file left in `cache/` there. The key never goes to the browser: the
Settings dialog shows whether one is configured, takes a new one, and forgets the remembered one.
The CLI takes the key from `LLM_API_KEY`; `--llm-api-key` still works but is deprecated and warns,
since a command line is visible in the process list. gitleaks runs in pre-commit and in CI.

## Cost and resource ceilings
The live LLM tier uses the local Ollama unless the owner asks otherwise; CI never configures a paid
provider or an LLM key (`tools/ci_guard.py`, plan Q7). Compose sets CPU and memory limits for
the four tool services (`docker-compose.yml`, `deploy.resources`); `ui` and the opt-in `ollama`
have none, and the services drop no capabilities and run on writable root filesystems (plan
Future Work, compose hardening).

## Open findings
None.

## Closed
| Finding | Severity | Surface | Closed by |
|---|---|---|---|
| R7 S-1 | low | The installer appended the shared secret to an existing `.env` and kept its mode, which `cp .env.example .env` leaves world-readable on Linux/macOS | Review R7: the installer warns when `.env` has a group or world bit (`env_file_readable_by_others`), and the docs create it readable by its owner only; an existing file's mode is still its owner's choice |
| SEC-04 | medium | The Linux installer wrote its Docker install script to a fixed `/tmp` path, re-opened it and ran it with sudo; no hash pin | Stage 19: every download goes into a fresh `mkdtemp()` folder (0700 on POSIX) and the file run is the one that passed the check (`1129019`); Docker's installers are versioned upstream, so there is still no hash pin, and the SHA-256 of what runs is printed |
| SEC-11 | low | Base images and `ollama/ollama:latest` not pinned by digest; actions pinned by tag with no `permissions:`; 3Dmol without version or checksum | Stage 18: `python:3.12-slim` and `ollama/ollama:0.40.23` by digest, every action by SHA, `permissions: contents: read` in every workflow (`8efad8c`); 3Dmol.js 2.5.5 recorded with its sha256 and licence (`cd68640`) |
| SEC-01 | medium | The GUI loaded the stored LLM API key into the Settings field for every browser client | Stage 16: the key stays on the server, the dialog shows "configured" and can replace or forget it, and a notice says the settings are shared (`8ea06f4`, `1764480`) |
| SEC-03 | medium | No Host-header check, so a web page could reach the 127.0.0.1 ports by DNS rebinding | Stage 16: the four services (`96461d7`) and the GUI (`1764480`) refuse a foreign `Host` |
| SEC-07 | low | The UI container mounted the whole repository (including `.env`), and the remembered key in `cache/` was mounted into all four tool services | Stage 16: the GUI mounts its code and `ui_settings/` only (`5010e1f`) |
| SEC-09 | low | `--llm-api-key` put the key in argv and shell history | Stage 16: deprecated with a warning; `LLM_API_KEY` is the documented way (`a479f9f`) |
| SEC-10 | low | Full tool arguments logged at INFO; `str(e)` returned to callers | Stage 16: argument names only; an unexpected failure answers with a ref (`2a73330`) |
| SEC-02 | medium | The path arguments of a `/mcp` call were not confined (authentication closed in Stage 13) | Stage 17: one work folder per call, -32602 before the handler runs (`25f0ca6`, `9bd4b30`); a request body limit (`39e743a`) |
| SEC-05 | low | LLM-extracted ids, upload names and error text went into markdown unescaped | Stage 17: `plain_text` / `code_span` at every sink (`0d9b4fa`, the user's own chat messages `cb839c9`) |
| SEC-06 | low | `from_container_path` passed `..` and outside-root paths through, and the results viewer read whatever a result JSON named (R0-57) | Stage 17: `None` outside both roots; the viewer keeps to the Job's folder (`63af2e7`) |
| SEC-08 | low | `ligand_folder` could name any directory, globbed without a bound | Stage 17: allowed roots and a 1000-file cap (`d378fc2`) |
| SEC-12 | low | `sanitize_filename` was lossy and kept `:` and NUL; `validate_pdb_id` accepted non-ASCII alphanumerics (R0-56) | Stage 17: percent-encoding over an allow-list; an ASCII-only id (`4f1bc06`) |
