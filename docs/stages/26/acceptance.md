# Stage 26 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 26`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 26`).

Files (`tests/acceptance/26/`):
- `stage26_support.py`: helpers. Stage 12's scripted `main()` (`cli`, which wires the CLI's Tool
  services through `harness.cli_tools` and feeds its LLM a `FakeLLMClient`), the deterministic
  wording of the clarification questions (`DOWN`: an LLM that cannot word one), the CLI's no-Job
  refusal and its confirmation question, and characterisation 20's recorded Intent table, read as
  data.
- `test_stage26_clarification.py`: EC1, EC2 (both its sentences, the second with the wording the
  centre question itself uses), EC3, EC4 and the Public interface's `names_parameter`.
- `test_stage26_first_request.py`: EC5, EC6, EC7, and the GUI half of the parity row (Q3).

Run (host): `python3 -m pytest tests/acceptance/26 -p no:cacheprovider`. Nothing here needs a
service image, a socket or Docker.

Tests per exit criterion: EC1 2 · EC2 3 · EC3 2 (one shared with EC1) · EC4 9 · EC5 2 + the
no-Job half of the table row · EC6 6 + the same table row · EC7 24 · Public interface
(`names_parameter`) 14 · Q3 1. That is 86 host tests.

Before the build (checked 2026-12-27 at `06ca9a6` with `PLAYBOOK_RUN_ALL_SPECS=1`), 21 failed and
65 passed. The failures are the two recorded defects and the new helper: both EC1 rows (the answer
to the centre question sets the box size too, and the answer to the box question overwrites the
centre), EC2's echo row (an answer that repeats the question's own "docking box center" sets the
box size as well), the fourteen `names_parameter` rows (the function does not exist yet), EC5's two
rows, and the two no-Job `rerun_steps` rows of the table. The 65 that pass are guards the stage
must not break: EC2's two positive rows, EC3, EC4, EC6, EC7 and the GUI parity row.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 "Asked for one parameter, answered with one value, only that parameter changes … the recorded defect, as a regression test" | `test_stage26_clarification.py::test_an_answer_to_the_center_question_leaves_the_box_size_unset` | The request gives no box. The loop asks for the centre; answered `13 22.5 5.5` (the reply naming `center` **and** `box_size` as the defect report recorded), the next question asks for the box size. Answered `20 20 20`, the Job's Parameters hold `center == [13.0, 22.5, 5.5]` and `box_size == [20.0, 20.0, 20.0]`. |
| A2 | EC1, the same leak the other way round, and EC3 "The target key is never filtered" | `::test_an_answer_to_the_box_question_leaves_the_center_as_it_was` | The request gives the centre only. Asked for the box size and answered `20 20 20` (the reply naming `box_size` and `center`), the Job keeps `center == [13.0, 22.5, 5.5]` and takes `box_size == [20.0, 20.0, 20.0]`. |
| A3 | EC2 "An answer that names both keys still sets both … each to its own numbers" | `::test_an_answer_that_names_both_keys_sets_each_to_its_own_numbers` (`center 13 22.5 5.5, box size 20 20 20`; `13 22.5 5.5 and a box of 20 20 20`) | No further question is asked (the next prompt is the confirmation), and the Job's Parameters are `center == [13.0, 22.5, 5.5]`, `box_size == [20.0, 20.0, 20.0]`. The second answer names the box by its everyday word alone. |
| A4 | EC2 "An answer whose box word only qualifies the centre (`box center 13 22.5 5.5`, the wording the centre question itself uses) sets the centre alone" | `::test_an_answer_that_echoes_the_center_question_sets_the_center_alone` | The question asked is worded "docking box center", so the answer echoes it. It sets `center == [13.0, 22.5, 5.5]` only: the next question asks for the box size, and `box_size` is the `[20.0, 20.0, 20.0]` answered there. With A3's first answer (`center 13 22.5 5.5, box size 20 20 20`) still setting both, the clause cannot be met by ignoring the box in every answer that names the centre. |
| A5 | EC3 "`6lu7` answered to the `protein_id` question sets `protein_id`" | `::test_the_key_the_loop_asked_for_is_set_by_an_answer_that_names_no_key` | The request gives no protein. Asked for the protein and answered `6lu7` (an answer naming no Parameter), the Job's `protein_id` is `6lu7`, no further question is asked, and the box the request typed is untouched. |
| A6 | Public interface 1: `names_parameter(text, name) -> bool`, "its table name or one of its everyday words", and "a box word that only qualifies the centre does not name the box size" | `::test_names_parameter_reads_a_keys_table_name_and_its_everyday_words` (14 rows) | True for `center`/`centre`/`Center` against `center`, for `box`/`size`/`box size` against `box_size`, and for a table name written out (`protein_id`). False for a bare `13 22.5 5.5` against either box key, for `6lu7` against `protein_id`, and for `box center 13 22.5 5.5` and `center of the box` against `box_size` — both of which do name `center`. |
| A7 | EC4 "the filter … **not** in `extract_updates_with_llm` or `_read_parameters`" (Public interface 2) | `::test_the_update_reader_still_returns_a_key_the_answer_does_not_name` | Asked for the centre and answered `13 22.5 5.5`, the reader returns `center` **and** the `box_size` of the reply, both as read. |
| A8 | EC4 "`extract_updates_with_llm` still returns a non-target key the answer names" | `::test_a_reader_still_returns_a_non_target_key_the_answer_names` (4 readers) | Each of the four LLM readers returns `center` and `box_size` for an answer that names both. |
| A9 | EC4 "and still drops a key the parameter table does not hold" | `::test_a_reader_still_drops_a_key_the_parameter_table_does_not_hold` (4 readers) | `{"seed": 42, "remove_waters": True}` reads as `{"remove_waters": True}` (`seed` is not in the parameter table). |
| A10 | EC5 "In `-i` mode with no Job, `dock MK1 into 1HSG with center 13 22.5 5.5 and box size 20 20 20` starts a Job and reaches the Execute prompt; `No active job yet. Start a workflow first.` is not printed" | `test_stage26_first_request.py::test_a_first_request_that_starts_with_dock_starts_a_job` | Typed as the first line of `--interactive`, the request is parsed, the confirmation question is asked, and the Job's Parameters are `1HSG`, `[13.0, 22.5, 5.5]` and `[20.0, 20.0, 20.0]`. The refusal is nowhere in what was printed. |
| A11 | EC5 at the dispatch, and Scope "The intent regex does not change" | `::test_the_cli_hands_a_first_dock_request_to_the_workflow_path` | `harness.cli_turn(…, job_active=False)` gives Intent `{"intent": "rerun_steps", "name": None}` and reply kind `workflow`, and prints no refusal. |
| A12 | Q3 front-end parity (the rule the CLI takes over is the GUI's) | `::test_the_gui_leaves_the_same_first_request_to_its_parse` | `harness.gui_turn(…, job_active=False)` leaves the same message to its request parse (reply kind `parse`) and refuses nothing. |
| A13 | EC6 "A bare run word with no Job still refuses: `run`, `rerun`, `start docking` print the refusal and make no Job" | `::test_a_bare_run_word_with_no_job_is_refused_and_makes_no_job` (3 words) | Each word typed as the first line of `--interactive` prints `No active job yet. Start a workflow first.` and leaves no Job folder under the output folder. |
| A14 | EC6 at the dispatch | `::test_a_bare_run_word_with_no_job_still_answers_needs_job` (3 words) | Each word's reply kind is `needs_job`. |
| A15 | EC7 "With a Job active, every intent answer and reply kind of the recorded intent table is unchanged" | `::test_an_intent_with_a_job_active_answers_exactly_as_recorded` (the 24 job-active rows of `tests/characterization/20/intent_table.json`) | Each row's `(Intent, reply kind)` is what the table records. |
| A16 | EC5 and EC6 over the whole table: only the recorded rows this stage changes change | `::test_with_no_job_only_a_rerun_that_names_something_changes` (the 24 no-Job rows) | Every row's Intent is unchanged. The reply kind is the recorded one, except a `rerun_steps` whose text is not `detect_run_command` (`dock HEM into 6LU7`, `run 6lu7`), which is `workflow`. |
| A17 | Q3 front-end parity | A12, A15, A16 | The message the GUI parses and the CLI refused is now parsed by both; with a Job active neither front end's answer moves. |

## Real-data run (performed by the owner)

The stage file's example, in Git Bash at the repository root, against a throwaway stack with the
local Ollama (`gemma3:4b`):

```
./docker_build.sh --tag s26 --test
python3 tools/stack_harness.py up --tag s26          # prints dockingtest-<id>
MSYS_NO_PATHCONV=1 docker compose -p dockingtest-<id> -f docker-compose.yml -f docker/compose.harness.yml \
  run --rm -it -e LLM_PROVIDER=ollama -e LLM_MODEL=gemma3:4b -e LLM_ENDPOINT=http://host.docker.internal:11434 \
  script-runner python nlp_orchestrator.py --interactive
python3 tools/stack_harness.py down --project dockingtest-<id>
```

(The compose flags follow `tools/stack_harness.py`'s own calls, as Stage 23's page records them;
adjust them to the harness's printout if they differ.)

Expected, in two sessions:
1. First line `dock MK1 into 1HSG with center 13 22.5 5.5 and box size 20 20 20`: no refusal, a Job
   is made, the summary shows `Docking Center: [13.0, 22.5, 5.5]` and `Box Size: [20.0, 20.0, 20.0]`;
   answer `y` and the dock runs.
2. First line `Download 1HSG and MK1, prepare and dock`, then `13 22.5 5.5` to the centre question:
   the summary shows that centre, and the next question asks for the box size.

## Negative and edge cases
- The leak in both directions: an answer to the centre question that the LLM reads as a box as well
  (A1), and an answer to the box question that it reads as a centre as well (A2).
- An answer that names no Parameter at all (`6lu7`, `13 22.5 5.5`) still sets the key that was asked
  for (A1, A2, A5).
- An answer that names the other key by its everyday word only (`a box of 20 20 20`) still sets it
  (A3, A6).
- An answer that echoes the question's own "docking box center", so its box word only qualifies the
  centre (A4, A6).
- A key the parameter table does not hold stays dropped, in all four readers (A9).
- A bare run word (`run`, `rerun`, `start docking`) with no Job: refused, and no Job folder is
  written (A13, A14).
- Every other recorded message with no Job keeps its answer, including the `unknown` and chain rows
  (A16).

## Harness needed
None. The checks use `harness.cli_turn`, `harness.gui_turn` and (through Stage 12's `cli`)
`harness.cli_tools`, all of which exist. `tests/characterization/20/intent_table.json` is read as
data, never written.

## Gaps in the stage design (proposed rewordings)
1. **EC1, "`box_size` still missing".** The parser's missing list is not a public interface these
   checks read; A1 observes it as "the loop asks for the box size next, and the Job's Parameters
   take the number answered to that question". Proposed: "… leaves `center == [13.0, 22.5, 5.5]`
   and asks for the box size next".
2. **EC4, "the four update readers".** The design does not name them. The checks use Stage 23's
   four: `parse_workflow_with_llm`, `parse_followup_with_llm`, `extract_updates_with_llm` and
   `extract_updates_from_command_with_llm` (a move or rename is a rewire).
3. **EC5, "reaches the Execute prompt".** A10 answers `n` there, so nothing docks: it checks that
   the confirmation was asked and that the Job holds the Parameters the request gave. That the dock
   then runs is the real-data run's step 1.
4. **EC7's scope.** Read as the CLI's column of the recorded table (the stage changes the CLI's
   dispatch only). The GUI's column stays characterisation 20's; A12 covers the GUI side of the one
   row this stage moves.
5. **The fold-ins have no exit criterion, so no check here:** `SAVE_REFUSALS[SaveBlockCode.RUNNING]`'s
   text (R10-26..30) and the bare strings in the CLI's intent switch (R8-21/R13). Proposed EC for the
   first, if the owner wants it checked: "the CLI's refusal of a save while a run is going says that
   a run is going". The second is a standards fix the review judges.

## Conflicts with frozen checks
- **Confirmed: `tests/characterization/20/intent_table.json`.** The rows
  `dock HEM into 6LU7|no job` and `run 6lu7|no job` record `reply_kind: "needs_job"`; both become
  `workflow`, so `test_20_intent_table_unchanged.py::test_the_cli_gives_the_recorded_intent_and_reply_kind`
  fails for those two ids. The recorded **Intent** does not change. Needs `/amend-acceptance 20`
  before `/approve-stage`. A16 holds the new answers, so the two sets agree once the table is
  amended.
- **`tests/characterization/8/test_8_cli_dispatch_rerun_save_unchanged.py:192` is unaffected.**
  That row (`test_job_commands_without_a_job_ask_for_a_workflow_first`) dispatches `rerun_steps`
  with the text `rerun`, and `detect_run_command("rerun")` is True, so the new branch does not take
  it and the refusal still prints. Its other three rows are `update_parameters`, `save_results` and
  `undo_revision`, which the new branch never sees. No amendment.
- **`tests/acceptance/20` stays green.** Its table rows assert Intents, not CLI reply kinds
  (`test_both_front_ends_give_the_clis_pre_stage_intent`,
  `test_recognize_intent_gives_the_clis_pre_stage_intent_with_the_clis_llm_calls`), and the
  `new_to_gui` rows it does assert reply kinds for hold no `rerun_steps`.
- **No frozen check pins the leak EC1 removes.** The hybrid loop's only frozen end-to-end row is
  `tests/acceptance/23/test_stage23_parameters.py::test_the_cli_asks_again_after_an_answer_of_y`,
  whose answer is `y` and whose reply is dropped by the box rule before the new filter sees it.
- **Nothing editable breaks.** No test in `tests/test_nlp_orchestrator.py` or
  `tests/test_session_intents.py` dispatches a `rerun_steps` that is not a bare run command with no
  active Job (checked by reading, 2026-12-27);
  `test_collect_missing_parameters_hybrid_asks_for_box_directly` answers both keys at once, which
  A3 keeps working.
- **Duplication, not conflict.** A9 restates Stage 23's A19 for one key and A15 restates
  characterisation 20's job-active rows. EC4 and EC7 ask for both, and keeping them here means the
  amendment to characterisation 20 cannot quietly move a job-active row.

## Not covered
- That the per-key words live in **checked-in config** rather than in a constant beside the
  function. No check can tell the two apart (as with Stage 23's upload limits); the review checks it.
- Whether a real small model's answer to the centre question names the box in words. Only the
  real-data run shows that.
- The legacy clarification loop (out of scope: it sets one key per branch).
- The GUI's own clarification: it has no hybrid loop, so EC1-EC4 have no GUI half.
- That the filter leaves the Job's Revision sources and history as they were: A1-A5 read the latest
  Parameters only.
- Mutation strength of the new filter and the new branch. That is measured at close and in R14.
