# Stage 26 - the request path says what the user said (defect)

Status: NOT PLANNED (the design comes from `/plan-stage 26 27 28`)

## Goal
A clarification answer changes only the parameter it names, and a first interactive-CLI request
that starts with "dock" starts a Job instead of being refused.

## Scope
- In:
  - `.scratch/stage23-findings/issues/06`: an answer to "what is the desired center value?" sets
    `center` **and** `box_size` to the same numbers, because `_collect_missing_parameters_hybrid`
    applies every key `extract_updates_with_llm` returns and the prompt only asks the model to
    "prefer the target parameter". Keep an update to another key only when the answer names that
    key; a box value taken from the same numbers as the other box value is the case to test.
  - `.scratch/stage23-findings/issues/04`: with no active Job, a `rerun_steps` intent whose text is
    not a bare run command (`detect_run_command` false) goes to the workflow parser, as the GUI
    already does with "run 6lu7". The intent regex itself does not change (owner, 2026-12-27).
- Out: the intent rules' LLM-classifier fallback (Future Work, box-centring commands); the GUI's
  write-handler boundaries (`.scratch/r10-findings/issues/01`, left).

## Contracts
None. The frozen intent rows of Stages 7, 9, 11, 20 and 23 and characterisation 14's one-shot
`dock MK1 into 1HSG` are checked before the approach is fixed; the design says whether any
amendment is needed.

## Exit criteria
Set by `/plan-stage 26 27 28`.
