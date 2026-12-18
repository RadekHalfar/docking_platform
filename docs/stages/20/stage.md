# Stage 20 — D5: one Intent recognition module; ratchet to 0

Status: IN PROGRESS
Batch: 20 21 22 → review R8
Design approved 2026-12-18 (`/approve-stage 20 21 22`; no owner notes: each fork in "Forks (owner, at approval)" as recommended: 1(a) the GUI keeps `parse_message` for Intents it has no handler for; 2 the GUI makes the classifier call)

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
Batch contract only (P-2.4): the detailed design (slices, seams, files, risks) is written when the
stage starts, against the code as it then is. Researched 2026-12-18 against `0be30e4`.

### What the code does today
- Every rule lives in `services/llm_orchestrator/workflow_llm_parser.py`:
  - `_deterministic_intent(text)`: in order, state, history, end, help, undo, save (adds
    `scope`), new, search, algorithm (adds `rerun`), the `rerun|run|dock|execute` prefix,
    geometry, the `change|set|use|update|switch` prefix, else `None`.
  - `classify_session_intent(llm_client, text)`: the deterministic tier first, then the LLM
    classifier; `{"intent": "unknown", "name": None}` on a failure.
  - `split_command_sequence(text)` and `_llm_split_command_sequence(llm_client, text)`: chains.
  - `detect_protein_geometry_command`, `detect_docking_algorithm_command` and
    `detect_run_command`: the GUI-only pre-checks.
  - An Intent is `{"intent": str, "name": Optional[str]}`, plus `scope` (save) or `rerun`
    (set_docking_algorithm).
- **CLI** (`nlp_orchestrator.py` `_run_interactive_loop`):
  - With an active job, a message other than `new …` is split first, with the LLM split when the
    text says "then" (one segment).
  - A chain goes to `_run_command_chain`.
  - A single message goes to `classify_session_intent` when a job is active, and to
    `_deterministic_intent` when none is.
  - Then `_dispatch_intent`.
- **GUI** (`ui/core/chat.py` `submit`):
  - geometry, algorithm and `detect_run_command` first;
  - then `_deterministic_intent`, acting only on history, undo and save;
  - everything else goes to `parse_message` (the Workflow and follow-up parse). There is no
    classifier tier and no chains.
- The two front ends answer differently today:
  - `state`, `help`, `end`, `search …`, `new …` and `set …`: own intents in the CLI, the LLM parse
    in the GUI.
  - `run 6lu7`: `rerun_steps` in the CLI, the LLM parse in the GUI.
  - Geometry and algorithm: checked before save and undo in the GUI, after in the CLI.
