# Stage 11 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 11`.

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
