# MCP-Based Docking System

A fully containerized molecular docking pipeline using Model Context Protocol (MCP) to coordinate protein preparation, ligand preparation, Moldina docking (PSO or classic Vina search), and an in-browser 3Dmol.js visualization.

**Zero Installation Required:** Everything runs in Docker containers, so you do not need to install Moldina, RDKit, or other dependencies locally.

**Natural Language Interface (optional):** Control the workflow with text commands through a pluggable LLM layer: a cloud provider with an API key, or a local Ollama. The GUI's forms work without any LLM.

> **New here and not a programmer?** Follow **[docs/GETTING_STARTED.md](docs/GETTING_STARTED.md)**: a step-by-step guide from installing Docker Desktop to your first docking run in the web interface, including optional API keys.

## Architecture

```
                 +---------------------------+
                 |  Orchestrator (Agent)     |  <-- Natural language command
                 |  - Parser / slot-filler   |
                 |  - Planner                |
                 |  - MCP client (caller)    |
                 +---------------------------+
                          | JSON-RPC (MCP tool_call)
   -------------------------------------------------------------
   |                |                |                         |
+------+  +-----------+     +-----------+         +-----------+
|RCSB  |  | LigPrep   |     | Moldina   |         | LigPrep   |
|Down- |  | (prep +   |     | (docking) |         | pose      |
|loader|  |  poses)   |     |           |         | -> GUI    |
+------+  +-----------+     +-----------+         +-----------+
```

3D viewing itself happens client-side in the browser (3Dmol.js) — the
fourth box above converts docked poses to PDB/SDF/MOL2, it doesn't render
anything server-side.

## Components

1. **RCSB Downloader** - Fetches protein structures and ligands from RCSB PDB.
2. **Protein Preparer** - Cleans proteins, adds hydrogens, and converts to PDBQT.
3. **Ligand Preparer** - Prepares ligands (protonation, 3D conformers, PDBQT conversion), and converts docked poses to PDB/SDF/MOL2 for the viewer/downloads.
4. **Moldina Runner** - Executes Moldina docking: its PSO search (default) or the classic Vina search, chosen per run.
5. **GUI 3D Viewer** - In-browser 3Dmol.js viewer + visual docking-box picker (no server-side rendering; see [docs/GUI_GUIDE.md](docs/GUI_GUIDE.md)).
6. **LLM Orchestrator** - Provides natural-language workflow orchestration via pluggable LLM providers (none configured by default; cloud or local Ollama).

All services run in Docker containers.

## Quick Start

### Docker Deployment (Recommended - 5 Minutes!)

**Prerequisites:** Docker Desktop (Windows/Mac) or Docker Engine (Linux)

```bash
# 1. Build all Docker images (~5-10 minutes first time)
.\docker_build.ps1      # Windows PowerShell
# ./docker_build.sh     # Linux/Mac

# 2. Give the install its shared secret (once; every /mcp request carries it)
python3 -c "import secrets; print('MCP_SHARED_SECRET=' + secrets.token_hex(32))" >> .env

# 3. Start all services (~30 seconds; about 2.2 GB of images, no LLM)
docker compose up -d

# 4. Check services are healthy
docker compose ps

# 5. Open the GUI and dock from its forms -- no LLM needed:
#    http://localhost:3000
#    The results tab shows the poses in an in-browser 3Dmol.js viewer, with
#    PDBQT/PDB/SDF/MOL2 downloads.

# 6. Optional: an LLM for chat and the natural-language CLI
#    (see "Choose an LLM" below)

# 7. Optional: run the host test tier in Docker (no socket, no docker, no repo writes)
docker compose --profile dev run --rm --no-deps script-runner python -m pytest -p no:cacheprovider
# GUI (NiceGUI) tests need the ui image instead (full file list: docs/DOCKER_DEPLOYMENT.md#gui-tests):
docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace \
  mcp-docking-ui-test:latest python -m pytest -c ui_nice/pytest.ini -p no:cacheprovider \
  tests/test_nicegui_*.py tests/test_ui_comparison.py tests/test_ui_results_rendering.py
```

**See [docs/DOCKER_DEPLOYMENT.md](docs/DOCKER_DEPLOYMENT.md) for the detailed guide.**

### Choose an LLM (optional)

No LLM is configured by default. The GUI's forms, **Run Docking**, the
results viewer and chat commands such as `run`, `use vina`, `history` and
`save results as <name>` all work without one. Only natural-language parsing
needs an LLM: free text in the GUI chat, and the CLI's commands.

