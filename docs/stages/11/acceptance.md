# Stage 11 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 11`.

Amended 2026-12-14 (`/amend-acceptance 11`, owner): construction moves into `tests/harness/` so
the checks survive Stage 13 with only the harness changed (see "Harness needed"). Every in-process
run of the CLI's `main()` (`stage11_support.run_cli`) builds its orchestrator on a Tool fake through
`harness.cli_tools`: Stage 9's `session_driver.FakeTools` for EC5's finished Workflow, otherwise
`harness.fake_tools()`; the EC5 check no longer replaces the orchestrator's tool-call method. The
CLI run as a program (A8) gets `harness.service_env()` in its environment. The characterisation of
the Tool services' health check builds the orchestrator with `harness.orchestrator` over
`harness.http_tools` at `harness.service_urls()`, instead of reading the orchestrator's service
map. No check's meaning, ID or expected value changed.

Amended 2026-12-24 (`/amend-acceptance 11`, owner): Stage 23's EC5 (R9-14) keeps a `center` or
`box_size` of an LLM reply only when the user's text holds each of its numbers, sign included, in
every reader, the initial workflow parse included; otherwise that box is dropped and the front end
asks for it again. `PARSED`, the reply four checks script, carries the box of `PARAMETERS`
(`center` [1, 2, 3], `box_size` [20, 20, 20]) while `REQUEST` names no number, so after Stage 23
those checks would be answered with a box question instead of reaching what they check. The
fixture gains that box: `stage11_support.BOXED_REQUEST` is `REQUEST` with "at center 1, 2, 3 and a
box of 20, 20, 20" typed in it, and the four checks whose reply is `PARSED` send it (A8's session row,
A8's clarification row, A11's CLI and GUI rows). `REQUEST` itself is unchanged, and the checks whose
LLM fails before any reply keep using it. No check's meaning, ID or expected value changed, and no
check of the box rule is added here — Stage 23 owns it (`tests/acceptance/23/test_stage23_parameters.py`).
`test_the_default_temperature_is_0_1` (characterisation) and A11's `temperature == 0.1` hold while
the config value Stage 23 introduces is 0.1, so neither changed.

