# Stage 20 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 20`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 20`).

Amended 2026-12-28 (`/amend-acceptance 4 10 20 24`, owner), for the approved-pending design of
Stage 26 (`docs/stages/26/stage.md`, "Conflicts with frozen checks"; owner's decision of 2026-12-27
in `docs/plan.md`): with no Job active, a `rerun_steps` Intent whose text is not a bare run command
is handed to the Workflow parser instead of being refused, as the GUI already does. The recorded
Intent of every row is unchanged, so `tests/acceptance/20` needed no change (confirmed: its only
reply-kind assertions are the `new_to_gui` rows, which are `undo_revision` and `save_results`, and
the job-active chain row). In `tests/characterization/20/intent_table.json` the two rows
`dock HEM into 6LU7|no job` and `run 6lu7|no job` now record both kinds — `reply_kind: "workflow"`
(from Stage 26) and `reply_kind_before_stage_26: "needs_job"` (until then) — and A3 expects the one
the CLI gives at the time it runs, keyed on the `stage-26-start` tag, the spec gate's own definition
of "the stage has started". So the two rows stay checked, with one exact expected value at every
moment: green today, green while Stage 26 has not started, and red from the moment it is tagged
until its dispatch branch is built (which is what a frozen check should do). `run|no job`, the bare
run command, records `needs_job` alone, and a new check pins that only those two rows change.

