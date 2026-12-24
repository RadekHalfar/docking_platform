# Stage 11 — C1: LLM port

Status: DONE (2026-12-07)

Design approved 2026-12-07 (owner, no changes requested; the two items in "Risks and open questions" stay open, as recommended).
Acceptance amended 2026-12-24: four fixtures whose fake LLM reply carries a box now have request texts holding those numbers, through an additive `BOXED_REQUEST` in `stage11_support.py`, so the rows go on checking the registry entry, the GUI chat and the failed-`new` fallback rather than stalling on a box question (R9-14, Stage 23 EC5). `REQUEST` itself is unchanged, since Stages 12 and 17 import it. Nothing removed or loosened (owner, `/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`). Status stays DONE.
Acceptance re-frozen 2026-12-24 (`/approve-stage 6b 7 8 9 10 11 12 12b 17 22`)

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
| `llm_split_command_sequence` | the text unsplit, as one segment |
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
- EC8 relies on the amendment of Stage 10's import-exception check (2026-12-07), which allows any
  subset of its four exceptions.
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

(2026-12-07)

**Delivered:** see "Delivered" below.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` at `b28aa75` → `4817 passed, 126 skipped, 111 deselected in 1035.05s (0:17:15)`
(includes `tests/acceptance/11`, `tests/contract/11`, every characterisation set and every earlier spec test).
· Live contract (A2): `6 passed, 2 skipped`. Not exercised live (A3): **`openai`, `anthropic` and
`metacentrum`**.
· GUI tier → `239 passed`; chemistry → `225 passed`; receptor → `108 passed` (images `:stage11`).
· Lint and architecture: `pre-commit run --all-files` all passed; `lint-imports` in its container 8
contracts kept, 0 broken; ratchet `ruff_baseline: 106 -> 106`, `importlinter_ignores: 4 -> 3`;
`tools/check_contracts.py` all valid; `tools/ci_guard.py` ok.
· Types: mypy in a container → 20 errors; the baseline in `pyproject.toml` went from 26 to 20.
· Spec files: `git diff --stat stage-11-start..HEAD` over the spec folders and `acceptance.md` is empty.

**Mutation testing:** `tools/mutate.sh --tag stage11` on `llm_adapters`, `llm_base`, `llm_factory`,
`llm_fake`, `workflow_llm_parser` and `common/mcp_client`, without `tests/acceptance` → 967/1505
killed (64.3%). After the new tests (`b28aa75`), re-run on `llm_adapters` only: **515/580 (88.8%)**,
which makes 1016/1505 (67.5%) in all. Not measured: `orchestrator.py` (one method changed),
`nlp_orchestrator.py`, `ui/`.
- Killed by the new tests (49): reasons and types of unusable replies, the blanked key, timeouts, pull failures.
- `llm_adapters` (65 left): log and error texts, defaults, and equivalents (`Content-Type`, which
  `requests` sets itself; `decode_unicode`; the message cut at exactly 300 characters).
- `llm_fake` (21): texts and defaults. `common/mcp_client` (23): `call_mcp_tool`, not changed here.
- `workflow_llm_parser` (380): prompts and intent rules older than the stage, and the follow-up
  question and fallbacks, which `tests/acceptance/11` checks.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| 403 mutation survivors outside the LLM port | `workflow_llm_parser.py`, `common/mcp_client.py` | mutation run | Defer: Stages 12 and 13 rewrite them | Future Work (new row) |
| `temperature` some models may refuse; unchecked model name in Settings | `llm_adapters.py`, settings dialog | by design (Risks) | Leave open | `.scratch/llm-findings/issues/01` (updated) |

Deviations from the design:
- `tests/test_nicegui_settings.py` also patched `pull_ollama_model` (twice), which the design's list
  missed. Both moved to `create_model_server`; no assertion changed.
- Slices 1 and 2 (errors, Ollama) are one commit: the shared HTTP base needed both.
- No changelog entry: the only one is `docs/archive/CHANGELOG.md`, which is archived.

**3. Docs updated:** `docs/adr/0002-llm-port.md` (new), `docs/architecture.md`,
`docs/LLM_ORCHESTRATION.md`, `README.md`, `docs/plan.md` · GLOSSARY: no new terms.

**4. Acceptance run sheet:**

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A1, A4–A14 | executable, see acceptance.md | all passed in the full suite |
| A2 | Passes through `ollama` and `openai_compatible` on the local Ollama. Exactly two skips: the refused model for `ollama` (it would pull), the model listing for `openai_compatible` | as expected |
| A3 | It names `openai`, `anthropic` and `metacentrum`, unless the owner asked for one | named in item 1 |
| A15 | No exception but the three; three at close | three |
| A16 | Passes; the file is listed; green | as expected; characterisation as part of the full suite |
| Real-data 1 | The request is parsed and its summary shown; answer `n`, and it says `Workflow cancelled.` | as expected |
| Real-data 2 | One line beginning `❌ Failed to process workflow: Failed to generate response:`, exit code 1, no traceback. | as expected; the same text also appears once as a log line |

Executable acceptance tests: run as part of the full suite above · acceptance files unchanged since
approval: yes

**5. Real-data example:** throwaway stack `dockingtest-5842e23f` (images `:stage11`, local Ollama
gemma3:4b), removed afterwards.
```
1. --llm-endpoint http://host.docker.internal:11434 "Download protein 6lu7"
   Services: get_input_files, prepare_protein
   Protein: 6lu7
   Execute this workflow? [Y/n]: Workflow cancelled.