Spec-test folders: `tests/acceptance/11/`, `tests/contract/11/` (the port contract suite) and
`tests/characterization/11/` (102 checks, all passing on today's code). Host tier, about 15 seconds:

```
python3 -m pytest tests/acceptance/11 tests/contract/11 tests/characterization/11 -p no:cacheprovider
```

The HTTP side is scripted in `tests/contract/11/llm_wire.py`. A provider beyond the five is added to
the suite in `tests/contract/implementations.py` (not frozen), without an amendment.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 Contract suite, offline | `tests/contract/11/test_11_llm_client_contract.py`, `test_11_model_server_contract.py` | Both fakes, all five adapters and the Ollama model server pass; a provider in `LLM_PROVIDERS` that is not under contract fails the suite |
| A2 | EC1 Contract suite, live (Q7) | `python3 -m pytest tests/contract/11 -m integration -p no:cacheprovider` (with `LLM_PROVIDER` unset) | Passes through `ollama` and `openai_compatible` on the local Ollama. Exactly two skips: the refused model for `ollama` (it would pull), the model listing for `openai_compatible` |
| A3 | EC1 "The close report names each provider not exercised live" (Q7) | Manual at close: read the close report | It names `openai`, `anthropic` and `metacentrum`, unless the owner asked for one |
| A4 | EC2 Typed errors: each row of the table | A1's `test_generate_raises_the_error_tables_type`; `tests/acceptance/11/test_stage11_errors.py`, "the types" | Every row raises exactly its type, for every adapter |
| A5 | EC2 Messages; the Ollama pull and its retry | `test_stage11_errors.py`, "the messages", "Ollama's pull" | The stated prefixes and ` — <provider's message>`; each pull failure and each failure of the retry is typed; one pull at most |
| A6 | EC2 The API key | `test_stage11_errors.py`, "the API key" | In no error's text, no chained error's, and no log line of `generate`, `check_health` or `list_models` at DEBUG; also when the provider quotes it or the key cannot be sent |
| A7 | EC3 Fallbacks: the functions | `tests/acceptance/11/test_stage11_fallbacks.py`, "the two parsers", "five callers" | Each row of the fallback table for each error type; any other exception surfaces |
| A8 | EC3 Fallbacks: the CLI | same file, "the CLI" | One `❌ Failed to process workflow: …` line, exit 1, a Session goes on; no traceback at any verbosity, checked on the CLI run as a program |
| A9 | EC3 Fallbacks: the GUI chat | same file, "the GUI's chat" | The reply; one warning without a traceback for an `LLMError`, with one for anything else |
| A10 | EC4 Follow-up question | same file, "EC4" | The deterministic question on every `LLMError` and on blank or non-string values |
| A11 | EC5 Swappable (Q4) | `tests/acceptance/11/test_stage11_swap_and_source.py`, "EC5" | One registry entry runs a Workflow to `completed` through `main()` and parses in the GUI's chat; the GUI's choices follow the registry |
| A12 | Public interface: the fakes | same file, "The fakes"; A1 | As described |
| A13 | EC6 Ollama | `test_stage11_errors.py`, "EC6" | Both `generate` requests use the timeout; no `//` in any URL |
| A14 | EC7 No `requests` in application code | `test_stage11_swap_and_source.py`, "EC7, EC8" | As the criterion says |
| A15 | EC8 Ratchet (Q6) | same; at close `grep -c -- "->" .importlinter`, not counting comments | No exception but the three; three at close |
| A16 | EC9 at close; behaviour unchanged | Manual: `lint-imports` in its container; `git ls-files docs/adr/0002-llm-port.md`; `python3 -m pytest tests/characterization -p no:cacheprovider` | Passes; the file is listed; green |

## Harness needed

Added by `/amend-acceptance 11` (2026-12-14). The checks use the functions of
`docs/stages/13/stage.md` ("Harness functions" and "Harness for the migration") as written, and
import nothing Stage 13 adds or removes (no `call_mcp_tool`, no `orchestrator.services`, no
`call_tool`, no port class, fake, adapter or port error). Used, and the behaviour the checks rely on:

- `harness.cli_tools(monkeypatch, tools: ToolServices) -> None`, called by
  `stage11_support.run_cli` before every in-process `nlp_orchestrator.main()` (A8, A11 and every
  other check that runs `main()`). The checks rely on: the orchestrator `main()` builds sends every
  Tool call of a run to `tools.call(service, tool, arguments, timeout=...)` and takes the returned
  dict as the Tool's result, unchanged (A11: the Workflow ends `completed` with the five Steps, and
  `run_docking` is among `FakeTools.calls`); with it in place, `main()` needs no
  `MCP_SHARED_SECRET` and opens no socket; `main()` still builds its LLM client through
  `LLM_PROVIDERS` as the test patched it, and the LLM's failures reach the CLI's handling unchanged.
- `harness.fake_tools(handlers=None, *, healthy=True)`, with no handlers: the Tool fake for the
  `main()` runs that never reach a Tool (the LLM fails, or the Workflow is declined). Relied on only
  to have the port's shape; were a Tool called, it raises, as the real services were never meant to
  be reached here.
- `harness.service_env() -> dict[str, str]`: added to the environment of the CLI run as a program
  (`test_stage11_fallbacks.py::test_the_terminal_shows_no_traceback`, A8), which a `monkeypatch`
  in the test process cannot reach. Relied on to hold what the CLI's `main()` needs to build its
  real Tool services adapter (`MCP_SHARED_SECRET`); the run fails at the LLM before any Tool call,
  so the adapter opens no socket. The design names this function for a service's `main()`; this
  check also relies on it being enough for the CLI's `main()` (both read the same
  `MCP_SHARED_SECRET`).
