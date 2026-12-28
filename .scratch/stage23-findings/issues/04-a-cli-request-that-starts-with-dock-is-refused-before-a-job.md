# In the interactive CLI, a first request that starts with "dock" is refused

Status: fixed in Stage 26 (`7f885d2`: a first request that names what to dock starts a Job); confirmed at review R14, 2026-12-28
Severity: medium (the natural first request "dock MK1 into 1HSG at …" does nothing in `-i` mode; the user must reword it)
Found in: Stage 23 close, 2026-12-24, the real-data example on a throwaway `s23` stack.

## Evidence
- `python nlp_orchestrator.py -i`, first line `dock MK1 into 1HSG with center 13 22.5 5.5 and box size 20 20 20`
  → `No active job yet. Start a workflow first.` and no Job is made.
- `recognize_intent(text, llm_client=None, job_active=False)` gives `rerun_steps` for any text
  matching `^(rerun|run|dock|execute)\b` (`services/llm_orchestrator/intent.py`, `deterministic_intent`,
  the line after the `set_docking_algorithm` rule). The rule is the same at `stage-23-start`.
- `nlp_orchestrator.py` (`# Intents below require an active job.`) then refuses every recognised
  intent when no Job is active.
- The one-shot path (`nlp_orchestrator.py "dock MK1 into 1HSG"`) is not affected: characterisation
  14 sends that request and the run goes ahead.
- Rewording as `Download 1HSG and MK1, prepare and dock …` starts the Job.

## Recommendation
With no active Job, a `rerun_steps` intent from text that is not a bare run command
(`detect_run_command` false) should be read as a workflow request, as the GUI does ("run 6lu7":
parse it). Check the frozen intent rows (Stages 7, 9, 11) before choosing between that and narrowing
the regex; an `/approve-fix` with a regression test.
