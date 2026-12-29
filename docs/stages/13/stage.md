# Stage 13 — C3: tool-call port, fake, JSON-RPC error codes and the shared secret

Status: DONE (2026-12-15)
Accepted 2026-12-15 (with review R5)
Batch: 13 14 → review R5
Design approved 2026-12-14 (`/approve-stage 13 14`; Stage 13 re-approved after its amendment the same day)
Acceptance amended 2026-12-14: `test_a_server_loads_nothing_from_the_environment` had no assertion (`.scratch/stage13-findings/issues/01`); it now checks each server's `settings` and which secret it accepts (A30)
Acceptance amended 2026-12-14: the CLI search check used "heme", which the CLI reads as a component ID, so no search ran (`.scratch/stage13-findings/issues/03`); it now searches "aspirin" (A4)
Acceptance re-frozen 2026-12-14 (`/approve-stage 13`)
Acceptance amended 2026-12-16: the failing-tool probe raises `ValueError` (Stage 16 keeps only deliberate refusals' text) and the live failing call's paths share one work folder (Stage 17) (`/amend-acceptance 1 6 6b 12b 13`)
Acceptance re-frozen 2026-12-16 (`/approve-stage 1 6 6b 12b 13`)
Acceptance amended 2026-12-28: the two whole-call characterisation checks take the minted `seed` out of the dock call's arguments as their helper already takes `run_id` (renamed `_without_per_run_values`), and assert its shape instead — a whole number of at least 1, since Stage 27 mints a seed per run and `--seed 0` is the binary's "choose one". Every other argument, the timeouts and the call order stay pinned exactly (owner, `/amend-acceptance 12b 13`). Status stays DONE.
Acceptance re-frozen 2026-12-29 (`/approve-stage 12b 13`)
Acceptance amended 2026-12-22: the real-adapter Workflow check (A26) copies its fixtures under the output base's `uploads/` first, since local input files must now sit under the allowed roots (R9-1, `/amend-acceptance 13 17`)
Acceptance re-frozen 2026-12-22 (`/approve-stage 13 17`)

Kind: **structural** · Module: M1 (envelope) and M2 (port) · Closes: R0-13, R0-14, R0-44, R0-85
(`.scratch/r0-baseline/issues/05-stage-c-ports-and-contracts.md`) and SEC-02's authentication half
(`.scratch/r0-baseline/issues/06-stage-f-security-hardening.md`)

## Goal
Give the tool services a port (A4 remote but owned) with an in-memory fake, so the orchestrator
can be tested without patching a module function at 41 sites; make the MCP server answer malformed
requests with the codes the API docs promise; and require the shared secret now, while the envelope
is still being authored, so Stage 14 writes an authenticated contract and X1 reviews it once
(owner's decision 2026-12-01).

## Scope
- In: a tool-call port with one real adapter over HTTP and one in-memory fake; `call_mcp_tool`'s
  body parsed before `raise_for_status`, `raise_on_error=False` honoured for non-2xx, a reply with
  neither `result` nor `error` raising instead of returning `None`, the orchestrator no longer
  turning a missing result into `{}` with status "ok"; `common/mcp_base` returning -32700/-32600/
  -32602 for invalid JSON, a non-object body and non-dict `params`, and rejecting unknown argument
  names; a shared-secret header required by every service and sent by the port's real adapter, with
  the secret read in the composition root and wired through compose, `.env.example` and the
  installer; the orchestrator taking its service URLs and the secret from the composition root, the
  package `__init__` no longer eagerly importing every adapter, and the CLI no longer reaching into
  `orchestrator.services` (R0-85); the literal JSON-RPC codes replaced by `JSONRPCErrorCodes`.
- Carried in from R3 (R3-24, owner 2026-12-06): `MCPServer` takes its `ServerSettings` from the
  composition root (`mcp_bootstrap`) instead of loading them itself; `get_max_tool_runtime_seconds`,
  which has no production caller, is removed through /amend-acceptance 6b.
- In, found at planning: the scripts that call Tools directly (`benchmark_docking.py`,
  `example_complete_workflow.py`, `example_prepare_ligand.py`, `tools/redocking_run.py`) read
  `MCP_SHARED_SECRET` and send it; `tools/stack_harness.py` gives each throwaway stack its own secret
  and passes it to `run` containers, so Stage 5's validation keeps running.
- Out: the contract documents themselves (Stage 14); the Workflow runner loop (Stage 15); path
  confinement and input bounds (Stage 17).

## Exit criteria
Sharpened at planning (2026-12-11); the numbers are the acceptance checks.
1. **No patching of the tool call.** `WorkflowOrchestrator` has no `call_mcp_tool` and no
   `services` attribute; its Steps call Tools through the injected `ToolServices` port. Outside the
   spec folders, no test patches or replaces a tool call: the count of
   `call_mcp_tool"`, `call_mcp_tool'`, `.call_mcp_tool =` and `setattr(…call_mcp_tool…)` under
   `tests/` drops from 44 (counted 2026-12-11; R0 counted 41) to 0, reported in the close report.
2. **Replies reach the caller.** A JSON-RPC error body on any HTTP status (2xx or not) reaches the
   caller with the server's code and message: `HttpToolServices.call` raises `ToolRefusedError`
   carrying both, and `call_mcp_tool(..., raise_on_error=False)` returns the reply's `error` object
   instead of raising or returning `None`. A body that is not JSON, or a reply with neither `result`
   nor `error`, or a `result` that is not an object, raises `ToolReplyError`; no connection or a read
   timeout raises `ToolUnreachableError`. All three are `ToolCallError`, which is a `RuntimeError`.
3. **No silent success.** A Step whose Tool reply is malformed fails with the `ToolReplyError`
   message in its result; the orchestrator never turns a missing result into `{}` with status `ok`.
4. **Envelope errors carry the right codes** (Flask test client): invalid JSON → HTTP 400, -32700;
   a body that is a JSON array or scalar → HTTP 400, -32600; `jsonrpc` other than `"2.0"` or a
   missing/non-string `method` → HTTP 400, -32600; `params` that is not an object, or `arguments`
   that is not an object → -32602. None of them is -32603, and none carries a Python traceback.
   `docs/API.md`'s error table matches.
5. **Unknown argument names are refused.** A `tool_call` naming an argument the Tool does not
   declare returns -32602 with every unknown name in the message, and the handler does not run.
6. **The shared secret.** Every `/mcp` request (`tools/list` and `tool_call`) without
   `Authorization: Bearer <secret>`, or with a different secret, is answered HTTP 401 with JSON-RPC
   error -32004 (`JSONRPCErrorCodes.UNAUTHORIZED`) and runs nothing, in all four services; `/health`
   answers 200 without it. A service's `main()` refuses to start, naming `MCP_SHARED_SECRET`, when the
   variable is unset, empty or shorter than 32 characters. The secret appears in no log line and in
   no `repr`.
7. **The documented setup still runs.** `docker-compose.yml` passes `MCP_SHARED_SECRET` to the four
   services, `script-runner`, `chem-runner` and `ui`, and `docker compose up` stops with a message
   naming it when `.env` lacks it; `installer/install.py` writes a generated secret into `.env` when
   none is there and never replaces an existing one; `.env.example` documents it;
   `tools/stack_harness.py` gives every throwaway stack its own secret. `HttpToolServices` and
   `call_mcp_tool` send it. A full Workflow runs end to end through the real adapter in a throwaway
   stack (`-m docker`), and Stage 5's redocking validation still runs there.
8. **Configuration is injected.** The composition roots (`nlp_orchestrator.py::main`, the GUI's
   `ui_nice` app, each service's `server.py::main`) read the service URLs and the secret once
   (`common.config.load_tool_service_settings`) and pass them in; `orchestrator.py` and
   `workflow_definition.py` read no environment variable. `MCPServer` takes its `ServerSettings` and
   secret as arguments and loads nothing itself (R3-24); `get_max_tool_runtime_seconds` is gone.
   Importing `services.llm_orchestrator` imports none of `llm_adapters` (a fresh interpreter's
   `sys.modules`, asserted). `nlp_orchestrator.py` reads no `orchestrator.services`.
9. **One home for the codes.** No literal JSON-RPC code (`-32xxx`) appears in `common/mcp_base.py`
   outside the `JSONRPCErrorCodes` class (grep asserted).
10. **Port contract suite.** `tests/contract/13/` passes for `FakeToolServices` on the host tier
    and for `HttpToolServices` against a throwaway stack (`-m docker`).
11. **Characterisation.** `tests/characterization/13/` (the five Step calls' requests and the
    request handling of `mcp_client` and `mcp_base`, outside the named defects) stays green.

## Real-data example
In a throwaway stack (`python3 tools/stack_harness.py up --tag <tag>`): `curl` with a truncated JSON
body and the secret returns -32700; the same `tools/list` without the secret returns HTTP 401 and
-32004; `curl …/health` without it returns 200; `nlp_orchestrator.py "Download 1HSG and MK1, prepare
and dock"` inside the stack's `script-runner` completes a full Workflow through `HttpToolServices`;
and the same Workflow completes offline through `FakeToolServices` on the host tier.

## Design
Batch stage: this is the stage's contract (scope, exit criteria, public interface, real-data
example). Its detailed design (slices, seams, files, risks) is written when the stage starts,
against the code as it then is (`/approve-stage` step 4).

### Public interface (used by the acceptance checks)
**The tool-call port** (A4 *remote but owned*; the port speaks Tools, not URLs):
- `common/tool_port.py`
  - `SERVICE_NAMES = ("rcsb_downloader", "ligand_preparer", "protein_preparer", "moldina_runner")`
  - `class ToolServices(Protocol)`:
    `call(service: str, tool: str, arguments: Mapping[str, Any], *, timeout: float = 300) -> dict`
    and `healthy() -> dict[str, bool]` (one entry per service name).
  - `@dataclass(frozen=True) class ToolCall`: `service`, `tool`, `arguments` (a copy), `timeout`.
  - Errors: `ToolCallError(RuntimeError)` (attributes `service`, `tool`); `ToolUnreachableError`
    (no reply: connection refused, read timeout); `ToolRefusedError` (the service answered with a
    JSON-RPC error; `code: int`, `message: str`, `http_status: int`); `ToolAuthError(ToolRefusedError)`
    (code -32004); `ToolReplyError` (the reply is not a JSON-RPC reply, or has neither `result` nor
    `error`, or its `result` is not an object). A service name outside `SERVICE_NAMES` raises
    `ValueError`. Constructors take keywords: `ToolRefusedError(*, service, tool, code, message,
    http_status)`, `ToolAuthError` likewise, `ToolUnreachableError(*, service, tool, message)`,
    `ToolReplyError(*, service, tool, message)`.
- `common/tool_fake.py`: `FakeToolServices(handlers: Mapping[str, Callable[[dict], dict]] | None = None,
  *, healthy: bool = True)`. `handlers` maps a Tool name to a function of the arguments; `calls:
  list[ToolCall]` records every call in order. A Tool with no handler raises
  `ToolRefusedError(code=-32601)`; a handler may raise any `ToolCallError`; a handler returning a
  non-dict raises `ToolReplyError`. `healthy()` reports `healthy` for every service.
- `common/mcp_client.py`: `HttpToolServices(urls: Mapping[str, str], secret: str, *, session=None)`
  (the real adapter, built on the retry session) and the lower-level
  `call_mcp_tool(service_url, tool_name, arguments, *, secret: str, request_id="1",
  raise_on_error=True, timeout=300, wrap_connection_errors=False, on_request=None, on_response=None)`
  used by the scripts; `service_is_healthy(service_url)` unchanged.
- `common/config.py`: `load_tool_service_settings(environ: Mapping[str, str] | None = None) ->
  ToolServiceSettings` (`urls: dict[str, str]` from `MCP_*_URL` over the defaults, `secret: str` from
  `MCP_SHARED_SECRET`, hidden from `repr`); `ConfigError` names `MCP_SHARED_SECRET` when it is unset,
  empty or shorter than 32 characters. `load_shared_secret(environ=None) -> str` for the services.

**The orchestrator:**
- `WorkflowOrchestrator(output_base: str = "./orchestrator_output", *, tools: ToolServices,
  verbosity: int = VERBOSITY_NORMAL, on_message: Callable[[str], None] = print)`; `tools` is required.
- `WorkflowOrchestrator.call_tool(service: str, tool: str, arguments: Dict[str, Any],
  timeout: int = 300) -> Dict[str, Any]` replaces `call_mcp_tool`: it keeps the per-Job request
  log, the `job.log` line on failure and the MCP-demo blocks through `on_message`, and raises the
  port's errors unchanged. `check_services_health()` returns `tools.healthy()`. The port has no
  JSON-RPC hooks, so a demo block shows the service, the Tool, its arguments and its result (or
  error), not the envelope.
- `installer/install.py`: the installer's `.env` step writes a generated `MCP_SHARED_SECRET` (64 hex
  characters) into `<install dir>/.env` when the file, the line or its value is absent or empty, and
  changes nothing when one is set. `.env.example` documents the variable with no value of 32 or
  more characters, so a copied example never hands everyone one known secret.
- The CLI searches ligands through `orchestrator.call_tool("rcsb_downloader", "search_ligands", …)`.
- `ui.orchestrator_bridge.OrchestratorBridge(tools: ToolServices)`; the GUI's composition root
  builds the adapter once and passes it.

**The envelope** (`common/mcp_base.py`):
- `MCPServer(name: str, port: int, host: str = "0.0.0.0", *, settings: ServerSettings,
  shared_secret: str)`; each service's server class takes the same two keyword arguments after its
  own (`RCSBDownloaderServer(port, host, cache_dir, *, settings, shared_secret)`, and likewise
  `LigandPreparerServer`, `ProteinPreparerServer`, `MoldinaRunnerServer`).
- `JSONRPCErrorCodes.UNAUTHORIZED = -32004` beside the existing codes.
- Request rules, in order: the `Authorization: Bearer <secret>` check (HTTP 401, -32004, `id`
  null); the JSON parse (400, -32700); the body shape (400, -32600); the method (`tools/list`,
  `tool_call`; else 404, -32601, as today); `params` and `arguments` objects (-32602); unknown
  Tool (-32601, as today); missing or unknown argument names (-32602). The method name stays
  `tool_call` (Part 2 of the plan said `tools/call`; the services have always answered `tool_call`).

**Harness functions** (`tests/harness/`, construction only; the spec tests build through these):
- `harness.TEST_SECRET: str` (32+ characters, fixed).
- `harness.tool_server(service: str, root: Path, **settings) -> MCPServer`: one of the four service
  servers by service name, built with `ServerSettings` from `settings` over the defaults, the
  cache under `root`, and `TEST_SECRET`; no socket.
- `harness.probe_server(tools: Sequence[MCPTool], **settings) -> MCPServer`: a bare `MCPServer`
  with the given Tools, built the same way.
- `harness.auth_headers(secret: str = TEST_SECRET) -> dict[str, str]`.
- `harness.orchestrator(root: Path, tools: ToolServices, **kwargs) -> WorkflowOrchestrator`.
- `harness.bridge(tools: ToolServices) -> OrchestratorBridge`.
- `harness.prepare_install_env(install_dir: Path) -> None`: runs the installer's `.env` step for a
  clone at `install_dir` (no Docker, no network).
- `harness.stack_tool_services(stack) -> HttpToolServices`: the real adapter for a throwaway stack,
  with that stack's URLs and secret (`ThrowawayStack.secret`).

### Level check
No A0 trigger: the platform is already L3; this stage adds the port L3 owes its remote-but-owned
dependency.

### Contract changes
The JSON-RPC envelope v1 gains the required `Authorization` header and error code -32004 before
Stage 14 writes the envelope contract, so v1 is authored authenticated (owner, 2026-12-01). X1
reviews it.

### Done stages whose spec tests this stage breaks (for `/approve-fix v3-harness`)
Under the interface above, these done stages' spec files construct or patch what changes, so their
construction moves into `tests/harness/` before the batch is approved:
- the orchestrator gains a required `tools` and loses `call_mcp_tool` and `services`: acceptance
  4 (`test_stage4_timeouts`), 6 (`test_stage6_tolerant_readers`), 6b (`stage6b_support`), 9 and 10
  (through `characterization/9/session_driver`), 11 (`test_stage11_swap_and_source`), 12
  (`stage12_support`, `test_stage12_parsing_rules` EC7, `test_stage12_sources`), 12b
  (`stage12b_support`, `test_stage12b_orchestrator`, `test_stage12b_sources`); characterisation 6b,
  9, 10, 11 (`orchestrator.services` in the health check) and 12b;
- the CLI's ligand search: acceptance 8 (`stage8_support`'s stand-in orchestrator) and
  characterisation 8;
