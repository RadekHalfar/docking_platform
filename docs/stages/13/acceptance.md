# Stage 13 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 13`.

Spec-test folders: `tests/acceptance/13/` (178 checks: 163 host tier, 15 `docker`),
`tests/characterization/13/` (42, host tier) and `tests/contract/13/` (45: 38 host tier, 7
`docker`). Host tier (no socket, no Docker; about a minute once built, most of it the twelve
service start-ups of EC6; before the stage, those that start a server wait out their 30 s timeout):

```
python3 -m pytest tests/acceptance/13 tests/characterization/13 tests/contract/13 -p no:cacheprovider
```

Docker tier (one throwaway stack for the session; images from `DOCKING_IMAGE_TAG`):

```
DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/13/test_stage13_docker.py tests/contract/13 -m docker -p no:cacheprovider
```

The scripted HTTP side (`tests/contract/13/tool_wire.py`) replaces `requests`' transport for one
test, so `HttpToolServices` and `call_mcp_tool` are exercised against real `MCPServer` envelopes
(through Flask's test client) or scripted replies without a socket. Shared Tool stand-ins are in
`tests/acceptance/13/stage13_support.py`.

File names below are in `tests/acceptance/13/` unless they say otherwise.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 — `WorkflowOrchestrator` has no `call_mcp_tool` and no `services` attribute | `test_stage13_injection.py::test_the_orchestrator_has_no_call_mcp_tool_and_no_services`, `::test_tools_is_a_required_keyword_of_the_orchestrator` | neither attribute on the class or an instance; `tools` keyword-only with no default |
| A2 | EC1 — its Steps call Tools through the injected `ToolServices` port | `::test_a_full_workflow_runs_offline_through_the_fake`, `::test_call_tool_returns_the_tools_reply`, `::test_a_handler_may_raise_any_tool_call_error_and_it_arrives_unchanged`, `::test_check_services_health_is_the_ports_answer` | a five-Step Workflow completes on `FakeToolServices`, whose `calls` are the five `(service, Tool)` pairs in order; `call_tool` raises the port's error object itself; health is `tools.healthy()` |
| A3 | EC1 — the patch count under `tests/` (outside the spec folders) drops from 44 to 0 | `::test_no_test_outside_the_spec_folders_patches_the_tool_call` | 0 matches of `call_mcp_tool"`, `call_mcp_tool'`, `.call_mcp_tool =`, `setattr(…call_mcp_tool…)` (44 on 2026-12-11, counted by the same function); the close report quotes the number |
| A4 | EC1 — the CLI searches ligands through `call_tool`; the GUI bridge runs on the injected port | `::test_the_cli_searches_ligands_through_the_port`, `::test_the_cli_reads_no_orchestrator_services`, `::test_the_gui_bridge_runs_through_the_injected_port`, `::test_the_bridge_takes_the_port` | one `search_ligands` call to `rcsb_downloader` with `{"name": "aspirin", "max_results": 10}` (a name of five or more characters; 1–4 letters or digits are read as a component ID), the chosen `AIN` stored; no `orchestrator.services` in `nlp_orchestrator.py`; a bridge run completes and its five calls reach the fake |
| A5 | EC2 — a JSON-RPC error body on any HTTP status reaches the caller with code and message | `test_stage13_replies.py::test_a_jsonrpc_error_on_any_status_raises_refused_with_the_servers_code_and_message` (200, 400, 401, 404, 500, 503), `::test_other_server_codes_arrive_unchanged`, `::test_a_401_with_32004_is_an_auth_error` | `ToolRefusedError` with the server's `code`, exact `message`, the `http_status`, `service` and `tool`; -32004 on 401 is `ToolAuthError` |
| A6 | EC2 — `call_mcp_tool(..., raise_on_error=False)` returns the reply's `error` object | `::test_raise_on_error_false_returns_the_error_object_on_any_status`, `::test_raise_on_error_true_raises_with_the_servers_code_and_message_on_any_status` | returns `{"code": -32000, "message": …}` on 200, 400, 404, 500; with `raise_on_error=True`, `ToolRefusedError` with code -32603 on 200 and 500 |
| A7 | EC2 — not JSON / neither `result` nor `error` / `result` not an object → `ToolReplyError` | `::test_a_reply_that_is_not_a_usable_jsonrpc_reply_raises_reply_error` (9 kinds), `::test_call_mcp_tool_raises_reply_error_instead_of_returning_none` | `ToolReplyError` naming service and Tool, for HTML on 200 and 502, an empty body, `{jsonrpc, id}` only, `result` null/list/string, a body that is an array or a number; `call_mcp_tool` raises it with either `raise_on_error` |
| A8 | EC2 — no connection or a read timeout → `ToolUnreachableError`; all three are `ToolCallError(RuntimeError)` | `::test_no_reply_raises_unreachable` (refused, read timeout, connect timeout); `tests/contract/13/…::test_the_error_types_form_one_family` | `ToolUnreachableError`; the class family as the design states, with no cross-inheritance |
| A9 | EC2 / EC7 — `HttpToolServices` sends a `tool_call` with the secret and the caller's timeout, to the service's own URL | `::test_the_request_is_a_tool_call_with_the_secret_and_the_timeout`, `::test_each_service_is_called_at_its_own_url`, `::test_an_unknown_service_sends_nothing`, `::test_healthy_asks_each_health_endpoint`, `::test_call_mcp_tool_sends_the_secret`, `::test_call_mcp_tool_requires_the_secret_by_keyword` | `POST <url>/mcp`, `Authorization: Bearer <secret>`, body `{"jsonrpc": "2.0", "method": "tool_call", "params": {"name", "arguments"}, "id"}`, read timeout 42; a bad service name raises `ValueError` before anything is sent; `healthy()` is True only for a 200 from `/health` |
| A10 | EC3 — a Step whose reply is malformed fails with the `ToolReplyError` message; never `{}` with `ok` | `::test_a_step_whose_reply_is_malformed_fails_with_the_reply_error_message` (each of the five Tools), `::test_a_malformed_http_reply_fails_its_step_through_the_real_adapter` | run `failed`, the error message in `results["errors"]`, the Step absent from `services_executed` and not stored as `{}`, the Steps before it executed, `workflow_results.json` says `failed` |
| A11 | EC4 — invalid JSON → 400, -32700 | `test_stage13_envelope.py::test_invalid_json_is_400_and_32700` (truncated, unquoted, empty, trailing comma) | 400, -32700, `id` null, no traceback, handler not run |
| A12 | EC4 — a JSON array or scalar → 400, -32600 | `::test_a_body_that_is_not_an_object_is_400_and_32600` (array, `[]`, number, string, `null`, `true`) | 400, -32600 |
| A13 | EC4 — `jsonrpc` not `"2.0"`, missing/non-string `method` → 400, -32600 | `::test_a_bad_jsonrpc_or_method_is_400_and_32600` (8 envelopes, including `{}`) | 400, -32600 |
| A14 | EC4 — `params` or `arguments` not an object → -32602 | `::test_tool_call_params_that_are_not_an_object_are_32602`, `::test_tools_list_params_that_are_not_an_object_are_32602`, `::test_arguments_that_are_not_an_object_are_32602` | -32602, not HTTP 500, no traceback, handler not run |
| A15 | EC4 — none of them is -32603 or carries a traceback; `docs/API.md` matches | `::test_none_of_the_envelope_errors_is_32603`, `::test_api_docs_error_table_lists_every_envelope_code` | no -32603, no `Traceback`/`File "`; the table has rows for -32700, -32600 (naming array/object), -32601, -32602 (naming unknown arguments), -32000, -32003, -32004 (naming 401, Authorization or the secret) |
| A16 | EC5 — an unknown argument name → -32602 naming every unknown name; the handler does not run | `::test_unknown_argument_names_are_32602_naming_every_one_and_the_handler_does_not_run`, `::test_declared_arguments_still_run`, `::test_a_real_service_refuses_an_unknown_argument_before_its_tool_runs`, `::test_moldina_runner_refuses_an_unknown_argument_before_docking`; `test_stage13_docker.py::test_every_service_refuses_unknown_argument_names_with_32602` | -32602 naming `zz_first` and `qq_second` (probe), `protien_id` (`rcsb-downloader`, which would otherwise open a socket), `exhaustivness` (`moldina-runner`, no output folder made); declared names still run; all four services in the stack |
| A17 | EC6 — every `/mcp` request without `Authorization: Bearer <secret>`, or with a different one, → 401, -32004, runs nothing | `test_stage13_envelope.py::test_without_the_secret_every_mcp_request_is_401_and_32004_and_runs_nothing` (7 header kinds × `tools/list`, `tool_call`), `::test_the_secret_is_checked_before_the_body_is_parsed`, `::test_a_real_service_requires_the_secret`; `test_stage13_docker.py::test_every_service_answers_401_and_32004_without_the_secret`, `::test_an_unauthenticated_tool_call_runs_nothing` | 401, -32004, `id` null, no `result`, handler not run, secret not echoed; with the secret, 200; all four services in the stack; an unauthenticated `prepare_ligands` leaves no folder, the authenticated one does |
| A18 | EC6 — `/health` answers 200 without the secret | `test_stage13_envelope.py::test_health_answers_200_without_the_secret`, `::test_a_real_service_requires_the_secret`; docker `::test_every_service_answers_401_and_32004_without_the_secret` | 200 |
| A19 | EC6 — `main()` refuses to start naming `MCP_SHARED_SECRET` when it is unset, empty or under 32 characters | `test_stage13_secret.py::test_a_service_refuses_to_start_without_a_usable_secret` (4 services × 3) | non-zero exit before serving, output names `MCP_SHARED_SECRET`, the short value not printed |
| A20 | EC6 — reading the secret | `test_stage13_secret.py::test_an_unusable_secret_is_a_config_error_naming_the_variable`, `::test_a_32_character_secret_is_read_as_it_is`, `::test_the_readers_default_to_the_process_environment` | `ConfigError` naming the variable without its value for unset/empty/31 characters, from both readers; 32 characters accepted as is |
| A21 | EC6 — the secret appears in no log line and no `repr` | `test_stage13_secret.py::test_the_secret_is_hidden_from_repr`, `::test_the_secret_reaches_no_log_message_or_file_of_a_run_through_the_real_adapter`; `test_stage13_envelope.py::test_the_secret_appears_in_no_log_line_of_the_server`, `::test_the_secret_appears_in_no_repr_of_a_server`; `::test_every_throwaway_stack_has_its_own_secret` | absent from `repr`/`str` of `ToolServiceSettings`, `HttpToolServices`, a server and a `ThrowawayStack`; absent from every log record, every MCP-demo block, every file of the Job folder and the results |
| A22 | EC7 — compose passes `MCP_SHARED_SECRET` to the four services, `script-runner`, `chem-runner`, `ui`; `docker compose up` stops naming it when `.env` lacks it | `test_stage13_secret.py::test_compose_passes_the_secret_to_the_four_services_the_runners_and_the_gui`, `::test_compose_requires_the_secret_rather_than_defaulting_it`; `test_stage13_docker.py::test_compose_stops_naming_the_secret_when_env_lacks_it`, `::test_compose_passes_the_secret_to_every_consumer` | each of the seven has `MCP_SHARED_SECRET: ${MCP_SHARED_SECRET:?…}`; `docker compose config` with an empty env file fails naming the variable, and with it set shows the value in all seven |
| A23 | EC7 — the installer writes a generated secret into `.env` when none is there and never replaces one; `.env.example` documents it | `::test_the_installer_writes_a_generated_secret_when_none_is_there`, `::test_the_installer_never_replaces_an_existing_secret`, `::test_the_installer_adds_a_secret_and_keeps_the_rest_of_an_existing_env`, `::test_the_installer_fills_an_empty_secret_copied_from_the_example`, `::test_env_example_documents_the_secret_without_a_usable_value` | 32+ characters free of whitespace, quotes, `$`, `#`, backslash and backtick; different per install; an existing value byte-for-byte unchanged across two runs; other lines kept; the example names the variable with no value of 32+ characters |
| A24 | EC7 — `tools/stack_harness.py` gives every throwaway stack its own secret | `::test_every_throwaway_stack_has_its_own_secret`, `::test_a_throwaway_stack_starts_its_services_and_run_containers_with_its_secret`; docker `::test_run_containers_get_the_stacks_secret` | two stacks, two different 32+ character secrets; `up` and `run` carry it; inside `script-runner` and `chem-runner` the variable's SHA-256 equals the stack's |
| A25 | EC7 (scope) — the four scripts read `MCP_SHARED_SECRET` and send it | `::test_the_scripts_read_the_secret_and_send_it` (`benchmark_docking.py`, `example_complete_workflow.py`, `example_prepare_ligand.py`, `tools/redocking_run.py`) | each names the variable or a reader; every call of the imported `call_mcp_tool` passes `secret=` |
| A26 | EC7 — a full Workflow runs end to end through the real adapter in a throwaway stack | `test_stage13_docker.py::test_a_full_workflow_runs_through_the_real_adapter_in_the_stack` | inside `script-runner`, settings from `load_tool_service_settings()`, `HttpToolServices`, the five Steps on copies of the repository's fixtures placed in a fresh folder under the output base's `uploads/` (local input files must sit under the allowed roots): `completed`, all five executed, ≥ 1 docked and converted |
| A27 | EC7 — Stage 5's redocking validation still runs there | Manual: `DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/validation -m validation -p no:cacheprovider` | passes within its budget (`docs/benchmarks/redocking.md`); `tools/redocking_run.py` reaches the services through the secret |
| A28 | EC8 — `orchestrator.py` and `workflow_definition.py` read no environment variable | `test_stage13_injection.py::test_the_orchestrator_modules_read_no_environment_variable` | no `environ`, `getenv`, `environb`, `getenvb`, `putenv` in either module's AST |
| A29 | EC8 — the composition roots read the settings once and pass them in | `::test_the_cli_and_the_gui_read_the_settings_in_their_composition_roots`, `::test_the_gui_builds_its_bridges_with_a_port`; A19 for the services; A26 for the real path | `load_tool_service_settings` used in `nlp_orchestrator.py` and in `ui_nice/`; no `OrchestratorBridge()` without arguments in `ui/` or `ui_nice/` |
| A30 | EC8 — `MCPServer` takes `ServerSettings` and the secret as arguments and loads nothing (R3-24); `get_max_tool_runtime_seconds` is gone | `::test_the_server_classes_take_settings_and_secret_by_keyword`, `::test_a_server_loads_nothing_from_the_environment`, `::test_get_max_tool_runtime_seconds_is_gone` | `settings` and `shared_secret` keyword-only, required, on `MCPServer` and the four service classes; servers build under a broken server environment with no secret, each holding the `settings` it was given (`tool_runtime_seconds` 5, no environment value in the pools or `co_dock_ligands`) and answering `tools/list` with `TEST_SECRET` (200) but not without it (401); with another secret in `MCP_SHARED_SECRET`, that secret is refused (401) and `TEST_SECRET` accepted; the function is not in `common.config` |
| A31 | EC8 — importing `services.llm_orchestrator` imports none of `llm_adapters` | `::test_importing_the_orchestrator_package_imports_no_llm_adapter` | a fresh interpreter's `sys.modules` has no `llm_adapters` module |
| A32 | EC9 — no literal JSON-RPC code in `common/mcp_base.py` outside `JSONRPCErrorCodes` | `test_stage13_envelope.py::test_no_literal_jsonrpc_code_outside_the_codes_class`, `::test_unauthorized_is_one_of_the_codes` | no `-32xxx` on any line outside the class; `UNAUTHORIZED == -32004`, the other codes unchanged |
| A33 | EC10 — the port contract suite passes for `FakeToolServices` (host) and `HttpToolServices` (throwaway stack) | `tests/contract/13/test_13_tool_port_contract.py` (host: fake and `HttpToolServices` over the wire to real envelopes, plus any registered implementation; `-m docker`: `HttpToolServices` against the stack) | replies arrive as the Tool's own object; arguments round-trip; any mapping accepted and left unchanged; all four service names accepted, five others `ValueError`; unknown Tool -32601; failing Tool -32000 with its reason (on `http-wire` the scripted Tool fails with a `ValueError`, a deliberate refusal whose message the envelope keeps; amended 2026-12-16); non-object reply `ToolReplyError`; no reply `ToolUnreachableError`; `healthy()` has the four names, all True or all False; live: a real reply, -32601, -32602, -32000 (co-dock cap), all healthy, wrong secret `ToolAuthError` (401, -32004), closed port unreachable; the live -32000 call sends the receptor, the five ligands and `output_dir` under its one `contract13_<id>` work folder in `/app/orchestrator_output` (amended 2026-12-16) |
| A34 | EC11 — characterisation stays green | `tests/characterization/13/` | see below |
| A35 | Q4 Portability — faking the tool services is an adapter, a passing contract suite and a config entry | A33 plus A2 (a full Workflow through the fake) and A26 (the same through the real adapter) | the orchestrator's code is the same in both |
| A36 | Q5 Localhost-desktop security — no unauthenticated caller can run a Tool | A17, A19, A21, A22, A23 | — |
| A37 | Q6 Suite trustworthiness — the host tier opens no socket | every host-tier check above (HTTP through the wire or Flask's test client; the real services' Tools would open a socket and fail the run) | the suite plugin's guards stay quiet |

### Characterisation (`tests/characterization/13/`)

Pinned from the code before Stage 13 (2026-12-11); each file's docstring says how. They are
written against the new interface (harness, `FakeToolServices`, `secret=`), so they cannot run
before the stage starts; run against today's code through a shim that stands in for those three,
all 42 passed (2026-12-11).

- `test_13_step_calls_unchanged.py` — the five Step calls' service, Tool, arguments and timeout
  for a co-dock of two copies (dock timeout 480) and for a run with every user parameter set
  (Vina, parallel 3, dock timeout 320); the dock call's two per-run values are taken out of the
  compared arguments by `_without_per_run_values`, which asserts the shape of each (`run_id`
  twelve hex characters, `seed` a whole number of at least 1, present); the dock's `run_id` is
  the one `current_docking_run.json`
  names; one `[INFO] MCP call: <tool> @ … completed in N.Ns` line per call and one
  `[ERROR] MCP call failed: <tool> @ … (after N.Ns): <reason>` line for a failed one; no `job.log`
  for a call outside a Job; MCP-demo mode shows a request block (`MCP Client → Server`, the Tool
  and its arguments as JSON) and a reply block (`MCP Server … → Client`, the result as JSON), only
  the request block when the call fails, and none at low verbosity.
- `test_13_envelope_unchanged.py` — authenticated, well-formed requests: the `tools/list` shape
  and order; a `tool_call` answers 200 with the caller's `id` (string, number or null); a missing
  required argument, a missing `name`, an unknown Tool and a raising Tool are all HTTP 200 with
  -32602/-32602/-32601/-32000 and today's messages; an unknown method is 404/-32601; `jsonrpc`
  "1.0" is 400/-32600 with the caller's id; a result that is a list or `null` is passed through
  (odd, pinned); the tool timeout is 200/-32003 with `; stop requested` only when the hook stops
  something; `/health` is `{"status": "ok", "service": <name>}`; `GET /mcp` is 405; the real
  services' Tool lists.
- `test_13_client_unchanged.py` — `call_mcp_tool` posts `{"jsonrpc": "2.0", "id": "1", "method":
  "tool_call", "params": {"name", "arguments"}}` as JSON to `<url>/mcp` (not doubled), timeout
  300 by default, the caller's id and timeout otherwise; the hooks see the request before it is
  sent and the whole reply; a 200 error raises a `RuntimeError` with the message; a refused
  connection raises `requests.ConnectionError`, or a `RuntimeError` naming the Tool with
  `wrap_connection_errors=True`; `service_is_healthy` is a `GET <url>/health` with timeout 5,
  True only for 200.

Excluded as the named defects: error bodies on non-2xx, `raise_on_error=False`, replies without a
result, malformed envelopes, unknown argument names, the missing secret.

## Amendments

Amended 2026-12-28 (`/amend-acceptance 12b 13`), so the two whole-call checks hold with Stage 27's
minted seed. Only `tests/characterization/13/test_13_step_calls_unchanged.py` changed; both checks
keep their promise — the five Step calls carry exactly these arguments, with these timeouts, in this
order:

- Stage 27 makes every docking run reproducible: the orchestrator mints a search seed per run
  (`common/docking_seed.new_seed`, `context.scratch["docking_seed"]`) and sends it as the
  `run_docking` argument `seed`. The seed is minted per run and is never a Parameter (the owner's
  decision of 2026-12-27 for the same conflict in Stage 10, extended to these checks 2026-12-28),
  so a check that pins a call's arguments treats it as it already treats the per-run `run_id`.
- The helper `_without_run_id` becomes `_without_per_run_values`: it pops `seed` as well as
  `run_id` from the dock call before the dicts are compared, and asserts the shape of each —
  `run_id` twelve hex characters as before, and `seed` present and a whole number (not a bool) of
  at least 1, since `--seed 0` is the binary's "choose one" and must never be sent. Nothing is
  ignored: the two checks now also pin that every run sends a usable seed.
- Nothing else changed. Every other argument, every timeout and the call order stay pinned exactly
  as they were, and `test_the_dock_call_carries_the_run_id_the_pointer_names` is untouched (it
  reads `run_id` from the dock call and compares no whole dict).

Amended 2026-12-16 (`/amend-acceptance 13`, with 1, 6, 6b and 12b), so the checks hold both
before and after Stages 15-17 (their acceptance files, "Conflicts with frozen checks"). Only
`tests/contract/13/test_13_tool_port_contract.py` changed; nothing removed or loosened, every
assertion as it was:

- `_HttpOverWire` (the `http-wire` implementation): the scripted Tool's `Failure` becomes a
  `ValueError` inside the real `MCPServer`, not a plain `RuntimeError`. Stage 16 EC7 answers an
  unexpected exception with a generic `internal error (ref ...)` and keeps the message of a
  `ValueError`; `test_a_failing_tool_reaches_the_caller_with_32000_and_its_reason` still asserts
  -32000 and the reason in the message and in `str(error)`.
- `test_live_a_failing_tool_reaches_the_caller_with_32000`: `receptor_path`, the five
  `ligand_paths` and `output_dir` lie under one work folder
  `/app/orchestrator_output/contract13_<id>` (`prepared/`, `docking_results/`), instead of
  `/app/prepared/...`, which Stage 17 EC1 refuses with -32602 before the co-dock cap is checked.
  The files need not exist (EC1 judges where a path resolves); the cap refusal comes first today.

Checked and left unchanged (they hold under Stages 15-17 as designed): the envelope and docker
unknown-argument checks that send paths outside a work folder or relative values (Stage 17 runs
the argument-name check before confinement); `test_a_real_service_refuses_an_unknown_argument_before_its_tool_runs`
(`save_dir` is the server's work folder under Stage 17's `tool_server`);
`test_live_a_tool_reply_reaches_the_caller` and `test_an_unauthenticated_tool_call_runs_nothing`
(`output_dir` is a work folder itself, accepted by EC1); the characterisation's raising Tool
(a `ValueError`, kept by Stage 16 EC7); every host-tier request (Flask's test client sends
`Host: localhost`; the scripted wire drops the client's `Host`); docker-tier requests go to
`127.0.0.1` ports or compose names; no check pins a service log line with argument values.

## Harness needed

The design's list (`docs/stages/13/stage.md`, "Harness functions") is used as written:
`TEST_SECRET`, `tool_server`, `probe_server`, `auth_headers`, `orchestrator`, `bridge`,
`stack_tool_services`. The checks rely on these details of it:

- `harness.probe_server(tools, **settings)` and `harness.tool_server(service, root, **settings)`
  build `ServerSettings` directly from `settings` over the dataclass defaults and read no
  environment variable (A30 sets broken server variables and no secret around them, then a
  different secret, and checks each server's `settings` and which secret it accepts).
- `harness.orchestrator(root, tools, **kwargs)` uses `root` as `output_base` and passes `kwargs`
  (`verbosity`, `on_message`) to `WorkflowOrchestrator`; it is also imported inside
  `script-runner` (A26), so it must import without pytest-only or RDKit-only modules at the top.

One function the design does not list:

```python
def prepare_install_env(install_dir: Path) -> None:
    """Run the installer's `.env` step for a clone at *install_dir*: write a generated
    `MCP_SHARED_SECRET` into `<install_dir>/.env` when it has none (absent file, absent line or an
    empty value), and change nothing when it has one. No Docker, no network."""
```

## Interface details the checks assume (not in the design's text)

- Error constructors take keywords: `ToolRefusedError(service=, tool=, code=, message=, http_status=)`
  and `ToolUnreachableError(service=, tool=, message=)` (the fake's handlers "may raise any
  `ToolCallError`", so tests build them). `str(error)` contains `message`.
- `ToolCall.arguments` compares equal to a `dict` after `dict(...)`; `ToolCall.timeout` is the
  number passed (`call_tool`'s default 300 reaches the port as 300).
- `ThrowawayStack.secret` exists before `up()` (A24 compares two unstarted stacks).
- The four services' `main()` read the secret before building their server (A19 runs the two
  RDKit services' `main()` on a host without RDKit).

## Real-data run (performed by the owner)

```
python3 tools/stack_harness.py up --tag <tag>                     # prints dockingtest-<id>
P=dockingtest-<id>; C="-p $P -f docker-compose.yml -f docker/compose.harness.yml"
SECRET=$(docker compose $C exec -T rcsb-downloader printenv MCP_SHARED_SECRET)
URL=http://$(docker compose $C port rcsb-downloader 8001)

curl -s -X POST $URL/mcp -H "Content-Type: application/json" -H "Authorization: Bearer $SECRET" \
     -d '{"jsonrpc": "2.0", "id": "1", "method": "tools/li'
curl -s -w ' HTTP %{http_code}\n' -X POST $URL/mcp -H "Content-Type: application/json" \
     -d '{"jsonrpc": "2.0", "id": "1", "method": "tools/list"}'
curl -s -w ' HTTP %{http_code}\n' $URL/health

MCP_SHARED_SECRET=$SECRET docker compose $C --profile dev run --rm -T \
  -e LLM_PROVIDER=ollama -e LLM_ENDPOINT=http://host.docker.internal:11434 -e LLM_MODEL=gemma3:4b \
  script-runner python nlp_orchestrator.py "Download 1HSG and MK1, prepare and dock"

python3 -m pytest tests/acceptance/13/test_stage13_injection.py::test_a_full_workflow_runs_offline_through_the_fake -p no:cacheprovider
python3 tools/stack_harness.py down --project $P
```

Expected: the truncated body answers `{"error": {"code": -32700, …}}` (HTTP 400); the
unauthenticated `tools/list` answers -32004 with `HTTP 401`; `/health` answers
`{"service": "rcsb_downloader", "status": "ok"}` with `HTTP 200`; the CLI run prints the five
Steps and `WORKFLOW COMPLETED` (with or without warnings) and its Job folder holds poses; the
offline check passes. Without `MCP_SHARED_SECRET=$SECRET`, the same `run` stops at compose with a
message naming `MCP_SHARED_SECRET`.

## Negative and edge cases

- Secret: absent header, another secret, the secret without `Bearer `, `Basic <secret>`, the
  secret plus one character, the secret minus one, `Bearer ` alone → 401/-32004, nothing runs.
- The secret is checked before the body is parsed: malformed JSON without it → 401, not 400.
- A 31-character secret → refused, and the refusal does not print the value.
- Bodies: empty, truncated, trailing comma; `[]`, `null`, `true`, a number, a string; `{}`;
  `jsonrpc` 2.0 as a number; `method` null, a number or a list.
- `params` or `arguments` a list, string, number, bool or `null`.
- Replies: HTML on 200 and on 502; an empty body; `result: null`, a list, a string; a body that is
  an array or a number; a JSON-RPC error on 200, 400, 401, 404, 500, 503.
- No reply: connection refused, connect timeout, read timeout.
- A service name outside the four (`""`, `rcsb-downloader`, `ui`, upper case, `ollama`) →
  `ValueError` and nothing sent.
- Arguments as a read-only mapping; unicode, nested, `None`, booleans and floats round-trip.
- Installer: no `.env`; `.env` without the line; `.env` with an empty value; `.env` with a value
  (unchanged across two runs).

## Not covered

- Whether the GUI's composition root builds the adapter exactly once per process: the GUI tier
  (NiceGUI) is not run by these checks; A29 checks statically that `ui_nice/` reads the settings
  and that no bridge is built without a port.
- Timing-safe comparison of the secret: not observable from a test with any confidence.
- Lower-case `bearer` (RFC 7235 makes the scheme case-insensitive): the stage does not say
  whether it is accepted, so neither answer is checked.
- A reply whose `error` is not an object (`"error": "boom"`): EC2 names three malformed kinds and
  this is none of them.
- A request with `Content-Type` other than `application/json` (today: 500/-32603): EC4 does not
  name it.
- The installer's full run (Docker install, build, start): only its `.env` step, through the
  harness.
- `chem-runner`'s use of the secret beyond receiving it: covered by the manual Stage 5 run (A27).
- The real-data CLI run needs a local Ollama model, so it is the owner's manual step, not a test.
