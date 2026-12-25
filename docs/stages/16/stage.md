# Stage 16 — F1: credential and auth exposure

Status: DONE (2026-12-17)
Accepted 2026-12-17 (with review R6)
Batch: 15 16 17 → review R6
Design approved 2026-12-16 (`/approve-stage 15 16 17`; the planning decisions in "Open defects and triggers" as proposed)
Acceptance amended 2026-12-24: an empty `convert_docked_poses` request takes Stage 24's EC3 rule. `test_a_conversion_of_no_poses_is_a_failed_result_naming_the_missing_input` requires `status: failed` carrying one `errors` entry (`tool: "request"`) that names the missing poses, in place of the reasonless `failed` pinned before, so EC11's "characterisation stays green" has that one exception until Stage 24 is built. The all-ligands-failed message of a non-empty dock is unchanged. (owner, `/amend-acceptance 3 4 6b 12b 16`). Status stays DONE.
Acceptance re-frozen 2026-12-24 (`/approve-stage 3 4 6b 12b 16`)
Acceptance amended 2026-12-25: the `max-results` case of `test_a_deliberate_refusal_reaches_the_caller_with_its_message` sent `max_results: "lots"`, which Stage 24's EC1 now answers `-32602` before the handler runs; its input is a non-finite number (`inf`), the only value of the declared type that `_coerce_max_results` refuses, and the row's promise, assertion and three other cases are unchanged (owner, `/amend-acceptance 24 16`). Status stays DONE.
Acceptance re-frozen 2026-12-25 (`/approve-stage 24 16`)

Kind: **defect** · Module: M3 (GUI) and M1 (service Host checks) · Closes: SEC-01, SEC-03, SEC-07,
SEC-09, SEC-10 (`.scratch/r0-baseline/issues/06-stage-f-security-hardening.md`) and
`.scratch/r5-findings/issues/01` (R5-5)

## Goal
Stop the stored LLM API key from reaching any browser client, close the DNS-rebinding path to the
127.0.0.1 ports, and keep credentials out of argv and logs.

## Scope
- In: the Settings dialog never receiving a stored key (a "configured / not configured" state plus
  a set-and-forget field), and a notice that provider settings apply to every browser; Host-header
  checks on the four MCP services and on NiceGUI; the UI container's mounts narrowed to the code it
  runs, and the settings file moved to a folder only the UI container mounts; `--llm-api-key`
  deprecated in favour of `LLM_API_KEY`; tool arguments logged by name only, and a generic message
  with a reference returned for an unexpected failure.
