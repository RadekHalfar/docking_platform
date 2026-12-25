# Install and quickstart

Kept current; every command here is run by the docs audit in review stages. The
longer guides are [INSTALLATION.md](INSTALLATION.md) (native setup, troubleshooting) and
[DOCKER_DEPLOYMENT.md](DOCKER_DEPLOYMENT.md) (the compose stack in depth).

## Prerequisites
- Docker Desktop (Windows, macOS) or Docker Engine with the Compose plugin (Linux); Compose
  2.24 or newer for the throwaway test stack
- 8 GB RAM, about 10 GB free disk for the images and their build layers
- For development on the host: Python 3.12 and git (`pre-commit` installs its own tools)

## Install

### With the installer (Windows, macOS, Linux)
The installer is a single Python script that needs a clone of this repository: it writes a
generated `MCP_SHARED_SECRET` into `.env` when none is set (a new `.env` is readable by you only;
it warns when an existing one is readable by others, or holds a secret the services will refuse),
moves a GUI settings file left in `cache/` into `ui_settings/`, checks for
Docker (installing Docker Desktop on Windows and macOS, Docker Engine through get.docker.com on
Linux), builds the images (the base image, then `docker compose build`), starts the stack, waits for the GUI and
writes a launcher script next to the compose file (`docking-platform.bat` on Windows,
`.command` on macOS, `.sh` on Linux) that runs `docker compose -f "<compose file>" up -d --remove-orphans`.

```
git clone <this repository> && cd docking_platform
python installer/install.py --dry-run      # print the steps only
python installer/install.py                # do them
```

The same script is published as a single-file binary per platform
(`docking-platform-installer` for Windows, macOS and Linux) by the `Build Installer` workflow on a
version tag; each binary is smoke-run with `--dry-run` before upload.

When the installer stops at once with one of these messages, fix the cause and run it again:
- *"Add your user to the docker group"* (Linux): Docker runs, but your user may not open its
  socket. Run `sudo usermod -aG docker $USER`, log out and back in (or `newgrp docker`).
- *"Restart your shell so docker is on PATH"* (Windows): Docker Desktop is installed, but this
  terminal was opened before it put `docker` on PATH. Close the terminal and open a new one.
- *"This looks like a WSL distribution"* (WSL): a distribution shares the Windows machine's
  engine, so the installer installs nothing there. Install Docker Desktop on Windows and turn on
  its WSL integration for this distribution (Docker Desktop -> Settings -> Resources -> WSL
  integration), then run the installer again; with the integration on, it carries on as on Linux.