Pick one in the GUI's **Settings** (the gear icon, top right), or in `.env`
for the CLI (see [.env.example](.env.example)):

| Option | Download | Notes |
|---|---|---|
| **OpenAI / Anthropic / MetaCentrum** | none | Needs an API key (MetaCentrum: an e-INFRA CZ token). Tick **Remember API key** to keep it across restarts. |
| **Local Ollama** (opt-in container) | ~4.8 GB image + a model | Private and free; runs on the CPU in Docker. |
| **Ollama app on the host** | Ollama installer + a model | Uses the GPU (Apple Metal on Mac). Endpoint `http://host.docker.internal:11434`. |
| **Other OpenAI-compatible server** | depends | LM Studio, vLLM, Groq and similar. |

**Local Ollama in Docker:**

```powershell
# Start the opt-in Ollama container (downloads the ~4.8 GB image once)
docker compose --profile local-llm up -d ollama

```

Then pick **Ollama (local)** in the GUI's Settings. The dialog finds the
running Ollama (the container, or the Ollama app on the host), offers the two
recommended models (the first two below) with their sizes, and downloads the one you pick
with a progress bar; select it and press **Apply settings**. Models persist
in the `ollama-data` volume. Without the GUI, download one with
`docker exec -it mcp-llm ollama pull gemma3:4b`. For the CLI, pass the
provider and model:

```powershell
docker compose --profile dev run --rm script-runner python nlp_orchestrator.py --llm-provider ollama --llm-model gemma3:4b "Download 6lu7 and ATP, prepare and dock"
```

| Model | Download Size | Notes |
|-------|---|---|
| **Gemma 3 4B** (`gemma3:4b`) | 3.3 GB | Lighter; fine for 8–16 GB RAM |
| **Qwen 2.5 Coder 7B Q4** (`qwen2.5-coder:7b-instruct-q4_K_M`) | 4.7 GB | Strong instruction following; 16 GB RAM recommended |
| **Mistral 7B Q4** (`mistral`) | 4.0 GB | Balanced |
| **Phi-3 Mini Q4** (`phi3`) | 2.0 GB | Fastest, lowest memory |

Switching models needs no rebuild: download another model (any name from the
Ollama library can be typed into the dialog's **Download a model** field —
press Enter after typing it, then **Download**) and select it, or pass `--llm-model`. `docker exec -it mcp-llm ollama list` shows what's downloaded.

**See [docs/LLM_ORCHESTRATION.md](docs/LLM_ORCHESTRATION.md) for the natural-language interface, providers and troubleshooting.**

### Natural-Language CLI

With an LLM configured:

```powershell
# Check everything is healthy (no local Python setup required)
docker compose --profile dev run --rm script-runner python nlp_orchestrator.py --check-health

# Run a complete workflow with natural language
docker compose --profile dev run --rm script-runner python nlp_orchestrator.py "Download protein 6lu7 and ligand ATP, prepare them, and dock with center at 10,20,30 and box size 25,30,35"

# Verbosity options (default is 'low' for clean output):
# --verbose low        # Minimal output (default)
# --verbose normal     # Show service logs
# --verbose mcp_demo   # Every Tool call and its full result

# Results automatically saved to ./orchestrator_output/<job_id>/

# A missing docking center/box_size is asked for, and the LLM parses it
# from your free-text answer; --clarification-mode legacy uses fixed prompts.
```

### Local Installation (Optional)

**Note:** Docker is recommended. Local installation only needed for development.

**See [docs/INSTALLATION.md](docs/INSTALLATION.md) for detailed instructions.**