- the GUI bridge gains `tools`: acceptance 4 (`test_stage4_per_run_files`), 7
  (`test_stage7_run_ending`);
- servers take settings and the secret, and `/mcp` needs the secret: acceptance 4
  (`test_stage4_rcsb_integrity`, `test_stage4_timeouts`), 6 (`test_stage6_docking_box`), 6b
  (`test_stage6b_config`), 8 (`test_stage8_startup`: `main()` now needs `MCP_SHARED_SECRET`), 12b
  (`test_stage12b_docker`: unauthenticated `tools/list` and `call_mcp_tool` against a throwaway
  stack); characterisation 6b;
- the GUI composition root's `OrchestratorBridge(tools)` call: acceptance 7 (`test_stage7_gui`'s bridge stand-in, found at the Stage 7 amendment) and 12b (`test_stage12b_gui`, to check at its amendment); builder side, `tests/nicegui_harness.py` swaps in `tests.ui_fakes.FakeBridge(result=None, error=None)`, which would take `tools` as `result`, and the NiceGUI page fixture may need the secret or a fake adapter once the GUI's root builds the real one (unverified);
- `get_max_tool_runtime_seconds` removed (R3-24): acceptance 6b and characterisation 6b need
  `/amend-acceptance 6b`, not a harness move, because the function itself is what they test.
