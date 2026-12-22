# 0002 — What the LLM port promises

- Status: accepted
- Date: 2026-12-07

## Context
The platform reads a free-text **Request** through one of five LLM providers (Ollama, OpenAI,
Anthropic, MetaCentrum, any OpenAI-compatible server). They are true-external dependencies (A4):
each has its own URLs, headers, reply shape and ways to fail. The code that uses a reply needs only
text, or to know that there is none.

## Decision
`BaseLLMClient` (`services/llm_orchestrator/llm_base.py`) is the port. It holds no HTTP.

- `generate` returns non-blank text exactly as the provider sent it, or raises an `LLMError`.
  `check_health` and `list_models` never raise.
- Five error types say what went wrong: `LLMTransportError`, `LLMAuthError`, `LLMRequestError`,
  `LLMResponseError`, `LLMEmptyResponseError`. `LLMError` is a `RuntimeError`.
- Callers with a fallback catch `LLMError` only; any other exception is a programming error and
  surfaces.
- No error text, chained error or log line of these three methods holds the API key.
- Listing installed models and downloading one is a separate port, `ModelServer`, because only
  Ollama can do it.
- A provider is one entry of `LLM_PROVIDERS` (`llm_factory.py`). The CLI and the GUI's choices
  follow it.
- `FakeLLMClient` and `FakeModelServer` (`llm_fake.py`) and every adapter pass one contract suite,
  `tests/contract/11/`.

## Alternatives considered
- **Vendor SDKs:** four dependencies in place of one small HTTP call each.
- **Catching `Exception` in the callers:** hides programming errors as LLM outages.
- **Model download on `BaseLLMClient`:** four adapters would carry methods they cannot honour.

## Consequences
The port is the lowest common denominator of the providers:

- One prompt and one optional system prompt in, one text out. No streaming, tool calls, structured
  output or prompt caching.
- Every request sends a `temperature`. A model that refuses it fails with `LLMRequestError`, which
  shows the provider's reason.
- Anthropic replies are read from the first content block and capped at 4096 tokens. A reply that
  starts with a block that is not text is an `LLMResponseError`.
- The content of a reply is not checked here; that belongs to the code that parses it.

Adding a provider takes an adapter, a registry entry, and its wire format in
`tests/contract/implementations.py` (create it for the first one), so that the contract suite covers it.

`.importlinter` bans `requests` from the GUI and from every orchestrator module except
`llm_adapters`; `tests/test_importlinter_coverage.py` fails when a module of the package is
missing from that contract's list.
