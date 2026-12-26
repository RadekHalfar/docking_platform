# Installation Guide

> Not a programmer? [GETTING_STARTED.md](GETTING_STARTED.md) walks through installation and a first docking run step by step.

## ⚡ Recommended: Docker Deployment

**No local installation needed!** Docker containers include all dependencies (Moldina, RDKit, OpenBabel, Meeko).

**Prerequisites:**
- Docker Desktop (Windows/Mac) or Docker Engine (Linux)
- 8 GB RAM (16 GB recommended if you add the optional local LLM)
- 10 GB free disk space: the images take about 2.2 GB, and building them
  needs room for intermediate layers. The optional local LLM adds about
  8–9.5 GB (the Ollama image plus a model).

**Quick Start:**
```bash
# See DOCKER_DEPLOYMENT.md for the complete guide
.\docker_build.ps1        # Build images (Windows; Linux/macOS: ./docker_build.sh)
# A shared secret for the services, in a .env only you can read (umask: Linux/macOS shells):
(umask 077 && python3 -c "import secrets; print('MCP_SHARED_SECRET=' + secrets.token_hex(32))" >> .env)
docker compose up -d      # Start services
# Then dock from the GUI at http://localhost:3000 (no LLM needed).
# The natural-language CLI needs an LLM first (see LLM_ORCHESTRATION.md), e.g.:
docker compose --profile local-llm up -d ollama
docker exec -it mcp-llm ollama pull gemma3:4b
docker compose --profile dev run --rm script-runner python nlp_orchestrator.py --llm-provider ollama --llm-model gemma3:4b "Download 6lu7 and ATP, prepare and dock"
```

**→ For Docker deployment, see [DOCKER_DEPLOYMENT.md](DOCKER_DEPLOYMENT.md)**

---

## Installer Script (Convenience Wrapper — Requires a Clone)

`installer/install.py` automates the steps above **for people who already
have this repo cloned**: it checks for Docker (installing it if missing),
builds the platform's images (the base image, then `docker compose build`), starts the stack,
waits for the GUI to become healthy, opens your browser to it, and writes a
launcher script (`docking-platform.bat` / `.command` / `.sh`) next to the
compose file, so you can double-click that next time instead of re-running the
installer. Docker's own installer is downloaded into a fresh private temporary
folder and only the downloaded, checked file is run.