Not affected: Stages 1, 2, 3, 5 (the throwaway stack and `stack.run` gain the secret inside
`tools/stack_harness.py`, which the builder owns).

#### Harness for the migration (fix-v3-harness, owner 2026-12-11)
The done stages' spec files are frozen, so the move is an `/amend-acceptance <id>` per stage (the
acceptance-author rewrites them to build through `tests/harness/`), and `fix-v3-harness` then
builds the harness against today's code. The amended files must pass before Stage 13 and after it
with only the harness changed, so they use the functions above plus the ones below, and they
import no name that Stage 13 adds or removes (`FakeToolServices`, `HttpToolServices`, the port's
errors, `call_mcp_tool`, `orchestrator.services`). Before Stage 13, the harness wires the
orchestrator through lines marked `# harness-ok:`; Stage 13 deletes them.

- A spec test's own Tool fake implements the port's shape: `call(service, tool, arguments, *,
  timeout=300) -> dict` and `healthy() -> dict[str, bool]`, with service names from
  `harness.SERVICE_NAMES`.
- `harness.fake_tools(handlers=None, *, healthy=True)`: Stage 13's `FakeToolServices` (`calls:
  list[ToolCall]`; a Tool with no handler raises `ToolRefusedError(code=-32601)`). Before Stage
  13 a harness stand-in with the same constructor, `calls` and errors; it does not check that a
  handler returned a dict.
- `harness.ToolCall`, `harness.ToolCallError`, `harness.ToolUnreachableError`,
  `harness.ToolRefusedError`, `harness.ToolReplyError`, `harness.SERVICE_NAMES`: re-exports of
  `common.tool_port` after Stage 13; harness definitions with the same keyword constructors before.
- `harness.orchestrator(root, tools, **kwargs)`: before Stage 13, it builds the orchestrator and
  routes `call_mcp_tool` (service URL → service name) to `tools.call` and `check_services_health`
  to `tools.healthy`.
  The Stage 9 and 10 checks rely on `call_tool` turning any exception a fake raises (a plain `RuntimeError` included, not only a `ToolCallError`) into a failed run with `str(exc)`, and on a `KeyboardInterrupt` propagating out of `execute_workflow`.
  The reroute forwards each Step's `timeout` to `tools.call` (Stage 12b's co-dock timeout check). Stage 12b's `test_the_tool_schema_offers_co_dock` builds `MoldinaRunnerServer` through `__new__` and calls `setup_tools`; it breaks if `setup_tools` starts reading constructor state.
  For an `http_tools` adapter the harness does not reroute `call_mcp_tool` before Stage 13, so the orchestrator's own MCP-demo blocks still wrap the real call (Stage 12's EC7 checks rely on it).
- `harness.call_tool(orchestrator, service, tool, arguments) -> dict` (added for Stage 12's EC7): one Tool call through the orchestrator's own method, `call_mcp_tool(<url of service>, …)` before Stage 13 and `call_tool(service, …)` after; it returns the result and prints nothing of its own.
- `harness.bridge(tools)`: before Stage 13, `OrchestratorBridge()` (a test that patches
  `WorkflowOrchestrator` keeps doing so itself).
- `harness.cli_tools(monkeypatch, tools)`: the CLI's `main()` then builds its orchestrator on
  `tools`. Before Stage 13 this patches `WorkflowOrchestrator` as above; after it, it patches the
  composition root's adapter construction. Both lines are `# harness-ok`. A test's own later `monkeypatch.setattr(nlp_orchestrator, "WorkflowOrchestrator", …)` must still win (Stage 8), and `main()` must build the adapter after the `compare` subcommand returns, or Stage 8's `compare` checks need the secret. If `run_control.run_docking` starts passing arguments to its bridge factory, Stage 8's `test_stage8_discard` `_Bridge`, Stage 9's `_InlineBridge` and Stage 10's `_NoStart` and Stage 12's `Bridges` factories break as Stage 7's did (unverified; `ui/core/run_control.py` calls `bridge_factory()` with no arguments today).
