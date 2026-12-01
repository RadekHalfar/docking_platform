# Stage 11 — C1: LLM port

Status: NOT STARTED

Kind: **structural** · Module: M2 · Closes: R0-16, R0-17, R0-43, R0-61, R0-A2 (its 1 ratchet line)
(`.scratch/r0-baseline/issues/05-stage-c-ports-and-contracts.md`)

## Goal
Give the LLM dependency a real port (A4 true external): typed errors, an in-memory fake, one
contract suite every adapter passes, and no `requests` import in application code.

## Scope
- In: `LLMError` and its subtypes at the adapter boundary (transport, auth, malformed body, empty
  content); `FakeLLMClient`; `tests/contract/llm/` run by the fake and by every adapter (real
  adapters in the live tier); the five adapters translating vendor errors and requiring `str`
  content; the Ollama adapter honouring `self.timeout` and its endpoint; model listing and pull
  through the port so `ui.ollama_models` stops importing `llm_adapters`; an ADR on the
  lowest-common-denominator trade-off (what the port promises across providers).
- Out: parser hardening and LLM-output validation (Stage 12); the tool-call port (Stage 13).

## Exit criteria
- The contract suite passes for `FakeLLMClient` offline, and in the live tier for every provider the
  owner has credentials for — the local Ollama by default (Q7). Providers that are not exercised are
  named in the close report as not-exercised with the suite ready, rather than silently skipped, and
  no paid provider runs in CI.
- Adding a provider needs only a new adapter, a passing suite and a config entry (Q4), asserted by
  swapping the whole app to the fake end to end in a test.
- A 200 with an error body, empty `content` or `content: null` raises a typed `LLMError`; the
  CLI and GUI fall back as documented instead of crashing (the confirmed R0-16 cases).
- `generate_llm_follow_up_question` falls back deterministically on a blank or non-string
  response.
- No application module imports `requests` to catch transport errors (grep asserted in a test).
- `.importlinter` loses the `ui.ollama_models` ratchet line.
- ADR committed in `docs/adr/`.
- Characterisation tests over the adapters' happy paths stay green.

## Real-data example
Against the local Ollama (`gemma3:4b`) on the owner's machine: a parse through the port succeeds;
with the endpoint pointed at a closed port the same call raises a typed transport `LLMError` and
the CLI prints its deterministic fallback instead of a traceback.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/11/`
- Characterisation: needed — `tests/characterization/11/` over the adapters' current request and
  response handling, excluding the named defects
- Port contract suite: needed — `tests/contract/11/` (the LLM port suite, reused by every adapter)
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
