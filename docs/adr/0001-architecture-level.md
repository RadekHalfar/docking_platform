# 0001 — Architecture level

- Status: accepted
- Date: 2026-12-01

## Context
The docking platform turns a free-text or form **Request** into a docking **Workflow** and runs
it against separately deployed **Tool services**. Evidence for each A0 trigger, checked in the
code during the R0 baseline review:

- **Long-running processes (L1):** four Flask/waitress tool services (`services/*/server.py`
  via `common/mcp_base.py`) and the NiceGUI web server (`ui_nice/app.py`).
- **External systems (L1):** the RCSB PDB HTTP API (`services/rcsb_downloader`), and LLM
  providers Ollama, OpenAI, Anthropic and OpenAI-compatible endpoints such as MetaCentrum
  (`services/llm_orchestrator/llm_adapters.py`).
- **Use cases (L2, three or more):** dock from a Request, change Parameters and Rerun/Redock,
  Undo to a Revision, Save results, Compare Jobs, clean up Jobs, search a Ligand, pick a
  Docking box.
- **Inbound adapters (L2, two or more):** the CLI (`nlp_orchestrator.py`), the web GUI
  (`ui_nice/`), and the MCP JSON-RPC endpoints of each tool service.
- **Separately deployed parts (L3):** each tool service and the GUI run as their own container
  with their own runtime: RDKit and Meeko in the ligand preparer, gemmi in the protein
  preparer, the Moldina binary in the Moldina runner, NiceGUI, pandas and plotly in the GUI.
  They talk over MCP JSON-RPC on HTTP (`docker-compose.yml`). A renamed tool parameter breaks
  at runtime, not at import (`tests/test_mcp_contract.py` exists for this reason).

All parts are built from one repository with one `VERSION` and released together.

## Decision
Level **L3**, with the **Full** process profile. The tool services run in their own runtimes
and talk over a wire protocol, which meets the L3 trigger. The JSON-RPC boundary has the
failure mode that interchange contracts exist to catch. The owner chose L3 over L2 on
2026-12-01, during the R0 baseline.

## Alternatives considered
- **L2 (Standard profile):** treat the containers as one product released together and guard
  the MCP boundary with `tests/test_mcp_contract.py` only. Rejected because the parts already
  have separate runtimes and drift between them shows up only at runtime. A versioned
  contract with a compatibility policy makes that drift visible in review.

## Consequences
- Structure used: L2 inside each part (thin layers, a composition root, ports per A4
  category), plus interchange contracts between parts (development_process_rules §5). Each
  tool service's MCP tool set gets a contract in `docs/contracts/` with a schema, examples and
  a compatibility policy, via `/define-contract`: `docs/contracts/` holds them, with their
  schemas in `contracts/` (checked by `tools/check_contracts.py`).
- Enforced today in `.importlinter`: system layers (`ui_nice` → `ui` → `services` →
  `common`), independence of the separately deployed services, transport-free tool logic, a
  framework-free UI core, `common` free of chemistry and UI runtimes, LLM adapters reached
  only through the factory, and the GUI reaching the orchestrator only through `ui.core`. No
  ratchet exception is left: the baseline's were removed as the code was fixed.
- **Inside each part the code stays flat modules, not vertical slices (CF-11).** The ratchet
  reaching 0 means the contracts above hold, not that the "L2 inside each part" structure has
  been built: `services/llm_orchestrator` and `ui/core` are flat modules with one use-case
  family each, and slices would add structure nothing varies across. The trigger to introduce
  slices (A1/A2 contracts) is the plan's Future Work row: a third inbound adapter, a second
  engine (docking), or a second use-case family in either part.
- True-external dependencies (LLM providers, RCSB) need a port, a fake and a contract suite
  (A4). Both have them: the LLM port `BaseLLMClient` with `FakeLLMClient` and
  `tests/contract/11/`, and RCSB's `StructureSource` with `FakeStructureSource` and
  `tests/contract/22/` (`docs/architecture.md`, Ports).
- The level is revisited downward if the tool services are merged into one process. It is
  revisited upward (separate plans per part) if a tool service gets its own release cycle or
  a consumer outside this repository.