- `harness.service_urls() -> dict[str, str]` (the default service URLs) and
  `harness.http_tools(urls=None)`: the real adapter with `TEST_SECRET` (before Stage 13, a stand-in
  over today's `call_mcp_tool` and `service_is_healthy`).
  Stage 11's characterisation pins the health check through `http_tools`: one `GET <url>/health` per service, `timeout=5`, through `requests`, in `service_urls()` order, `True` only on HTTP 200; `HttpToolServices.healthy()` keeps today's `service_is_healthy` requests.
- `harness.tool_server(service, root, **settings)` and `harness.probe_server(tools, **settings)`
  as above; before Stage 13 the settings replace the server's loaded `ServerSettings` after
  construction (the tool timeout takes effect; pool sizes do not).
- `harness.service_env() -> dict[str, str]`: the environment a composition root's `main()` (a
  service's, or the CLI's in a child process) needs beyond the test's own (`MCP_SHARED_SECRET` = `TEST_SECRET`; harmless before Stage 13).
- `harness.stack_call(stack, service, tool, arguments, **kwargs) -> dict`: the raw JSON-RPC reply
  from a throwaway stack's service, errors returned rather than raised; and
  `harness.stack_headers(stack) -> dict[str, str]` for a raw request (the stack's secret after
  Stage 13).