- Folded in at planning: R5-5 (the GUI's first Run click without `MCP_SHARED_SECRET`) and R5-10 (a
  service's `main()` lets `ConfigError` escape as a traceback): both sit on the credential and
  bootstrap paths this stage changes.
- Out: path confinement and input bounds (Stage 17); image pinning (Stage 18); real multi-user
  authentication (Future Work: it needs the owner's deployment decision).

## Exit criteria
Sharpened at planning (2026-12-16); the numbers are the acceptance checks.
1. **No stored key in the browser.** With a key remembered in the settings file, opening the
   Settings dialog leaves the API-key field (`settings-api-key`) empty, and a state label
   (`settings-api-key-state`) reads `configured`; with none, `not configured`. No element's value,
   text or props, and no message the server sends the client, contains the stored key (GUI-tier test
   scanning the page's elements and the outbound websocket payloads). The reveal toggle is gone.
2. **Set and forget.** Apply with the key field empty keeps the stored key (the GUI's LLM client
   still gets it); Apply with a value replaces it; `settings-api-key-forget` clears it from memory and
   from the file. `ui.core.llm_settings.api_key_state(settings) -> str` returns `"configured"` or
   `"not configured"` for the key the GUI would use. Forget clears only the remembered key: with
   `LLM_API_KEY` set in the environment the state reads `configured` afterwards, and the dialog says
   the key comes from the environment.
3. **Shared settings say so.** The dialog shows a notice (`settings-shared-notice`) that the
   provider, model and remembered key apply to every browser that opens the GUI.
4. **Foreign Host refused.** Each of the four MCP services answers a request whose `Host` header
   (port ignored, case ignored) is not in its allowed set with HTTP 400 and JSON-RPC error -32600
   (`Host not allowed`), on `/mcp` and `/health`, before the shared-secret check and without running
   anything; a missing `Host` is refused the same way. The allowed set is `localhost`, `127.0.0.1`,
   `::1`, the service's compose name (`rcsb-downloader`, `ligand-preparer`, `protein-preparer`,
   `moldina-runner`) and the comma-separated names in `DOCKING_ALLOWED_HOSTS`. NiceGUI refuses a
   foreign `Host` with HTTP 400 on `/`, `/health` and `/files/...`, with `localhost`, `127.0.0.1`,
   `::1` and `DOCKING_ALLOWED_HOSTS` allowed. Parametrised per service and the GUI; the compose
   healthchecks and the throwaway-stack harness keep working (`-m docker`).
5. **Narrow mounts.** In `docker-compose.yml`: the `ui` service mounts neither the repo root (`./` or
   `.`) nor `./cache` nor any path holding `.env`; it mounts `./ui_settings` read-write, and
   `DOCKING_PLATFORM_SETTINGS_FILE` points inside it; no other service mounts `./ui_settings`.
   `ui_settings/` is git-ignored. The installer moves a settings file left at
   `cache/.docking_platform_settings.json` to `ui_settings/` (when none is there yet), so no key stays
   readable by the tool services: after the step no `cache/.docking_platform_settings.json` is left,
   and the installer prints that it moved the file. It never overwrites a file already in
   `ui_settings/` (then it leaves both and prints that the old one should be deleted).
6. **Deprecated flag.** `nlp_orchestrator.py --llm-api-key X` still works, prints one warning to
   stderr naming `LLM_API_KEY`, and its help says it is deprecated; no CLI message (the help epilog,
   `NO_LLM_MESSAGE`), `README.md` or page under `docs/` recommends the flag, and they name
   `LLM_API_KEY` as the way to pass a key.
7. **Logs and errors.** A tool call's log line names the Tool and its argument names, with no
   argument values. A Tool failing with an unexpected exception is answered with -32000 and the
   message `Tool execution failed: internal error (ref <8 hex>)`; the exception text appears in
   neither the reply nor its HTTP body, and the same ref and the traceback appear in the service log.
   A deliberate refusal keeps its message in the reply, as today: a `ValueError` (which covers
   `LigandPreparationError`, `DuplicateLigandStemError`, `CoDockLimitError`, `CoDockBudgetError`) or
   an `MCPToolError` (new in `common/mcp_base`, a `RuntimeError`). These become `MCPToolError`s:
   `DockingRunInProgressError`, `ReceptorPreparationError`, `InvalidStructureBody`, `LigandNotFound`,
   rcsb-downloader's "Failed to search ligands" and "Failed to download" (so a mistyped PDB id still
   names itself), ligand-preparer's two OpenBabel conversion failures, and moldina-runner's "Moldina
   execution failed for all ligands". Every other exception, a plain `RuntimeError` included (a
   missing RDKit or WSL, rcsb-downloader's "Failed to save <path>"), gets the generic message. The
   envelope's -32603 reply likewise carries no `str(e)`.
8. **The GUI without the secret** (R5-5). With `MCP_SHARED_SECRET` unset, a Run click (and a Redock)
   creates no Job folder and shows an inline error naming `MCP_SHARED_SECRET`; no exception escapes
   the handler.
9. **A service without its config** (R5-10). Each service's `main()`, with `MCP_SHARED_SECRET` unset,
   exits non-zero with one stderr line naming the variable and no traceback.
10. **Docs.** `docs/security.md` describes the posture these changes leave and what is still open;
    SEC-01, SEC-03, SEC-07, SEC-09 and SEC-10 move to closed; `docs/contracts/mcp-envelope.md` and
    `docs/API.md` describe the Host rule and the internal-error message.
11. **Characterisation.** `tests/characterization/16/` (settings load and save, the services'
    request handling outside the named defects) stays green.

## Real-data example
In the live-style GUI (throwaway stack) with a key configured: the Settings page shows "configured"
with no value in the DOM or the websocket frames, and `curl -H "Host: evil.test"` against each
service port and the GUI is refused, while the same `curl` with `Host: localhost` is answered. The
services' half runs as a `-m docker` check; the GUI half is an owner check (the `throwaway_stack`
fixture starts only the four services), with the steps in `acceptance.md`.

## Design
Batch stage: this is the stage's contract (scope, exit criteria, public interface, real-data
example). Its detailed design (slices, seams, files, risks) is written when the stage starts,
against the code Stage 15 leaves (`/approve-stage` step 4).

### Public interface (used by the acceptance checks)
- **Settings** (`ui/core/llm_settings.py`, `ui/settings.py`):
  `api_key_state(settings: Mapping[str, Any]) -> str`;
  `settings_from_form(provider, model, endpoint, api_key, base_url, remember_api_key=False, *,
  current: Mapping[str, Any] | None = None, forget_api_key: bool = False) -> dict`: an empty
  `api_key` keeps `current`'s key, `forget_api_key` drops it. `load_settings()` and
  `save_settings()` keep their names and file shape.
