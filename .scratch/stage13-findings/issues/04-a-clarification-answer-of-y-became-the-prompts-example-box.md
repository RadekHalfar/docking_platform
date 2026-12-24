# A clarification answer of "y" became the prompt's example box

Status: closed by Stage 23 (`36f4807`: every reader keeps only a box whose numbers the user typed)
Severity: medium (a Workflow can dock in a box nobody gave)

## Evidence
Stage 13's real-data run, 2026-12-14, throwaway stack on `:stage13`, CLI in `script-runner` with
local Ollama gemma3:4b: `echo y | python nlp_orchestrator.py 'Download 1HSG and MK1, prepare and dock' ...`.
The CLI asked for the docking box ("Please provide docking box center coordinates [x, y, z] (e.g.,
'10, 20, 30')" and the same for the size, example '25, 30, 35'), read "y", and the next Workflow
Summary showed `Docking Center: [10.0, 20.0, 30.0]` and `Box Size: [10.0, 20.0, 30.0]`. The model
took the prompt's example as the answer; nothing checked that the answer held any numbers.

## Recommendation
Unverified where the copy happens (the LLM's clarification merge, or a fallback). Diagnose first; a
likely fix is to accept a box from a clarification answer only when the answer itself contains the
numbers, and ask again otherwise.
