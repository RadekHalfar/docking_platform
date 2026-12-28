# Architecture

This file describes the code as it is. Refactoring candidates are the Future Work rows in
`docs/plan.md`.

## Level
L3: separately deployed tool services, each in its own runtime, talking MCP JSON-RPC over
HTTP. Inside each part the target is L2. Evidence and decision:
`docs/adr/0001-architecture-level.md`.

## Context
```mermaid
flowchart LR
  user([User]) --> gui[Web GUI<br/>ui_nice + ui]
  user --> cli[CLI<br/>nlp_orchestrator.py]
  gui --> orch[Orchestrator library<br/>services/llm_orchestrator]
  cli --> orch
  orch -- MCP JSON-RPC --> rcsb[rcsb-downloader :8001]
  orch -- MCP JSON-RPC --> lig[ligand-preparer :8002]
  orch -- MCP JSON-RPC --> prot[protein-preparer :8003]
  orch -- MCP JSON-RPC --> mold[moldina-runner :8004]
  orch -- HTTP --> llm[(LLM provider<br/>Ollama / OpenAI / Anthropic / OpenAI-compatible / MetaCentrum)]
  rcsb -- HTTPS --> pdb[(RCSB PDB API)]
  mold -- subprocess --> bin[[Moldina binary]]
  lig -- subprocess --> obabel[[Open Babel, optional]]
  prot -- subprocess --> pqr[[pdb2pqr + PROPKA]]
  orch -. shared volume .- out[(OUTPUT_BASE<br/>job folders)]
  rcsb -. shared volume .- out
  lig -. shared volume .- out
  prot -. shared volume .- out
  mold -. shared volume .- out
```

Deployment (`docker-compose.yml`): one container per tool service, `mcp-ui` (GUI with the
orchestrator library inside), `mcp-llm` (Ollama), and `mcp-script-runner` for the CLI. Host
ports are published on 127.0.0.1 only. The orchestrator is a library, not a service: it runs
inside the GUI process or the CLI process.

