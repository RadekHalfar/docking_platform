# Stage 11 — C1: LLM port

Status: AWAITING APPROVAL

Kind: **structural** · Module: M2 · Closes: R0-16, R0-17, R0-43, R0-61, R0-A2 (its 1 ratchet line)
(`.scratch/r0-baseline/issues/05-stage-c-ports-and-contracts.md`)

## Goal
Give the LLM dependency a real port (A4 true external): typed errors, an in-memory fake, one
contract suite every adapter passes, and no `requests` import in application code.

## Scope
- In: `LLMError` and its subtypes; `FakeLLMClient`; a contract suite (`tests/contract/11/`) run by the
  fake and every adapter; the five adapters translating vendor errors and requiring text; the Ollama
  adapter honouring its timeout and endpoint; model listing and pull through a port, so
  `ui.ollama_models` stops importing `llm_adapters`; an ADR on what the port promises.
- Out: checking the *content* of an LLM reply (Stage 12); the tool-call port and trimming the package
  `__init__` (Stage 13); Intent recognition (Stage 20).

## Exit criteria
- EC1. **Contract suite.** It passes offline for `FakeLLMClient` and for all five adapters over
  scripted HTTP, and live (`-m integration`) for the local Ollama through both the `ollama` and the
  `openai_compatible` adapter. The close report names each provider not exercised live. A paid
  provider runs only with `ALLOW_PAID_LLM=1`, and none in CI (Q7).
- EC2. **Typed errors.** For every adapter, each row of the error table in "Public interface" raises
  its type. No `requests` error, `KeyError`, `IndexError`, `TypeError` or `ValueError` escapes
  `generate`, including the retry after an Ollama pull. The API key appears in neither the error's
  text, nor that of any chained error, nor any log line of `generate`, `check_health` or
  `list_models`, also when the key itself cannot be sent as a header.
- EC3. **Fallbacks.** With an LLM that fails in any of those ways, each caller behaves as in the
  fallback table; neither the CLI nor the GUI crashes or shows a traceback.
- EC4. **Follow-up question.** `generate_llm_follow_up_question` returns its deterministic question on
  an `LLMError`, and also on a blank or non-string value from `generate`.
- EC5. **Swappable (Q4).** A provider added by one `LLM_PROVIDERS` entry that builds a `FakeLLMClient`
  drives the CLI's `main()` from request to finished Workflow (Tool services stubbed) and the GUI's
  `build_llm_client` and `chat.parse_message`, with nothing else replaced. The GUI's provider choices
  are `none` plus the `LLM_PROVIDERS` entries.
- EC6. **Ollama.** Every `generate` request, the retry included, uses the client's `timeout`; an
  endpoint with a trailing `/` gives URLs without `//`.
- EC7. **No `requests` in application code.** In `services/llm_orchestrator/` only `llm_adapters.py`
  imports it; `ui/`, `ui_nice/` and `nlp_orchestrator.py` do not. `llm_base` and `llm_fake` load no
  HTTP library of their own.
- EC8. **Ratchet.** `.importlinter` has 3 exceptions; the `ui.ollama_models` line is gone.
- EC9 (checked at close). ADR 0002 is committed; `lint-imports` passes; characterisation stays green.

## Real-data example
With `gemma3:4b` on the local Ollama, through `script-runner` of a throwaway stack:
1. `nlp_orchestrator.py "Download protein 6lu7"` is parsed and its summary shown; decline the run.
2. The same command with `--llm-endpoint http://127.0.0.1:9` prints one line beginning
   `❌ Failed to process workflow: Failed to generate response:` and exits 1, with no traceback.

## Design
### Approach
`BaseLLMClient` stays the port. It becomes free of HTTP, gains typed errors, and gets a fake. The
adapters share one private HTTP base that sends the request, translates failures and checks the
reply; each adapter supplies only its URL, headers, payload and where the text sits in the body.

Commit order, each test-first: (1) errors and the shared HTTP base; (2) Ollama; (3) fake and provider
registry; (4) callers catch `LLMError`; (5) model-server port and the ratchet line; (6) the
`requests` ban in `.importlinter`, ADR, docs.

Decided (agent):
- *`LLMError` subclasses `RuntimeError`.* Callers and tests that expect `RuntimeError` keep working.
- *Model listing and pull are a separate port, `ModelServer`.* Only Ollama has them; four adapters
  would otherwise carry methods they cannot honour (A4: optional features get an extension port).
- *The GUI's listing keeps making single requests, without the LLM retry session.* Retries would make
  the settings dialog wait on every address that does not answer.
- *The fake is not a selectable provider.* Tests add it to the registry; users never see it.
- *The orchestrator's Tool-service health check moves to `common/mcp_client`*, only to drop its
  `requests` import. Stage 13 reshapes that module.

