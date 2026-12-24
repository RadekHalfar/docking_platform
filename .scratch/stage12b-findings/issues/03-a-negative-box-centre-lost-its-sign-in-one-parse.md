# A negative box centre lost its sign in one parse

Status: closed by Stage 23 (`36f4807`: a box holding a number the request does not, sign included, is dropped and asked for again)
Severity: medium (user-visible, model-dependent)

## Evidence
In Stage 12b's real-data run through a throwaway stack with the local Ollama `gemma3:1b`
(2026-12-09), the request

    Dock 6lu7 with two ATP, center -10.7 12.4 68.9, box 24 24 24

was summarised as `Docking Center: [10.7, 12.4, 68.9]` — the sign is gone, and the run docked in
that other box without a word. The CLI shows the parsed centre before asking "Execute this
workflow?", so a reader who checks the summary sees it; one who answers `y` does not. Binding
sites with negative coordinates are ordinary, so this is not an exotic input.

Not a Stage 12b regression: nothing in this stage touches coordinate parsing. Unmeasured on
other models; `evals/12b` grades ligand multiplicity and `co_dock` only, so it would not catch it.

## Recommendation
Read the three box numbers from the request's own words when the reply's centre disagrees, the way
`services/llm_orchestrator/request_copies.py` now reads copies and co-docking — a number with a
sign is easy to match and the stakes (a dock in the wrong place) are higher than for multiplicity.
Add the phrasing to an eval set. Fits the LLM-boundary work rather than this stage.