- `harness.service_urls() -> dict[str, str]`: the default service URLs, keyed by the four service
  names in `harness.SERVICE_NAMES` order.
- `harness.http_tools(urls: Mapping[str, str] | None = None)`, called with `service_urls()`, and
  `harness.orchestrator(root, tools)`: the characterisation `test_the_tool_services_health_check`.
  It relies on: `orchestrator.check_services_health()` returns one entry per service name, `True`
  only for an HTTP 200 to the health check; that health check is one `GET <url>/health` per
  service with `timeout=5`, sent through `requests` (so `llm_wire.Wire`, which replaces
  `requests.adapters.HTTPAdapter.send`, sees it), in the order of `service_urls()`, with a
  connection error or a read timeout counted as unhealthy and not retried past `send`. Before
  Stage 13 that is today's `service_is_healthy` per URL; after it, the adapter's `healthy()` must
  keep the same requests (the design states `healthy()` only as `dict[str, bool]`, so the timeout
  of 5 and the order are this pin's, not the design's).

Not used: `harness.bridge` (no check builds an `OrchestratorBridge`; the GUI checks stop at
`ui/core.chat`). No function the design lacks.

`session_driver.FakeTools` (Stage 9) is used through its port shape (`call`, `healthy`); its old
`__call__` is no longer needed by Stage 11.

## Real-data run (performed by the owner)
With `gemma3:4b` in the local Ollama, in Git Bash at the repository root. `<name>` is the
`dockingtest-…` project that `up` prints; both `-f` files are needed, so that nothing touches the
running stack.
```
python3 tools/stack_harness.py up --tag <tag>
export DOCKING_IMAGE_TAG=<tag>
cli="docker compose -p <name> -f docker-compose.yml -f docker/compose.harness.yml run --rm --no-deps script-runner python nlp_orchestrator.py --llm-provider ollama --llm-model gemma3:4b"
$cli --llm-endpoint http://host.docker.internal:11434 "Download protein 6lu7"
$cli --llm-endpoint http://127.0.0.1:9 "Download protein 6lu7"; echo "exit code $?"
python3 tools/stack_harness.py down --project <name>
```
Expected:
1. The request is parsed and its summary shown; answer `n`, and it says `Workflow cancelled.`
2. One line beginning `❌ Failed to process workflow: Failed to generate response:`, exit code 1, no traceback.

## Negative and edge cases
- A reply that is padded, or is `0` → returned exactly as sent.
- An Anthropic `content` that is `null` or `[]` → `LLMEmptyResponseError`.
- `"error": null` beside a reply → a reply, not an error.
- A reply field holding `false`, `0` or `[]` → `LLMResponseError`, not an empty reply.
- HTTP 404 from an Ollama that has the model → `LLMRequestError`, nothing pulled.
- 404 again after the pull → `LLMRequestError`, pulled once.
- The connection drops during a pull → `LLMTransportError`.
- A key with a line break or a character HTTP headers cannot carry → `LLMRequestError`, the key not shown.
- A malformed endpoint (`localhost`, `http://`, `http://[::1`) → `LLMRequestError`; health `False`, listing `[]`.
- Text without JSON → still "No JSON found in LLM response".
- A `RuntimeError` that is no `LLMError` → surfaces; the chat logs its traceback.

## Not covered
- Real OpenAI, Anthropic and MetaCentrum replies: their bodies here are written from the stage's reply fields.
- urllib3's own retries (`tests/test_http_retry.py`) and redirects, which the error table does not mention.
- The API key in log lines of other modules, or in those of a model download (which is sent no key).
- The NiceGUI chat drawer itself (the GUI tier); these checks stop at `ui/core`.
- The content of an LLM's reply (Stage 12).
- Whether a reply's box numbers are held by the request text (Stage 23 EC5): these checks only send
  a request that holds them, so the port's checks stay about the port.