- Private names across a module line: `_deterministic_intent` (`ui/core/chat.py:31`,
  `nlp_orchestrator.py:41`) and `_llm_split_command_sequence` (`nlp_orchestrator.py:33`, and in the
  package's `__all__`).
- `.importlinter` contract `gui-through-ui-core` keeps three exceptions:
  - `ui_nice.chat_drawer -> services.llm_orchestrator.workflow_llm_parser`: it passes the two
    parse functions that are already `chat.parse_message`'s defaults;
  - `ui_nice.results_tab -> services.llm_orchestrator.interactive_session`:
    `SAVED_RESULTS_DIRNAME`;
  - `ui_nice.settings_dialog -> services.llm_orchestrator`: `NO_LLM_PROVIDER`.
  - `ui/core/__init__.py` re-exports nothing today.

### Public interface (used by the acceptance checks)
- A new module `services/llm_orchestrator/intent.py`, with no underscore name in its `__all__`:
  - `recognize_intent(text: str, *, llm_client: Optional[BaseLLMClient], job_active: bool) ->
    Optional[Intent]`: the one decision both front ends call. It applies today's CLI rule:
    deterministic only when no job is active, otherwise the classifier tier after the
    deterministic one; with no `llm_client`, the deterministic tier alone (`None` when it does not
    match). The rule order is the CLI's: "undo protein center" is `undo_revision` in both front
    ends.
  - `detect_run_command`, `detect_protein_geometry_command` and `detect_docking_algorithm_command`
    move into the module (public). `detect_run_command` stays the GUI's way to tell a bare "run"
    (start the docking) from `rerun_steps` with arguments (parse): it decides how the GUI acts on
    an Intent, not which Intent a message is.
  - `split_commands(text: str, *, llm_client: Optional[BaseLLMClient], job_active: bool) ->
    list[str]`: today's CLI splitting, the LLM split included.
  - `Intent`: a `TypedDict` of today's shape (`intent`, `name`, optional `scope` and `rerun`); no
    new keys.
  - The names it replaces become public:
    - `_deterministic_intent` → `deterministic_intent`;
    - `_llm_split_command_sequence` → `llm_split_command_sequence`.
    - The frozen Stage 10, 11 and 12 spec files and Stage 12's characterisation that import the
      old names are rewired (P-1.10, imports and renames only; this closes R5-26).
- `ui/core/chat.py` `submit` calls `recognize_intent`. The GUI keeps its own dispatch: it acts on
  the Intents it handles today, and for the rest it calls `parse_message`, as it does today (fork
  1).
- `nlp_orchestrator.py` calls `recognize_intent` and `split_commands`; `_dispatch_intent`,
  `_run_command_chain` and `_run_interactive_loop` remain (Stage 10's `CLI_MAY_DEFINE`).
- `ui.core` re-exports `NO_LLM_PROVIDER`, `SAVED_RESULTS_DIRNAME` and the request parser that
  `ui_nice` uses. The three `ignore_imports` lines are deleted, and `lint-imports` passes with
  none.
- ADR 0001 gains a note: the parts stay flat modules inside; the trigger for slices is the
  Future Work row (a third inbound adapter, a second engine or a second use-case family) (CF-11).
- Harness functions the spec tests use (the acceptance-author adds what is missing):
  - `cli_turn(text, *, llm_replies=(), job_active) -> Turn` and `gui_turn(text, *,
    llm_replies=(), job_active) -> Turn`. Each returns the Intent, or `None`, and the reply kind,
    through the real front end with the Stage 11 `FakeLLMClient` fed fixed replies.
  - The existing drivers in `tests/characterization/9/session_driver.py`.

### Exit criteria (sharpened)
1. The Intent table:
   - A message → (Intent, reply kind) table, recorded per front end before the stage
     (`tests/characterization/20/`), covers at least the real-data example's ten messages and one
     message per deterministic rule, each with no job active and with one active.
   - After the stage, both front ends give the CLI's pre-stage Intent for every row (Q3).
   - The CLI's reply kinds are unchanged.
   - The GUI's reply kind is unchanged for every row whose Intent it already recognised and acts
     on. For an Intent it has no handler for, the reply stays `parse_message`'s (fork 1). A row
     whose Intent the GUI now gets for the first time (one only the classifier recognises, or one
     the CLI's rule order decides) takes the GUI's handler for that Intent, and the table records
     that expected reply.
   - A chain has no single Intent: the chain row checks the CLI still runs it as a chain, and the
     GUI's reply stays as recorded.
2. No product module (outside `tests/` and `evals/`) imports an underscore name from another module (`ui/core/results_view.py`'s
   `outcome_notes as _outcome_notes` is a local alias, which is allowed). No `__all__` lists an
   underscore name.
3. `.importlinter` has no `ignore_imports` line, and `lint-imports` passes. `tools/ratchet.py
   count` reports 0 import exceptions. `docs/architecture.md`'s "3 ratchet exceptions" is updated.
4. `nlp_orchestrator.py` and `ui/core/chat.py` both call `recognize_intent`, and neither applies an
   intent rule of its own (the GUI's pre-checks become rules inside the module; `detect_run_command`
   is called from the module, as above).
5. The ADR 0001 note exists (CF-11).
6. The characterisation tests of Stages 8, 9 and 12 stay green unchanged apart from the rewires.

### Real-data example
With a job active and the local Ollama, the owner types the same ten messages ("review", "show
me the parameters", "dock HEM into 6LU7", "undo", "save as x", "state", "history", "run 6lu7",
"set the box size to 20", "help") in the CLI and in the GUI chat. For the Intents the GUI acts on,
both front ends give the same reply kind; for the others the GUI gives its parse reply. No log line
names the Intent; the Intent itself is checked by the table tests.

### Level check
No A0 trigger: it merges one module and adds no part or adapter.

### Contract changes
None. The Intent shape stays internal.

### Forks (owner, at approval)
1. **What the GUI does with an Intent it has no handler for** (`state`, `help`, `end`, `search
   …`, `new …`, `set …`, chains):
   - **(a) recommended:** keep today's GUI reply (`parse_message`). Only the decision is shared,
     and new GUI handlers are Future Work.
   - (b) add the GUI handlers now; this grows the stage into GUI features.
   - (c) the GUI keeps deterministic recognition only. This fails EC1 for the messages only the
     LLM tier recognises ("review", "show me the parameters").
2. **The GUI's classifier call.** With (a), a GUI message the deterministic tier misses during an
   active job costs one LLM classifier call before `parse_message`, as in the CLI today.
   - Recommended: accept it. It is the price of one decision, and the local Ollama classifier
     reply is short.
   - The alternative: skip the classifier in the GUI. This breaks EC1 for the LLM-only rows.

### Risks noted for the detailed design
- With fork 2, the GUI's classifier call must not block NiceGUI's event loop: it runs where
  `parse_message`'s LLM call runs today (the detailed design names the place).
- Stage 10 caps `nlp_orchestrator.py` at 1760 lines (1755 today) and fixes which functions the CLI
  may define, so the CLI adapter must shrink or stay level.

### Open defects and triggers
- Fold in:
  - R5-26, the private name in `__all__`. Its trigger fires, and the rewires close it.
  - The mutation survivors in `workflow_llm_parser.py` (Future Work: "the next stage that changes
    the parsers"). Only the intent functions the stage moves are triaged at close.
- Leave:
  - R1-19, the ratchet that compares counts and not sets. Its trigger fires ("before Stage 20
    takes it to 0"), but at 0 import exceptions the count is the set. I recommend closing its
    import half at this stage's close and keeping the ruff half's row.
  - The box-centring LLM fallback (out of scope, Future Work).
  - CF-11 slices (only the ADR note).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/20/`
- Characterisation: needed — `tests/characterization/20/`, the message → Intent table per front end
- Port contract suite: not needed
- Eval set: not needed (the LLM tier runs against the Stage 11 fake with fixed replies)

## Close report

## Acceptance findings

## Delivered
