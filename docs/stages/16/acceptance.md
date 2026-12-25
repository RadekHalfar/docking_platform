# Stage 16 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 16`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 16`).

Spec-test folders: `tests/characterization/16/` (47 checks, host tier; one is POSIX-only, and one
— the empty-request row of A23 — pins the shared empty-request rule and is red until the converter
follows it) and `tests/acceptance/16/` (205: 163 host tier, 31 GUI tier, 11 `docker`).
The spec gate skips both until `stage-16-start` exists; before that, `PLAYBOOK_RUN_ALL_SPECS=1`
runs them. On 2026-12-16, before the build, the host tier collected and failed for the stage's
reasons (missing `load_allowed_hosts`, `api_key_state`, `MCPToolError`, the `current` argument;
argument values in the log; exception text in replies; the old mounts; the installer; the CLI
message and README; the docs); 19 host checks pass today as guards (the key still reaches the
client, a `ValueError` keeps its message, the mistyped-PDB-id and all-ligands-failed messages
reach the caller, no tool service mounts a folder above `ui_settings/`, ...). The GUI tier: 24
fail for the stage's reasons, 7 pass (the allowed-Host guards). The `docker` tier: 7 fail, 4 pass
(the healthchecks and the compose-name Tool call).

Host tier (no socket, no Docker; about 15 s):

```
python3 -m pytest tests/characterization/16 tests/acceptance/16 -p no:cacheprovider
```

