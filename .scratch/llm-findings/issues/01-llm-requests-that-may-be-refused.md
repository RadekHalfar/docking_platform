# LLM requests the provider may refuse, and one refusal shown raw

Status: open (the third item is fixed in Stage 11; the first two stay open, owner 2026-12-07)
Found in: fix-llm-error-detail, 2026-12-07, reading `services/llm_orchestrator/llm_adapters.py`.
Severity: low to medium.

- Every request sends `temperature` (0.1 from the parser). Some newer OpenAI models are said to
  refuse any value but their default, so the chat could not use them. Unverified: needs one paid call.
- The settings dialog saves any model name unchecked, so a typing error shows only at the next chat
  message. The adapters' `list_models()` could check it on Apply.
- When Ollama lacks the model, `OllamaAdapter.generate` pulls it and retries inside the `except`
  block; a failure of that retry escapes as a raw `requests` error, without Ollama's message.

## Recommendation
Leave the two open items until a model refuses our `temperature`, or a wrong model name is reported.