Rejected:
- *Vendor SDKs*: four dependencies in place of one small HTTP call each.
- *Catching `Exception` in the callers*: hides programming errors as LLM outages.

### Public interface (used by the acceptance checks)
**`services/llm_orchestrator/llm_base.py`**

`BaseLLMClient` (abstract), attributes `endpoint: str` and `model: str`:
- `generate(prompt, system=None, temperature=0.1) -> str` — non-blank text exactly as the provider
  sent it, or raises `LLMError`.
- `check_health() -> bool` and `list_models() -> list[str]` — never raise; `False` and `[]` on failure.

`ModelServer` (abstract), a server whose models can be downloaded:
- `installed_models(*, timeout: float = 3.0) -> Optional[list[str]]` — sorted names; `[]` when it has
  none; `None` when it cannot be reached or does not answer like a model server. Never raises.
- `pull_model(name, *, on_progress=None, should_cancel=None) -> bool` — `True` when finished, `False`
  when cancelled; `on_progress(status, completed, total)`; raises `LLMError`.

Errors, all direct subclasses of `LLMError(RuntimeError)`:

| What the provider did | Error |
|---|---|
| Unreachable, timed out, or HTTP 5xx | `LLMTransportError` |
| HTTP 401 or 403 | `LLMAuthError` |
| Any other HTTP 4xx, or a key or URL that cannot be sent | `LLMRequestError` |
| 200 whose body is not JSON, is an error body, lacks the reply field, or holds non-text there (not `null`) | `LLMResponseError` |
| 200 with the reply field `null` or blank, or an Anthropic `content` that is `null` or an empty list | `LLMEmptyResponseError` |

`generate`'s messages start `Failed to generate response: `, and after a status error end with
` — <provider's message>` as today. A 200 error body's message is included the same way. An Ollama
pull that fails inside `generate` keeps its `Failed to pull Ollama model <name>: ` message: an error
line or a 4xx other than 401/403 is `LLMRequestError`; unreachable or 5xx is `LLMTransportError`.

Reply fields: Ollama `response`; OpenAI, OpenAI-compatible and MetaCentrum
`choices[0].message.content` (an empty `choices` is `LLMResponseError`); Anthropic `content[0].text`.

**`services/llm_orchestrator/llm_fake.py`**
- `FakeLLMClient(replies=(), *, endpoint="fake://llm", model="fake", models=("fake",), healthy=True)`.
  `generate` takes the next of `replies`: an `LLMError` instance is raised, text is returned, and
  blank or `None` raises `LLMEmptyResponseError`, any other non-text `LLMResponseError`. With none
  left: `AssertionError`. `calls` lists `(prompt, system, temperature)` tuples. `healthy=False` makes
  `check_health` `False` and `list_models` `[]`.
- `FakeModelServer(models=(), *, reachable=True)`. Unreachable: `installed_models` is `None` and
  `pull_model` raises `LLMTransportError`. A pull reports progress at least once, then checks
  `should_cancel`; a finished one adds the name.

**`services/llm_orchestrator/llm_factory.py`**
- `LLM_PROVIDERS: dict[str, LLMProvider]`, keyed by provider name, in the order the GUI lists them:
  `ollama`, `openai`, `anthropic`, `metacentrum`, `openai_compatible`.
  `LLMProvider(label: str, takes_api_key: bool, build)`, a frozen dataclass;
  `build(*, endpoint, model, api_key, base_url) -> BaseLLMClient`. Read at each call.
- `create_llm_client(...)` is unchanged; `KNOWN_PROVIDERS` becomes the registry's keys, so the
  unknown-provider `ValueError` names the same providers in the registry's order.
- `create_model_server(endpoint) -> ModelServer`, an Ollama one.

`services.llm_orchestrator` also exports `LLMError` and its subtypes. `OllamaAdapter` gains
`timeout=120.0`. `ui.ollama_models` keeps its public functions.
`ui.core.llm_settings.PROVIDER_LABELS` and `API_KEY_PROVIDERS` keep their contents, now taken from
the registry.

**Fallbacks (EC3)**

| Caller | On `LLMError` |
|---|---|
| `parse_workflow_with_llm`, `parse_followup_with_llm` | the error propagates |
| CLI request (one-shot, or `new` in a Session) | `❌ Failed to process workflow: <message>`, exit code 1 (a Session goes on), no traceback |
| GUI chat | reply `Sorry, I couldn't parse that: <message>`; logged as a warning without a traceback |
| `classify_session_intent` | `{"intent": "unknown", "name": None}` |
| `_llm_split_command_sequence` | the text unsplit, as one segment |
| `extract_updates_with_llm`, `extract_updates_from_command_with_llm` | `{}` |
| `generate_llm_follow_up_question` | the deterministic question for that parameter |