- **Settings dialog markers** (`ui_nice/settings_dialog.py`): `settings-api-key` (empty input, no
  reveal toggle), `settings-api-key-state`, `settings-api-key-forget`, `settings-shared-notice`.
- **Allowed hosts** (`common/config.py`): `DEFAULT_ALLOWED_HOSTS = ("localhost", "127.0.0.1", "::1")`;
  `SERVICE_HOST_NAMES: dict[str, str]` (service name → compose name);
  `load_allowed_hosts(service: str | None, environ: Mapping[str, str] | None = None) ->
  frozenset[str]` (`None` = the GUI). `ServerSettings` gains `allowed_hosts: frozenset[str]`, which
  `mcp_bootstrap.load_server_config` fills.
- **The envelope** (`common/mcp_base.py`): the Host check runs first, on every route; then the
  request rules of Stage 13 unchanged. `class MCPToolError(RuntimeError)`: a handler's deliberate,
  caller-facing failure.
- **The GUI**: `ui_nice.app` adds Starlette's `TrustedHostMiddleware` (Starlette 1.10.0, checked in
  `mcp-docking-ui:latest` 2026-12-16) with `load_allowed_hosts(None)`.
- **The CLI**: `--llm-api-key` kept, deprecated.
- **The installer**: `installer/install.py`'s settings step; harness
  `harness.prepare_install_env(install_dir)` runs it with the `.env` step.
- **Harness**: `tool_server(service, root, **settings)` (accepts `allowed_hosts=`), `probe_server`,
  `auth_headers`, `stack_call`, `stack_headers`, the GUI-tier `tests/nicegui_harness.py` fixtures
  (`page`, `nice_env`, `element`, `set_value`, `click`), and the `throwaway_stack` fixture. Harness
  changes: `Page.use_app_tools()` (pages built after it use the composition root's `tool_services`
  instead of the fake; EC8); `nice_env` sets `DOCKING_ALLOWED_HOSTS=test`, because NiceGUI's
  simulated user is `http://test` and every GUI-tier test would otherwise be refused once the
  middleware lands; `harness.prepare_install_env` runs the installer's settings step too.
- The new GUI-tier file `tests/acceptance/16/test_stage16_gui.py` joins the CI `gui-tier` job's list
  and CLAUDE.md's GUI-tier command.

### Detailed design (2026-12-16, against the code Stage 15 left)