### Detailed design (2026-12-14, against the code at `stage-13-start`)
**Drift absorbed.** `get_max_tool_runtime_seconds` gained a production caller in Stage 12b
(`services/moldina_runner/__init__.py::_check_co_dock`), and Stage 12b's frozen engine checks set
`MAX_JOB_RUNTIME_SECONDS` / `MAX_CO_DOCK_LIGANDS` after the runner is built. So the runner keeps
reading the service's runtime limit when a co-dock call is checked, through
`load_server_settings().tool_runtime_seconds`; `get_max_co_dock_ligands` stays (Stage 12b's checks
call it). Nothing else has drifted: the
harness built by `fix-v3-harness` matches "Harness for the migration".

**Slices** (one commit each, test-first; builder tests in `tests/` beside the spec tests):
1. *Port and fake*: `common/tool_port.py` (names, `ToolServices`, `ToolCall`, the five errors,
   `check_service(name)` raising `ValueError`), `common/tool_fake.py`.
2. *Configuration*: `common/config.py` gains `ToolServiceSettings` (secret hidden from `repr`),
   `load_shared_secret`, `load_tool_service_settings` and the URL defaults and variable names
   (moved from `workflow_definition`, which keeps re-exported constants and reads no environment);
   `get_max_tool_runtime_seconds` goes (drift above).
