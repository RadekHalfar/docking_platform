# Verbosity Levels Guide

`nlp_orchestrator.py` supports three verbosity levels that control output detail during workflow execution.

The examples assume an LLM is configured (`LLM_PROVIDER`/`LLM_MODEL` in `.env`
for a `script-runner` run, exported in the shell for a run on the host, or
`--llm-provider`/`--llm-model`); see [LLM_ORCHESTRATION.md](LLM_ORCHESTRATION.md).

## Overview

| Level | Flag | Purpose | Use Case |
|-------|------|---------|----------|
| **Low** | `--verbose low` (default) | Minimal output, step summaries only | Production use, clean output |
| **Normal** | `--verbose normal` | Show service logs and detailed progress | Development and debugging |
| **MCP Demo** | `--verbose mcp_demo` | Every Tool call and its full result | Demonstrating Model Context Protocol |

## Low Verbosity (Default)

**Usage:**
```bash
python nlp_orchestrator.py "Download 6lu7 and ATP, prepare and dock"
# or explicitly:
python nlp_orchestrator.py --verbose low "Download 6lu7 and ATP, prepare and dock"
```

**Output Example** (one call: the Tool call the orchestrator makes, then the Tool's result):
```
📥 STEP 1: Getting input files...

................................................................................
📡 MCP Client → Server (rcsb_downloader)
................................................................................

Tool call:
{
  "service": "rcsb_downloader",
  "tool": "download_structures",
  "arguments": {
    "protein_id": "6lu7",
    "ligand_ids": ["ATP"],
    "formats": {
      "protein": "pdb",
      "ligand": "sdf"
    },
    "save_dir": "/app/orchestrator_output/job_20261029_070450_7a1a17/downloads"
  }
}
────────────────────────────────────────────────────────────────────────────────

................................................................................
📡 MCP Server (rcsb_downloader) → Client
................................................................................

Result:
{
  "status": "ok",
  "protein_path": "/app/orchestrator_output/job_20261029_070450_7a1a17/downloads/6LU7.pdb",
  "ligand_paths": ["/app/orchestrator_output/job_20261029_070450_7a1a17/downloads/ATP.sdf"],
  ...
}
────────────────────────────────────────────────────────────────────────────────
```

A refused call shows `Error:` with the service's code and message instead of `Result:`. On the
wire each call is a JSON-RPC 2.0 `tool_call` request with an id `<tool>-<8 hex digits>` and the
shared secret; [API.md](API.md) shows the envelope.

**Features:**
- Clean, emoji-based step indicators
- Brief success/failure messages
- No internal service logging
- Ideal for production workflows and demos
- A Step that reports problems (a `partial` or `failed` status, skipped ligands, a fallback)
  prints `⚠️` with one indented line per problem instead of `✅`, and the run then ends with
  `⚠️ WORKFLOW COMPLETED WITH WARNINGS`

## Normal Verbosity

**Usage:**
```bash
python nlp_orchestrator.py --verbose normal "Download 6lu7 and ATP, prepare and dock"
```

**Output Example:**
```
2026-10-29 07:04:38,816 - services.llm_orchestrator.llm_adapters - INFO - Calling Ollama with model: gemma3:4b
2026-10-29 07:04:50,886 - services.llm_orchestrator.orchestrator - INFO - Starting workflow execution: job_20261029_070450_7a1a17

================================================================================
STEP 1: Getting input files
================================================================================
2026-10-29 07:04:50,887 - services.llm_orchestrator.orchestrator - INFO - Calling download_structures on http://rcsb-downloader:8001
2026-10-29 07:04:52,123 - services.llm_orchestrator.orchestrator - INFO - ✅ Got protein (RCSB download): /workspace/orchestrator_output/job_20261029_070450_7a1a17/downloads/6LU7.pdb
2026-10-29 07:04:52,123 - services.llm_orchestrator.orchestrator - INFO - ✅ Got 1 ligand(s) (RCSB download)

================================================================================
STEP 2: Preparing ligands
================================================================================
2026-10-29 07:04:52,124 - services.llm_orchestrator.orchestrator - INFO - Calling prepare_ligands on http://ligand-preparer:8002
...
```

**Features:**
- Full Python logging with timestamps
- Service names and log levels
- Detailed progress information
- File paths and parameters
- Ideal for development and troubleshooting

## MCP Demo Mode

**Usage:**
```bash
python nlp_orchestrator.py --verbose mcp_demo "Download 6lu7 and ATP, prepare and dock"
```

**Output Example:**
```
📥 STEP 1: Getting input files...

................................................................................
📡 MCP Client → Server (http://rcsb-downloader:8001)
................................................................................

JSON-RPC:
{
  "jsonrpc": "2.0",
  "id": "orchestrator_job_20261029_070450_7a1a17_3f9c2a1b",
  "method": "tool_call",
  "params": {
    "name": "download_structures",
    "arguments": {
      "protein_id": "6lu7",
      "ligand_ids": ["ATP"],
      "formats": {
        "protein": "pdb",
        "ligand": "sdf"
      },
      "save_dir": "/workspace/orchestrator_output/job_20261029_070450_7a1a17/downloads"
    }
  }
}
................................................................................
📡 MCP Server (http://rcsb-downloader:8001) → Client
................................................................................

JSON-RPC:
{
  "jsonrpc": "2.0",
  "id": "orchestrator_job_20261029_070450_7a1a17_3f9c2a1b",
  "result": {
    "protein_path": "/app/orchestrator_output/job_20261029_070450_7a1a17/downloads/6LU7.pdb",
    "ligand_paths": ["/app/orchestrator_output/job_20261029_070450_7a1a17/downloads/ATP.sdf"],
    "sources": {"protein": "https://files.rcsb.org/download/6LU7.pdb", "ligands": ["..."]},
    "checksums": {"protein": "...", "ligands": ["..."]},
    "status": "ok"
  }
}
────────────────────────────────────────────────────────────────────────────────
```

**Features:**
- Every Tool call the orchestrator makes, with its full arguments
- Every result or refusal, in full
- All service calls with complete payloads
- Ideal for:
  - Teaching/demonstrating Model Context Protocol
  - Understanding MCP architecture
  - Debugging communication issues
  - Protocol-level analysis

## When to Use Each Level

### Use **Low Verbosity** when:
- Running production workflows
- You want clean, readable output
- Presenting to stakeholders
- Running automated scripts
- You only care about success/failure

### Use **Normal Verbosity** when:
- Developing or debugging
- You need detailed progress information
- Troubleshooting service issues
- Understanding timing and performance
- Need file paths and parameters

### Use **MCP Demo Mode** when:
- Teaching about Model Context Protocol
- Demonstrating microservice architecture
- Debugging JSON-RPC communication
- Understanding service interactions
- Creating educational content
- Analyzing protocol-level behavior

## Examples

### Production Workflow
```bash
# Clean output for end users
python nlp_orchestrator.py "Dock 6lu7 with ATP at center 10,20,30 and box size 25,30,35"
```

### Development and Debugging
```bash
# See what's happening under the hood
python nlp_orchestrator.py --verbose normal "Dock 6lu7 with ATP at center 10,20,30 and box size 25,30,35"
```

### MCP Education/Demo
```bash
# Show complete JSON-RPC protocol
python nlp_orchestrator.py --verbose mcp_demo "Dock 6lu7 with ATP at center 10,20,30 and box size 25,30,35"
```

### Interactive Mode with Custom Verbosity
```bash
# Interactive with normal verbosity
python nlp_orchestrator.py --verbose normal --interactive

# Interactive with MCP demo mode
python nlp_orchestrator.py --verbose mcp_demo --interactive
```

## Technical Details

### Implementation
- **Low**: Filters out all service-level logging, only prints step summaries to stdout
  (or to the `on_message` sink a caller passes `WorkflowOrchestrator`; the GUI's
  `OrchestratorBridge` passes its run's log queue)
- **Normal**: Standard Python logging with INFO level
- **MCP Demo**: Suppresses all logging (`VerbosityFilter` drops every record) and prints the step lines plus the formatted JSON-RPC messages instead

The three integer constants (`VERBOSITY_LOW = 0`, `VERBOSITY_NORMAL = 1`, `VERBOSITY_MCP_DEMO = 2`) are
defined once in `services/llm_orchestrator/orchestrator.py` and imported by `nlp_orchestrator.py` —
there is no duplication.

### Log Filtering
The verbosity system uses a custom `VerbosityFilter` in `nlp_orchestrator.py` that:
- Filters messages by logger name
- Controls log level dynamically
- Preserves normal logging for CLI messages
- Adds formatted JSON output for MCP demo mode

### Service Logging
Logging is configured only by a process's entry point, never on import or in a constructor:
- The CLI: `main()` calls `configure_cli_logging()` (`nlp_orchestrator.py`). It adds a root
  handler carrying the `VerbosityFilter` at INFO (`--debug`: DEBUG), unless the root logger
  already has handlers: an embedding program or a test runner keeps its own handlers and level,
  and each of its handlers gets the `VerbosityFilter`. Importing `nlp_orchestrator` changes no
  logging.
- Each tool service: `services/*/server.py::main()` calls
  `configure_service_logging(<service name>)` (`common/mcp_bootstrap.py`), which sets INFO with
  the format `[<service name>] %(asctime)s - %(levelname)s - %(message)s`. Building an
  `MCPServer` configures nothing.

Service `__init__` modules (`ligand_preparer`, `protein_preparer`, `moldina_runner`,
`rcsb_downloader`) do **not** call `logging.basicConfig()` either. This prevents service
libraries from silently overriding the logging configuration set by the caller.

The CLI's output replaces characters its console encoding cannot show (for example the emoji
on a cp1250 pipe) instead of failing with `UnicodeEncodeError`.

### Environment Variables
No variable sets the verbosity or the log level; use `--verbose` and
`--debug`. `PYTHONUNBUFFERED=1` (set in every container) keeps the output
unbuffered, so lines appear as they happen.

### Service Port Configuration
Each MCP service reads its port from an environment variable defined in `common/config.py`
(`SERVICE_PORT_ENV_VARS`). The shared helper `get_service_port(service_name)` encapsulates the
env-var lookup with a fallback to `SERVICE_DEFAULT_PORTS`. The cache directory follows the same
pattern via `get_cache_dir()` / `CACHE_DIR_ENV`.
