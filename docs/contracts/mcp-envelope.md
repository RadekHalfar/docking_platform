# Contract: mcp-envelope

| Field | Value |
|---|---|
| Version | 1.3.0 |
| Status | active |
| Producer (owner) | `common/mcp_base` (`MCPServer`), in all four Tool services |
| Consumers | the orchestrator, the CLI and the GUI through the tool-call port's HTTP adapter (`common/mcp_client.HttpToolServices`); `benchmark_docking.py`, `example_complete_workflow.py`, `example_prepare_ligand.py` and the redocking tools through `common/mcp_client.call_mcp_tool`; any MCP client |
| Format | JSON-RPC 2.0 over HTTP, described in JSON Schema 2020-12 |
| Machine-readable definition | `contracts/mcp-envelope/mcp-envelope.v1.schema.json`: `$defs.request` and `$defs.response` |
| Examples | `contracts/mcp-envelope/examples/` (`<definition>.<case>.json`) |

## Purpose
Lets any caller reach a **Tool** of the four Tool services the same way: list a service's Tools
with their arguments and result fields, call one, and tell a refused request, a failed Tool and
a timed-out Tool apart by code. Each Tool's own arguments and result are its service's contract:
[rcsb-downloader](rcsb-downloader.md), [ligand-preparer](ligand-preparer.md),
[protein-preparer](protein-preparer.md), [moldina-runner](moldina-runner.md).

## Operations or messages
Every service answers `POST /mcp` and `GET /health`. Each `/mcp` request carries the header

```
Authorization: Bearer <MCP_SHARED_SECRET>
```

| Name | Direction | Request / payload | Response | Errors |
|---|---|---|---|---|
| `tools/list` | caller → service, `POST /mcp` | `{"jsonrpc": "2.0", "id": <id>, "method": "tools/list"}` | `result.tools`: one `{name, description, parameters, returns}` per Tool; `returns` names the result's top-level fields, an array of entries showing one entry's fields | see Errors |
| `tool_call` | caller → service, `POST /mcp` | `{"jsonrpc": "2.0", "id": <id>, "method": "tool_call", "params": {"name": <tool>, "arguments": {...}}}` | `result`: the Tool's result object, as its service's contract defines it | see Errors |
| `/health` | caller → service, `GET /health` | none; open: it needs no secret and runs nothing | `{"status": "ok", "service": <name>}` | none |

After the body-size limit (a larger body is answered 413 unread), a request is checked in this
order and answered with the first rule it breaks: the Host rule
(below; it applies to `/health` too); the secret; the
body is JSON; the body is an object; `jsonrpc` is `"2.0"` and `method` a string; the method is
`tools/list` or `tool_call`; `params` is an object; a `tool_call` names a Tool and the name is a
string; its `arguments` are an object; the Tool exists; every required argument is
there and every argument name is one the Tool declares; every argument has its declared type.

## Semantics
- Ordering: one request, one reply; a service runs at most its pool of Tools at once
  (`MCP_SERVER_THREADS`, default 8) and queues the rest.
