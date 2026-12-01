# Stage 16 — F1: credential and auth exposure

Status: NOT STARTED

Kind: **defect** · Module: M3 (GUI) and M1 (service Host checks) · Closes: SEC-01, SEC-03, SEC-07,
SEC-09, SEC-10
(`.scratch/r0-baseline/issues/06-stage-f-security-hardening.md`)

## Goal
Stop the stored LLM API key from reaching any browser client, close the DNS-rebinding path to the
127.0.0.1 ports, and keep credentials out of argv and logs.

## Scope
- In: the Settings dialog never receiving a stored key (a "configured / not configured" state plus
  a set-and-forget field), and provider settings that one client cannot change for everyone
  without saying so; Host-header checks on the MCP services (waitress/Flask) and on NiceGUI;
  the UI container's mounts narrowed so `.env` and the key cache are not shared with the four tool
  services; `--llm-api-key` deprecated in favour of `LLM_API_KEY`; tool arguments logged by key
  only and generic messages returned to callers.
- Out: path confinement and the shared secret (Stage 17); image pinning (Stage 18); real
  multi-user authentication (Future Work: it needs the owner's deployment decision).

## Exit criteria
- No HTTP response from the GUI contains the stored key (asserted by scanning the rendered
  Settings page and its websocket payloads in a GUI-tier test).
- A request with a foreign `Host` header is refused by every MCP service and by NiceGUI
  (parametrised test per port).
- The UI container no longer mounts the repo wholesale, and the tool services no longer see the
  settings cache (asserted against `docker-compose.yml` in a test).
- `--llm-api-key` warns and is documented as deprecated; `LLM_API_KEY` is the documented path.
- Tool-argument logs contain keys without values; a caller receives no `str(e)` internals
  (asserted on a failing tool call).
- `docs/security.md` describes the posture these changes leave, and what is still open.

## Real-data example
In the live-style GUI (throwaway stack) with a key configured: the Settings page shows
"configured" with no value in the DOM or the websocket frames, and `curl -H "Host: evil.test"`
against each service port and the GUI is refused.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/16/`
- Characterisation: needed — `tests/characterization/16/` over settings load/save and the services'
  request handling, excluding the named defects
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
