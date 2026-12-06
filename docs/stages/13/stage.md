# Stage 13 — C3: tool-call port, fake, JSON-RPC error codes and the shared secret

Status: NOT STARTED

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
- Out: the contract documents themselves (Stage 14); the Workflow runner loop (Stage 15); path
  confinement and input bounds (Stage 17).

## Exit criteria
- The orchestrator's tests run against the fake with no patching of `call_mcp_tool`; the patch
  count drops from 41 to 0 (counted in the close report).
- A JSON-RPC error body on a non-2xx response reaches the caller with the server's message, and
  `raise_on_error=False` returns it instead of raising.
- Invalid JSON, an array body and a non-dict `params` return -32700, -32600 and -32602 (verified
  with the Flask test client), matching `docs/API.md`.
- An unknown argument name is rejected rather than ignored.
- A `/mcp` request without the shared secret is refused by every service, the port's real adapter
  sends it, and a full Workflow still runs end to end in the documented local setup (compose,
  `.env.example` and the installer updated together); `/health` stays reachable without it.
- Service URLs and the secret are injected from the composition root; importing
  `services.llm_orchestrator` imports no adapter (asserted), and the CLI touches no
  `orchestrator.services` internals.
- No literal JSON-RPC code remains beside `JSONRPCErrorCodes` (grep asserted).
- The port's contract suite passes for the fake and, in the live tier, against the real services.
- Characterisation tests of the orchestrator's five Step calls stay green.

## Real-data example
Against the running tool services in a throwaway stack: `curl` with a truncated JSON body returns
-32700, a valid `tools/call` still runs, and the orchestrator completes a full Workflow through the
real adapter while the same Workflow runs offline through the fake.

## Design
### Approach
### Public interface (used by the acceptance checks)
### Slices, ports and adapters touched (A4 category for each dependency)
### Level check (does this stage fire an A0 trigger?)
### Data shapes and contract changes
### Files
### Test seams (unit, contract/integration, live, evals)
### Dependencies added (with reasons)
### Risks and open questions

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/13/`
- Characterisation: needed — `tests/characterization/13/` over `mcp_client` and `mcp_base` request
  handling, excluding the named defects
- Port contract suite: needed — `tests/contract/13/` (the tool-call port suite: fake plus live
  adapters)
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