```bash
# Python 3.12 required (not Python 2.7!); every dependency is pinned with hashes
python3.12 -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install --require-hashes -r requirements.txt
pip install --require-hashes -r requirements/ligand-preparer.txt    # chemistry stack
pip install --require-hashes -r requirements/protein-preparer.txt   # adds pdb2pqr, PROPKA

# Every service, the CLI and the GUI read the shared secret from the environment
export MCP_SHARED_SECRET=<the value in .env>       # Windows: $env:MCP_SHARED_SECRET = "..."

# Start core API services individually (ports 8001-8004)
python3 -m services.rcsb_downloader.server
python3 -m services.ligand_preparer.server
python3 -m services.protein_preparer.server
python3 -m services.moldina_runner.server
```
A native service accepts paths only under `MCP_PATH_ROOTS` (default: the containers' `/app/...`
folders); a whole Workflow against native services is not supported. See
[docs/INSTALLATION.md](docs/INSTALLATION.md#starting-services).

### Docker Deployment Details

**No installation required!** All dependencies (Moldina, RDKit, OpenBabel, Meeko) are included in containers.

**Services:**
- RCSB Downloader (port 8001)
- Ligand Preparer (port 8002)
- Protein Preparer (port 8003)
- Moldina Runner (port 8004), with the prebuilt Moldina executable committed under `Moldina/`
- Web GUI (port 3000)

All five images share one ~2 GB base layer, so together they take about
2.2 GB of disk (measured with `docker system df -v`).

**See [docs/DOCKER_DEPLOYMENT.md](docs/DOCKER_DEPLOYMENT.md) for complete Docker guide.**

## Example Workflow

### Using Natural Language

These need an LLM (see [Choose an LLM](#choose-an-llm-optional)): add
`--llm-provider`/`--llm-model`, or export `LLM_PROVIDER`/`LLM_MODEL` in your
shell. A provider's API key goes in `LLM_API_KEY` (exported, or in `.env`), never
on the command line: other users can read a command line in the process list.
`.env` is read only by Docker Compose, so it covers the
`script-runner` commands above, not a `python` run on the host, which needs
`MCP_SHARED_SECRET` exported as well.

```powershell
# Simple command-line mode
python nlp_orchestrator.py "Download 6lu7 and ATP, prepare and dock"
# Or use python3 if needed:
# python3 nlp_orchestrator.py "Download 6lu7 and ATP, prepare and dock"

# Interactive mode with prompts
python nlp_orchestrator.py --interactive

# Interactive commands:
#   state                          -> show active job, parameters, last status
#   history                        -> show revision history table
#   change ligand to HEM           -> update parameters (LLM-extracted)
#   set center to 10,20,30         -> update docking box center
#   search adenosine               -> find RCSB ligand IDs by name, pick one (CLI only)
#   rerun / dock                   -> re-execute invalidated steps only
#   save results as <name>         -> save named result bundle (docking + visualization)
#   save docking as <name>         -> save docking-only bundle
#   save visualization as <name>   -> save visualization-only bundle
#   undo <revision>                -> restore parameters/state to a prior revision
#   new <request>                  -> start a fresh workflow in current session
#   end / quit / exit              -> stop session (so do Ctrl+C, Ctrl+D, end of piped input)
#
# Chained commands: join multiple follow-up commands with "and"/"then" to run
# them in order after one confirmation, e.g.:
#   🧬 > state and save results as trial_a
#   🧬 > change ligand to HEM and rerun docking
#
# Example multi-variant session:
#   🧬 > Download 6lu7 and ATP, prepare and dock with center 10,20,30 and box 25,25,25
#   🧬 > save results as atp_box1
#   🧬 > change ligand to HEM
#   🧬 > rerun
#   🧬 > save results as hem_box1
#   🧬 > set center to 15,18,7
#   🧬 > rerun
#   🧬 > save docking as hem_box2
#   🧬 > history
#   🧬 > undo 3
#   🧬 > end
#
# Note: save is blocked when parameters have been changed but not yet re-executed.
# Run 'rerun' first to sync results with the current parameters.
# The GUI has the same history / undo / save-as commands (panel controls and
# chat) -- see docs/GUI_GUIDE.md.

# Example output (abridged):
# Workflow Summary:
# ==================================================
# Services: get_input_files, prepare_ligands, prepare_protein, dock, visualize
#
# Parameters:
#   Protein: 6lu7
#   Ligands: ATP
#   Docking Center: [10.0, 20.0, 30.0]
#   Box Size: [25.0, 25.0, 25.0]
#
# Executing workflow...
# 📥 STEP 1: Getting input files...
# ...
# WORKFLOW RESULTS
# Job ID: job_20261029_070450_7a1a17
# Status: completed
#
# A missing value (e.g. the box center) is first asked for in a short
# follow-up conversation; see --clarification-mode in docs/LLM_ORCHESTRATION.md.
# Results land in ./orchestrator_output/<job_id>/.
```

### Using Python API

`example_complete_workflow.py` calls each MCP service directly (bypassing the
orchestrator) — it's a standalone demo of the raw service APIs. Its last step
calls `convert_docked_poses`, the same tool behind the workflow's `visualize`
step (see [docs/GUI_GUIDE.md](docs/GUI_GUIDE.md)). It needs `MCP_SHARED_SECRET` (from `.env`)
and reaches the services at `MCP_RCSB_DOWNLOADER_URL`, `MCP_LIGAND_PREPARER_URL`,
`MCP_PROTEIN_PREPARER_URL` and `MCP_MOLDINA_RUNNER_URL` (default `http://localhost:8001`–`8004`);
it exits 1 when a service cannot be reached or a step's result is not `ok` or `partial`.

```bash
python3 example_complete_workflow.py
```
```powershell
$env:PYTHONIOENCODING="utf-8"   # Windows PowerShell: UTF-8 output for the status symbols
python example_complete_workflow.py
```
```text

# Output (abridged; each step prints its details and the paths it wrote):
# ✅ Downloaded protein: .../6LU7.pdb
# ✅ Downloaded 2 ligands:
# ✅ Prepared protein: .../6LU7.pdbqt
# ✅ Prepared 2 ligands:
# ✅ Docking completed!
# ✅ Converted 2 ligand(s):
# DOCKING RESULTS (sorted by best affinity)
# ✅ Workflow completed successfully!
```

**Results in `./demo_output/example_complete_workflow/`** (the example's work folder):
- `downloaded/` - Raw PDB/SDF files
- `prepared_proteins/` - PDBQT receptor files
- `prepared_ligands/` - PDBQT ligand files
- `docking_results/` - Docked poses from Moldina
- `visualization/` - Docked poses as SDF/PDB/MOL2

`example_prepare_ligand.py` is the ligand half alone: it downloads and prepares one ligand, the
ligand of a protein-ligand complex, and several ligands at once, into a folder of `demo_output/`.
It needs the stack up and `MCP_SHARED_SECRET`, reaches `MCP_RCSB_DOWNLOADER_URL` and
`MCP_LIGAND_PREPARER_URL` (default `http://localhost:8001` and `:8002`), and exits 1 when any
example fails:
```bash
python3 example_prepare_ligand.py
```

## Development

### Project Structure

```
docking_platform/
├── common/                      # Shared utilities used across services/ui/cli
│   ├── mcp_base.py             # Base MCP server implementation (Flask + JSON-RPC)
│   ├── mcp_bootstrap.py        # Shared --host/--port/--cache-dir CLI parsing; service logging set-up
│   ├── mcp_client.py           # Shared JSON-RPC MCP client (built by the CLI and GUI composition roots; examples)
│   ├── mcp_tooling.py          # Tool-parameter registration helpers
│   ├── path_confinement.py     # Path confinement: a Tool call's paths stay in one work folder
│   ├── tool_errors.py          # The Tool refusal (MCPToolError), raised by a service's Tool logic
│   ├── tool_port.py            # The tool-call port the orchestrator calls Tools through
│   ├── tool_fake.py            # In-memory fake of the tool-call port, for tests
│   ├── http_retry.py           # Retry/backoff policies for LLM vs MCP HTTP calls
│   ├── file_io.py              # Atomic JSON writes, strict JSON reads, cross-platform FileLock
│   ├── file_utils.py           # Local-folder ligand scanning
│   ├── job_log.py              # Per-Job human-readable job.log
│   ├── param_diff.py           # Which Parameters changed between two sets
│   ├── docking_algorithm.py    # Docking algorithm names and aliases (PSO / Vina)
│   ├── docking_box.py          # The Docking box rule (center, box_size) for parser and runner
│   ├── docking_stop.py         # Per-run file names and the Stop request flag
│   ├── docking_budget.py       # The time budget of a docking call (client timeout, server refusal)
│   ├── docking_bounds.py       # The checked-in ranges of the search numbers, and what was applied
│   ├── docking_seed.py         # The minted random seed of a docking run, and the check of a given one
│   ├── receptor_files.py       # Which prepared receptor file a reader should take
│   ├── run_lock.py             # The lock a live docking run holds on its Job folder
│   ├── batch_status.py         # The ok / partial / failed rule for a Tool's batch result
│   ├── pdb_geometry.py         # Protein centre and box from PDB coordinates
│   ├── path_utils.py           # Host<->container path conversion
│   ├── config.py               # Env-var-backed service settings, checked against their bounds (ConfigError)
│   ├── schemas.py              # MCP tool-definition models
│   └── utils.py                # Validation, checksums, misc helpers
│
├── services/                    # MCP service implementations
│   ├── rcsb_downloader/        # Protein/ligand download service (port 8001)
│   │   ├── structure_source.py # RCSB's port (StructureSource), its adapter and the component-ID check
│   │   └── structure_source_fake.py # In-memory StructureSource, for tests
│   ├── ligand_preparer/        # Ligand prep + docked-pose->PDB/SDF/MOL2 conversion (port 8002)
│   │   ├── chemistry.py        # Protonation, 3D embedding and metal-charge repair (RDKit, dimorphite)
│   │   └── status.py           # What a ligand batch reports, and its error entries
│   ├── protein_preparer/       # Protein preparation service (port 8003)
│   │   ├── receptor.py         # The trustworthy receptor path: pdb2pqr/PROPKA then Meeko's Polymer
│   │   └── naming.py           # Output names, and disambiguation when two inputs share a stem
│   ├── moldina_runner/         # Molecular docking service (port 8004)
│   │   └── pose_table.py       # Reads Moldina's Mode table (parse_mode_table)
│   └── llm_orchestrator/       # LLM-based workflow orchestration
│       ├── llm_base.py         # The LLM port: client and model-server interfaces, typed errors
│       ├── llm_adapters.py     # Provider implementations (Ollama/OpenAI/Anthropic/MetaCentrum/OpenAI-compatible)
│       ├── llm_factory.py      # Provider registry and factory
│       ├── llm_fake.py         # In-memory fakes of the LLM port, for tests
│       ├── intent.py           # What a chat message means, for both front ends: rules, then the LLM classifier
│       ├── workflow_llm_parser.py    # LLM-facing extraction (parse, the LLM intent classifier, extract updates)
│       ├── workflow_parser.py        # Stateful validation/enrichment (WorkflowParser)
│       ├── workflow_definition.py    # Required-parameters-by-step, defaults
│       ├── workflow_state_manager.py # Revisioned checkpoints, undo/restore, the run record
│       ├── orchestrator.py     # Workflow executor (WorkflowOrchestrator)
│       ├── step_table.py       # The step table: each Step's name, upstream Steps and work
│       ├── ligand_inputs.py    # Ligand inputs: the ids ligands are docked as, and their copies
│       ├── request_copies.py   # Ligand copies and co-docking read from the request's words
│       ├── workflow_results.py # The one reader of a Job's workflow_results.json
│       ├── run_sources.py      # Which protein and ligand inputs may be docked together
│       ├── step_outcome.py     # The one reader of a Step's result: its outcome and notes
│       ├── interactive_session.py    # The rules of a Session for both front ends, result bundles
│       ├── rerun_planner.py    # Partial-rerun invalidation planning
│       ├── job_comparator.py   # Cross-job binding-affinity comparison
│       └── job_cleanup.py      # Job-folder retention clean-up (opt-in); removing a Job folder no run used
│
├── ui/                          # GUI logic and helpers, framework-free (the NiceGUI app is ui_nice/; see docs/GUI_GUIDE.md)
│   ├── core/                   # GUI logic on a GuiSession: state, form, uploads, run_control, sessions, chat, box_picker, save_results, results_view, llm_settings
│   ├── worker_cap.py           # docker-compose.yml-aware CPU cap + per-algorithm benchmarked default workers
│   ├── orchestrator_bridge.py  # Background-thread workflow execution, per-run log sink (no stdout capture)
│   ├── job_history.py          # Session list scan, job naming/rename
│   ├── ollama_models.py        # Ollama model listing
│   ├── components/mol_viewer/vendor/  # Vendored 3Dmol.js, served to the viewer element (no build step)
│   ├── results.py              # Results/comparison rendering
│   └── settings.py             # Persisted LLM provider settings, LLM client builder
│
├── ui_nice/                     # The web GUI (NiceGUI, port 3000; persistent sessions: redock, history/undo, save-as)
│   ├── app.py                  # Entry point: the page (one GuiSession per client), /health, /files downloads
│   ├── layout.py               # Header, settings dialog, chat drawer, Setup/Results/Jobs tabs
│   ├── controller.py           # Per-client page controller: progress timer, sync of the views
│   ├── setup_tab.py            # Setup tab: inputs, Docking Box, Advanced, actions, redock dialog, progress
│   ├── chat_drawer.py          # Chat drawer: messages, Run log, input (LLM parse via run.io_bound)
│   ├── box_picker_panel.py     # Setup tab's right side: the visual box picker
│   ├── results_tab.py          # Results tab: viewer + ligand/pose grids, save-as, Job Log, downloads, compare
│   ├── sessions_tab.py         # Jobs tab: revision history + Restore, session lists (Load/Rename/Delete/Compare)
│   ├── settings_dialog.py      # Settings dialog: LLM provider, endpoint, model (Ollama list), API key
│   ├── mol_viewer.py           # 3Dmol.js viewer element (camera kept; box/poses redrawn in place)
│   ├── mol_viewer.js           # Its Vue component (3Dmol.js scene, box overlay, poses)
│   ├── widgets.py              # Small shared NiceGUI widgets
│   └── pytest.ini              # GUI test tier config (NiceGUI User fixture)
│
├── installer/                   # Standalone PyInstaller installer (a package)
│   ├── install.py              # Installer entry point (Docker check/install, build, launch)
│   └── build.sh                # Freezes install.py into a single-file executable
│
├── tests/                       # Unit and integration tests
│   ├── conftest.py, suite_plugin.py  # Opt-in tiers, the default-tier guards, the throwaway_stack fixture
│   ├── harness/                # The only helpers spec tests use to build their world (no assert/if/patching)
│   ├── golden/<id>/            # Reference outputs a stage's tests compare against
│   ├── acceptance/<id>/        # A stage's acceptance checks (written by the acceptance-author only)
│   ├── characterization/<id>/  # Characterisation tests pinned before a structural change
│   ├── contract/<id>/          # Port contract suites
│   ├── fixtures/               # Test data (benzene.sdf, water.sdf, ...)
│   ├── test_*.py               # Per-module/service tests
│   ├── test_mcp_contract.py    # Orchestrator -> MCP tool -> service signatures
│   ├── test_integration.py     # Download-then-prepare, in process (RCSB mocked)
│   ├── test_real_docking.py    # A real dock with the real Moldina binary
│   ├── validation/             # Redocking validation tier (-m validation, a throwaway stack)
│   └── test_docker_integration.py  # Live services, run inside a throwaway stack (-m docker)
│
├── docker/                      # Docker configurations
│   ├── base.Dockerfile         # Base image with common dependencies + non-root user
│   ├── rcsb_downloader.Dockerfile
│   ├── ligand_preparer.Dockerfile
│   ├── protein_preparer.Dockerfile
│   ├── moldina_runner.Dockerfile
│   ├── test.Dockerfile         # Each image's -test variant (the image plus pytest)
│   └── compose.harness.yml     # Override for a throwaway test stack (tools/stack_harness.py)
│
├── requirements/                # Hashed locks (.in -> .txt): base, ligand-preparer, protein-preparer, ui, dev, test,
│                                # installer, tools; chemistry.in is shared by the two preparers' .in files
├── contracts/                   # Machine-readable interchange contracts: schemas and examples
├── evals/<id>/                  # LLM eval sets: cases and a score threshold (-m integration)
├── .github/workflows/           # CI: tests, lint, types, architecture, installer builds
├── .playbook/                   # Engineering-playbook config and gates (spec gate, hooks)
├── .scratch/                    # Issue tracker: one markdown file per issue (docs/agents/issue-tracker.md)
├── .claude/                     # Claude Code project settings
├── tools/                       # Development tooling (a package: tests import tools.<name>)
│   ├── __init__.py
│   ├── stack_harness.py        # Throwaway compose stack for tests (never the owner's stack)
│   ├── ratchet.py              # Every lint suppression kind may only shrink (compared as sets)
│   ├── check_contracts.py      # Validates contract schemas and both sides' examples
│   ├── ci_guard.py             # No paid LLM provider or LLM key in CI
│   ├── lock_requirements.sh    # Recompiles requirements/*.txt with hashes (uv, in a container)
│   ├── mutate.sh               # mutmut on given files, in a container (--tier, --acceptance)
│   ├── mutation.py             # The plan of one mutation run: its image and test selection
│   ├── tiers.py                # The image test tiers: image, pytest arguments and files
│   ├── redocking.py            # Redocking validation: crystal-ligand extraction, in-place RMSD, gates
│   ├── redocking_run.py        # The validation tier's measuring step (inside its container)
│   ├── image_inputs.py         # Which repo files each image is built from
│   └── build_status_page.py    # Builds the plain-language status page in docs/status/
│
├── docs/                        # Documentation
│   ├── API.md                  # MCP tool specifications
│   ├── GUI_GUIDE.md            # Web GUI guide (3Dmol.js viewer, visual box picker)
│   ├── INSTALLATION.md         # Installation guide
│   ├── DOCKER_DEPLOYMENT.md    # Docker deployment guide (incl. security model)
│   ├── LLM_ORCHESTRATION.md    # Natural language interface guide
│   ├── DOCKING_PARAMETERS.md   # Docking parameters reference
│   ├── STATE_PERSISTENCE_STRATEGY.md  # Checkpoint/undo persistence design (CLI + GUI)
│   ├── VERBOSITY_LEVELS.md     # Verbosity modes guide
│   ├── benchmarks/             # Redocking validation: how to run and read it, and the baseline
│   ├── status/                 # Plain-language progress report (status.json and its builder's page)
│   ├── adr/                    # Architecture decision records
│   ├── contracts/              # Interchange contract pages (one per Tool service, the envelope, the job folder)
│   ├── agents/                 # Skill wiring: issue tracker, triage labels, domain docs
│   └── *.md                    # Additional documentation
│
├── Moldina/                     # Moldina executable
│   ├── moldina                 # PSO-based docking binary (prebuilt, committed)
│   └── README.md               # Binary provenance, source, update instructions
│
├── cache/                       # Downloaded structures cache (gitignored)
├── ui_settings/                 # The GUI's saved Settings and a remembered API key (gitignored)
├── demo_output/                 # Example workflow outputs (gitignored)
├── orchestrator_output/         # LLM orchestrator outputs (gitignored, use `cleanup-jobs` to prune)
│
├── nlp_orchestrator.py          # CLI for natural language workflows (also: compare, cleanup-jobs)
├── benchmark_docking.py         # Sequential vs. parallel docking benchmark script
├── benchmark_gui.py             # GUI container CPU/memory sampler (docs/GUI_GUIDE.md "Performance")
├── benchmark_gui_latency.js     # Browser-console GUI interaction-latency snippet
├── benchmark_gui_browser.py     # Headless-browser (Playwright) GUI timing driver
├── example_complete_workflow.py # Example Python API usage
├── example_prepare_ligand.py    # Example ligand preparation
│
├── docker-compose.yml           # Multi-service Docker orchestration
├── Dockerfile.ui                # GUI image (NiceGUI, non-root appuser)
├── docker_build.ps1/.sh         # Docker build scripts
├── docking-platform-installer.spec  # PyInstaller-generated (not committed, see installer/build.sh)
│
├── requirements.txt             # Host development entry point (base + dev + test locks)
├── pytest.ini                   # Pytest configuration (markers, opt-in tiers)
├── ruff.toml, pyproject.toml    # ruff (with its baseline), mypy and mutmut configuration
├── .importlinter                # Architecture contracts (lint-imports)
├── .pre-commit-config.yaml      # ruff, mypy, gitleaks, import-linter on every commit
├── .coveragerc, .dockerignore, .gitattributes
├── conftest.py                  # Playbook spec gate: skips spec tests of stages not yet started
├── VERSION                      # Platform version
├── CLAUDE.md, CODING_STANDARDS.md, GLOSSARY.md  # Agent instructions, review standards, vocabulary
├── .env.example                 # Environment variable reference
├── .gitignore                   # Git ignore rules
├── README.md                    # This file
└── QUICK_START.md              # Quick start guide
```

### Running Tests

```bash
# The host tier: no network, no services, no Moldina binary. What CI runs on Linux and Windows.
# It cannot open a socket, start docker or leave a file in the repo (the run fails if it does).
python3 -m pytest

# The GUI tier (nicegui/pandas/plotly live only in the ui image; full file list in docs/DOCKER_DEPLOYMENT.md)
docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace \
  mcp-docking-ui-test:latest python -m pytest -c ui_nice/pytest.ini -p no:cacheprovider \
  tests/test_nicegui_*.py tests/test_ui_comparison.py tests/test_ui_results_rendering.py

# A real dock with the real Moldina binary, poses converted with RDKit (no network or services needed)
docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace \
  -e MOLDINA_PATH=/workspace/Moldina/moldina \
  mcp-ligand-preparer-test:latest python -m pytest tests/test_real_docking.py \
  tests/acceptance/27/test_stage27_reproducible_poses.py -m image -p no:cacheprovider

# The live-service tests, in a throwaway stack of their own (never a running one)
DOCKING_IMAGE_TAG=latest python3 -m pytest -m docker

# The redocking validation: three known complexes re-docked and measured against their
# crystal poses (about 6 minutes; docs/benchmarks/redocking.md)
DOCKING_IMAGE_TAG=latest python3 -m pytest tests/validation -m validation
```

Opt-in tiers run only when `-m` names them: `integration` (RCSB or an LLM), `validation`
(redocking validation), `docker` (throwaway stack, image checks) and `image` (inside a service
image). A plain `python3 -m pytest` runs none of them.

## Key Features

- **Natural Language Control** - Command workflows with plain text.
- **Three Verbosity Levels** - Choose minimal, detailed, or protocol-level output.
- **Modular LLM Layer** - Provider interface + adapters (no provider by default; Ollama, OpenAI, Anthropic, MetaCentrum, OpenAI-compatible) with runtime model selection.
- **Containerized Deployment** - Run all dependencies in Docker.
- **Moldina Docking** - PSO search (default, fast) or the classic Vina search, selectable per run.
- **In-Browser 3Dmol.js Viewer** - Client-side pose viewing and a visual docking-box picker, no server-side rendering.
- **Cross-Platform** - Works across Windows and Linux path styles.
- **Caching** - Reuses downloaded structures to reduce repeated work.
- **MCP Protocol** - Standard JSON-RPC interface across services.

## Important Notes

### Security: Single-Machine Use Only
- The four tool services answer only a request carrying the shared secret (`Authorization: Bearer <MCP_SHARED_SECRET>`) and a known `Host`; the GUI and the optional Ollama have no login, so the platform is for a **trusted single machine**
- `docker-compose.yml` binds every port to `127.0.0.1` for this reason; do not expose them on the network without a GUI login and TLS in front
- See [docs/DOCKER_DEPLOYMENT.md](docs/DOCKER_DEPLOYMENT.md#production-deployment) for details and what's required before any shared/remote deployment

### Python Version
- **Use `python3` command** (Python 3.12, as Docker and CI use) when `python` points to an incompatible interpreter
- System `python` may be Python 2.7 (not compatible)
- Check: `python3 --version` should show 3.12

### Windows Users
- Use PowerShell (not CMD)
- Set UTF-8 encoding: `$env:PYTHONIOENCODING="utf-8"`
- Use `python3` not `python`

### Viewing Results
- The GUI's in-browser 3Dmol.js viewer needs no desktop viewer and no
  server-side rendering — see [docs/GUI_GUIDE.md](docs/GUI_GUIDE.md)
- Download docked poses as PDBQT (native), PDB, SDF, or MOL2 from the same
  panel

### Job Output Cleanup
`orchestrator_output/` is never pruned automatically. To list (dry run) or delete old jobs:
```bash
# List jobs older than 30 days without deleting anything
python nlp_orchestrator.py cleanup-jobs --older-than-days 30

# Keep only the 20 most recent jobs, actually delete the rest
python nlp_orchestrator.py cleanup-jobs --keep-last 20 --yes
```

## Documentation

- **[docs/GUI_GUIDE.md](docs/GUI_GUIDE.md)** - Web GUI guide: sessions/redock, revision history + undo, saved result bundles, 3Dmol.js viewer, visual docking-box picker, download formats
- **[docs/VERBOSITY_LEVELS.md](docs/VERBOSITY_LEVELS.md)** - Guide to verbosity levels (`low`, `normal`, `mcp_demo`)
- **[docs/LLM_ORCHESTRATION.md](docs/LLM_ORCHESTRATION.md)** - Natural language interface guide and examples
- **[docs/DOCKING_PARAMETERS.md](docs/DOCKING_PARAMETERS.md)** - Comprehensive guide to all docking parameters across all stages
- **[docs/API.md](docs/API.md)** - Complete MCP tool specifications and JSON-RPC examples
- **[docs/GETTING_STARTED.md](docs/GETTING_STARTED.md)** - Step-by-step guide for non-programmers: install, first docking in the GUI, optional LLM/API key setup
- **[docs/INSTALLATION.md](docs/INSTALLATION.md)** - Installation instructions (Docker and local)
- **[docs/DOCKER_DEPLOYMENT.md](docs/DOCKER_DEPLOYMENT.md)** - Docker deployment guide
- **[docs/MOLDINA_DOCKING.md](docs/MOLDINA_DOCKING.md)** - The docking engine: PSO vs. Vina mode, output files, stopping a run
- **[docs/BATCH_DOCKING.md](docs/BATCH_DOCKING.md)** - Docking a folder of ligands, parallel docking and its benchmarks
- **[docs/LIGAND_PREPARATION.md](docs/LIGAND_PREPARATION.md)** / **[docs/PROTEIN_PREPARATION.md](docs/PROTEIN_PREPARATION.md)** - The preparation pipelines
- **[docs/SERVICE_SELECTION_AND_DEPENDENCIES.md](docs/SERVICE_SELECTION_AND_DEPENDENCIES.md)** - Workflow steps, their inputs/outputs and rerun rules
- **[docs/STATE_PERSISTENCE_STRATEGY.md](docs/STATE_PERSISTENCE_STRATEGY.md)** - Checkpoints, history/undo and saved bundles
- **[docs/archive/CHANGELOG.md](docs/archive/CHANGELOG.md)** - What changed until December 2026, by phase

## License

MIT License