3. *Client*: `call_mcp_tool(..., *, secret, ...)` parses the body before the status, maps replies to
   the port's errors (`raise_on_error=False` returns the `error` object), keeps the unwrapped
   `requests` errors by default; `HttpToolServices(urls, secret, *, session=None)` over it, mapping
   `requests` failures to `ToolUnreachableError`. The four scripts read the secret and pass it.
4. *Envelope*: `MCPServer(name, port, host, *, settings, shared_secret)`; request rules in the
   design's order (Bearer check with `hmac.compare_digest`, parse, shape, method, params,
   arguments, unknown Tool, missing and unknown names); codes only from `JSONRPCErrorCodes`
   (+ `UNAUTHORIZED`). The four server classes take the two keywords; each `main()` reads the
   secret and server settings first, printing the `ConfigError` and exiting non-zero; the two
   preparer servers import their chemistry module inside `__init__`/`setup_tools`, so `main()`
   refuses a bad secret on a host without RDKit. `docs/API.md`'s error table.
5. *Orchestrator and its roots*: `WorkflowOrchestrator(..., *, tools)`, `call_tool(service, ...)`
   (request log, `job.log` lines, demo blocks showing service, Tool, arguments and result; a
   non-dict result is the port's `ToolReplyError`), `check_services_health() = tools.healthy()`;
   `services.llm_orchestrator.__init__` resolves its names lazily (PEP 562 `__getattr__`), so
   importing the package loads no adapter. CLI: `nlp_orchestrator._tool_services()` builds the
   adapter from `load_tool_service_settings()` after `compare` returns; a missing secret prints a
   message naming it and exits 1. GUI: `ui_nice/app.py` builds the adapter once, lazily (first
   bridge), and hands it to `build_page` → `PageController` → `OrchestratorBridge(tools)`; GUI tests
   that swap the bridge never need the secret. Builder tests move from patching `call_mcp_tool`
   to `FakeToolServices` (EC1's count 46 today, incl. the harness's 2, → 0); the harness drops
   its `# harness-ok: until Stage 13` lines and re-exports the port.
6. *Deployment*: compose `MCP_SHARED_SECRET: ${MCP_SHARED_SECRET:?...}` on the seven consumers;
   `.env.example`; `installer/install.py::ensure_env_secret(install_dir)` (64 hex, `secrets`),
   called by `main()` before compose; `tools/stack_harness.py` gives each `ThrowawayStack` its own
   secret (hidden from `repr`), passed to `up` and `run`; `harness.prepare_install_env`,
   `harness.stack_tool_services`, `harness.stack_headers` with the stack's secret.

**Seams**: the port (orchestrator ↔ services), `requests`' transport (client tests, no socket),
Flask's test client (envelope), `ThrowawayStack(runner=...)` (stack secret).

**Risks**: the GUI and chemistry tiers run only in images (rebuilt with a stage tag before close);
the docker tier needs a stack built from this stage's images; a secret leaking into a log line
(the client never logs headers; the server logs no request headers); done stages' spec tests
rely on harness details listed under "Harness for the migration", so the full host suite runs
after slices 4 and 5.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/13/`
- Characterisation: needed — `tests/characterization/13/` over `mcp_client` and `mcp_base` request
  handling, excluding the named defects
- Port contract suite: needed — `tests/contract/13/` (the tool-call port suite: fake plus live
  adapters)
- Eval set: not needed

## Close report
Closed 2026-12-14 (batch stage: CLOSED, reviewed at R5).

1. **Suites** (images rebuilt as `:stage13`):
   - Host tier, after both amendments: 6104 passed, 275 skipped, 0 failed (16 min).
     - Before them it was 3 failed, 6101 passed. The failures were the two spec-test conflicts
       (issues 02 and 03) and Stage 6's intermittent atomic-write check, which passed three
       times alone afterwards (`.scratch/stage8-findings/issues/01`).
   - Stage 13 spec set (acceptance, characterisation, contract): 243 passed.
     - The spec files changed since `stage-13-start` only by two recorded amendments: A30
       before the build, A4 `4b03622` ("heme" → "aspirin"). There were no rewires.
     - 6b's characterisation was amended (`c3ba400`, the probe Tool declares `seconds`) and
       re-frozen.
   - Chemistry tier 231 passed; receptor tier 108 passed; GUI tier 246 passed.
   - Redocking validation (A27): 15 passed (8.5 min).
   - `-m docker`: 58 passed, 9 failed.
     - My compose-render test had no secret; fixed in `b8eec65`.
     - Stage 3's 7 image-byte checks fail on any image built after `stage-3-done` (R1-35,
       deferred, in Future Work). The growth is this stage's own code.
     - Stage 1's `mutate.sh` check failed twice over. Issue 02 broke mutmut's baseline; then
       the container copy ran the spec tests of stages not yet started (`8e75338` leaves them
       out). After both: see the line below.
   - Lint: ruff passes. Architecture: import-linter 8 kept, 0 broken.
   - Types: mypy 18 errors, below the baseline of 20; the baseline is lowered to 18 (`c90bd76`).
   - Harness: `tests/harness/__init__.py` (+67/-171). The `# harness-ok` lines are `cli_tools`
     (lines 101, 108, 109), which monkeypatch the CLI's composition root.
   - EC1 patch count: 46 at `stage-13-start` (44 counted at planning, plus the harness's 2), 0
     now.
   - **Mutation testing**, on the files behind the design's seams (`common/tool_port.py`,
     `tool_fake.py`, `mcp_client.py`, `mcp_base.py`, `config.py`), with `tests/acceptance/13`
     included through a one-off copy of `mutate.sh` (the committed script ignores
     `tests/acceptance`):
     - 650/778 before the close's tests. After `f1fb634` and `942b97a`: **750/778 (96.4%)**.
       Without acceptance 13: 582/778.
     - The 28 survivors are all in `mcp_base.py` and `config.py`:
       - Equivalent (9):
         - header-name case and the missing-header default: Werkzeug headers ignore case,
           and any default fails the check;
         - `get_data(as_text=…)`: `json.loads` takes bytes and raises a `ValueError`
           subclass;
         - the `error_msg or "Invalid params"` fallback, which cannot be reached because
           `validate_arguments` always returns a message when it fails;
         - the port check's default, whose value is discarded.
       - Log-only (15): log lines, `exc_info`, the logger's name, and the timeout text that
         only the log carries.
       - Tool pool (4): `max_workers` and `thread_name_prefix`. Seeing these through the
         interface would need a timing test.
       - All but the envelope's are older than Stage 13. In Future Work.
   - Stage 1's `mutate.sh` check after `8e75338`: 1 passed. A first re-run failed only because I
     edited the plan during it; the check compares the working tree before and after.
2. **Unfixed:**
   - `.scratch/stage13-findings/issues/04`: a clarification answer of "y" became the
     prompt's example box (gemma3:4b). Predates Stage 13.
   - Stage 6's atomic-write check: intermittent (`.scratch/stage8-findings/issues/01`, logged
     again).
   - 28 mutation survivors (above): Future Work.
   - Issues 01–03: resolved by the amendments.
   - Drift absorbed: see the detailed design.
   - The live stack's `.env` needs `MCP_SHARED_SECRET` (at least 32 characters) before its
     next `docker compose up`. Compose refuses without it; the owner sets it.
