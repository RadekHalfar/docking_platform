# Stage C — ports and contracts at the seams

Status: ready-for-human (needs a planned stage: `/plan-project`, then `/plan-stage`)
Source: `docs/reviews/R0-baseline-2026-12-01.md` · 18 findings (7 low, 11 medium)

| ID | Sev | Finding (file:line) | Recommendation |
|---|---|---|---|
| R0-13 | medium | `call_mcp_tool` calls `raise_for_status()` before reading the JSON-RPC error, so the server's message is lost and `raise_on_error=False` is ignored for non-2xx; `.json()` is outside the wrapped block; a reply with neither `result` nor `error` returns `None`, and the orchestrator turns a missing result into `{}` with status "ok". `common/mcp_client.py:59-77`, `services/llm_orchestrator/orchestrator.py:218,448` | Parse the body first; raise on a malformed reply |
| R0-14 | medium | Malformed JSON-RPC requests (invalid JSON, array body, non-dict `params`) return HTTP 500 / -32603 with Python error text instead of -32700/-32600/-32602 (verified with the Flask test client); API.md documents -32700. `common/mcp_base.py:97-154` | `get_json(silent=True)`, shape checks, reject unknown argument names |
| R0-16 | medium | OpenAI, Anthropic and OpenAI-compatible adapters index the response body directly; a 200 with an error body or empty `content` raises KeyError/IndexError, and `content: null` returns None (confirmed). Callers catch only `RequestException`/`RuntimeError`, so the CLI/GUI crash instead of falling back. `services/llm_orchestrator/llm_adapters.py:214,277,344` | Translate to a typed `LLMError`; require `str` |
| R0-17 | medium | `generate_llm_follow_up_question` does `response.strip().splitlines()[0]`; a blank or `None` response raises, so the promised deterministic fallback never runs (confirmed). `services/llm_orchestrator/workflow_llm_parser.py:301` | Treat empty/non-str as failure |
| R0-18 | medium | The shape of LLM JSON is never checked: `parameters: null`, `services: "dock"` (iterated by character) or `null` crash or misbehave in `parse_workflow_with_llm`/`validate_workflow` (confirmed). `workflow_llm_parser.py:150-165,255-258`, `workflow_parser.py:136-148` | Normalise at the LLM boundary like `parse_followup_with_llm` does |
| R0-20 | medium | The guard on the LLM command split checks only that the word count did not shrink; an invented word passes (confirmed: "change ligand to HEM and box…" → segment "change ligand to ATP" accepted). `workflow_llm_parser.py:760-763` | Compare word multisets; regression test |
| R0-21 | medium | Visualize keywords match as substrings ("review", "preview", "show me the parameters") and add an unrequested visualize Step. `workflow_llm_parser.py:134-147,258` | Word-boundary regex; negative tests |
| R0-A2 | medium | `ui.ollama_models` calls `llm_adapters` directly, bypassing the factory. Ratchet: 1 line in `.importlinter`. `ui/ollama_models.py:10-11` | Model listing/pull through the LLM port |
| R0-43 | medium | LLM port (true external): no in-memory fake, no contract suite, no typed errors (application code imports `requests` to catch transport errors at 6 sites); provider differences are implicit (Ollama auto-pulls a model on 404 with a hard-coded 120 s timeout; Anthropic `max_tokens` fixed). `services/llm_orchestrator/llm_base.py`, `llm_adapters.py:22-62` | `LLMError`, `FakeLLMClient`, `tests/contract/llm/`, ADR on the common denominator |
| R0-44 | medium | Tool services (remote but owned) have no port or fake: `call_mcp_tool` is a module function with three behaviour flags over a global session; 41 test sites patch it; the CLI reaches into `orchestrator.services`. `common/mcp_client.py`, `orchestrator.py:25-195` | Tool-call port + fake + contract suite |
| R0-46 | medium | L3 requires interchange contracts: none of the six MCP tools has a versioned schema, examples or compatibility policy; `tools/list` `returns` declarations are incomplete (D-15). `docs/contracts/` | `/define-contract` per tool service |
| R0-58 | low | `update_parameters` drops a key from `missing_required` whenever present, valid or not (latent; the CLI re-validates). `workflow_parser.py:259` | Recompute with `get_parameter_issue` |
| R0-59 | low | `_extract_json_object` cuts from the first `{` to the last `}`; a reply with two objects or prose braces fails. `workflow_llm_parser.py:116-131` | `raw_decode` from each `{` |
| R0-61 | low | Ollama adapter ignores `self.timeout`, keeps a trailing `/` in the endpoint, and lets a raw `HTTPError` escape after a model pull. `llm_adapters.py:22-62` | With R0-43 |
| R0-62 | low | The LLM intent classifier's `name` is passed on untyped; `{"name": 5}` crashes `validate_bundle_name` in the CLI. `workflow_llm_parser.py:805` | Coerce to str |
| R0-64 | low | MCP demo verbosity prints raw JSON-RPC with `print`, bypassing `on_message` (interleaves concurrent GUI runs). `orchestrator.py:168-186` | Route through `_on_message` |
| R0-85 | low | `WorkflowOrchestrator` reads env itself instead of taking config from the composition root; the package `__init__` eagerly imports every adapter. `orchestrator.py:117`, `workflow_definition.py:150-156`, `services/llm_orchestrator/__init__.py:8-15` | Inject URLs; stop re-exporting adapters |
| R0-86 | low | Private names cross module lines: `ui/core/chat.py` and the CLI import `_deterministic_intent`; `_llm_split_command_sequence` is in `__all__`. | Public names |

## Comments