- Idempotency and retries: `tools/list` is safe to repeat; whether a `tool_call` is depends on
  the Tool (its service's contract says).
- Size and rate limits: a request body may be at most `MCP_MAX_REQUEST_BODY_BYTES` (default
  8 MiB, 8388608 bytes); waitress answers a larger one with HTTP 413 and a plain-text body, without
  reading it, before any check above (so without the secret too). A Tool runs at most
  `MAX_JOB_RUNTIME_SECONDS` (default 3600 s) before the reply is `-32003`; the caller sets its own
  HTTP timeout per call.
- Types: every argument a Tool declares with a JSON type (`string`, `number`, `integer`,
  `boolean`, `array`, `object`) must have that type; `any` takes every value, and a `null` skips
  the check (a required argument sent as `null` counts as present and reaches the Tool). A number is not a boolean, and `integer` takes only an integral number. The
  refusal is -32602 with the message `Invalid params: <name> must be <a|an> <declared type>, not
  <a|an> <JSON type>`, checked after the argument names and before the Tool runs.
- Paths: a Tool's path arguments are confined to one work folder, a first-level folder under the
  service's path roots (`MCP_PATH_ROOTS`; [security](../security.md), "Path confinement"); the
  refusal is -32602, checked after the argument names and before the Tool runs.
- Time, ids and units: `id` is the caller's (string or number) and comes back unchanged; it is
  null when the server answers before reading it (`-32004`, `-32700`, `-32603`, and `-32600` for
  the Host rule or a body that is not an object).

## Errors
| Code | Message | HTTP status | When |
|---|---|---|---|
| -32600 | Invalid Request: Host not allowed (add the name to DOCKING_ALLOWED_HOSTS) | 400 | On `/mcp` or `/health`, the `Host` header is missing or names no allowed host (`localhost`, `127.0.0.1`, `::1`, the service's Compose name, or a name in `DOCKING_ALLOWED_HOSTS`; port and case ignored); nothing runs |
| -32004 | Unauthorized | 401 | No `Authorization: Bearer <MCP_SHARED_SECRET>` header, or another secret; nothing runs |
| -32700 | Parse error | 400 | The body isn't valid JSON |
| -32600 | Invalid Request | 400 | The body is a JSON array or value rather than an object, `jsonrpc` isn't `"2.0"`, or `method` is missing or not a string |
| -32601 | Method not found / Tool not found | 404, 200 | An unknown method (404), or an unknown Tool name (200) |
| -32602 | Invalid params | 200 | `params` or `arguments` not an object, no Tool `name`, a missing required argument, unknown argument names, an argument that does not have its declared type, or a path argument outside the call's one work folder (all named in the message) |
| -32603 | Internal error | 500 | An unexpected server error; the message is `Internal error (ref <8 hex>)` and the detail stays in the service log under that ref |
| -32000 | Tool execution failed | 200 | The Tool refused (a `ValueError` or `MCPToolError`, for example an invalid PDB ID): the message carries the reason. Any other exception: `Tool execution failed: internal error (ref <8 hex>)`, with the exception and its traceback in the service log under that ref |
| -32003 | Timeout | 200 | The Tool ran past `MAX_JOB_RUNTIME_SECONDS`; a Tool with a stop hook (`run_docking`) is asked to stop |

A consumer should: on -32004, stop and report the secret as wrong (retrying cannot help); on
-32700, -32600, -32601 and -32602, treat the request as a bug in the caller; on -32000, report
the Tool's message as the Step's failure; on -32003, report a timeout; on -32603, report a
service fault. Through the tool-call port these arrive as `ToolAuthError` (-32004) and
`ToolRefusedError` (every other code), with the code and message.

## Security
Every request must name an allowed host in its `Host` header (the Host rule above), so a web page
cannot reach a service through a rebound DNS name. `/mcp` needs the shared secret, compared in constant time; `/health` is open and answers only
`ok` with the service's name. The secret is `MCP_SHARED_SECRET` (at least 32 characters; the
installer writes a generated one, and a service refuses to start without a usable one). The
services are reachable only on the Compose network and, from the host, on `127.0.0.1`. The
secret authenticates the caller as part of this installation; it does not tell callers apart.

## Compatibility policy
- Additive change (a new optional field in a request or reply, a new method, a new error code):
  minor version; consumers keep working and treat an unknown code as a failure.
- Removal, rename or changed meaning of a method, field or code: major version, with a
- A tightening (a request refused that used to be accepted, no documented client affected): minor version, described in its changelog row ([ADR 0004](../adr/0004-contract-tightening-as-a-minor-version.md)).
  deprecation window agreed with every consumer.
- Adding or removing the authentication requirement is a major version and needs a
  compatibility review of every caller, because a caller on the other side of the change is
  refused (or, removed, left open).
- The schema and its examples are checked by `tools/check_contracts.py`; the server's refusals
  are checked against the Errors table above by `tests/acceptance/14/` and `docs/API.md` keeps
  the same table.

## Changelog
| Version | Date | Change | Deprecation window |
|---|---|---|---|
| 1.3.0 | 2026-12-25 | An argument that does not have its declared type is -32602 naming the argument and its declared type, before the Tool runs (`ligand_ids: "MK1"` was read one character at a time); `null` is taken as absent and `any` takes every value; the code set is unchanged (no documented client is affected: the orchestrator, the CLI and the GUI send each argument with its declared type or `null` (`protein_id: None`), and `benchmark_docking.py`, the example scripts and the redocking tools send `ligand_paths`, `protein_paths`, `center`, `box_size`, `pose_results` and `formats` as the lists they are declared to be; an MCP client of someone's own that sent a wrong-typed argument now reads `-32602` instead of whatever the Tool made of it) | — |
| 1.2.0 | 2026-12-17 | A request body larger than `MCP_MAX_REQUEST_BODY_BYTES` (8 MiB) is answered 413 unread; a path argument outside the call's one work folder is -32602 (no documented client is affected: each sends absolute paths inside one Job or work folder) | — |
| 1.1.0 | 2026-12-16 | The Host rule: a request whose `Host` names no allowed host is refused with 400 and -32600 before any other check, on `/health` too (no documented client is affected: each reaches a service as `localhost:<port>` or by its Compose name). The -32603 reply and the -32000 reply to an unexpected exception carry `internal error (ref <8 hex>)` in place of the exception text; a refusal (`ValueError`, `MCPToolError`) keeps its message | — |
| 1.0.0 | 2026-12-14 | Initial version, describing the envelope as the services answer it: `tools/list`, `tool_call`, the Bearer shared secret on every `/mcp` request, `/health` open, the request rules and the error table | — |