3. **Docs:**
   - `docs/API.md` (authentication, request rules, error table), `docs/architecture.md`
     (port, composition roots), `docs/INSTALLATION.md`, `docs/DOCKER_DEPLOYMENT.md`,
     `docs/SERVICE_SELECTION_AND_DEPENDENCIES.md`, `.env.example` and `GLOSSARY.md` (Tool-call
     port, Shared secret).
   - No stale references to removed symbols remain.
4. **Run sheet** (acceptance.md "Real-data run"; I ran it, see 5):

   | Row | Expected | Observed |
   |---|---|---|
   | Truncated body with the secret | `{"error": {"code": -32700, …}}` (HTTP 400) | HTTP 400, -32700 |
   | Unauthenticated `tools/list` | -32004 with `HTTP 401` | HTTP 401, -32004 |
   | `/health` without the secret | `{"service": "rcsb_downloader", "status": "ok"}` with `HTTP 200` | HTTP 200 (body not printed) |
   | CLI run | prints the five Steps and `WORKFLOW COMPLETED` (with or without warnings) and its Job folder holds poses | Look closely. With gemma3:4b the CLI asked for a box and turned "y" into the prompt's example (issue 04). With MetaCentrum and the box in the request: 4 Steps (the parser planned no `convert`), `WORKFLOW COMPLETED SUCCESSFULLY`, docking 1 successful |
   | Offline check | passes | passes (in the Stage 13 spec set) |
   | Without `MCP_SHARED_SECRET` | the `run` stops at compose with a message naming `MCP_SHARED_SECRET` | `docker compose … config`: "required variable MCP_SHARED_SECRET is missing a value: set MCP_SHARED_SECRET in .env (the installer writes one; at least 32 characters)" |
   | A27 redocking | passes within its budget | 15 passed in 8.5 min |