## Modules
| Module | Purpose | Inbound adapters | Depends on (real imports) |
|---|---|---|---|
| `common/` | Shared kernel: MCP server base and client, JSON file I/O and locks, path mapping, PDB geometry, the prepared receptor's files and atoms (`receptor_files`), docking algorithm names, the Docking box rule, the bounded docking parameters (`docking_bounds`, with `docking_bounds.json`), the `ok`/`partial`/`failed` batch rule (`batch_status`), server config with its bounds, path confinement of Tool arguments (`path_confinement`), the Tool refusal (`tool_errors`), the per-run docking files and the cross-container stop signal (`docking_stop`), the docking time budget (`docking_budget`), the minted random seed of a docking run and the check of a seed a caller names (`docking_seed`), the kernel lock held for a run's life (`run_lock`) | — | stdlib, flask, waitress, pydantic, requests, urllib3 |
| `services/rcsb_downloader/` | Tools `search_ligands`, `download_structures` | `server.py` (MCP) | `common`; requests |
| `services/ligand_preparer/` | Tools `prepare_ligands`, `convert_docked_poses` | `server.py` (MCP) | `common`; rdkit, meeko, dimorphite-dl; obabel (subprocess) |
| `services/protein_preparer/` | Tool `prepare_proteins` | `server.py` (MCP) | `common`; rdkit, gemmi, meeko; pdb2pqr with propka (subprocess) |
| `services/moldina_runner/` | Tool `run_docking` (Moldina PSO or Vina search); `pose_table.py` reads Moldina's Mode table | `server.py` (MCP) | `common`; Moldina binary (subprocess) |
| `services/llm_orchestrator/` | What a chat message means for both front ends (`intent`: the rules, then the LLM classifier), request parsing (LLM), Workflow execution (the Steps are the rows of `step_table.DEFAULT_STEPS`, run by one loop in `orchestrator`; a services list that would leave an earlier result stale is refused before anything runs; ligand ids and renames in `ligand_inputs`), the one reader of a Step's result and of how a run ended (`step_outcome`), the rules of a Session for both front ends (`interactive_session`: the one rerun rule, what a change may set, the local-input precheck), one run of a Job at a time (`job_run`, on `common.run_lock`), the one parameter table (`workflow_definition.PARAMETERS`), the one reader of a Session command's change (`workflow_llm_parser.read_change`), the box-number rule every LLM reader applies and the words each Parameter is named by (`box_numbers`, with `parameter_words.json`), the LLM call policy from checked-in config (`llm_policy`, `llm_policy.json`), the Intent names and save scopes (`intent_names`), the one rule for which inputs may be docked together (`run_sources`), Revisions, Reruns, Comparison, Job clean-up | — (library) | `common`; requests |
| `ui/` | Framework-free GUI core (`ui/core/`; its upload limits are checked-in config, `ui/core/upload_limits.json`), the bridge that runs the orchestrator in a thread, Job history, settings, result charts | — (library) | `common`, `services.llm_orchestrator`; pandas, plotly, yaml |
| `ui_nice/` | NiceGUI web front end | `app.py` (HTTP, port 3000) | `ui`, `ui.core`, `common` (the orchestrator only through `ui.core`); nicegui, fastapi, starlette (the Host check) |
| `nlp_orchestrator.py` | Command-line front end: questions, wording and the interactive loop over the Session module | `main()` (CLI) | `common`, `services.llm_orchestrator`, `services.rcsb_downloader.structure_source` (the component-ID shape check, `is_probable_component_id`; it loads `requests`; import-linter cannot check the top-level CLI) |
| `installer/` | One-file installer: installs Docker, builds images, starts the stack | `install.py` (CLI) | stdlib only |
| Top-level scripts | `benchmark_*.py`, `benchmark_gui_latency.js`, `example_*.py`, `docker_build.*` | CLI | `common`, `services.llm_orchestrator` (`benchmark_docking.py` reads a Job's results through `workflow_results`); requests, playwright |
| Build and test configuration | `docker/` (the Dockerfiles and the throwaway stack's compose override), `Dockerfile.ui`, `docker-compose.yml`, `requirements/` (the `.in` files and their hashed locks), `contracts/` (the schemas, owned by the producing service's module), `pytest.ini`, `pyproject.toml`, `ruff.toml`, `.importlinter`, `.pre-commit-config.yaml`, `.github/workflows/` | — | — |
| Test support | `conftest.py` (loads the playbook's spec gate, `.playbook/spec_gate.py`), `tests/conftest.py`, `tests/suite_plugin.py` (tiers, the socket, docker and repo-write guards, the `throwaway_stack` fixture), `tests/harness/` (the functions spec tests call), the fakes and stubs (`tests/docker_stub.py`, `tests/installer_fakes.py`, `tests/service_stubs.py`) | pytest plugin | `tools.stack_harness`, the code under test |
| `tools/` | Development tooling, a regular package (`tools.<name>`): the **Throwaway stack** harness, lint ratchet, contract checker, CI guard, requirement locks, the tier manifest (`tiers.py`), mutation runner (`mutate.sh` with its run plan, `mutation.py`), the redocking validation tools (`redocking.py`, `redocking_run.py`), the status-page builder (not part of any image) | CLI | `common` (`pdb_geometry`, `mcp_client`, `tool_port`, `batch_status`, `config`, `docking_seed`, for the redocking tools); stdlib, jsonschema, pyyaml; rdkit (redocking, in the `chem-runner` container only); docker CLI |

Module-level import graph (from an AST scan of every tracked `.py` file outside `tests/` and `evals/`; no cycles; `.importlinter` does not cover `tools`). The eval sets (`evals/<id>/`) import `services.llm_orchestrator`, as tests do:

```mermaid
flowchart TD
  ui_nice --> ui_core[ui.core]
  ui_nice --> ui
  ui_nice --> common
  ui_core --> ui
  ui_core --> orch[services.llm_orchestrator]
  ui_core --> common
  ui --> orch
  ui --> common
  cli[nlp_orchestrator.py] --> orch
  cli --> common
  cli -. is_probable_component_id .-> rcsb
  orch --> common
  rcsb[services.rcsb_downloader] --> common
  lig[services.ligand_preparer] --> common
  prot[services.protein_preparer] --> common
  mold[services.moldina_runner] --> common
  scripts[benchmark_* / example_*] --> common
  scripts --> orch
  tools --> common
```

The tool services import nothing from each other or from the orchestrator. The orchestrator
reaches them only through the tool-call port (`ToolServices`, `common/tool_port.py`), whose
adapter `HttpToolServices` (`common/mcp_client.py`) sends the MCP calls and the `/health` checks.
Every `/mcp` request carries the shared secret (`MCP_SHARED_SECRET`) as a Bearer token.

## External dependencies by A4 category
| Dependency | Used by | A4 category | Port today |
|---|---|---|---|
| LLM providers (Ollama, OpenAI, Anthropic, OpenAI-compatible, MetaCentrum) | `services/llm_orchestrator/llm_adapters.py` | True external | `BaseLLMClient` (`llm_base.py`), 5 adapters, one `LLM_PROVIDERS` entry each, built by `llm_factory.create_llm_client`; `docs/adr/0002-llm-port.md` |
| Ollama's model store | `ui/ollama_models.py` | True external | `ModelServer` (`llm_base.py`), 1 adapter, built by `llm_factory.create_model_server` |
| RCSB PDB API | `services/rcsb_downloader/structure_source.py` | True external | `StructureSource`, 1 adapter `RcsbStructureSource` (the one module of the package that imports `requests`); `RCSBDownloader` builds it by default, tests pass `source=` |
| Tool services (MCP over HTTP) | orchestrator, CLI, GUI | Remote but owned | `ToolServices` (`common/tool_port.py`), 1 adapter `HttpToolServices` (`common/mcp_client.py`), injected into `WorkflowOrchestrator` |
| Moldina binary, Open Babel, pdb2pqr | `moldina_runner`, `ligand_preparer`, `protein_preparer` | Local executable (in-image) | none; called through `subprocess` |
| RDKit, Meeko, gemmi, dimorphite-dl, PROPKA (through pdb2pqr) | preparers | In-process | none (correct per A4) |
| Shared output volume, job folders | all parts | Local-substitutable | none; tests use temp dirs (correct per A4) |

## Ports
| Port | A4 category | Adapters | Fake | Contract suite |
|---|---|---|---|---|
| `BaseLLMClient` | True external | Ollama, OpenAI, Anthropic, OpenAI-compatible, MetaCentrum | `FakeLLMClient` | `tests/contract/11/` |
| `ModelServer` | True external | Ollama | `FakeModelServer` | `tests/contract/11/` |
| `ToolServices` | Remote but owned | `HttpToolServices` (`common/mcp_client.py`) | `FakeToolServices` (`common/tool_fake.py`) | `tests/contract/13/` |
| `StructureSource` | True external | `RcsbStructureSource` (`services/rcsb_downloader/structure_source.py`) | `FakeStructureSource` (`services/rcsb_downloader/structure_source_fake.py`) | `tests/contract/22/` |

## Interchange contracts
The parts talk over seven contracts, each a page with its producer, consumers, version and
compatibility policy, and a v1 schema with examples under `contracts/<name>/` (checked by
`tools/check_contracts.py`, and against the producers and consumers by `tests/contract/14/`):

| Contract | Between |
|---|---|
| [mcp-envelope](contracts/mcp-envelope.md) | every caller and the four Tool services: `/mcp`, `tools/list`, `tool_call`, the shared secret, the error codes |
| [rcsb-downloader](contracts/rcsb-downloader.md) | the orchestrator and the CLI's ligand search, and `rcsb-downloader` |
| [ligand-preparer](contracts/ligand-preparer.md) | the orchestrator and `ligand-preparer` (preparation and pose conversion) |
| [protein-preparer](contracts/protein-preparer.md) | the orchestrator and `protein-preparer` |
| [moldina-runner](contracts/moldina-runner.md) | the orchestrator, the GUI's progress view and `moldina-runner` |
| [job-folder](contracts/job-folder.md) | the orchestrator and `moldina-runner` (writers) and both front ends, Comparison and the Results view (readers), on the shared volume |
| [saved-bundle](contracts/saved-bundle.md) | the save gate (writer) and people (readers): no code reads a bundle back |

## Composition roots
There is no single composition root; each process wires itself:
- `services/<name>/server.py`: reads `ServerSettings` and the shared secret once
  (`common/mcp_bootstrap.load_server_config`), builds the service object and registers its MCP tools.
  Each server also takes that object as an optional keyword (`downloader=`, `preparer=`, `runner=`),
  so a test can build the real server and handlers around a stand-in
  (`tests/service_stubs.py`, `harness.stubbed_tool_server`).
- `ui_nice/app.py`: loads settings, builds the LLM client (`ui/settings.py` →
  `llm_factory`) and one `HttpToolServices` from `load_tool_service_settings()`, and creates
  one GUI Session per browser client.
- `nlp_orchestrator.py` `main()`: parses arguments, builds the LLM client, an
  `HttpToolServices` from `load_tool_service_settings()` and the `WorkflowOrchestrator`.

## Test and validation tooling
`tools/stack_harness.py` brings up a throwaway compose project (`dockingtest-<id>`, its own
volumes, ephemeral 127.0.0.1 ports) for the tiers that need real services. No service in it
takes an LLM provider or key from the repository's `.env`: `ui`, `script-runner` and
`chem-runner` get `LLM_PROVIDER=none` and an empty key, and a run that needs an LLM passes the
local Ollama with `-e` (`LLM_PROVIDER=ollama`, `LLM_ENDPOINT`, `LLM_MODEL`). Each stack
generates its own `MCP_SHARED_SECRET`; `harness.stack_tool_services(stack)` builds the adapter for it.

The `validation` tier (`tests/validation/`, opt-in, never in CI) is the redocking validation: it
re-docks the crystal ligand of 1HSG, 6W63 and 1STP through the real services and measures each
pose in place against its crystal pose (`tools/redocking.py`). Two levels, because the
measurement needs RDKit, Meeko and the services' hostnames at once: `tools/redocking_run.py` runs
inside a one-off `chem-runner` container of the throwaway project — a `dev`-profile compose
service on the ligand-preparer image with the repository mounted read-only — and records its
numbers; the host-side tier judges them against `docs/benchmarks/redocking_baseline.json`.
`docs/benchmarks/redocking.md` holds the gates, the budget and what a miss means.

## Enforcement
`lint-imports` reads `.importlinter`. It runs in the pre-commit hook and in the CI job
`architecture` (`.github/workflows/ci.yml`). Ratchet exceptions remaining: none (`.importlinter` lists no
`ignore_imports`); `tools/ratchet.py check` in the CI job `ratchet` fails a
push that adds a suppression of any kind it reads (the per-file pairs, ruff's ignore, exclude and
select entries, inline `# noqa` and `# type: ignore`, whole-file switches, the import-linter
exceptions and contracts). `nlp_orchestrator.py` is a top-level module, which
import-linter cannot take as a root, so its imports are checked in review only.
