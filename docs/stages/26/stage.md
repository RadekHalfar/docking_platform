# Stage 26 - the request path says what the user said (defect)

Status: IN PROGRESS
Batch: 26 27 28 → review R14
Design approved 2026-12-28 (`/approve-stage 26 27 28`; no owner notes, no stop-after)

## Goal
A clarification answer changes only the parameter it names, and a first interactive-CLI request
that starts with "dock" starts a Job instead of being refused.

## Scope
- In:
  - `.scratch/stage23-findings/issues/06`: an answer to "What is the desired center value?" sets
    `center` **and** `box_size` to the same numbers. `_collect_missing_parameters_hybrid`
    (`nlp_orchestrator.py:1404-1446`) applies every key `extract_updates_with_llm` returns, and that
    function's `target_param` reaches only its prompt text (`workflow_llm_parser.py:482,486`), never
    `_read_parameters`. Stage 23's box rule cannot catch it: the user did type those numbers, so
    `keep_typed_boxes` keeps both boxes (`box_numbers.py:37-40`).
  - `.scratch/stage23-findings/issues/04`: with no active Job, a `rerun_steps` intent whose text is
    not a bare run command is handed to the workflow parser, as the GUI already does
    (`ui/core/chat.py:144-148`). The intent regex does not change (owner, 2026-12-27).
- Out: the LLM-classifier fallback for box-centring commands (Future Work); the GUI's write-handler
  boundaries and the Execute-prompt "n" Job folder (`.scratch/r10-findings/issues/01`); the legacy
  clarification loop (`nlp_orchestrator.py:1466-1562`), which sets one key per branch and has no
  leak.

## Public interface
1. **A new public reader helper**, beside `keep_typed_boxes` in
   `services/llm_orchestrator/box_numbers.py`:

   ```python
   def names_parameter(text: str, name: str) -> bool:
       """Whether *text* asks for the parameter *name*: its table name or one of its everyday
       words ("box"/"size" for box_size, "center"/"centre" for center).

       A box word that only qualifies the centre does not name the box size: "box center
       13 22.5 5.5" and "center of the box" name `center` alone. The deterministic question
       for the centre is itself worded "Please provide docking box center", so an answer that
       echoes it must not set the box size."""
   ```

   The per-key words live in checked-in config beside the parameter table, not in the function
   (design default: thresholds, orderings and policies live in config). `PARAMETERS[...].prompt`
   (`workflow_definition.py:94-116`) carries no alias list today, so this vocabulary is new.

2. **`nlp_orchestrator._collect_missing_parameters_hybrid` keeps only what the answer is about**:
   the target key always, plus any other key the answer names by `names_parameter`. Everything else
   the reader returned is dropped before `parser_obj.update_parameters(updates)`
   (`nlp_orchestrator.py:1433-1436`).

   The filter sits in the loop, **not** in `extract_updates_with_llm` or `_read_parameters`: those
   are shared by four readers and frozen rows require a non-target key the answer names to survive
   (`tests/acceptance/23/test_stage23_parameters.py::test_a_box_number_the_user_did_not_type_drops_that_box`,
   case "a lost minus sign"; `tests/characterization/12/test_12_parsers_unchanged.py::test_parameters_are_passed_on_as_read`).
   The loop is the only place that knows which key was asked for.

