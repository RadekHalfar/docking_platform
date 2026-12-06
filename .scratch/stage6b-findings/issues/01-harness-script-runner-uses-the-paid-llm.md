# A throwaway stack's script-runner calls the paid LLM from the repository's `.env`

Status: fixed in fix-harness-llm-override (awaiting acceptance)
Found in: Stage 6b close, 2026-12-05. Pre-existing (the override dates from Stage 1).
Severity: medium. It spends money unasked, and a run's environment holds the API key.

## Evidence
`docker/compose.harness.yml` resets `ui`'s LLM settings (`LLM_PROVIDER: none`, `LLM_API_KEY: ""`)
but not `script-runner`'s. `docker-compose.yml` gives `script-runner`
`LLM_PROVIDER=${LLM_PROVIDER:-none}` and the same pattern for the model and key, and Compose fills
these from the repository's `.env`. On this host that file names `openai`, `gpt-4o-mini` and a
real key. At the Stage 6b close, two `nlp_orchestrator.py` runs in a throwaway stack's
script-runner each parsed their request through OpenAI. The owner had not approved that (Q7).
The first run then waited on a CLI prompt for about two hours until it was stopped.
`env | grep ^LLM` inside the container printed the key into the session; the owner was asked to
rotate it.

## Recommendation
Give `script-runner` (and `chem-runner`, if its scripts ever build an LLM client) the same
`environment` override as `ui` in `docker/compose.harness.yml`: `LLM_PROVIDER: none`,
`LLM_API_KEY: ""`. A run that needs an LLM then passes the local Ollama with `-e`. Add a harness
test that the composed config (`docker compose ... config`) gives no service an LLM key.

## Comments
- 2026-12-06: the owner rotated the OpenAI key. One minimal test call with the new key (gpt-4o-mini,
  13 tokens, owner-approved) returned HTTP 200. The harness override is still missing, so this issue
  stays open.
- 2026-12-06: fixed in `b40598a` (fix-harness-llm-override, `docs/devlog.md`).
