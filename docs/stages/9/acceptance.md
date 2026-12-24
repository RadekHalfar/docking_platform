# Stage 9 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 9`.

Amended 2026-12-24 (`/amend-acceptance 9`, owner), for the approved-pending design of Stage 23
(`docs/stages/23/stage.md`): the one rerun rule (EC1, R10-12/R10-16), the GUI's words (EC7, R10-18),
`read_change` (the public interface) and one run at a time (EC2, R9-7). What changed:
- **The interrupted run of EC6/EC7** (the `interrupted_job` fixture) is now the Rerun a changed
  `protein_id` plans, interrupted at the protein's preparation, because a bare `rerun` with nothing
  changed plans nothing under the one rerun rule. Starting that Rerun consumes the pending change
  and interrupting it does not put it back, so the Job has nothing pending, as EC7 says ("with no
  Parameters change"), and the replan can come only from the un-ended run. A "killed" copy of the
  folder leaves lock files out: a live run's lock dies with its process (Stage 23 fork 2).
- **The CLI's bare rerun with nothing changed** (characterisation 9) now says there is nothing to
  rerun and calls no Tool, as the GUI does; a first run that failed or was stopped at the dock is
  resumed from the dock in both front ends; "dock with vina" typed again with nothing pending says
  "already" and calls no Tool, and still redocks a pending change (Stage 23's gap 2).
- **The GUI's save refusal** calls the stored Job a "Job" (`GUI_RUNNING`), compared with the case of
  that one word left free. The CLI's text already says "job".
- **EC2's one remaining `CORE_PARAMS` use** in `nlp_orchestrator.py` is gone: the CLI holds none.
- **`CliDriver.change`** (`tests/characterization/9/session_driver.py`, used by Stages 10, 12 and 23
  too) scripts the LLM's reply with `FakeLLMClient` instead of patching
  `extract_updates_from_command_with_llm`, which Stage 23 retargets to `read_change(user_input, *,
  llm, current) -> ParameterChange`. Its command text names every value it asks for, so the box-number
  rule (R9-14) keeps them. The driver's public surface (`start`, `open`, `dispatch`, `change`,
  `rerun`, `plan`, `decline`, `undo`, `save`, `planned`, `pending`, `DRIVERS`) is unchanged.
- **One run at a time (EC2/R9-7)** contradicts no Stage 9 row: the second Session of A8 only saves,
  and both interrupted-run rows rely on an interrupted run freeing the Job at once, which Stage 23
  promises (its EC2 and fork 2).
No check's ID changed, and no exit criterion lost a check.

Before the build (run 2026-12-24 at the amendment's commit: `python3 -m pytest tests/acceptance/9
tests/characterization/9 -q -p no:cacheprovider` → 16 failed, 214 passed), the failures are only
these, each for the behaviour Stage 23 changes:
- the GUI save refusal's one word, in the five rows that read it (`test_a_save_after_an_interrupted_run_is_refused[gui-*]`,
  `test_an_interrupted_rerun_of_a_change_is_refused_as_running_then_redone[gui]`,
  `test_a_save_from_a_second_session_during_a_run_is_refused[gui]`,
  `test_a_first_run_that_was_interrupted_can_be_run_again`);
- the CLI's `CORE_PARAMS` fallback: `test_the_cli_does_not_use_core_params`,
  `test_the_steps_of_an_interrupted_run_are_planned_again_and_then_it_can_be_saved[cli-*]` (it plans
  `prepare_ligands`, which that run was not asked for), characterisation's
  `test_rerun_with_nothing_changed_the_cli_has_nothing_to_rerun`,
  `test_rerun_after_a_first_run_that_did_not_complete[cli-*]` and
  `test_dock_with_vina_docks_then_says_already_vina_but_still_runs_a_pending_change` (it reruns
  instead of stopping at "already Vina").
Every other row of both folders passes on today's code, the amended fixture included.

Amended 2026-12-14 (`/amend-acceptance 9`, owner): construction moves into `tests/harness/` so
the checks survive Stage 13 with only the harness changed (see "Harness needed"). Every run's
orchestrator (`session_driver.make_orchestrator`, used by both drivers and by
`test_stage9_run_record.py`) is the real orchestrator built by `harness.orchestrator` on the Tool
fake `session_driver.FakeTools`, which now has the tool-call port's shape (`call(service, tool,
arguments, *, timeout=300)`, `healthy()`) instead of being set as the orchestrator's tool-call
method. No check's meaning, ID or expected value changed.

Spec-test folders: `tests/acceptance/9/` (119 host checks in three files plus `stage9_support.py`)
and `tests/characterization/9/` (111 checks, both front ends through `session_driver.py`; all pass on
today's code apart from the three rows the 2026-12-24 amendment retargeted to the one rerun rule, and
the GUI save refusal's one word). No port contract suite (no port changes) and no eval set. Everything runs in the host
tier: `python3 -m pytest tests/acceptance/9 tests/characterization/9 -p no:cacheprovider` (about 2
minutes).

File names below are in `tests/acceptance/9/` unless they say otherwise.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 Record: `running` before the first tool call, then its ending, one run per call, none without a state manager | `test_stage9_run_record.py`, "EC1" section | The record seen from inside the first tool call is `running`; after the run every field has its value; a second call appends run 2 with its own Steps and Revision; the Revisions are unchanged |
| A2 | EC1, fail closed (design) | same section: `..._could_not_be_written_stays_running`, `..._cannot_be_recorded_does_not_run` | Results not written: the run stays `running`. Record not writable: the run fails and calls no tool |
| A3 | EC2 One answer | every rule check asserts `parameters_ran() is not pending_parameters()`; `test_stage9_source_and_docs.py`, "EC2" | No `CORE_PARAMS` in `ui/`, `ui_nice/` or `nlp_orchestrator.py` (`test_the_cli_does_not_use_core_params`: EC2's "every Step" exception goes with the one rerun rule) |
| A4 | EC3 Exact Load | `test_stage9_sessions.py`, "EC3" | Nothing changed: "nothing to redock". Cancelled plan for `center`: exactly `{center}`, dock + visualize |
| A5 | EC4 Exact undo, both front ends | `test_stage9_sessions.py`, "EC4" | The change ran: `{center}`. It never ran: nothing pending, the new text, the save works |
| A6 | EC15 Changed back, both front ends (Goal check 2) | `test_a_change_set_back_...` in both files | Nothing pending, the save works |
| A7 | EC5 A run that did not complete still counts | `test_stage9_sessions.py`, "EC5"; `test_stage9_run_record.py`, "The rule" | `undo A` leaves `{protein_id}`; the Rerun runs the protein's Steps; then a save works |
| A8 | EC6 Save gate (a) interrupted, (b) second Session | `test_stage9_sessions.py`, "EC6 and EC7" | `SaveBlock("last_run_not_completed", status="running")`, the exact texts (the GUI's says "job"), no bundle; codes and order as designed. The interrupted run is a `protein_id` Rerun stopped at the protein's preparation, and nothing is pending afterwards, so only the un-ended run can refuse |
| A9 | EC7 An interrupted run can be redone | same section | Both front ends plan the interrupted run's own Steps from the protein's preparation on, and no Step that run was not asked for (`_plans_the_rest_of`, so a builder that resumes exactly from that Step passes too); after it completes the save works. A dock-only change still plans that preparation, which only the un-ended run can put there. For a Job whose *first* run was interrupted at the dock, the plan holds the dock and the visualization, in Workflow order |
| A10 | EC8 Old Jobs, rollback | both files, "EC8"; every `unrecorded` row of `tests/characterization/9` | `CORE_PARAMS` while no Step followed the latest Parameters, else nothing; the same after deleting the record |
| A11 | EC9 A record an older build ran past | `test_stage9_run_record.py`, "EC9" | Stale after an unrecorded Step; not after a change, an undo, or the Steps of a run in progress; the next run ends it |
| A12 | EC10 Damaged record | both files, "EC10" | Eight kinds of damage: no exception, EC8's answer, save refused with status None, `steps_to_redo()` is every Step. Both front ends plan every Step, with and without a change; that run is run 1 and saving works |
| A13 | EC11 R3-19 | `test_stage9_source_and_docs.py`, "EC11"; `tests/acceptance/8/test_stage8_discard.py` unamended | `open_existing` is None and writes nothing; a folder with a record is kept; the file names are gone from the two modules' code |
| A14 | EC12 Characterisation | `python3 -m pytest tests/characterization/9 -p no:cacheprovider` | Green before and after, apart from the three rows amended for the one rerun rule (`test_rerun_with_nothing_changed_the_cli_has_nothing_to_rerun`, `test_rerun_after_a_first_run_that_did_not_complete`, `test_dock_with_vina_docks_then_says_already_vina_but_still_runs_a_pending_change`), which pin the agreed rule and are green only after Stage 23 |
| A15 | EC13 Contract page, glossary | `test_stage9_source_and_docs.py`, "EC13" | Writer, readers, every field and status named; the page's one example is read by `list_runs`; **Run record** defined |
| A16 | EC14 | Manual at close: `lint-imports` in its container, `python3 tools/ratchet.py check --base stage-9-start`, then the host tier | No new exception; every earlier spec test green |
| A17 | Q2 State integrity: no Pose labelled with Parameters that did not produce it | A7, A8 and `test_a_parameters_change_during_a_run_is_in_the_record` | Each such case refuses the save until a Rerun |

## Harness needed

Added by `/amend-acceptance 9` (2026-12-14). The checks use the functions of
`docs/stages/13/stage.md` ("Harness functions" and "Harness for the migration") as written, and
import nothing Stage 13 adds or removes (no `call_mcp_tool`, no `orchestrator.services`, no
`call_tool`, no port class, fake or adapter). Used, and the behaviour the checks rely on:

- `harness.orchestrator(root: Path, tools: ToolServices, **kwargs) -> WorkflowOrchestrator`,
  called as `harness.orchestrator(output_base, FakeTools(), verbosity=VERBOSITY_LOW,
  on_message=<a function that drops the message>)` by `session_driver.make_orchestrator` (every
  run of both drivers, the CLI driver's own orchestrator, and `test_stage9_run_record.py`'s
  `_execute`). The checks rely on:
  - the result is the real `WorkflowOrchestrator` with `output_base` = *root* and the keyword
    arguments passed through; its `execute_workflow` and the CLI's dispatch run unchanged
    (the CLI driver replaces `execute_workflow` on the instance it gets, as before);
  - every Tool call of a run, and the CLI's ligand search, reaches `tools.call(service, tool,
    arguments, timeout=...)` with the Tool's name and the arguments the orchestrator built, and
    the returned dict is the Tool's result, unchanged;
  - an exception raised inside `tools.call` reaches the orchestrator unchanged: a `RuntimeError`
    ("the tool service is down") fails the run with that text, a `KeyboardInterrupt` propagates
    out of `execute_workflow` (A2, A8, A9, A12 and the characterisation's failed and interrupted
    rows);
  - building it writes nothing under *root* and calls no Tool and no health check.
- `harness.SERVICE_NAMES: tuple[str, ...]`: the four service names, used by
  `FakeTools.healthy()` (one `True` per name). No check calls `healthy()` today; it is there so
  the fake has the port's whole shape.

Not used: `harness.bridge` (the GUI driver passes its own bridge factory, `_InlineBridge`, to
`run_control`, and builds no `OrchestratorBridge`) and `harness.cli_tools` (no check runs the
CLI's `main()`; the CLI driver calls `_dispatch_intent` and `_run_command_chain` with the
orchestrator above). No function the design lacks.

No harness function is needed for the 2026-12-24 amendment: `CliDriver.change` scripts the reply with
the product's own `services.llm_orchestrator.llm_fake.FakeLLMClient`, which the drivers now hand to
`nlp_orchestrator._dispatch_intent` in place of the `Mock()` for that one command.

`FakeTools` keeps a `__call__(service_url, tool_name, arguments, **kwargs)` with the old
tool-call signature and the same behaviour as `call`, only because Stages 11
(`test_stage11_swap_and_source`) and 12 (`stage12_support`) still patch the orchestrator's
tool-call method to call it; their amendments remove that use, and `__call__` can go with the
last of them.

## Real-data run (performed by the owner)
The stage file's "Real-data example", in the GUI on the stack built from this stage. Step 3 runs on a
throwaway stack (`python3 tools/stack_harness.py up --tag <tag>`, later `down --project <name>`).

```
1. Load job_20261001_084546_3747f6. Run Docking. Cancel the plan.
2. New Session: dock a new Job. Change the box centre, Run Docking, Confirm redock, wait until it
   completes. In the chat: undo 1. Run Docking. Cancel the plan. In the chat: show history, then
   undo <the second centre's revision>. Run Docking. In the chat: save results as second
3. On the throwaway stack: dock a Job to the end, change the box centre, Run Docking, Confirm redock,
   and restart the GUI container while it docks. Load the Job. In the chat: save results as during.
   Once the interrupted dock has ended in moldina-runner (which refuses a second dock in the same
   folder until then): Run Docking, Confirm redock, wait until it completes, save results as after
```
Expected:
- 1: it loads, and the plan is all five Steps, as today.
- 2: after `undo 1` the plan is dock + visualize only. After the second undo: "The results come from
  these parameters — nothing to rerun.", Run Docking says there is nothing to redock, and the save works.
- 3: the first save is refused ("A run of this session has not finished …") and writes no folder in
  `saved_results/`; Run Docking plans the Steps again; after it completes, the save works.

## Negative and edge cases
- A run recorded as `running` that a later run followed → only the latest run decides.
- The Parameters changed by another front end during a run → that key is pending after the run completes.
- A recorded Revision whose checkpoint is damaged or missing → EC8's answer, no exception.
- The first run of a Job is interrupted → save refused as `running`; the Steps from the one that did
  not complete are planned (Stage 23 EC1 allows the earlier ones too).
- A dock-only change after a Rerun interrupted at the protein's preparation → that preparation is
  still planned.
- A Job run by the CLI and loaded in the GUI → the GUI sees the same pending change.
- No Parameters ever checkpointed → the run lists no Revision; nothing is pending.

## Conflicts with frozen checks
Found while amending for Stage 23 (2026-12-24); each is for the owner to decide at approval.
- **The save-refusal texts and "one table of refusal messages" (R10-43).** Stage 23's Scope asks for
  one table of save-refusal messages but states no exit criterion for it. If that table makes the
  CLI's and the GUI's texts equal, `CLI_RUNNING` and `GUI_RUNNING` here (and Stage 8's
  `test_stage8_save_gate.py::_gui_text`) conflict, because each pins its front end's own wording.
  This amendment changed only the one banned word ("session" → "job"); making the two texts equal
  would need another `/amend-acceptance 9` (and 8).
- **The exact plan after an interrupted run.** Stage 9 EC7 says "both front ends plan the interrupted
  run's Steps again"; Stage 23 EC1 says "Steps *k*..5 included", and Stage 23's own rows accept
  either. A9's rows therefore assert the band both readings satisfy (`_plans_the_rest_of`: every Step
  of that run from the one that did not complete on, nothing it was not asked for, Workflow order),
  so a builder who plans *only* *k*..5 passes and EC7's "its Steps again" is no longer pinned exactly.

## Not covered
- A process really killed: the checks use the Job folder as it is mid-run, which is what a kill
  leaves. The real interruption is step 3 of the real-data run.
- A failure writing the run's *end* (the other fail-closed write): no black-box way to fail only it.
- NiceGUI's drawing of the refusal, and the caption that refreshes only on its own client's changes.
- Both front ends writing the record at the same instant, and two uids writing it (the design reuses
  the manifest's lock and atomic write, which Stage 6 checks).
- A save already copying when another front end's run starts, and two overlapping runs (the design's Risks).
- A second Session's in-memory pending set after another front end ran the change, and the dock plan
  the GUI stages for a value set back (both under the design's Risks, not promised).
- A pending change that survives the Rerun it planned: starting the Rerun consumes it, and an
  interruption does not put it back (only an `undo` re-creates it, A7). A8 and A9 therefore pin an
  interrupted run with nothing pending; what is pending *after* an interrupted Rerun is A7's row.
- The run lock itself (which file holds it, and two live runs): Stage 23's EC2. A9's "killed" copy
  only leaves lock files out of the copy.