2. --llm-endpoint http://127.0.0.1:9 "Download protein 6lu7"
   ❌ Failed to process workflow: Failed to generate response: HTTPConnectionPool(host='127.0.0.1',
   port=9): Max retries exceeded with url: /api/generate (Caused by NewConnectionError("HTTPConnection(
   host='127.0.0.1', port=9): Failed to establish a new connection: [Errno 111] Connection refused"))
   exit code 1
```

**6. Secrets scan:** `gitleaks detect --log-opts="stage-11-start..HEAD"` → no leaks found; the keyword
grep matches only code about keys and made-up test keys; `.env` is ignored.

**7. Commits in this stage** (and this close commit):
```
b28aa75 test(llm): pin the failures mutation testing found unpinned
b790246 docs(llm): record what the LLM port promises
7e06338 refactor(llm): keep requests inside the LLM adapters
0fb748f refactor(llm): list and download models through a port
b1b5a56 feat(llm): fall back on an LLM error only, without a traceback
6f4c2a7 feat(llm): add the in-memory fakes and the provider registry
6ef401a feat(llm): raise typed errors from every adapter
```
Status: AWAITING ACCEPTANCE

## Acceptance findings
Accepted 2026-12-07 (owner, `/accept-stage 11 accepted`, no findings).
Acceptance amended 2026-12-14: every in-process `main()` run gets its Tool services from `harness.cli_tools` (the swap check passes `FakeTools` there instead of patching `call_mcp_tool`), the CLI child process gets `harness.service_env()`, and the health-check pin builds the orchestrator on `harness.http_tools(harness.service_urls())` instead of reading `orchestrator.services` ("Harness needed" in acceptance.md); no check changed meaning (owner, /amend-acceptance 11).
Acceptance re-frozen 2026-12-14 (owner, /approve-stage 11).
Acceptance amended 2026-12-18: `_llm_split_command_sequence` is the public `llm_split_command_sequence` (Stage 20's intent module); the import, its calls and one parametrisation label follow; construction only, no check changed (owner, /amend-acceptance 11 12).
Acceptance re-frozen 2026-12-18 (owner, /approve-stage 11 12).

## Delivered
`BaseLLMClient` became a port without HTTP: every adapter returned non-blank text or raised one of five
`LLMError` types, and never showed the API key. The adapters shared one HTTP base; the Ollama adapter
honoured its timeout and a trailing `/`, and a failed retry after a pull was typed. Callers fell back on
an `LLMError` only, and the CLI and the chat reported it without a traceback. `FakeLLMClient`,
`FakeModelServer` and one contract suite were added, providers became `LLM_PROVIDERS` entries, and
`ModelServer` took over Ollama's listing and downloads. The import exceptions went from 4 to 3.
