# A clarification answer sets a parameter it was not asked for

Status: fixed in Stage 26 (`98d58ae`: an answer changes only the Parameter it names); confirmed at review R14, 2026-12-28
Severity: medium (the box size can silently take the centre's numbers; the user sees it only in the summary before the confirmation)
Found in: Stage 23, 2026-12-25, real-data check of `5b39efe` on a throwaway `s23b` stack (local Ollama `gemma3:4b`).

## Evidence
- `python nlp_orchestrator.py -i`, request `Download 1HSG and MK1, prepare and dock` (no box).
  The hybrid clarification asked "What is the desired center value?"; the answer `13 22.5 5.5`
  set **both** `center` and `box_size` to `[13.0, 22.5, 5.5]`, and the box size was never asked.
- `_collect_missing_parameters_hybrid` (`nlp_orchestrator.py`) applies every key
  `extract_updates_with_llm` (`services/llm_orchestrator/workflow_llm_parser.py`) returns. That
  function's prompt only asks the model to "prefer the target parameter"; its result is not
  limited to it. Stage 23's box-number rule does not catch it: the user did type those numbers.
- The same answer naming both values (`center 13 22.5 5.5, box size 20 20 20`) is read correctly.

## Proposed fix
Keep an update to a key other than the target only when the answer names that key (or keep only
the target key); a box value taken from the same numbers as the other box value is the case to
test. Via `/approve-fix` after triage.