Spec tests: `tests/acceptance/20/` (`test_stage20_intent.py`, `test_stage20_source.py`) and
`tests/characterization/20/` (`intent_table.json`, the message → (Intent, reply kind) table
recorded against `0be30e4`'s code before the stage, and `test_20_intent_table_unchanged.py`).

```
python3 -m pytest tests/acceptance/20 tests/characterization/20 -p no:cacheprovider
python3 -m pytest tests/acceptance/20 -m docker -p no:cacheprovider      # lint-imports in a throwaway container
```

## Forks these checks take
- **Fork 1 (a)**: the GUI keeps today's reply (`parse_message`) for the Intents it has no handler
  for (`state`, `help`, `end`, `search …`, `new …`, `set …`, chains). Every GUI reply kind
  `parse` in `intent_table.json` depends on it; with (b) those rows would change, with (c) the
  LLM-only rows fail A2.
- **Fork 2, accepted**: during an active Job the GUI asks the classifier for a message the
  deterministic tier misses, as the CLI does. Depending on it: A2's job-active rows only the
  classifier recognises (`review`, `show me the parameters`, `frobnicate the widget`, `what now`),
  the `llm_replies` those rows feed the GUI, and A5's two classifier rows of `new_to_gui`
  (`test_the_gui_takes_its_handler_for_an_intent_it_gets_for_the_first_time`).
  With the classifier skipped in the GUI, those rows' GUI Intent stays None and the checks fail.

## Reply kinds
What `harness.cli_turn` / `harness.gui_turn` report as `reply_kind` (`+` joins two).
- CLI (which reply `_dispatch_intent` gave): `help`, `history`, `undo`, `save`, `rerun`,
  `update`, `geometry`, `algorithm` (`algorithm+rerun` for "dock with vina"), `search`,
  `workflow` (a Workflow request: `new …`, or no Intent with no Job), `chain` (a command chain),
  `state`, `end`, `needs_job` ("No active job yet"), `not_understood` (Intent `unknown` during a
  Job), `algorithm_unknown`.
- GUI (what `ui.core.chat.submit` did): `history`, `undo`, `save` (its `run_save`), `run` (its
  `run_docking`), `geometry`, `algorithm` (`algorithm+run`), `no_llm` (no LLM set up), `parse`
  (left to `parse_message`).

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1: "A message → (Intent, reply kind) table, recorded per front end before the stage (`tests/characterization/20/`), covers at least the real-data example's ten messages and one message per deterministic rule, each with no job active and with one active" | `tests/characterization/20/test_20_intent_table_unchanged.py::test_the_table_covers_the_real_data_example_and_one_message_per_rule_in_both_states` | 24 messages × 2 Job states; every rule (state, history, end, help, undo, save, new, search, algorithm, rerun prefix, geometry, update prefix) and the ten real-data messages, each in both states |
| A2 | EC1: "both front ends give the CLI's pre-stage Intent for every row (Q3)" | `tests/acceptance/20/test_stage20_intent.py::test_both_front_ends_give_the_clis_pre_stage_intent` (all rows but the chain row); `::test_recognize_intent_gives_the_clis_pre_stage_intent_with_the_clis_llm_calls` | `cli_turn(...).intent` and `gui_turn(...).intent` equal the recorded CLI Intent; `recognize_intent` gives it with exactly the CLI's LLM calls (0 when the deterministic tier answers or no Job is active, 1 otherwise) |
| A3 | EC1: "The CLI's reply kinds are unchanged"; "the chain row checks the CLI still runs it as a chain, and the GUI's reply stays as recorded" | `tests/characterization/20/...::test_the_cli_gives_the_recorded_intent_and_reply_kind` (`rows` and `new_to_gui`); `tests/acceptance/20/test_stage20_intent.py::test_a_chain_still_runs_as_a_chain_in_the_cli` | Every row's CLI (Intent, reply kind) as recorded; `state and help` with a Job is still a `chain`. Amended 2026-12-28: the two rows that record a kind for before Stage 26 (`dock HEM into 6LU7\|no job`, `run 6lu7\|no job`) expect `needs_job` while Stage 26 has not started and `workflow` from then on; every other row has one recorded kind as before |
| A3b | How narrow Stage 26's change to this table is (amended 2026-12-28) | `tests/characterization/20/...::test_only_the_two_rerun_rows_with_no_job_record_a_reply_kind_stage_26_changes` | Exactly two rows record a second kind, both `needs_job` → `workflow`; `run` with no Job (a bare run command, `detect_run_command` true) records `needs_job` alone |
| A4 | EC1: "The GUI's reply kind is unchanged for every row whose Intent it already recognised and acts on. For an Intent it has no handler for, the reply stays `parse_message`'s (fork 1)" | `tests/characterization/20/...::test_the_gui_gives_the_recorded_reply_kind`, `::test_the_gui_without_an_llm_gives_the_recorded_reply_kind` | Every `rows` row's GUI reply kind as recorded (`parse` where the GUI has no handler, the chain row included); with no LLM set up, `no_llm` for free text, the commands as before |
| A5 | EC1: "A row whose Intent the GUI now gets for the first time (one only the classifier recognises, or one the CLI's rule order decides) takes the GUI's handler for that Intent, and the table records that expected reply" | `tests/acceptance/20/test_stage20_intent.py::test_the_gui_takes_its_handler_for_an_intent_it_gets_for_the_first_time` (`new_to_gui` in the table: `reply_kind_before` → `reply_kind_after`) | Job active, classifier: "go back to the previous revision" → `undo_revision` / `undo`, "keep these results as trial_b" → `save_results` `trial_b` / `save`. Rule order, with and without a Job: "undo protein center" → `undo_revision`, GUI `undo` (was `geometry`); "save as protein center" → `save_results` `protein`, GUI `save` (was `geometry`). Same Intent in both front ends; the CLI's reply as recorded |
| A6 | Real-data example: "for the Intents the GUI acts on, both show the same reply kind" | `tests/acceptance/20/test_stage20_intent.py::test_for_the_intents_the_gui_acts_on_both_front_ends_give_the_same_reply_kind` | With a Job active, `undo`, `save as x` and `history` give the same reply kind in both |
| A7 | Public interface: `recognize_intent`, `split_commands`, `Intent`; no underscore name in the module's `__all__`; `deterministic_intent` and `llm_split_command_sequence` public; the three GUI pre-checks in the module | `tests/acceptance/20/test_stage20_intent.py::test_split_commands_is_the_clis_splitting`, `::test_the_intent_module_exports_the_three_names_and_no_private_one`, `::test_an_intent_has_todays_shape`, `::test_deterministic_intent_is_public_and_answers_as_before`, `::test_llm_split_command_sequence_is_public_and_splits_as_before`, `::test_the_gui_pre_checks_live_in_the_intent_module` | `split_commands` gives the CLI's segments and LLM calls (8 cases: deterministic split, no split without a Job, `new …` never split, the LLM split on "then", its fallback); `Intent` is a TypedDict with required `intent`, `name` and optional `scope`, `rerun` only; `intent.detect_run_command`, `detect_protein_geometry_command`, `detect_docking_algorithm_command` answer 12 messages as today's functions do ("run" True, "run 6lu7" False, …) |
| A7b | Public interface: "with no `llm_client`, the deterministic tier alone (`None` when it does not match)" | `tests/acceptance/20/test_stage20_intent.py::test_with_no_llm_client_recognize_intent_is_the_deterministic_tier_alone`, `::test_the_gui_with_no_llm_recognises_with_the_deterministic_tier_alone` | `recognize_intent(text, llm_client=None, job_active=False/True)` equals the no-Job CLI Intent of every table message ("review" → None, "undo protein center" → `undo_revision`), with no LLM to call; the GUI with no LLM set up and a Job active gives the same Intent |
| A8 | EC2: "No product module (outside `tests/` and `evals/`) imports an underscore name from another module … No `__all__` lists an underscore name" | `tests/acceptance/20/test_stage20_source.py::test_no_module_imports_an_underscore_name_from_another_module`, `::test_no_all_lists_an_underscore_name`, `::test_the_orchestrator_package_exports_no_underscore_name` | No `from x import _name` / `import x._y` in `common`, `services`, `ui`, `ui_nice`, `installer`, `tools` or the top-level scripts (dunders and local aliases allowed); no `__all__` (literal or computed) holds an underscore name |
| A9 | EC3: "`.importlinter` has no `ignore_imports` line, and `lint-imports` passes. `tools/ratchet.py count` reports 0 import exceptions. `docs/architecture.md`'s "3 ratchet exceptions" is updated" (Q6) | `tests/acceptance/20/test_stage20_source.py::test_importlinter_has_no_ignore_imports_entry`, `::test_the_ratchet_counts_no_import_exception`, `::test_the_gui_imports_nothing_from_the_services`, `::test_the_architecture_doc_counts_no_ratchet_exception`, `::test_lint_imports_passes` (`-m docker`); and the CI `architecture` job | No entry under any `ignore_imports`; `importlinter_ignores=0`; no `ui_nice` module imports from `services`; no "N ratchet exceptions" (N ≥ 1) in the doc; `lint-imports` exits 0 with "0 broken" |
| A10 | EC4: "`nlp_orchestrator.py` and `ui/core/chat.py` both call `recognize_intent`, and neither applies an intent rule of its own" | `tests/acceptance/20/test_stage20_source.py::test_both_front_ends_call_recognize_intent`, `::test_the_cli_splits_through_split_commands`, `::test_no_front_end_applies_an_intent_rule_of_its_own` | Both call `recognize_intent`; the CLI names `split_commands`; no front end names `deterministic_intent`, `classify_session_intent`, `split_command_sequence`, `llm_split_command_sequence` (either spelling) or the geometry / algorithm detectors (`detect_run_command` is allowed: it stays the GUI's bare-run test, called from the intent module) |
| A11 | EC5: "The ADR 0001 note exists (CF-11)" | `tests/acceptance/20/test_stage20_source.py::test_adr_0001_records_flat_parts_and_the_trigger_for_slices` | The ADR names CF-11, flat parts, slices, and the three triggers (third inbound adapter, second engine, second use-case family) |
| A12 | EC6: "The characterisation tests of Stages 8, 9 and 12 stay green unchanged apart from the rewires" | Manual: `python3 -m pytest tests/characterization/8 tests/characterization/9 tests/characterization/12 tests/characterization/20 -p no:cacheprovider`, then `git diff --stat stage-20-start -- tests/characterization/8 tests/characterization/9` and `git log --format='%h %s%n%b' stage-20-start..HEAD -- tests/characterization/12 tests/acceptance/10 tests/acceptance/11 tests/acceptance/12` | All green; the first diff is empty; every commit touching the frozen folders carries `Rewire: 20` and changes only imports and the renamed names |
| A13 | Q3 Front-end parity ("the same Session command yields the same decision in the CLI and the GUI, proven by one shared suite run against both front ends") | A2 (one table run through `cli_turn` and `gui_turn`) | As A2 |

## Real-data run (performed by the owner)
CLI, against the services, with the local Ollama:
```
python3 nlp_orchestrator.py --interactive --llm-provider ollama --llm-model gemma3:4b
```
Type `Download ligand HEM and protein 6LU7, prepare and dock` first (so a Job is active), then the
ten messages in order: `review`, `show me the parameters`, `dock HEM into 6LU7`, `undo`,
`save as x`, `state`, `history`, `run 6lu7`, `set the box size to 20`, `help` (answer `n` to any
rerun question). Then the same in the GUI (http://localhost:3000, Ollama selected in Settings):
Run Docking on the same request, and the same ten messages in the chat.

Expected: for `undo`, `save as x` and `history` both front ends give the same reply kind: undo
asks which revision, save as x saves (or says why it cannot), history lists the Revisions. For
the others the CLI answers with its own command and the GUI with its parameter parse ("Got it! …"
or "Sorry, I couldn't parse that"); the GUI stays responsive while it answers `review` and
`show me the parameters` (each costs a classifier call). No log line names the Intent: the
Intent itself is checked by the table tests (A2, A5).

## Negative and edge cases
- No Job active: the CLI answers `needs_job` to every command that needs one (`undo`, `save as
  x`, `run`, `use vina`, …), while the GUI acts on undo / save / run / algorithm / geometry
  itself: recorded, unchanged (A3, A4). From Stage 26, a `rerun_steps` whose text names what to
  dock (`dock HEM into 6LU7`, `run 6lu7`) takes the Workflow path instead of the refusal; the bare
  run command `run` still refuses (A3, A3b).
- A classifier reply that is not JSON (`what now`) or says `unknown` (`frobnicate the widget`):
  Intent `unknown`; the CLI says it did not understand, the GUI parses (A2–A4).
- No LLM set up in the GUI, Job active: free text (`review`, `state`) gets the no-LLM reply, no
  classifier call is possible; the commands still work (A4, `gui_without_llm`); the Intent is
  the deterministic tier's, None for "review" (A7b).
- A message that matches two rules ("undo protein center", "save as protein center"): the CLI's
  order wins in both front ends, undo / save before geometry (A5).
- A message the deterministic tier recognises never costs an LLM call, in either front end
  (A2's LLM-call count, and each such row feeds the fake no reply, so an extra call fails).
- `new …` is never split; "and" without a recognised command after it is not split; "then"
  without a deterministic cut costs one LLM split call plus one classifier call per segment, and
  a split whose segment classifies `unknown` falls back to the whole text (A7).
- A chain during a Job stays a CLI chain (A3); the GUI parses it (A4).

## Harness needed
Added by the acceptance-author in `tests/harness/__init__.py` (they work against today's code;
the builder keeps them working through the refactor, P-1.10):
- `cli_turn(text, *, llm_replies=(), job_active) -> Turn`: the CLI's interactive loop for one
  typed message (then end of input), the LLM a `FakeLLMClient(llm_replies)`, a Job with
  `TURN_PARAMETERS` in a temp folder when `job_active`. The reply functions `_dispatch_intent`
  picks are stand-ins that record their reply kind; `intent` is what `_dispatch_intent` was given.
- `gui_turn(text, *, llm_replies=(), job_active, llm=True) -> Turn`: `ui.core.chat.submit` on a
  plain `GuiSession` (the Job Loaded with `sessions.resume_session` when `job_active`; no LLM
  when `llm` is False); `reply_kind` as in "Reply kinds".
  **The builder must re-point its Intent observation**: today it records what
  `ui.core.chat._deterministic_intent` returned; after the stage it must record what `submit`'s
  call to `recognize_intent` returned (None when `submit` made none).
- `Turn(intent, reply_kind, output)`, `TURN_JOB_ID`, `TURN_PARAMETERS`.

## Rewires expected (P-1.10, footer `Rewire: 20`)
Imports and renames only, for `_llm_split_command_sequence` → `llm_split_command_sequence` and
`_deterministic_intent` → `deterministic_intent`:
- `tests/acceptance/11/test_stage11_fallbacks.py`: the import from `services.llm_orchestrator`
  (line 33), the `FALLBACKS` key and calls (lines 84, 122).
- `tests/acceptance/12/test_stage12_llm_replies.py`: the import (line 36), the key and call
  (lines 295–297).
- `tests/acceptance/12/test_stage12_parsing_rules.py`: the import (line 17), calls (lines 68, 75).
- `tests/characterization/12/test_12_parsers_unchanged.py`: the import (line 16), calls (lines
  94, 124, 131); and its import of `detect_docking_algorithm_command`,
  `detect_protein_geometry_command`, `detect_run_command` from `workflow_llm_parser`, which
  follows them into `intent.py` unless `workflow_llm_parser` keeps the names.
- If `classify_session_intent`, `split_command_sequence` or the other functions those files import
  from `services.llm_orchestrator` move, the package keeps exporting them or the imports follow.
- `tests/acceptance/10/test_stage10_source.py::test_the_cli_imports_no_private_name_but_the_two_allowed`
  needs none: its subset check passes with no private import.

## Conflicts with frozen checks
- Resolved by the 2026-12-28 amendment: Stage 26 turns the recorded CLI reply kind of
  `dock HEM into 6LU7|no job` and `run 6lu7|no job` from `needs_job` into `workflow`. Both rows now
  record both kinds and A3 expects the one that holds while the `stage-26-start` tag is absent or
  present, so no check has to be deleted and no row stops being checked. Stage 26's own frozen
  checks read this table and agree with the amended values: `tests/acceptance/26/…
  ::test_with_no_job_only_a_rerun_that_names_something_changes` already expects `workflow` for
  exactly the rows whose text is not a bare run command, and
  `::test_an_intent_with_a_job_active_answers_exactly_as_recorded` reads the job-active rows, which
  did not change. Neither reads `reply_kind_before_stage_26`, and `cli.reply_kind` keeps its name
  and type, so the new key breaks nothing.
- Checked, no conflict: `tests/characterization/8/test_8_cli_dispatch_rerun_save_unchanged.py
  ::test_job_commands_without_a_job_ask_for_a_workflow_first` dispatches its `rerun_steps` row with
  the text `rerun`, and `detect_run_command("rerun")` is true (verified by running it), so Stage 26
  leaves that row refusing. No amendment of Stage 8 is needed.
- Constraints the builder works within (not contradictions):
  - Stage 10 `test_the_cli_defines_only_what_the_design_lists` (`CLI_MAY_DEFINE`): the CLI adapter
    can define no new function; and `test_the_cli_has_at_most_1760_lines` (the CLI has 1755).
  - Stage 10 `test_the_ratchet_holds_no_exception_but_the_four`, Stage 11
    `test_the_ratchet_lost_the_ollama_line`: subset checks, which an empty list passes.
  - Stage 9's `session_driver.py` calls `cli._dispatch_intent` and `cli._run_command_chain`
    directly; both stay.
  - Not frozen, but affected: `tests/test_nlp_orchestrator.py` patches `cli._deterministic_intent`
    and `cli._llm_split_command_sequence`; `tests/test_session_intents.py`,
    `tests/test_save_bundle.py`, `tests/test_llm_replies.py` import the old names; GUI unit
    tests that send free text during an active Job with one fake LLM reply now meet a classifier
    call first (fork 2).

## Gaps in the stage design
Raised while writing these checks; all resolved in the stage file's Design before approval:
1. Resolved (EC1): a row whose Intent the GUI gets for the first time (classifier-only, or decided
   by the CLI's rule order) takes the GUI's handler; the table records it (`new_to_gui`), A5.
2. Resolved (public interface, EC4): `detect_run_command` moves into the intent module and stays
   the GUI's bare-run test; A10 allows it, A7 checks it lives in the module.
3. Resolved (public interface): the CLI's rule order in both front ends; "undo protein center"
   and "save as protein center" are pinned in A5.
4. Resolved (EC1): the chain row checks the CLI still chains and the GUI's reply as recorded; it
   is left out of A2's Intent equality.
5. Resolved (public interface): `recognize_intent` with no `llm_client` is the deterministic tier
   alone, None on no match; A7b.
6. Resolved (real-data example): no log line names the Intent; the table tests check it.
7. Recorded as a risk in the stage file: the GUI's classifier call must not block NiceGUI's event
   loop. No check here measures it (the checks stop at `ui.core.chat.submit`); the real-data run
   asks the owner to watch for it.
8. Resolved (EC2): product modules only; A8 scans `common`, `services`, `ui`, `ui_nice`,
   `installer`, `tools` and the top-level scripts.
9. Open, minor: where `ui.core` re-exports `NO_LLM_PROVIDER`, `SAVED_RESULTS_DIRNAME` and the
   request parser is not pinned; A9 checks the promise behind it (`ui_nice` imports nothing from
   `services`).

## Not covered
- The GUI's reply text and the NiceGUI page (the drawer's threading, the rendered chat): the
  checks stop at `ui.core.chat.submit`'s decision; the GUI tier's existing tests cover the page.
- What each reply does (a rerun's Steps, a save's bundle, an undo's Revision): Stages 8 and 9
  pin those through the same dispatch, which this stage does not change.
- The live classifier: every LLM reply is a fixed `FakeLLMClient` reply; the real-data run is the
  only check with Ollama.
- `lint-imports` on the host (not installed): A9's docker-tier test and the CI `architecture` job.
- Mutation testing of the moved intent functions (at close, per the stage file).
- A copy of the repository that git cannot read (no git binary, or no work tree): A3 cannot tell
  whether Stage 26 has started there and expects the table's `reply_kind` (`workflow`) for the two
  rows, so those two cases are red in such a copy until Stage 26 is built. Every documented host-tier
  run has git and the tags (the Windows work tree, the Linux `git clone` in `docs/DOCKER_DEPLOYMENT.md`,
  CI's `fetch-depth: 0`), and only the host tier runs `tests/characterization/20`.