- *"Installing Docker failed: <step>: <reason>"*: the step says which part failed (the download,
  its check, or running Docker's installer); install Docker yourself from docs.docker.com and
  run the installer again.
- *"Docker daemon did not start within 60s"*: start Docker Desktop (or `sudo systemctl start
  docker` on Linux) and run it again.

### With docker compose
```
./docker_build.sh                          # Linux, macOS (Windows: .\docker_build.ps1)
(umask 077 && python3 -c "import secrets; print('MCP_SHARED_SECRET=' + secrets.token_hex(32))" >> .env)
docker compose up -d                       # the four tool services and the GUI
```
The `umask` makes a new `.env` readable by you only: it holds the shared secret and usually an LLM
key. An existing `.env` keeps its mode; `chmod 600 .env` if other users can read it.
`./docker_build.sh --tag <tag>` builds every image under another tag, and
`DOCKING_IMAGE_TAG=<tag> docker compose up -d` runs them; the default tag is `latest`, so a
build under another tag never replaces the images a running stack uses.

Each image installs only its own pinned, hashed requirements: `requirements/base.txt` in every
image, plus `ligand-preparer.txt`, `protein-preparer.txt` or `ui.txt`. Regenerate the locks from
their `.in` files with `tools/lock_requirements.sh` (runs uv in a container).

### For development on the host
Python 3.12 or newer is required; on an older interpreter `pytest` stops at once and says so.
Use a virtual environment so the system's own packages cannot shadow the locked ones:
```
python3.12 -m venv .venv && . .venv/bin/activate   # Windows: py -3.12 -m venv .venv; .venv\Scripts\activate
pip install --require-hashes -r requirements.txt   # base, dev tooling and test runner, hashed
pre-commit install
```

## Run
- GUI: <http://localhost:3000> once `docker compose up -d` reports the services healthy.
- CLI: `docker compose --profile dev run --rm script-runner python nlp_orchestrator.py --help`.

### Running services natively (without their containers)
The services and the orchestrator read these environment variables:

| Variable | Read by | Default | Meaning |
|---|---|---|---|
| `MCP_RCSB_DOWNLOADER_URL` | orchestrator, GUI, CLI | `http://localhost:8001` | where the RCSB downloader listens |
| `MCP_LIGAND_PREPARER_URL` | orchestrator, GUI, CLI | `http://localhost:8002` | ligand preparer |
| `MCP_PROTEIN_PREPARER_URL` | orchestrator, GUI, CLI | `http://localhost:8003` | protein preparer |
| `MCP_MOLDINA_RUNNER_URL` | orchestrator, GUI, CLI | `http://localhost:8004` | docking runner |
| `MCP_SHARED_SECRET` | every tool service, orchestrator, GUI, CLI (`common/config.py`) | none (required) | the secret every `/mcp` request carries as `Authorization: Bearer <secret>`; at least 32 characters |
| `MCP_SERVER_THREADS` | every tool service (`common/config.py`) | `8` | tool worker threads, 1–256 |
| `MCP_HEALTH_RESERVE_THREADS` | every tool service | `4` | extra waitress threads kept free so `/health` answers under load, 1–64 |
| `MAX_JOB_RUNTIME_SECONDS` | every tool service | `3600` | per-tool-call timeout in seconds, 1–604800 |
| `MCP_PATH_ROOTS` | every tool service | `/app/orchestrator_output`, `/app/demo_output`, `/app/cache/validation` | the folders whose first-level folders (work folders) a Tool call's paths must lie in, `os.pathsep`-separated, each absolute |
| `MCP_MAX_REQUEST_BODY_BYTES` | every tool service | `8388608` (8 MiB) | the largest `/mcp` request body; a larger one is answered 413 unread, 1024–1073741824 |
| `DOCKING_LIGAND_FOLDER_ROOTS` | GUI, CLI | none | comma-separated folders a Ligand folder or a local protein or ligand file may lie in, besides the output base (and, for the CLI, its working directory); under Compose the folder must also be mounted into `ui` or `script-runner` |
| `MAX_CO_DOCK_LIGANDS` | moldina-runner | `4` | most ligands one co-dock call may hold, 2–16 |
| `RCSB_DOWNLOADER_PORT`, `LIGAND_PREPARER_PORT`, `PROTEIN_PREPARER_PORT`, `MOLDINA_RUNNER_PORT` | every tool service | `8001`–`8004` | listening ports, 1–65535 |
| `MOLDINA_PATH` | moldina-runner | none (the image sets `/usr/local/bin/moldina`) | the Moldina binary |
| `MOLDINA_WSL_DISTRO` | moldina-runner on Windows | `Ubuntu` | WSL distribution that runs the Linux Moldina binary |
| `OUTPUT_BASE` | GUI | `/workspace/orchestrator_output` | the shared job-folder root |
| `CACHE_DIR` | rcsb-downloader, ligand-preparer, protein-preparer (`common/config.py`) | `./cache` | each service's cache folder, unless `--cache-dir` names one; moldina-runner does not read it (its cache is `--cache-dir`, else `~/.docking_cache/moldina`) |
| `DOCKING_ALLOWED_HOSTS` | every tool service, GUI (`common/config.py`) | none | more `Host` names to answer, comma-separated, besides `localhost`, `127.0.0.1`, `::1` and the service's compose name; a wildcard is refused |
| `RCSB_SEARCH_URL` | rcsb-downloader | `https://search.rcsb.org/rcsbsearch/v2/query` | the RCSB search API (ligand name search) |
| `LLM_PROVIDER` | GUI, CLI | `none` | the LLM provider (`none` works without one) |
| `LLM_MODEL` | GUI, CLI | empty | the model name |
| `LLM_ENDPOINT` | GUI, CLI | `http://localhost:11434` | the Ollama endpoint |
| `LLM_BASE_URL` | GUI, CLI | empty | base URL for `openai_compatible` servers, or to override `metacentrum`'s gateway |
| `LLM_API_KEY` | GUI, CLI | empty | the provider's API key (the CLI's `--llm-api-key` is deprecated: argv is visible to other users) |
| `CLARIFICATION_MODE` | CLI | `hybrid` | how a missing parameter is asked for: `hybrid` (LLM plus deterministic checks) or `legacy` (deterministic only); another value stops the CLI |
| `DOCKING_PLATFORM_SETTINGS_FILE` | GUI | `~/.docking_platform_settings.json` (Compose: `/workspace/ui_settings/.docking_platform_settings.json`) | where the GUI keeps its settings, including a remembered LLM key |

A tool service checks every numeric variable above when it starts; a value that is not an
integer within its range stops it with `ConfigError` naming the variable and the value.

Each tool service started natively (`python -m services.<name>.server`) also takes these options;
an option wins over its variable:

| Option | Services | Default | Meaning |
|---|---|---|---|
| `--host` | all four | `0.0.0.0` | the address to listen on |
| `--port` | all four | the service's `*_PORT` variable, else `8001`–`8004` | the port to listen on |
| `--cache-dir` | all four | `CACHE_DIR`, else `./cache` (moldina-runner: `~/.docking_cache/moldina`) | the cache folder |
| `--moldina-path` | moldina-runner | `MOLDINA_PATH`, else found on its own | the Moldina binary |
| `--wsl-distro` | moldina-runner | `MOLDINA_WSL_DISTRO`, else `Ubuntu` | the WSL distribution on Windows |

A preparer run natively also needs its chemistry lock:
`pip install --require-hashes -r requirements.txt -r requirements/ligand-preparer.txt` (or
`protein-preparer.txt`).

## Test
```
python3 -m pytest                                  # host tier: no socket, no docker, no repo writes
python3 -m pytest -m integration                   # live tier: RCSB or an LLM (local Ollama by default)
DOCKING_IMAGE_TAG=<tag> python3 -m pytest -m docker  # throwaway stack and image checks
python3 -m pytest tests/acceptance/<id>            # one stage's spec tests
```
The GUI, chemistry and real-dock tiers run inside the images' test images (the runtime images
carry no pytest; `./docker_build.sh --tag <tag> --test` builds `mcp-<image>-test:<tag>`, which
the `docker` tier's `script-runner` needs too); the exact commands are in CLAUDE.md and
`.github/workflows/tests.yml`. A throwaway stack by hand (`up` also takes `--service <name>`,
repeatable, and `--project dockingtest-<id>`; `health` reports a service that has stopped):
`python3 tools/stack_harness.py up --tag <tag>`, then `health --project <name>` and
`down --project <name>`.