These five catch `LLMError` only: any other exception is a programming error and surfaces.

### Slices, ports and adapters touched (A4 category for each dependency)
- LLM providers, true external: `BaseLLMClient`, five adapters, `FakeLLMClient`.
- Ollama's model store, true external: `ModelServer`, one adapter, `FakeModelServer`.
- No change to composition roots: `nlp_orchestrator.main` and `ui/settings.build_llm_client`.

### Level check (does this stage fire an A0 trigger?)
No. The project is already L3.

### Data shapes and contract changes
None between deployed parts. Settings file, environment variables and CLI flags are unchanged.

### Files
- New: `llm_fake.py` in `services/llm_orchestrator/`, `docs/adr/0002-llm-port.md`.
- Changed there: `llm_base.py`, `llm_adapters.py`, `llm_factory.py`, `workflow_llm_parser.py`,
  `orchestrator.py`, `__init__.py`. Also `common/mcp_client.py`, `ui/ollama_models.py`,
  `ui/core/llm_settings.py`, `ui/core/chat.py`, `nlp_orchestrator.py`, `.importlinter`.
- Docs: `docs/architecture.md`, `docs/LLM_ORCHESTRATION.md`, `README.md` (file tree), `CHANGELOG`.
- Existing unit tests whose stand-ins must follow the design (approval covers these edits; no
  assertion changes):
  - three fakes in `tests/test_session_intents.py` raise `RuntimeError`; they will raise `LLMError`;
  - seven patch targets `services.llm_orchestrator.orchestrator.requests.*` in
    `tests/test_llm_orchestrator.py` become `requests.*`;
  - `pull_ollama_model` patches in `tests/nicegui_harness.py` and `tests/test_ollama_models.py` move to
    `create_model_server`.
  `llm_adapters` keeps the functions `list_ollama_models` and `pull_ollama_model` (with `requests.get`
  and `requests.post` when given no session) and the adapters' `_pull_model` and `_headers`, which
  other unit tests use.

### Test seams (unit, contract/integration, live, evals)
| Seam | Tier | Catches | Misses |
|---|---|---|---|
| The port, `BaseLLMClient` / `ModelServer` | contract, host | a fake or adapter that breaks a promise | real provider behaviour |
| The wire: `requests.adapters.HTTPAdapter.send` replaced, so a test sees the prepared request and its timeout and returns a `requests.Response` | contract and characterisation, host | wrong URL, header, payload, timeout, error type | urllib3's retries (`tests/test_http_retry.py` has them) |
| The parser functions and `main()` with `FakeLLMClient` | acceptance, host | a missing fallback, a traceback | wording from a real model |
| A real provider chosen by `LLM_PROVIDER`, `LLM_ENDPOINT`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL`; unset, the local Ollama at `http://localhost:11434` with `gemma3:4b`, through `ollama` and again through `openai_compatible` at its `/v1` | live, `-m integration` | drift in a provider's API | providers without credentials |

A live run makes at most three `generate` calls per provider, never pulls a model, and asserts that
text came back, not what it says.

### Dependencies added (with reasons)
None.

### Risks and open questions
- **Needs the owner: `/amend-acceptance 10`.** The frozen
  `test_the_ratchet_holds_four_exceptions` asserts exactly four exceptions, so EC8 turns it red.
  Proposal: assert that the exceptions are *a subset of* those four, as Stage 1's count check was
  amended on 2026-12-05 to "at most". Needed before slice 5; the other slices do not depend on it.
- **Question: two items of `.scratch/llm-findings/issues/01-…` beyond the port.** (a) Some models are
  said to refuse our `temperature`; (b) Settings does not check a typed model name. Recommendation:
  leave both open. (a) is unverified without a paid call, and the refusal now reaches the user with
  the provider's reason; (b) adds a network call to Apply, new behaviour in a structural stage. The
  issue's third item, the raw error after a pull, is fixed here.
- A blank reply that was silently "no JSON found" now reports an empty reply. Same exit code.
- Anthropic replies are still read from the first content block and capped at 4096 tokens; ADR 0002
  records both as limits of the port.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/11/` (EC2–EC8)
- Characterisation: needed — `tests/characterization/11/`: each adapter's request (URL, headers,
  payload, timeout) and successful reply, health, model listing, Ollama's pull-and-retry,
  `ui.ollama_models`, and the factory; not the defects this stage fixes. Green on today's code
- Port contract suite: needed — `tests/contract/11/` (EC1), offline and live
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