GUI tier, in the UI image (`test_stage16_gui.py` must be added to the CI `gui-tier` job's file
list and to CLAUDE.md's GUI-tier command; the stage adds it there):

```
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest -c ui_nice/pytest.ini tests/acceptance/16/test_stage16_gui.py -p no:cacheprovider --fail-on-skip
```

Docker tier (a throwaway stack of the four tool services; about a minute):

```
DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/16/test_stage16_docker.py -m docker -p no:cacheprovider
```

File names below are in `tests/acceptance/16/` unless they say otherwise; `C/` is
`tests/characterization/16/`. Counts in brackets are parametrised cases.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 — no stored key in the browser | `test_stage16_gui.py::test_a_remembered_key_never_reaches_the_browser`, `::test_without_a_key_the_state_reads_not_configured` | with a key remembered in the settings file: after opening Settings, `settings-api-key` is empty, `settings-api-key-state` reads `configured` (and not `not configured`); no element's props, text, value or content, no page HTML (`GET /`) and no Socket.IO message the server emits (at least one recorded) contains the key; the GUI's LLM client was still built with it. With no key: `not configured` |
| A2 | EC1 — the reveal toggle is gone | `test_stage16_gui.py::test_the_reveal_toggle_is_gone` | no `visibility` / `visibility_off` icon inside `settings-api-key` |
| A3 | EC2 — `api_key_state` | `test_stage16_settings.py::test_api_key_state_says_configured_or_not` (4), `::test_api_key_state_never_returns_the_key` | a key → `"configured"`; `""`, absent, `None` → `"not configured"` |
| A4 | EC2 — keep / replace / forget, logic and file | `test_stage16_settings.py::test_an_empty_key_field_keeps_the_current_key`, `::test_a_blank_key_field_keeps_the_current_key_too`, `::test_a_typed_key_replaces_the_current_key`, `::test_forget_drops_the_key_even_with_one_typed`, `::test_without_current_an_empty_field_means_no_key`, `::test_a_provider_without_a_key_field_keeps_no_key`, `::test_apply_with_an_empty_field_keeps_the_remembered_key_on_disk`, `::test_apply_with_a_value_replaces_the_remembered_key_on_disk`, `::test_forget_clears_the_key_from_the_file`, `::test_the_file_keeps_its_shape` | `settings_from_form(..., current=…)`: empty or blank field → `current`'s key; a typed key (stripped) replaces it; `forget_api_key=True` → no key, typed or not; no `current` → no key; `ollama` carries none forward. Through `save_settings`/`load_settings`: kept, replaced, and after Forget the file holds no key and both states read `not configured`; the file's keys are unchanged (`provider`, `model`, `endpoint`, `base_url`, `remember_api_key`, `api_key`) |
| A4a | EC2 — Forget clears only the remembered key | `test_stage16_settings.py::test_forget_clears_only_the_remembered_key`; GUI: `test_stage16_gui.py::test_forget_with_a_key_in_the_environment_says_where_the_key_comes_from` | with `LLM_API_KEY` set: after Forget the file holds neither key, the reloaded settings carry the environment's key and `api_key_state` reads `configured`; in the dialog, the state reads `configured`, a visible text in the dialog names the environment (or `LLM_API_KEY`), the rebuilt client gets the environment's key, and neither key is in any element or Socket.IO message |
| A5 | EC2 — set and forget in the dialog | `test_stage16_gui.py::test_apply_with_the_field_empty_keeps_the_stored_key`, `::test_apply_with_a_value_replaces_the_key`, `::test_forget_clears_the_key_from_memory_and_the_file` | Apply with the field empty: the rebuilt client gets the stored key, the file keeps it, the field stays empty, no message carries it. Apply with a value: the client gets the new key, the file holds it and not the old one; reopened, the field is empty, `configured`, no message carries either key. `settings-api-key-forget` then Apply: the file holds no key, `state.settings` has none, the state reads `not configured`, the client is rebuilt without one |
| A6 | EC3 — shared settings say so | `test_stage16_gui.py::test_the_dialog_says_the_settings_apply_to_every_browser` (2) | `settings-shared-notice` visible, with a stored key and with the default provider; its text names the browser, the provider, the model and the key |
| A7 | EC4 — the allowed set | `test_stage16_host_check.py::test_the_default_allowed_hosts_are_the_three_loopback_names`, `::test_each_service_has_its_compose_name`, `::test_a_services_allowed_set_is_loopback_plus_its_compose_name` (4), `::test_docking_allowed_hosts_adds_comma_separated_names` (4), `::test_the_guis_allowed_set_has_no_service_name`, `::test_an_empty_item_never_allows_an_empty_host` (4), `::test_the_allowed_set_defaults_to_the_process_environment`, `::test_server_settings_carry_the_allowed_hosts` | `DEFAULT_ALLOWED_HOSTS == ("localhost", "127.0.0.1", "::1")`; `SERVICE_HOST_NAMES` maps the four services to `rcsb-downloader`, `ligand-preparer`, `protein-preparer`, `moldina-runner`; `load_allowed_hosts(service, {})` is a frozenset of the three plus its compose name; `DOCKING_ALLOWED_HOSTS="a.example,b.example"` adds both; `None` (the GUI) has no service name; an empty item never adds `""`; the default environ is `os.environ`; `ServerSettings(allowed_hosts=…)` keeps it |
| A8 | EC4 — a foreign or missing Host refused by each service | `test_stage16_host_check.py::test_a_foreign_or_missing_host_is_400_and_32600_on_mcp` (24), `::test_a_foreign_or_missing_host_is_400_and_32600_on_health` (24), `::test_another_services_compose_name_is_foreign` (4), `::test_the_host_check_comes_before_the_secret_check` (4), `::test_a_refused_request_runs_nothing`, `::test_a_server_built_with_default_settings_still_refuses_a_foreign_host` | per service, on `/mcp` (with the secret) and `/health`: `evil.test`, `evil.test:8001`, `localhost.evil.test`, `127.0.0.1.nip.io`, an empty and a missing `Host` → HTTP 400, JSON-RPC -32600, message containing `Host not allowed`, no traceback; a neighbour's compose name likewise; a foreign Host without the secret is 400, not 401 (and `localhost` without it is 401); a Tool call from a foreign Host does not run the handler; a server built with default settings refuses `evil.test` and answers `localhost:8001` |
| A9 | EC4 — allowed Hosts answered (port and case ignored) | `test_stage16_host_check.py::test_every_allowed_form_of_host_is_answered` (4) | per service: `localhost`, `localhost:<port>`, `LOCALHOST:<port>`, `127.0.0.1[:<port>]`, `[::1][:<port>]`, its compose name (with port, upper case) and a `DOCKING_ALLOWED_HOSTS` name → `/health` 200 with `{"status": "ok", "service": …}` and `tools/list` 200 |
| A10 | EC4 — the GUI | `test_stage16_gui.py::test_a_foreign_host_is_refused_with_400` (12), `::test_an_allowed_host_is_served` (7) | `evil.test`, `evil.test:3000`, `localhost.evil.test`, `127.0.0.1.nip.io` → 400 on `/`, `/health` and `/files/<job>/<file>`; `localhost`, `localhost:3000`, `LOCALHOST:3000`, `127.0.0.1:3000`, `[::1]:3000`, `gui.example[:3000]` (from `DOCKING_ALLOWED_HOSTS`) → `/health` 200 `{"status": "healthy"}`, `/files/…` of a missing Job 404 |
| A11 | EC4 — over the wire; healthchecks and callers keep working | docker: `test_stage16_docker.py::test_every_service_refuses_a_foreign_host_and_answers_localhost` (4), `::test_the_compose_healthchecks_still_pass` (4), `::test_the_services_answer_their_compose_names_inside_the_stack`, `::test_a_full_tool_call_still_crosses_the_stack_by_compose_name` | from the host, `Host: evil.test` on `/health` and `/mcp` → 400, -32600, `Host not allowed`; `Host: localhost` → 200; each service's in-container healthcheck passes; from `script-runner`, each service's `/health` by its compose name → 200, by a neighbour's name → 400; `HttpToolServices` at the compose URLs finds all four healthy, and a refused `run_docking` arrives as -32000 `Tool execution failed: center: expected 3 numbers, got 2` |
| A12 | EC5 — narrow mounts | `test_stage16_compose_and_installer.py::test_ui_does_not_mount_the_repo_root`, `::test_ui_does_not_mount_the_cache_folder`, `::test_ui_mounts_no_path_holding_env`, `::test_ui_mounts_ui_settings_read_write`, `::test_the_settings_file_variable_points_inside_the_ui_settings_mount`, `::test_no_other_service_mounts_ui_settings`, `::test_no_tool_service_can_read_the_settings_folder` (4), `::test_ui_settings_is_git_ignored`; docker: `test_stage16_docker.py::test_compose_starts_the_ui_with_the_narrowed_mounts` | in `docker-compose.yml` (yaml, merge keys resolved; short and long volume syntax): `ui` has no bind of the repo root, of `cache/` or inside it, of `.env`, of a folder above `.env` or of a folder holding one; one read-write bind of `./ui_settings`; `DOCKING_PLATFORM_SETTINGS_FILE` lies inside its target; no other service binds `./ui_settings` (or inside it), and none of the four tool services binds a folder above it; `git check-ignore --no-index` ignores files in `ui_settings/`; `docker compose config` resolves the same |
| A13 | EC5 — the installer moves the settings file | `test_stage16_compose_and_installer.py::test_the_installer_moves_a_settings_file_left_in_cache`, `::test_the_installer_never_overwrites_an_existing_settings_file`, `::test_the_settings_step_is_idempotent`, `::test_the_settings_step_needs_no_cache_folder`, `::test_a_moved_settings_file_stays_readable_only_by_its_owner` (POSIX) | `harness.prepare_install_env(dir)` with `cache/.docking_platform_settings.json`: it is now `ui_settings/<basename of compose's DOCKING_PLATFORM_SETTINGS_FILE>`, byte for byte, no `cache/.docking_platform_settings.json` is left, no file under `cache/` holds the key, and the output (stdout or stderr) says it was moved (names the file and `ui_settings`, contains "moved", not the key); with a file already in `ui_settings/`, both are left byte for byte and the output names the old file under `cache` and says to delete it (not the key); a second run changes nothing; no `cache/` → `.env` written, no settings file invented; the moved file keeps mode 0600 (no group/other bits) |
| A14 | EC6 — deprecated flag | `test_stage16_entry_points.py::test_the_flag_still_reaches_the_llm_client`, `::test_llm_api_key_reaches_the_llm_client_without_the_flag`, `::test_the_flag_prints_one_warning_to_stderr_naming_llm_api_key`, `::test_without_the_flag_there_is_no_warning`, `::test_the_help_says_the_flag_is_deprecated`, `::test_the_help_epilog_names_llm_api_key`, `::test_the_no_llm_message_names_llm_api_key_not_the_flag`, `::test_the_docs_name_llm_api_key_and_never_teach_the_flag_as_the_way` | `--llm-api-key X` (in process, a recording registry entry) builds the client with `X`, as `LLM_API_KEY=X` does; a fresh `python -B nlp_orchestrator.py --llm-provider none --llm-api-key X --list-models` prints exactly one stderr line naming `LLM_API_KEY`, never `X`, no traceback; without the flag, no such line; `--help`: the flag's help contains "deprecated", the epilog (after the options) names `LLM_API_KEY` and not the flag; `NO_LLM_MESSAGE` names `LLM_API_KEY` and not the flag; `README.md` names `LLM_API_KEY`, as does some page under `docs/` (history and plan pages excluded), and every line of either that shows `--llm-api-key` says it is deprecated |
| A15 | EC7 — the log line | `test_stage16_errors_and_logs.py::test_a_tool_calls_log_line_names_the_tool_and_its_argument_names_only`, `::test_argument_values_stay_out_of_the_log_when_the_tool_fails` | one log record names the Tool and both argument names; no record (nor `caplog.text`) holds either value, for a passing and a failing Tool |
| A16 | EC7 — an unexpected exception | `test_stage16_errors_and_logs.py::test_an_unexpected_exception_is_answered_with_a_generic_message_and_a_ref` (5), `::test_two_failures_get_their_own_refs` | `RuntimeError`, `KeyError`, `OSError`, `AttributeError`, `Exception` → HTTP 200, -32000, message exactly `Tool execution failed: internal error (ref <8 hex>)`; the exception text in neither the message nor the HTTP body; a log record carries the same ref; the log holds the traceback and the text; three failures → three refs |
| A17 | EC7 — a deliberate refusal keeps its message | `test_stage16_errors_and_logs.py::test_mcp_tool_error_is_a_runtime_error`, `::test_an_mcp_tool_error_keeps_its_message`, `::test_a_subclass_of_mcp_tool_error_keeps_its_message`, `::test_a_value_error_keeps_its_message`, `::test_the_real_moldina_runner_refusal_keeps_its_message`; A11's Tool call; `C/test_16_requests_unchanged.py::test_a_deliberate_refusal_reaches_the_caller_with_its_message` (4) | `MCPToolError` subclasses `RuntimeError`; `MCPToolError`, a subclass of it, a `ValueError` subclass and the real Docking-box refusal → `{"code": -32000, "message": "Tool execution failed: <message>"}` |
| A17a | EC7 — the named service refusals | `test_stage16_errors_and_logs.py::test_the_named_service_refusals_are_mcp_tool_errors` (4), `::test_the_value_error_refusals_stay_value_errors` (4), `::test_a_mistyped_pdb_id_still_names_itself`, `::test_moldina_failing_for_every_ligand_keeps_its_message` | `DockingRunInProgressError`, `ReceptorPreparationError`, `InvalidStructureBody`, `LigandNotFound` subclass `MCPToolError`; `LigandPreparationError`, `DuplicateLigandStemError`, `CoDockLimitError`, `CoDockBudgetError` subclass `ValueError`; through the stubbed real servers, `download_structures` for `9ZZZ` (stand-in 404) → -32000 `Tool execution failed: Failed to download 9ZZZ…`, and `run_docking` whose only ligand file is missing → -32000 `Tool execution failed: Moldina execution failed for all ligands: L:…`. A plain `RuntimeError` is generic: A16 |
| A18 | EC7 — the envelope's -32603 | `test_stage16_errors_and_logs.py::test_the_envelopes_internal_error_carries_no_exception_text` | a `tools/list` that fails inside the envelope → HTTP 500, -32603, the exception text not in the body; the log holds it |
| A19 | EC8 — the GUI without the secret (R5-5) | `test_stage16_gui.py::test_run_without_the_secret_makes_no_job_and_names_the_variable`, `::test_redock_without_the_secret_names_the_variable`, `::test_run_with_the_secret_still_starts` | `MCP_SHARED_SECRET` unset, the page on the GUI's own tool-services factory (`page.use_app_tools()`): Run with a valid form → `action-error` visible naming `MCP_SHARED_SECRET`, no Job folder, no bridge, no ERROR log (an escaped handler exception is logged at ERROR by NiceGUI, and the `user` fixture fails on it too); a confirmed Redock → the same error, no new Job folder; with the secret set, the same Run creates one Job folder |
| A20 | EC9 — a service without its config (R5-10) | `test_stage16_entry_points.py::test_a_service_without_the_secret_exits_with_one_line_and_no_traceback` (4) | each service's `main()` in a fresh `python -B`, `MCP_SHARED_SECRET` unset → non-zero exit, exactly one non-empty stderr line, naming the variable, no `Traceback` |
| A21 | EC10 — docs | `test_stage16_docs.py::test_the_finding_left_the_open_table` (5), `::test_the_finding_is_listed_as_closed` (5), `::test_security_describes_the_host_rule_and_the_settings_folder`, `::test_the_envelope_pages_describe_the_host_rule` (2), `::test_the_envelope_pages_describe_the_internal_error_message` (2), `::test_the_envelope_changelog_records_the_change_and_stays_v1` | `docs/security.md`: no `SEC-01/03/07/09/10` row under "Open findings", each named under "Closed"; "no Host check exists" gone; names `DOCKING_ALLOWED_HOSTS`, `ui_settings` and the `internal error (ref` message. `docs/contracts/mcp-envelope.md` and `docs/API.md`: `Host not allowed`, `DOCKING_ALLOWED_HOSTS`, `internal error (ref`, and `MCPToolError` or `ValueError`; the envelope's Changelog names the Host rule and the page names no `v2` |
| A22 | EC10 — the posture is described well | Reviewer-checked at close: read `docs/security.md` | it says what the Host rule, the key handling, the narrowed mounts, the deprecated flag and the generic errors now guarantee, and what is still open (SEC-02, SEC-04, SEC-05, SEC-06, SEC-08, SEC-11, SEC-12 as their stages stand; no multi-user authentication) |
| A23 | EC11 — characterisation | `C/test_16_settings_unchanged.py` (19), `C/test_16_requests_unchanged.py` (28) | green before and after the stage: `save_settings`' file (fields, the key only when remembered, unticking removes it, only given keys, 0600 on POSIX), the round trip and the environment fallback, `settings_from_form` per provider (called without the new arguments), `API_KEY_PROVIDERS`, `persist_settings` (model required, none provider, client built before the save); per service `/health`, the `tools/list` names, 401/-32004, -32601/-32602, 405/404, a search result, four `ValueError` refusals with their messages, per-item failures as `failed` results. One row pins a promise instead: `::test_a_conversion_of_no_poses_is_a_failed_result_naming_the_missing_input` — `convert_docked_poses` with `pose_results: []` → HTTP 200, no JSON-RPC error, `converted == []`, `status: "failed"` and exactly one `errors` entry with `tool: "request"` whose `error` names the missing poses (the empty-request rule the four services share; red until the converter follows it) |
| A24 | Q5 — no stored credential reaches a browser client; no unauthenticated caller writes | A1, A2, A5, A10 (the browser); A8, A11 (DNS rebinding to the services and the GUI) | as those rows |
| A25 | Q6 — the host tier opens no socket and writes no repo state | every host-tier check (Flask's WSGI app and test client; subprocesses exit before serving; temp folders) | the suite plugin's guards stay quiet |

## Real-data run (performed by the owner)

```
DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/16/test_stage16_docker.py -m docker -p no:cacheprovider
python3 tools/stack_harness.py up --tag <tag> --service rcsb-downloader --service ligand-preparer --service protein-preparer --service moldina-runner --service ui
docker ps --filter "label=com.docker.compose.project=<project>" --format "{{.Names}} {{.Ports}}"
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: evil.test" http://127.0.0.1:<port>/health      # each of the five ports
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: localhost" http://127.0.0.1:<port>/health      # each of the five ports
```

Then open `http://127.0.0.1:<ui port>/` in a browser: Settings → OpenAI, model `gpt-4o-mini`,
API key `sk-owner-check-0000000000000000`, tick "Remember", Apply; reload the page and open
Settings again; in the browser's developer tools search the Elements panel and the WebSocket
frames (Network → WS → Messages) for `sk-owner-check`. Finally
`python3 tools/stack_harness.py down --project <project>`.

Expected: the pytest run passes (11 checks); each `evil.test` curl prints `400` and each
`localhost` curl `200`; after the reload the Settings dialog shows the key as "configured" with
an empty field and no reveal toggle, a notice says the settings apply to every browser, and the
search finds `sk-owner-check` in neither the DOM nor any WebSocket frame.

## Negative and edge cases
- A missing `Host` header, and an empty one → 400 (A8); Werkzeug falls back to `SERVER_NAME`
  (`localhost`) when the header is missing, so a check reading `request.host` would pass it.
- `localhost.evil.test`, `127.0.0.1.nip.io` (rebinding names that contain an allowed one) → 400 (A8, A10).
- A neighbour service's compose name → 400 (A8, A11).
- An empty item in `DOCKING_ALLOWED_HOSTS` (`""`, `","`, `"a.example,"`) never admits an empty Host (A7).
- IPv6 loopback with brackets and a port (`[::1]:8001`, `[::1]:3000`) is answered (A9, A10).
  Starlette's `TrustedHostMiddleware` compares the bracketed form `[::1]`, so passing
  `load_allowed_hosts(None)` to it unchanged refuses it; the builder must cover both.
- A foreign Host without the secret → 400, not 401 (A8).
- A blank key field (spaces) keeps the stored key (A4); Forget wins over a typed key (A4).
- `--llm-api-key` with a value is never echoed in the warning (A14).
- An unexpected exception's text, and a path in it, stay out of the reply (A16, A18); each failure gets its own ref (A16).
- A settings file already in `ui_settings/` is never overwritten, both are left and the output
  says to delete the old one; no `cache/` folder at all (A13).
- Forget with `LLM_API_KEY` in the environment: `configured`, from the environment (A4a).
- A plain `RuntimeError` is generic, while the named service refusals keep their message (A16, A17a).

## Harness needed
The stage's public interface now names these harness changes; the builder adds them, and the
checks fail on them until then.
- `tests/nicegui_harness.py` — `Page.use_app_tools() -> None`: pages built after the call get the
  tool-services factory the GUI's composition root passes to `build_page` (`ui_nice.app`'s
  `tool_services`, which reads `MCP_SHARED_SECRET` on the first Run) instead of
  `FakeToolServices`. (A19)
- `tests/nicegui_harness.py` — `nice_env` sets `DOCKING_ALLOWED_HOSTS=test`: NiceGUI's simulated
  user reaches the app as `http://test`, so without it every GUI-tier test's `user.open("/")` is
  refused once the middleware lands (this file sets the variable itself, with `gui.example` added).
- `tests/harness.prepare_install_env(install_dir)` — runs the installer's settings step as well
  as the `.env` step. (A13)
- `tests/harness.tool_server(service, root, allowed_hosts=…)` and `probe_server(...,
  allowed_hosts=…)` already pass the keyword to `ServerSettings`; no change beyond the field. (A7–A9)
- `tests/acceptance/16/test_stage16_gui.py` joins the CI `gui-tier` job's file list and
  CLAUDE.md's GUI-tier command.

Design constraints the frozen checks of earlier stages put on the build (not conflicts):
- `ServerSettings()`'s default `allowed_hosts` must admit `localhost`: every earlier spec test
  that builds a server through `harness.tool_server` / `probe_server` uses Flask's test client,
  whose `Host` is `localhost` (confirmed 2026-12-16, Flask 3.1.2 / Werkzeug 3.1.3), and the
  scripted wire of `tests/contract/13/tool_wire.py` drops the URL's host the same way.
- `docker/compose.harness.yml`'s `ui` override must not bind the repository's `./ui_settings`
  (it would hand the owner's remembered key to a throwaway stack); a project volume suits.
- `ui/worker_cap.py` reads `docker-compose.yml` from the repo root inside the `ui` container;
  narrowing the mounts must keep that file (read-only) or the GUI falls back to `os.cpu_count()`.

## Conflicts with frozen checks
- **Resolved by amendment 2026-12-16** (the owner's `/amend-acceptance 1 6 6b 12b 13`): the
  `http-wire` probe now raises `ValueError` (not `MCPToolError`), so the check holds before and
  after Stage 16. The conflict as first recorded:
  13 (port contract suite): `tests/contract/13/test_13_tool_port_contract.py::test_a_failing_tool_reaches_the_caller_with_32000_and_its_reason[http-wire]`:
  the `http-wire` implementation turns the scripted `Failure` into a plain
  `RuntimeError(str(exc))` inside a real `MCPServer` (`_HttpOverWire.build`, `handler`), and
  the test asserts `"the PDB ID 9ZZZ does not exist"` reaches the caller. Under EC7 a plain
  `RuntimeError` is an unexpected exception, answered `Tool execution failed: internal error
  (ref …)`, so the check cannot pass. Options: amend contract 13 to raise `MCPToolError` there
  (`/amend-acceptance 13`; the suite's meaning — "a failing Tool reaches the caller with -32000
  and its reason" — is a deliberate refusal), or widen EC7's kept-message set to every
  `RuntimeError`, which would keep SEC-10 open. Recommended: `/amend-acceptance 13`, the probe
  raising `MCPToolError`.
- **The shared empty-request rule** (`/amend-acceptance 16`, 2026-12-24): the characterisation of
  an empty `convert_docked_poses` call pinned a `failed` reply with no reason
  (`{"converted": [], "errors": [], "status": "failed"}`). One rule now covers an empty request in
  all four services: `failed` with one entry naming the missing input (`tool: "request"`). A23's
  row is retargeted to that rule and stays red until the converter follows it. Unchanged by the
  rule, and deliberately so:
  - A17a's `::test_moldina_failing_for_every_ligand_keeps_its_message` — a **non-empty** dock whose
    every ligand fails keeps `Moldina execution failed for all ligands: <id>: …` byte for byte.
  - A17a's and A17's stand-in receptors (`X\n`, a path with no file behind it) — the box-against-
    receptor refusal does not refuse a receptor whose ATOM coordinates cannot be read.
- **The envelope's declared-type check** (`/amend-acceptance 16`, 2026-12-25): A17's and A23's
  `::test_a_deliberate_refusal_reaches_the_caller_with_its_message[max-results]` sent
  `max_results: "lots"`, a string where `number` is declared. Stage 24's EC1 checks every argument
  against its declared type before the handler runs, so that input is now `-32602`
  (`Invalid params: max_results must be a number, not a string`) and never reaches
  `search_ligands`. The row's promise is unchanged — a handler's deliberate `ValueError` reaches
  the caller as `-32000` with its message — and its input is now a number the handler's own guard
  refuses: `max_results: inf` → `Tool execution failed: max_results must be a number, got inf`.
  (`_coerce_max_results` clamps every finite number into 1..50, a negative, a zero and an
  oversized one included, so a non-finite number is the only value of the declared type it
  refuses; verified against `services/rcsb_downloader/__init__.py` on 2026-12-25.) The row's other
  three cases (`invalid-pdb-id`, `docking-box`, `duplicate-stem`) and its assertion are unchanged.
- none other found. Checked: `tests/acceptance/{1,2,3,4,5,6,6b,7,8,10,11,12,12b,13,14}`,
  `tests/characterization/{6b,11,13}`, `tests/contract/{11,13,14}` for the settings file and its
  path, `api_key`, compose parsing of `ui` and the runners (Stage 5 pins `chem-runner`'s `./`
  mount, which EC5 leaves alone), the -32000 / -32603 message text (Stage 13's characterisation
  raises a `ValueError`, kept; Stage 4's `BOOM` is a direct call, not through the envelope;
  Stage 14's probe checks codes only), the "Executing tool" log line (pinned nowhere),
  `mcp_bootstrap` (Stage 13's startup refusal asks less than EC9), `--llm-api-key` (Stage 11
  checks the key is never printed, which A14 keeps), and `Host` (no earlier check sends one
  other than `localhost`).

## Not covered
- A real browser's DOM and WebSocket frames: the GUI tier checks NiceGUI's simulated user (the
  page HTML and every Socket.IO message the server emits); the owner's browser check above
  covers the real ones.
- The GUI's Host check in a running stack: the `throwaway_stack` fixture starts the four tool
  services only, so the GUI's half of the real-data `curl`s is the owner's (steps above).
- EC7's named refusals not reachable on the host: rcsb-downloader's "Failed to search ligands"
  (the stand-in RCSB never fails a search) and ligand-preparer's two OpenBabel conversion
  failures (raised inline, no class to check, and Open Babel is not on the host); nor the plain
  `RuntimeError`s the EC names as generic (missing RDKit or WSL, "Failed to save <path>"). The
  rule itself is checked on the probe server (A16, A17); the reviewer reads those raise sites.
- The `dev`-profile runners (`script-runner`, `chem-runner`) mount the repository, so they can
  read `ui_settings/` and `.env`; EC5 is about the `ui` service and the tool services.
- How well `docs/security.md` describes the posture (A22 is the reviewer's).

## Noticed
Found while writing these checks and left unfixed (for the issue tracker):
- `tests/service_stubs.py`: `StubMoldinaRunner` has no `_settings` attribute, so `run_docking`
  with `co_dock=True` through `harness.stubbed_tool_server` raises `AttributeError`.
- rcsb-downloader's `download_structures` with `formats` given as a list raises `'list' object
  has no attribute 'get'`, answered -32000; the parameter's type is not checked.
- The local `mcp-*:latest` images predate Stage 12b (`run_docking` rejects `co_dock`), so
  earlier `docker`-tier checks that send `co_dock` fail on `latest`; this stage's docker checks
  use the Docking-box refusal instead.