**Seams and files.**
- *Allowed hosts* (`common/config.py`): `DEFAULT_ALLOWED_HOSTS`, `SERVICE_HOST_NAMES`,
  `load_allowed_hosts(service, environ=None)` (empty items dropped, names lower-cased);
  `ServerSettings.allowed_hosts` defaults to `frozenset(DEFAULT_ALLOWED_HOSTS)`, so a server built
  with default settings (every earlier spec test, Flask's test client sends `localhost`) still
  answers loopback and refuses the rest. `load_server_config(service)` takes the service name
  and fills it; the four `main()`s pass theirs.
- *The Host rule* (`common/mcp_base.py`): one `before_request` hook on the Flask app reads the raw
  `HTTP_HOST` from the WSGI environ (not `request.host`, which Werkzeug fills from `SERVER_NAME`
  when the header is missing), strips the port (`[::1]:8001` → `::1`), lower-cases it and answers
  400/-32600 `Host not allowed: …` before any route, the secret check included.
- *Errors* (`common/mcp_base.py`): `MCPToolError(RuntimeError)`; `_handle_tool_call` keeps the
  message of a `ValueError` or `MCPToolError`, and answers anything else with
  `internal error (ref <8 hex>)`, logging the ref with the traceback; the envelope's -32603 reply
  drops `str(e)` the same way. The tool-call log line names the Tool and `sorted(arguments)`.
  The named refusals in the four services become `MCPToolError` subclasses or raises.
- *Startup* (R5-10): `mcp_bootstrap.load_server_config` stays the one reader; each service's
  `main()` catches `ConfigError` around it, prints `str(exc)` as one stderr line and exits 2.
- *Settings* (`ui/core/llm_settings.py`): `api_key_state`, `settings_from_form(..., *, current,
  forget_api_key)`; `ui/settings.py` keeps its file shape. A `key_source(settings)` helper (or the
  dialog's own check of `LLM_API_KEY`) feeds the "comes from the environment" text.
- *Dialog* (`ui_nice/settings_dialog.py`): the key input starts empty, no `password_toggle_button`;
  `settings-api-key-state`, `settings-api-key-forget` (a toggle Apply honours),
  `settings-shared-notice`. The key lives in `state.settings` on the server only.
- *GUI Host check* (`ui_nice/app.py`): `TrustedHostMiddleware` with `load_allowed_hosts(None)` plus
  the bracketed `[::1]` (Starlette compares the bracketed form).
- *EC8* (`ui/core/run_control.py`): the tools factory is called before the Job folder is made; a
  `ConfigError` becomes `Outcome(error=…)` naming `MCP_SHARED_SECRET`, shown in `action-error`.
- *Mounts* (`docker-compose.yml`): `ui` binds `./common`, `./services`, `./ui`, `./ui_nice` and
  `./docker-compose.yml` read-only under `/workspace`, `./orchestrator_output` and `./ui_settings`
  read-write; `DOCKING_PLATFORM_SETTINGS_FILE=/workspace/ui_settings/.docking_platform_settings.json`.
  `docker/compose.harness.yml`'s `ui` gets the same code binds and a project volume for
  `ui_settings`. `.gitignore` gains `ui_settings/`.
- *Installer* (`installer/install.py`): `move_settings_file(install_dir)`; `harness.prepare_install_env`
  runs it after `ensure_env_secret`.
- *CLI* (`nlp_orchestrator.py`): `--llm-api-key` help says deprecated; one stderr warning naming
  `LLM_API_KEY`; `NO_LLM_MESSAGE` and the epilog name `LLM_API_KEY`; README and docs likewise.
- *Harness*: `nicegui_harness.Page.use_app_tools()`, `nice_env` sets `DOCKING_ALLOWED_HOSTS=test`.

**Build order** (one commit each, `Stage: 16`).
1. Allowed hosts and the services' Host rule (A7–A9); `load_server_config(service)`; R5-10 (A20).
2. Errors and logs (A15–A18): `MCPToolError`, the generic message, the named refusals.
3. Settings logic (A3, A4, A4a): `api_key_state`, `settings_from_form`'s new arguments.
4. The dialog and the GUI's Host check (A1, A2, A5, A6, A10) and EC8 (A19), with the GUI-tier
   harness changes; `test_stage16_gui.py` joins the CI `gui-tier` job and CLAUDE.md.
5. Mounts and the installer (A12, A13).
6. The CLI flag and the docs (A14, A21, A22); `docs/security.md`, `mcp-envelope.md`, `API.md`.
7. Docker tier (A11) on a stage tag.

**Risks.**
- Every earlier spec test that builds a server must keep passing: the default allowed set holds
  `localhost`, and Flask's test client sends it.
- Turning a plain `RuntimeError` generic changes messages callers saw; the named refusals keep
  theirs. A refusal raised as a plain `RuntimeError` that no check names would go generic: the
  raise sites in the four services are read at slice 2.
- The narrowed `ui` mounts must still hold everything the GUI imports at runtime (`services/`
  pulls in the orchestrator package); the docker check A12 and the GUI tier on a stage image
  prove it.

### Level check
No A0 trigger.

### Contract changes
`mcp-envelope.md` v1 gains the Host rule (a refusal for a request no documented client sends: every
client reaches a service as `localhost:<port>` or by its compose name) and the internal-error
message text; no new code, no field change, so it stays v1 with a changelog entry. R6 checks both
sides of the changed rule as X1 did.

### Open defects and triggers
- `.scratch/r5-findings/issues/01` (R5-5; the owner deferred it to this stage): **fold in** (EC8),
  as the issue's second option: refuse before the Job folder is made, inline error. Rejected: failing
  GUI startup without the secret, which would amend Stage 13's approved lazy adapter.
- R5-10 (fires: the stage changes `mcp_bootstrap` to load the allowed hosts): **fold in** (EC9).
- "19 mutation survivors in `common/mcp_base.py`" (fires in part: EC7 makes the tool-call log line
  observable): **leave** the row; R6's mutation pass re-measures it.
- "Settings 'Download a model' needs Enter" (fires: next Settings-dialog stage): **leave**. Its fix
  must be reproduced in the owner's browser, and it has nothing to do with credentials.
- R0-75, settings load on the event loop (fires: `app.py` changes): **leave**. No slow open is
  observed, and the middleware does not change it.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/16/`
- Characterisation: needed — `tests/characterization/16/` over settings load/save and the services'
  request handling, excluding the named defects
- Port contract suite: not needed
- Eval set: not needed

## Working notes
- 2026-12-16: started after Stage 15 closed. Drift check (source changed since the design commit
  `542890c`): Stage 15's own changes only. `common/mcp_base.py` `to_definition` passes the
  parameter models (no effect on the Host rule or the error replies); the orchestrator, step table
  and `ui/job_history.py`'s lock path are not named by this stage. Nothing to absorb.
- Slice 1 done: `common/config.py` holds the allowed set, `load_allowed_hosts` and
  `host_allowed(header, allowed)` (a pure check, unit-tested in `tests/test_config.py`);
  `MCPServer` refuses a foreign Host in a `before_request` hook reading the raw `HTTP_HOST`;
  `load_server_config(service=None)` (optional: Stage 17's frozen checks call it with none) prints
  one stderr line and exits 2 on a `ConfigError` (R5-10).
- Harness: the frozen host-tier checks build all four servers with `harness.tool_server`, which
  cannot build the two preparers without RDKit (Stage 13 limited its own such check to the other
  two). `tool_server` now builds a preparer around its `service_stubs` chemistry where RDKit is not
  installed (`# harness-ok`); the envelope under test is the same class. Decided here, not an
  amendment: no spec test changed.
- Slice 2 done. Design adjusted: `MCPToolError` lives in `common/tool_errors.py`, re-exported by
  `common/mcp_base` (the public name stays). The `tool-logic-is-transport-free` contract forbids a
  service's Tool logic from importing `common.mcp_base` (it pulls in Flask). `MCPTool.to_definition`
  dumps each parameter again (`model_validate` of dicts): the mypy fix in Stage 15 had dropped the
  call, and A18 builds its failing `tools/list` through it. `test_mcp_base`'s caller-id test raises
  an `MCPToolError`, since a plain `RuntimeError` no longer keeps its text.
- Slice 3 done: `api_key_state`, `key_from_environment` (the dialog's "comes from the
  environment" text) and `settings_from_form(..., *, current, forget_api_key)`. An empty field keeps
  `current`'s key even when the provider changes, as the design says and as the old pre-filled field
  did.
- Slice 4 done.
  - The dialog's key field opens empty, with no reveal toggle.
  - `settings-api-key-state` reads `API key: configured` or `not configured`, plus "(from the
    LLM_API_KEY environment variable)" when the key is the environment's.
  - `settings-api-key-forget` is a checkbox that Apply honours. Forget also unticks Remember.
    `llm_settings.with_environment_key` gives a forgotten key the environment's, as
    `load_settings` does.
  - The GUI Host check is Starlette's `TrustedHostMiddleware`, listing `[::1]` bracketed.
  - EC8: `run_control._new_bridge` builds the bridge (so reads the secret) before the Job folder.
    The box picker's Load had the same gap and got the same refusal (unit test).
  - Harness (`tests/nicegui_harness.py`): `nice_env` allows Host `test`, and
    `Page.use_app_tools()` gives the page the app's tool factory.
  - `test_stage16_gui.py` is now in the CI `gui-tier` job (`tests.yml`) and in CLAUDE.md.
  - GUI tier on s15 with the working tree: 277 passed.
- Slice 5 done.
  - `ui` binds `common/`, `services/`, `ui/`, `ui_nice/` and `docker-compose.yml` read-only,
    plus `ui_settings/` and `orchestrator_output/` read-write. The harness `ui` does the same,
    with a project volume `harness-ui-settings`.
  - `Dockerfile.ui` makes `/workspace/ui_settings` owned by appuser, so that volume starts
    writable.
  - `installer.move_settings_file` creates `ui_settings/` and moves the old file without
    overwriting. `prepare_install_env` runs it.
  - Docs: DOCKER_DEPLOYMENT (security model) and GUI_GUIDE (location; the key's
    configured/forget behaviour).
- Slice 6 done.
  - `--llm-api-key` is deprecated (`a479f9f`). Its help and the warning say to export
    `LLM_API_KEY`: `.env` reaches only Compose containers.
  - Compose passes `DOCKING_ALLOWED_HOSTS` (empty by default) to the four services (through the
    `x-service-common` anchor and moldina-runner's own list) and to `ui`. Without it, a name set
    in `.env` would never reach the containers. The variable is documented in `.env.example` and
    DOCKER_DEPLOYMENT.
  - `docs/security.md` closes SEC-01/03/07/09/10 with their commits.
  - `mcp-envelope.md` goes to 1.1.0 (still v1): the Host rule row, Security, changelog.
    `API.md` gains the Host rule and the same error row.
- Full host suite on 2026-12-16 found two regressions this stage caused, both fixed:
  - Stage 6b's frozen checks call a service's `main()` in process and expect `ConfigError`. Slice
    1's `load_server_config` turned it into `SystemExit(2)`, and Stage 17's frozen checks expect
    `ConfigError` too. Fix: `load_server_config` raises `StartupConfigError(ConfigError,
    SystemExit)`. Caught, it is the `ConfigError`; uncaught, Python prints its `code` (one line:
    the service and the error) and exits 1, with no traceback.
  - Stage 10's CLI cap (1,760 lines) was crossed by the deprecation code. Fix: four redundant
    `default=None` lines and one empty comment removed, and the hint inlined.
- GLOSSARY: **Allowed host**, **Tool refusal**. The `.scratch` security issue (06) records the
  five closed SEC rows.
- Slice 7 done: the docker tier on `s16`. It found the `load_server_settings` shadowing bug
  (`5c7666a`, with a unit test). Stage closed 2026-12-16.

## Close report (2026-12-16)

**Delivered:**
- *Secrets stay on the server.* The Settings dialog never receives the API key: the field opens
  empty with no reveal toggle; `settings-api-key-state` reads `configured` or `not configured`
  (naming `LLM_API_KEY` when the environment supplies it); Apply keeps, replaces or (with
  `settings-api-key-forget`) forgets the key; a notice says the settings are shared by every
  browser.
- *Host checks.* The four services and the GUI refuse a `Host` they do not allow with 400: the
  services with -32600, before the secret check, on `/mcp` and `/health`; the GUI through
  `TrustedHostMiddleware`. The allowed set is the loopback names, the service's Compose name and
  `DOCKING_ALLOWED_HOSTS`, which Compose now passes through.
- *Narrower mounts.* The `ui` container mounts only its code, `ui_settings/` and
  `orchestrator_output/`. The settings file moved to `ui_settings/`, which the installer creates,
  moving an old file there without ever overwriting.
- *The CLI flag.* `--llm-api-key` is deprecated with one warning; `LLM_API_KEY` is the documented
  way.
- *Errors and logs.* Tool calls are logged by argument names only. An unexpected failure answers
  `Tool execution failed: internal error (ref <8 hex>)` with the traceback logged under that ref;
  a `ValueError` or `MCPToolError` (new, `common/tool_errors.py`, re-exported by `common/mcp_base`)
  keeps its message, and the named service refusals became `MCPToolError`s.
- *Folded in.* R5-5: Run, Redock and the box picker's Load refuse inline, naming
  `MCP_SHARED_SECRET`, before any Job folder is made. R5-10: a bad setting at startup is a
  `StartupConfigError`, both a `ConfigError` and a `SystemExit`, so a service prints one line and
  exits without a traceback.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `6698 passed, 576 skipped, 184 deselected in 1068.28s` (Stage 16's spec tests ran in it: the start tag exists).
- An earlier full run the same day failed 25 checks, all of them regressions from this stage, now
  fixed (`ea50b85`):
  - 24 in Stage 6b: `main()` must raise `ConfigError`, which slice 1 had turned into
    `SystemExit(2)`.
  - 1 in Stage 10: the CLI's 1,760-line cap.
- Spec tests:
  - Host tier (`tests/characterization/16` 47, `tests/acceptance/16` 163) green in the full run.
    The 3 POSIX-only checks passed in `mcp-docking-ui:s16` (Linux).
  - GUI tier: `test_stage16_gui.py` 31 passed, within the whole GUI tier.
  - Docker tier: `DOCKING_IMAGE_TAG=s16 python3 -m pytest tests/acceptance/16/test_stage16_docker.py -m docker`
    → `11 passed`. Its first run found the shadowing bug (below).
- Image tiers on `s16`: GUI 277 passed · chemistry 231 passed · receptor 108 passed · real dock 2
  passed.
- The whole repo's docker tier on `s16`: 92 passed, 7 failed, 41 skipped. All 7 are Stage 3's byte
  checks (`test_stage3_images.py`), which compare images with Stage 3's recorded sizes and fail on
  any later build. This is R1-35, deferred with a Future Work row. The growth is 47–66 KB of code
  in `mcp-docking-base`.
- Lint, types, architecture: pre-commit (gitleaks, ruff, import-linter, mypy) passed on every
  commit.

**Spec files unchanged since approval:** `git diff --stat stage-16-start..HEAD -- tests/acceptance/16 tests/characterization/16 docs/stages/16/acceptance.md` → empty.

**Rewires:** none.

**Harness:**
- `tests/harness/__init__.py` (+19 −4): `tool_server` builds the preparers with their stand-ins
  when RDKit is missing (one new `harness-ok` line: "the preparers cannot be built without RDKit;
  the stand-in keeps their envelope checkable on the host"), and `prepare_install_env` runs the
  installer's settings step.
- `tests/nicegui_harness.py` (not under `tests/harness`): `nice_env` allows Host `test`, and
  `Page.use_app_tools()`.
- The file keeps 5 `harness-ok` lines, one of them new.

**Build mode:** in this session; 7 slices in 8 commits, plus 2 regression fixes and 1 test commit ·
main-session compactions: one, before slice 2.

**Bugs found while building (each with a regression test):**
- `load_server_settings` reused `service` as its port-loop variable, so three services allowed
  `moldina-runner` instead of their own Compose name. Found by the docker tier; fixed in `5c7666a`,
  covered by `test_config.py::test_server_settings_allow_the_named_services_compose_name_only`.
- The two regressions above (`ea50b85`).
- The box picker's Load had R5-5's gap too. It got the same refusal (`1764480`), with a unit test.

**Mutation testing:** `tools/mutate.sh --tag s16 common/config.py common/mcp_base.py common/mcp_bootstrap.py common/tool_errors.py ui/core/llm_settings.py ui/core/run_control.py installer/install.py`.
- First run: 1094/1551 killed (70.5%), 403 survived, 54 with no tests.
  - Most of the survivors in this stage's code came from checks that exist only in
    `tests/acceptance/16`, which mutmut leaves out: `load_allowed_hosts`, the log lines, the ref,
    `move_settings_file`, `key_from_environment`, forget, `run_control`'s refusals.
  - Unit tests now cover them (`7b0496b`).
- Re-run (without `tool_errors.py`, which has no mutants): 1176/1551 killed (75.8%), 321 survived.
  In the functions this stage changed or names, 16 survive:
  - 1 is killed by a test added after the re-run (`load_allowed_hosts` with no variable).
  - Equivalent (6): `host_allowed`'s `rpartition` for any realistic allowed set;
    `load_server_settings`' port-check default (the value is discarded); `key_from_environment`'s
    `None` default (×2, falsy like `""`); `run_docking`'s `missing_required` default (×2,
    `validate_workflow` always sets it).
  - Unreachable (3): `_handle_tool_call`'s "Invalid params" fallback (`validate_arguments` always
    gives a message).
  - Log text that predates the stage (5): the timeout log line in `_handle_tool_call`.
- Elsewhere (code this stage did not change), counts only:
  - `installer/install.py`: `install_docker` 96, `main` 93, `ensure_env_secret` 16,
    `is_docker_*` 24, `_download_and_verify` 11, `wait_for_health` 9, `_print_dry_run` 8,
    `write_launcher` 2.
  - `common/mcp_bootstrap.build_service_arg_parser` 16.
  - `common/mcp_base`: `_answer` 5, `__init__` 4, `run` 2, `register_tool` 1, `_run_timeout_hook`
    1.
  - `common/config`: `load_tool_service_settings` 5, `get_max_co_dock_ligands` 1.
  - `ui/core`: `run_control.save_session` 4, `plan_redock` 4, `process_docking_bridge` 1;
    `llm_settings.persist_settings` 3.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| Stage 13's timeout envelope check measured 5.6 s against its 4 s bound while a throwaway stack and a browser ran | `tests/characterization/13/test_13_envelope_unchanged.py` | the mutation runner's baseline run; it passed in the full suite and in the re-run on a quiet machine | leave unless it fails again on a quiet machine | `.scratch/stage16-findings/issues/01` |
| An existing install keeps its settings file in `cache/` until the installer runs (or a hand move); a recreated live stack opens with the `.env` defaults | owner's live stack | design of the mount change | owner: run `installer/install.py` once when rebuilding `latest` | `.scratch/stage16-findings/issues/02` |
| Stage 3's docker byte checks fail on any image built after Stage 3 (7 on `s16`) | `tests/acceptance/3/test_stage3_images.py` | the repo-wide `-m docker` run | as R1-35 says: amend when an all-folders docker run must be green | Future Work (R1-35) |
| An empty key field keeps the current key even when Apply changes the provider (the old pre-filled field did the same) | `ui/core/llm_settings.settings_from_form` | design reading | leave; the design says so; R6 may weigh sending a key only to the provider it was entered for | this report |
| The throwaway stack's `ui` takes `LLM_MODEL` and `LLM_ENDPOINT` from the owner's `.env` (the harness resets only the provider and key) | `docker/compose.harness.yml` | the real-data run's dialog showed the `.env` model | leave: neither is a secret, and the provider is `none` | this report |
| `download_structures` with `formats` as a list now answers the generic internal error instead of the `AttributeError` text | `services/rcsb_downloader` | the new error rule applies to the open defect | fix with that issue | `.scratch/stage16-planning/issues/02` (comment) |

**3. Docs updated:**
- `docs/security.md`: threat model, agent surfaces, credentials; SEC-01/03/07/09/10 Closed with
  their commits.
- `docs/contracts/mcp-envelope.md` 1.1.0 (Host rule row, Security, changelog) and `docs/API.md`
  (the Host rule, the error table).
- `docs/DOCKER_DEPLOYMENT.md` (the Host check, `ui_settings/`, the security model).
- `docs/GUI_GUIDE.md` (the key state, keep/replace/forget, the shared notice, the file location).
- `docs/LLM_ORCHESTRATION.md` and `README.md` (`LLM_API_KEY`, the flag deprecated).
- `.env.example` (`DOCKING_ALLOWED_HOSTS`), `docker-compose.yml` and
  `docker/compose.harness.yml` comments, `Dockerfile.ui`.
- `CLAUDE.md` and `.github/workflows/tests.yml` (the GUI-tier file list).
- GLOSSARY: **Allowed host**, **Tool refusal**.
- Plan: the R5-10 Future Work row removed (done); `.scratch/r5-findings/issues/01` (R5-5) marked
  fixed; the R0 security issue file commented.

**4. Acceptance run sheet:** every row of `acceptance.md` is executable except A22 (a reader's
judgement) and the browser part of the real-data run.

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A22 | it says what the Host rule, the key handling, the narrowed mounts, the deprecated flag and the generic errors now guarantee, and what is still open (SEC-02, SEC-04, SEC-05, SEC-06, SEC-08, SEC-11, SEC-12 as their stages stand; no multi-user authentication) | `docs/security.md` covers each: the Host rule in the threat model, the log and error rule in agent surfaces, the key, mounts and flag in credentials. The open table keeps SEC-02/04/05/06/08/11/12 with their stages, and the threat model still says there is no multi-user authentication (Future Work) |
| Real-data run, pytest part | the pytest run passes (11 checks) | 11 passed (`s16`) |
| Real-data run, curls | each `evil.test` curl prints `400` and each `localhost` curl `200` | stack `dockingtest-9c05d4d0` (four services and `ui`): all five ports `evil.test=400 localhost=200` |
| Real-data run, browser | after the reload the Settings dialog shows the key as "configured" with an empty field and no reveal toggle, a notice says the settings apply to every browser, and the search finds `sk-owner-check` in neither the DOM nor any WebSocket frame | headless Chromium (Playwright, sharing the `ui` container's network): set OpenAI, `gpt-4o-mini`, `sk-owner-check-0000000000000000`, Remember, Apply → "Settings applied."; after the reload: `API key: configured`, field empty, 0 reveal toggles, notice shown, key in the DOM: no, in any of the 11 WebSocket frames after the reload: no. The owner's own browser run is still theirs |

Executable acceptance tests: host tier in the full run above; GUI tier 31 passed; docker tier
`11 passed` · acceptance files unchanged since approval: yes.

**5. Real-data example:** the run sheet's real-data rows above, against throwaway stack
`dockingtest-9c05d4d0` on `s16` images; output as quoted there.

**6. Secrets scan:** `gitleaks detect --log-opts="stage-16-start..HEAD"` → 10 commits scanned, no
leaks found. The diff grep for `sk-`, `ghp_`, `glpat-`, `AKIA`, private keys and bearer values
matched nothing. The keys in the tests are fixed fakes (`sk-stage16-…`, `sk-owner-check-…`).
`.gitignore` covers `.env`, `.env.*`, `cache/` and now `ui_settings/`.

**7. Commits in this stage:**
```
7b0496b test(security): kill Stage 16's mutation survivors
5c7666a fix(config): each service allows its own Compose name
ea50b85 fix(startup): a bad setting is a ConfigError and a clean exit
50def91 docs(security): the Host rule, the settings folder and closed SEC rows
a479f9f feat(cli): --llm-api-key is deprecated in favour of LLM_API_KEY
5010e1f feat(deploy): the GUI mounts only its code and ui_settings/
1764480 feat(ui): the key stays on the server; GUI refuses a foreign Host
8ea06f4 feat(ui): settings keep, replace or forget the key without showing it
2a73330 feat(security): Tool failures reply with a ref, logs name arguments only
96461d7 feat(security): services refuse a foreign Host header
ab62273 docs(16): detailed design
```
plus this close commit.

Status: CLOSED (a stage of batch 15 16 17 → R6)

## Acceptance findings

## Delivered
Stage 16 did the following:
- Kept the LLM key on the server. The Settings dialog shows only whether one is configured, can
  replace or forget it, and says the settings are shared.
- Made the four services and the GUI refuse a foreign `Host` header, so DNS rebinding cannot
  reach them.
- Narrowed the GUI container to its code and a new `ui_settings/` folder, which the installer
  fills from the old location.
- Deprecated `--llm-api-key` in favour of `LLM_API_KEY`.
- Logged Tool arguments by name only, and answered unexpected failures with a ref.
- Folded in R5-5 (a missing secret is refused inline before a Job folder exists) and R5-10 (a
  startup config error is one line, no traceback).

Closed 2026-12-16 (batch 15 16 17; acceptance at review R6).