**It is not a zero-dependency, no-clone download.** The platform's own images
(`rcsb-downloader`, `ligand-preparer`, `protein-preparer`, `moldina-runner`,
`ui`) are only ever built locally
from the Dockerfiles in this repo — they are not published to any container
registry — so the installer needs the Dockerfiles alongside `docker-compose.yml`,
which means a git clone. No LLM is installed: the GUI's forms work without
one, and an LLM can be added later (a cloud provider's API key, or the
opt-in local Ollama; see the README's "Choose an LLM").

Run it from the repo root — it's a single, dependency-free Python script, no
`pip install` needed to run it from source:

```bash
# See the steps it would take without actually doing anything:
python installer/install.py --dry-run

# Run for real (installs Docker if needed, builds images, starts the stack,
# opens the browser). Must be run from inside the clone:
python installer/install.py

# Or point it at a compose file explicitly, e.g. from another directory:
python installer/install.py --compose-file /path/to/docking_platform/docker-compose.yml
```

**System requirements:** 8 GB RAM, 10 GB free disk space, a Docker-compatible
OS (Windows 10/11, macOS, or Linux).

**Building a standalone binary:** if you'd rather double-click an `.exe` than
run a Python script, freeze it with PyInstaller via `installer/build.sh` (or
the `Build Installer` GitHub Actions workflow, which builds it for Windows,
Mac, and Linux, and uploads each as a workflow artifact). `installer/build.sh`
leaves the binary at `installer/dist/docking-platform-installer[.exe]`. Copy
it into the repo root (or always pass `--compose-file`) before running it —
double-clicking it from an arbitrary folder with no `docker-compose.yml`
nearby stops with "docker-compose.yml not found. Run this from inside a clone
of the docking-platform repo, or pass --compose-file path/to/docker-compose.yml."
rather than doing anything unexpected.

**Troubleshooting:**
- *"docker-compose.yml not found"*: you're not running the installer from
  inside a clone of this repo. `cd` into it, or pass `--compose-file`.
- *"Add your user to the docker group"* at step [1/5] (Linux): Docker is
  installed but your user may not use its socket. Run
  `sudo usermod -aG docker $USER`, log out and back in (or run
  `newgrp docker`), and re-run the installer.
- *"Restart your shell so docker is on PATH"* at step [1/5] (Windows): Docker
  Desktop is installed, but the terminal you ran the installer from was opened
  before it was. Close it, open a new one, and re-run the installer.
- *"This looks like a WSL distribution, and `docker` is not on its PATH"* at step [1/5]:
  the installer will not put a second Docker engine inside WSL. Install Docker
  Desktop on Windows, turn on its WSL integration for this distribution (Settings ->
  Resources -> WSL integration), and re-run the installer.
- *"Installing Docker failed: <step>: <reason>"*: the step names what failed
  (downloading Docker's installer, checking the download, or running it).
  Install Docker yourself from docs.docker.com and re-run the installer.
- *Docker Desktop won't start / installer hangs at step [2/5]*: start Docker
  Desktop manually and re-run the installer — it will skip straight to
  building images once the daemon is reachable.
- *"Building the images failed" at step [3/5]*: make sure you have the full
  repo checked out (the `Dockerfile*` files must be present, not just
  `docker-compose.yml`).
- *`docker compose up` fails at step [4/5]* with a container-name conflict:
  another instance of the stack is already running (e.g. started manually
  elsewhere) — stop it first with `docker compose down`.
- *Port 3000 already in use*: stop whatever else is bound to it, or edit
  `docker-compose.yml`'s `ui.ports` mapping and re-run
  `docker compose up -d`.
- *The chat says it needs an LLM*: none is configured by default. Pick a
  provider in the GUI's Settings. For a local one, start Ollama first:
  `docker compose --profile local-llm up -d ollama`.
- *Chat parsing fails with Ollama selected*: the Ollama container isn't
  running (it's opt-in) or has no model yet. Settings says which: "Ollama
  isn't running" (start it as above, then **Re-check**), or "No models
  downloaded yet" (download one there, e.g. `gemma3:4b`).
- *Installer times out at step [5/5]*: run `docker compose logs` to see
  which service failed to become healthy.

The installer needs a clone of this repository. On a version tag the `Build Installer` workflow
also builds it as a single-file binary per platform, published as workflow artifacts; the binary
still runs from inside a clone.

---

## Alternative: Local Installation (Development Only)

Only use local installation for development or when Docker is unavailable.

### Prerequisites

- **Python 3.12** (the suite stops on anything older; Python 2.7 will not work)
- **Git** (optional, for cloning repository)

## Installation Methods

### Method 1: Docker (Recommended)

All services and dependencies are pre-packaged in Docker images.

```bash
docker compose up -d
```

### Method 2: A Python 3.12 virtual environment with the hashed locks

Every dependency is pinned with hashes in `requirements/*.txt` (compiled from `.in` by
`tools/lock_requirements.sh`), the same files the images install. See
[install.md](install.md) for the full list.

```bash
# 1. Create and activate a Python 3.12 environment (from the repository root)
python3.12 -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate

# 2. The shared core and the development tooling
pip install --require-hashes -r requirements.txt

# 3. The chemistry stack of the service you work on
pip install --require-hashes -r requirements/ligand-preparer.txt    # RDKit, Meeko, dimorphite-dl
pip install --require-hashes -r requirements/protein-preparer.txt   # adds pdb2pqr, PROPKA
```

**Note:** Without step 3 the preparers do not work; their tests skip on the host and run in
the service images instead.

## Verifying Installation

### Check Python Version
```bash
python3 --version
# Should be 3.12
```

### Check RDKit Installation
```bash
python3 -c "from rdkit import Chem; print('RDKit OK')"
```

### Check Meeko Installation (Optional but Recommended)
```bash
python3 -c "from meeko import MoleculePreparation; print('Meeko OK')"
```

### Check OpenBabel Installation (Optional)
```bash
obabel --version
```

## Running Tests

### The Host Tier (what CI runs)
```bash
pytest
```

A plain `pytest` runs only the host tier: tests that need the network, an LLM,
Docker or a service image carry an opt-in marker (`integration`, `validation`,
`docker`, `image`) and run only when `-m` names it. The host tier cannot open a
socket, start `docker` or leave a file in the repository; a run that does fails.
The GUI tier, the real-docking test and the live-service tests run in Docker;
see the README's "Running Tests".

### Specific Test Files
```bash
# Core tests (no chemistry packages needed)
pytest tests/test_schemas.py tests/test_utils.py tests/test_mcp_base.py -v

# RCSB Downloader tests (no chemistry packages needed)
pytest tests/test_rcsb_downloader.py -v

# Ligand Preparer tests (requires RDKit)
pytest tests/test_ligand_preparer.py -v
```

### With Coverage Report
```bash
pytest tests/ --cov=. --cov-report=html
# Open htmlcov/index.html in browser
```

### Tests Requiring Optional Dependencies
Tests that need RDKit (or Meeko) skip themselves when it isn't installed, so
no marker is needed.

## Starting Services

Each MCP service can be run independently. Every one of them reads the shared secret from the
environment and stops without it, so export it first (the value is the `MCP_SHARED_SECRET` line
of `.env`):

```bash
export MCP_SHARED_SECRET=<the value in .env>     # Windows: $env:MCP_SHARED_SECRET = "..."
```

A native service accepts path arguments only under its path roots, which default to the
containers' `/app/orchestrator_output`, `/app/demo_output` and `/app/cache/validation`. Set
`MCP_PATH_ROOTS` (os.pathsep-separated absolute folders) to the folders you pass it. The CLI and
the GUI map a Job's paths to `/app/...` for the containers, so a whole Workflow against native
services is not supported (`.scratch/stage19b-findings/issues/03-native-workflow-paths.md`);
run a native service to develop it and call it directly.

### RCSB Downloader
```bash
python -m services.rcsb_downloader.server
# Runs on http://localhost:8001
```

### Ligand Preparer (Requires RDKit)
```bash
python -m services.ligand_preparer.server
# Runs on http://localhost:8002
```

### Protein Preparer
```bash
python -m services.protein_preparer.server
# Runs on http://localhost:8003
```

### Moldina Runner (Requires the Moldina binary)
```bash
python -m services.moldina_runner.server
# Runs on http://localhost:8004
```

### Check Service Health
```bash
curl http://localhost:8001/health
# {"service": "rcsb_downloader", "status": "ok"}
```

## Testing Services

### Using curl
```bash
# List available tools
curl -X POST http://localhost:8001/mcp \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $MCP_SHARED_SECRET" \
  -d '{
    "jsonrpc": "2.0",
    "id": "1",
    "method": "tools/list"
  }'

# Download a structure
curl -X POST http://localhost:8001/mcp \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $MCP_SHARED_SECRET" \
  -d '{
    "jsonrpc": "2.0",
    "id": "2",
    "method": "tool_call",
    "params": {
      "name": "download_structures",
      "arguments": {
        "protein_id": "1CRN",
        "save_dir": "/app/orchestrator_output/my_work/downloads"
      }
    }
  }'
```

## Troubleshooting

### Issue: "RDKit is required but not installed", or `ModuleNotFoundError: No module named 'rdkit'` (or `'meeko'`)
**Solution:** Install the service's pinned chemistry stack:
```bash
pip install --require-hashes -r requirements/ligand-preparer.txt
```

### Issue: "ModuleNotFoundError: No module named 'common'"
**Solution:** Make sure you're running from the project root directory and Python can find the modules:
```bash
cd docking_platform
export PYTHONPATH="${PYTHONPATH}:$(pwd)"  # Linux/Mac
$env:PYTHONPATH = "$env:PYTHONPATH;$PWD"  # Windows PowerShell
```

### Issue: "Address already in use"
**Solution:** Service port is occupied. Either:
- Stop the existing service
- Change the **host** port in `.env` (only remaps what's exposed to your machine; the container keeps using its normal internal port, so no other config needs to change):
```bash
RCSB_DOWNLOADER_PORT=8011
LIGAND_PREPARER_PORT=8012
PROTEIN_PREPARER_PORT=8013
MOLDINA_RUNNER_PORT=8014
```
Then restart with `docker compose up -d` (or `docker compose down && docker compose up -d` if services are already running) for the new mapping to take effect.

### Issue: "pytest: command not found"
**Solution:** Install pytest:
```bash
pip install --require-hashes -r requirements.txt
```

### Issue: RDKit or Meeko tests are skipped on the host
**Solution:** This is expected when RDKit is not installed: tests that need it skip themselves. The chemistry tests run in the service images (CLAUDE.md, "Chemistry tier"), or install `requirements/ligand-preparer.txt`.

## Environment Configuration

Create a `.env` file in the project root:

```bash
# Copy the example file, readable by you only (it will hold the shared secret)
install -m 600 .env.example .env    # Windows: Copy-Item .env.example .env

# Edit as needed
nano .env  # or your preferred editor
```

Docker Compose reads `.env` and passes on the shared secret `MCP_SHARED_SECRET`
(required, at least 32 characters; the installer writes a generated one), the
host-side service ports and the `LLM_*` variables (to the `ui` and
`script-runner` containers), and, when set, `DOCKING_ALLOWED_HOSTS`,
`MCP_PATH_ROOTS`, `MCP_MAX_REQUEST_BODY_BYTES`, `DOCKING_LIGAND_FOLDER_ROOTS` and
`DOCKING_IMAGE_TAG` ([install.md](install.md) says what each means):
```bash
# Required; generate one with: python3 -c "import secrets; print(secrets.token_hex(32))"
MCP_SHARED_SECRET=

# Host-side service ports
RCSB_DOWNLOADER_PORT=8001
LIGAND_PREPARER_PORT=8002
PROTEIN_PREPARER_PORT=8003
MOLDINA_RUNNER_PORT=8004

# LLM for the GUI chat and the CLI (default: none)
LLM_PROVIDER=ollama
LLM_MODEL=gemma3:4b
```

No Python code loads `.env`. For a local (non-Docker) run, export the
variables in your shell instead, e.g. `export LLM_PROVIDER=ollama`.
A local run of a service, the CLI or the GUI needs `MCP_SHARED_SECRET` exported too.
`CACHE_DIR`, `RCSB_SEARCH_URL` and `MAX_JOB_RUNTIME_SECONDS` are read only
this way; `.env.example` describes each one.

## Development Setup

### Install Development Dependencies
```bash
pip install --require-hashes -r requirements.txt   # shared core, dev tooling, test runner
pre-commit install
```

### Linting and Formatting
```bash
pre-commit run --all-files   # ruff (rules in ruff.toml), mypy, gitleaks, import-linter
```

### Type Checking
```bash
mypy   # the files listed under [tool.mypy] in pyproject.toml
```

## Next Steps

After installation:

1. **Read the documentation**: [../QUICK_START.md](../QUICK_START.md) for the
   fastest path to a working workflow, then `docs/API.md` for the wire-level
   reference and `docs/LLM_ORCHESTRATION.md` for the natural-language CLI
2. **Run the tests**: `pytest`
3. **Start services**: Try the RCSB Downloader first
4. **Explore examples**: Check `example_complete_workflow.py` and the test
   files for direct-API usage examples

## Minimum System Requirements

The requirements are in [install.md](install.md#prerequisites): 8 GB RAM and about 10 GB of free
disk for the images and their build layers (16 GB RAM with the optional local LLM).
- **OS**: Windows 10/11, Linux, macOS

## Recommended System Requirements

- **CPU**: 4+ cores
- **RAM**: 16 GB
- **Disk**: 10 GB+ (for docking data)
- **OS**: Linux (Ubuntu 20.04+) or macOS

## Support

For issues and questions:
1. Check this installation guide
2. Review documentation in `docs/`
3. Check test files for examples
4. Review error messages and logs