5. **Real data:**
   - Throwaway stack on `:stage13`, CLI on MetaCentrum (the owner's instruction 2026-12-14);
     the key was checked absent from the output.
   - Truncated JSON with the secret: 400, -32700. `tools/list` without the secret: 401, -32004.
     `/health` without the secret: 200.
   - `nlp_orchestrator.py 'Download 1HSG and MK1, prepare and dock with box center 13, 22.5,
     5.5 and box size 22, 22, 22'`: exit 0, `WORKFLOW COMPLETED SUCCESSFULLY`,
     `job_20261214_151202_b52d55`.
6. **Secrets:** gitleaks over `stage-13-start..HEAD`: no leaks. The diff grep for key patterns
     is clean. `.env` is ignored; `.env.example` holds an empty `MCP_SHARED_SECRET=`.

## Acceptance findings

## Delivered
- The **Tool-call port** `ToolServices` (`common/tool_port.py`) with its typed errors
  (`ToolCallError` > `ToolUnreachableError`, `ToolReplyError`, `ToolRefusedError` > `ToolAuthError`),
  the in-memory fake `FakeToolServices` (`common/tool_fake.py`) and the HTTP adapter
  `HttpToolServices` (`common/mcp_client.py`). `call_mcp_tool` reads every reply before its HTTP
  status and sends the **Shared secret**.
- `WorkflowOrchestrator` took the port as a required `tools` keyword. Its Steps, the CLI's ligand
  search and the GUI bridge call Tools only through it, and `call_mcp_tool` and `services` are gone
  from the orchestrator. Tests patch no tool call (46 → 0).
- `MCPServer` took its `ServerSettings` and the secret as arguments, and checks the secret in
  constant time (401, -32004). It answers malformed requests with their JSON-RPC codes
  (-32700, -32600, -32601, -32602), refuses unknown argument names, and keeps its codes in
  `JSONRPCErrorCodes`.
- Configuration was read once in the composition roots (`load_tool_service_settings`,
  `load_shared_secret`, `load_server_config`); `get_max_tool_runtime_seconds` was removed.
- Compose requires `MCP_SHARED_SECRET`, the installer writes a generated one into `.env`, and
  each throwaway stack generates its own. `.env.example`, `docs/API.md`, `docs/architecture.md`,
  `docs/INSTALLATION.md`, `docs/DOCKER_DEPLOYMENT.md` and `GLOSSARY.md` describe the port and the
  secret.
