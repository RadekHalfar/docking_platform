# Stage 20 — D5: one Intent recognition module; ratchet to 0

Status: NOT STARTED

Kind: **structural** · Module: M3 · Closes: R0-86
(`.scratch/r0-baseline/issues/05-stage-c-ports-and-contracts.md`) and R0-A1's remaining 3 ratchet
lines

## Goal
One module decides what a message means, so the same message gives the same Intent in the CLI and
the GUI, and no private name crosses a module line. With its ratchet lines gone, `.importlinter`
reaches 0 exceptions (Q6).

## Scope
- In: one Intent recognition module (the deterministic tier plus the LLM classifier tier behind
  the Stage 11 port), used by both front ends; `_deterministic_intent` and
  `_llm_split_command_sequence` replaced by public names; the remaining `ui_nice` imports of
  `services.llm_orchestrator` (constants and the request parser) re-exported through `ui.core`;
  the last `.importlinter` exceptions deleted.
- Out: changing which Intent any message yields (a message → Intent table pins today's answers);
  the geometry-command LLM recognition item (Future Work).

## Exit criteria
- A message → Intent table, recorded per front end before the stage, gives identical answers
  through both front ends afterwards (Q3), and identical to the pre-stage CLI answers.
- No private name is imported across a module line; `__all__` exports no underscore name.
- `.importlinter` has 0 `ignore_imports` exceptions and `lint-imports` passes (the ratchet reaches
  zero, as R0's architecture pass set out).
- `nlp_orchestrator.py` and `ui_nice` call the same module; the CLI keeps only its adapter.
- ADR 0001 gains a short note recording that the parts stay flat-module inside, with the trigger
  that would introduce slices (CF-11), so the ratchet reaching 0 is not mistaken for the stated
  "L2 inside each part" target being met.
- Characterisation tests green unchanged.

## Real-data example
The same ten real chat messages (including "review", "show me the parameters", "dock HEM into
6LU7", "undo", "save as x") typed in the CLI and in the GUI chat produce the same Intent and the
same reply kind in both.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/20/`
- Characterisation: needed — `tests/characterization/20/`, the message → Intent table per front end
- Port contract suite: not needed
- Eval set: not needed (the LLM tier runs against the Stage 11 fake with fixed replies)

## Close report

## Acceptance findings

## Delivered