3. **`nlp_orchestrator._dispatch_intent` gains one branch above the active-Job gate**
   (`nlp_orchestrator.py:777-780`), mirroring the `new_workflow` branch at `:757-775`: a
   `rerun_steps` intent with no active Job whose text is not `detect_run_command` is passed to
   `process_workflow(user_input, ...)`. `_dispatch_intent` already takes `user_input` and every
   argument `process_workflow` needs, so no signature changes.

   The CLI may call `detect_run_command`: `tests/acceptance/20/test_stage20_source.py::test_no_front_end_applies_an_intent_rule_of_its_own`
   deliberately leaves it out of `RULES` ("it stays the GUI's bare-run test, called from the intent
   module"). It is not in the package's lazy exports, so the import is
   `from services.llm_orchestrator.intent import detect_run_command`, as `ui/core/chat.py:34` does.

### Harness functions the spec tests use
- `tests/harness/__init__.py::cli_turn(text, *, llm_replies=(), job_active)` → `Turn(intent, reply_kind, output)`.
  `_CLI_REPLIES` maps `process_workflow` to reply kind `workflow` and `_rerun_pending` to `rerun`;
  `_CLI_PRINTED` maps `"No active job yet."` to `needs_job`. The intent rows assert the kind.
- `tests/acceptance/12/stage12_support.py::cli(monkeypatch, out, *args, replies=, answers=, asked=)`
  — the scripted clarification runner (records every question in `asked`), with
  `updates_reply(**updates)` and `saved_parameters(out)`.
- `tests/acceptance/23/stage23_support.py::say(front, text, *answers)` for the job-active rows.

## Exit criteria
1. **EC1** Asked for one parameter, answered with one value, only that parameter changes: the
   hybrid loop asked "center", answered `13 22.5 5.5`, leaves `center == [13.0, 22.5, 5.5]` and
   `box_size` still missing — the recorded defect, as a regression test.
2. **EC2** An answer that names both keys still sets both: `center 13 22.5 5.5, box size 20 20 20`
   sets each to its own numbers. An answer whose box word only qualifies the centre
   (`box center 13 22.5 5.5`, the wording the centre question itself uses) sets the centre alone.
3. **EC3** The target key is never filtered, even when the answer does not name it: `6lu7` answered
   to the `protein_id` question sets `protein_id`.
4. **EC4** The four update readers are unchanged: `extract_updates_with_llm` still returns a
   non-target key the answer names, and still drops a key the parameter table does not hold.
5. **EC5** In `-i` mode with no Job, `dock MK1 into 1HSG with center 13 22.5 5.5 and box size 20 20 20`
   starts a Job and reaches the Execute prompt; `No active job yet. Start a workflow first.` is not
   printed.
6. **EC6** A bare run word with no Job still refuses: `run`, `rerun`, `start docking` print the
   refusal and make no Job.
7. **EC7** With a Job active, every intent answer and reply kind of the recorded intent table is
   unchanged.

## Real-data example
`python nlp_orchestrator.py -i` against a throwaway stack with the local Ollama (`gemma3:4b`),
two sessions:
- first line `dock MK1 into 1HSG with center 13 22.5 5.5 and box size 20 20 20` → a Job is made,
  the summary names that box, the dock runs;
- first line `Download 1HSG and MK1, prepare and dock`, then `13 22.5 5.5` to the centre question →
  the summary shows that centre and the loop asks for the box size next.

## Open defects and triggers
| Item | Where | Recommendation |
|---|---|---|
| R10-26..30 (`.scratch/r10-findings/issues/01`): `SAVE_REFUSALS[SaveBlockCode.RUNNING]`'s text describes another refusal code | `nlp_orchestrator.py:619-624` | **Fold in** (2-3 lines). The file is open; `tests/acceptance/10/…::test_each_front_end_words_exactly_the_five_codes` checks the five keys, not the texts |
| R8-21 / R13 standards: the CLI's intent switch compares bare strings beside `IntentName` | `nlp_orchestrator.py:738-836` (13 comparisons) | **Fold in** (~14 lines). The stage adds a fourteenth branch to this switch; adding one more bare string would be adding to the smell |
| `.scratch/r10-findings/issues/01`, the Execute-prompt "n" Job folder | `nlp_orchestrator.py:1684-1694, 1740-1742` | **Leave**. `process_workflow` is in this stage's call chain, but six frozen rows run `answers=["n"]` and read the Job folders, so it needs its own test-first pass |
| `.scratch/stage23-findings/issues/05`: `WorkflowParser.state_manager` / `set_state_manager` unused | `workflow_parser.py:84-90` | **Leave**. This design does not open `workflow_parser.py`, and removing them needs `/amend-acceptance 12b` first |
| Future Work: box-centring commands have no LLM-classifier fallback | `intent.py:108-122, 256-263` | **Leave**. Out of scope; `intent.py` is read, not changed |
| R13 standards: `"unknown"` as a bare string beside `IntentName.UNKNOWN` | `intent.py:389` | **Leave** with the row above: the stage changes no line of `intent.py` |

## Risks
- The "names that key" vocabulary is new. Too narrow and EC2 fails for a paraphrase ("the box is
  20 cubed"); too wide and EC1 fails again. The words go in config so the owner can widen them
  without a code change, and both directions have an exit criterion.
- The hybrid loop's only frozen end-to-end row is
  `tests/acceptance/23/…::test_the_cli_asks_again_after_an_answer_of_y`; the rest of the loop is
  covered by the editable `tests/test_nlp_orchestrator.py`, whose
  `test_collect_missing_parameters_hybrid_asks_for_box_directly` (answering both keys at once) is
  EC2's existing positive case and must stay green.

## Conflicts with frozen checks
`tests/characterization/20/intent_table.json` records `reply_kind: "needs_job"` for
`dock HEM into 6LU7|no job` and `run 6lu7|no job`; both become `workflow`. The recorded **intent**
does not change, so acceptance 20's rows stay green. Needs `/amend-acceptance 20`.
`tests/characterization/8/test_8_cli_dispatch_rerun_save_unchanged.py:192` asserts the refusal text
for a dispatched `rerun_steps`; the acceptance author checks whether that row's text is a bare run
command (then it is unaffected) or needs the same amendment.

## Spec tests this stage needs
- **Acceptance** `tests/acceptance/26/`: EC1-EC7.
- **Characterisation**: none of its own — the behaviour it changes is recorded in
  characterisation 20's intent table, which the amendment above updates.

## Detailed design (2026-12-28)
Written against the code at `stage-26-start`; nothing in `services/`, `ui/` or `nlp_orchestrator.py`
has moved since the design commit, so every line reference above still points where it did.

### What the two paths do today
- `_collect_missing_parameters_hybrid` (`nlp_orchestrator.py:1404-1446`) picks `current_param` from
  `prompt_order`, words the question, reads the answer with `extract_updates_with_llm(...,
  target_param=current_param)` and hands **everything it returns** to
  `parser_obj.update_parameters(updates)` at `:1434`. `target_param` reaches the reader's prompt
  text only. There is no place between the reader and `update_parameters` that knows the question.
- `_dispatch_intent` (`nlp_orchestrator.py:739-852`) handles `end_session`, `help`, `show_state`,
  `show_history` and `new_workflow`, then gates everything else on
  `session.has_active_job()` at `:777-780` and prints `No active job yet. Start a workflow first.`.
  `rerun_steps` is answered below that gate at `:830`, so every `rerun_steps` with no Job is
  refused, bare run word or not. The GUI already splits the two
  (`ui/core/chat.py:144-148`: `detect_run_command(message)` runs the dock, anything else falls
  through to its request parse).
- The words the answers are matched against do not exist: `box_numbers.py` (40 lines) holds
  `typed_numbers`, `_untyped` and `keep_typed_boxes` only, and no checked-in config in the package
  carries per-Parameter vocabulary. The pattern to copy is `common/docking_bounds.json` +
  `common/docking_bounds.py` (`CONFIG_PATH = Path(__file__).with_name(...)`, a `load_*` reader).

### Build order
Each slice is one commit, test-first, footer `Stage: 26`, with `tests/acceptance/26/` as the target.
Slice 1 comes first because slice 2 calls what it adds; slice 4 is last because it rewrites the
switch slice 3 adds a branch to.

1. **`names_parameter` and its config** (Public interface 1; A6's 14 rows). New checked-in
   `services/llm_orchestrator/parameter_words.json`: per-Parameter everyday words (`center`:
   center, centre; `box_size`: box, size) and, beside them, the centre phrases whose box word only
   qualifies the centre (`box center`, `center of the box`, their `centre` spellings). A reader in
   `box_numbers.py` beside `keep_typed_boxes`, loading it as `common/docking_bounds.py` loads its
   JSON. A Parameter's own table name always counts, written with `_` or with a space; matching is
   case-insensitive and on whole words (`\b`), so `6lu7` does not name `protein_id` and the `size`
   of a longer word does not name the box. The qualifier rule is phrase-level: the centre phrases
   are cut out of the text before the box words are looked for, which is what separates A6's
   `box center 13 22.5 5.5` and `center of the box` (box_size False) from
   `center 13 22.5 5.5, box size 20 20 20` (box_size True) — both name the centre.
   Files: `services/llm_orchestrator/parameter_words.json` (new),
   `services/llm_orchestrator/box_numbers.py`, `tests/test_box_numbers.py` (unit, mine).
   Depends on: nothing.
   Risk: too narrow and A3's "a box of 20 20 20" fails; too wide and A4 fails. Both are rows, and
   the words are in config so the owner can widen them without a code change.
2. **The clarification loop keeps only what the answer is about** (Public interface 2; EC1-EC3,
   A1-A5). In `_collect_missing_parameters_hybrid`, between the reader at `:1427-1432` and
   `update_parameters` at `:1434`: keep `current_param` always, and any other key
   `names_parameter(user_answer, key)` is true for; drop the rest. The `else` branch's "I could not
   extract a valid value" must not fire when the filter emptied a non-empty reply — the target key
   is always kept, so an emptied reply means the reader returned nothing for the target either.
   Files: `nlp_orchestrator.py`, `tests/test_nlp_orchestrator.py` (unit, mine).
   Depends on: 1.
   Guard: `test_collect_missing_parameters_hybrid_asks_for_box_directly` (editable, answers both
   keys at once) and `tests/acceptance/23/…::test_the_cli_asks_again_after_an_answer_of_y` stay
   green; the filter is in the loop, never in the four readers (A7-A9).
3. **A first request that names something goes to the workflow path** (Public interface 3; EC5,
   EC6, A10-A14, A16). One branch in `_dispatch_intent` above the active-Job gate at `:777`,
   worded as the GUI's rule: a `rerun_steps` with no active Job whose text is not
   `detect_run_command` is passed to `process_workflow(user_input, ...)` with the same arguments
   the `new_workflow` branch passes at `:757-775`. Import
   `from services.llm_orchestrator.intent import detect_run_command` (not a lazy package export;
   `ui/core/chat.py:34` imports it the same way).
   Files: `nlp_orchestrator.py`, `tests/test_session_intents.py` (unit, mine).
   Depends on: nothing (independent of 1 and 2; committed after 2 to keep the file's history in
   one line).
   Guard: `tests/characterization/8/…:192` dispatches `rerun_steps` with the text `rerun`, which
   `detect_run_command` matches, so the branch does not take it and the refusal still prints.
4. **The two fold-ins** (no exit criterion; the review judges them). `SAVE_REFUSALS[SaveBlockCode.
   RUNNING]` (`nlp_orchestrator.py:619-624`) is worded for the refusal it actually answers — a run
   in a CLI session is in the foreground, so the code means "no results from this session's run" —
   and the CLI's intent switch (`:739-852`, 13 string comparisons plus the branch slice 3 adds)
   compares `IntentName` members (`services/llm_orchestrator/intent_names.py`) instead of bare
   strings. `IntentName` is a `StrEnum`, so `intent == IntentName.HELP` holds for the string the
   recognition returns and no recorded Intent value changes.
   Files: `nlp_orchestrator.py`, `tests/test_nlp_orchestrator.py`.
   Depends on: 3.
   Guard: `tests/acceptance/10/…::test_each_front_end_words_exactly_the_five_codes` checks the five
   keys, not the texts; A15 and A16 re-run the whole recorded table after the rewrite.

### Seams the checks drive
- `names_parameter(text, name)` — called directly by A6, and by slice 2 for every non-target key.
- The hybrid loop, end to end through Stage 12's scripted `main()` (`cli`): the LLM is a
  `FakeLLMClient` fed the leak the defect recorded, the answers are typed, and the Parameters are
  read back from the Job's Revisions (`saved_parameters`). The filter has no other observable
  surface: A1-A5 see it only through what the Job keeps.
- `_dispatch_intent`, through `harness.cli_turn(..., job_active=False)`, whose `_CLI_REPLIES`
  stand-in for `process_workflow` reports reply kind `workflow` and whose `_CLI_PRINTED` marker
  `"No active job yet."` reports `needs_job` (`tests/harness/__init__.py:576-598`). Nothing in the
  branch may print the refusal before calling `process_workflow`, or the turn reports both kinds.

## Working notes
- 2026-12-28 — `/approve-stage 26 27 28`, no owner notes, no stop-after. Drift check: clean (no
  source file changed between the design commit `cba3838` and the start tag; the only changes are
  the four spec-test amendments the designs asked for, re-frozen 2026-12-28).
- 2026-12-28 — all four slices built, each test-first, its own commit:
  1. `names_parameter` + `services/llm_orchestrator/parameter_words.json` (`0582fa1`). The
     qualifier rule is phrase-level: a key's qualifier phrases are cut out of the text before its
     words are looked for, so "box center 13 22.5 5.5" and "center of the box" name the centre
     alone while "center 13 22.5 5.5, box size 20 20 20" names both. The config also carries words
     for `ligand_ids`, `protein_id`, `docking_algorithm`, `exhaustiveness`, `num_modes` and
     `co_dock`, so the filter reads more than the two box keys. `box_numbers` imports
     `workflow_definition` for the table (no cycle: that module imports `common` only), and a name
     the table does not hold is never named.
  2. The clarification filter in `_collect_missing_parameters_hybrid` (`98d58ae`), four lines in
     the loop; the four readers untouched.
  3. The first-request branch in `_dispatch_intent`, above the active-Job gate (`7f885d2`).
  4. The two fold-ins (`0c9cdcb`): the thirteen bare-string intent comparisons (fourteen with the
     new branch) became `IntentName` members, and the `running` save refusal now says a run of the
     job is going and to wait for it. The old text repeated `last_run_not_completed`'s wording and
     told the user to rerun while a run was going.
- Spec tests: 86/86 green (21 failed at the start tag, exactly the set `acceptance.md` recorded).
  Guards re-run green along the way: acceptance 8, 10, 20, 23, characterisation 8, 9, 12, 20
  (1340 checks over three runs), and `tests/test_nlp_orchestrator.py` (157).
- Next action: /close-stage 26 (the full host tier is running).
