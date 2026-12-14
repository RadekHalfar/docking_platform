# Stage 10 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 10`.

Amended 2026-12-14 (`/amend-acceptance 10`, owner): construction moves into `tests/harness/` so
the checks survive Stage 13 with only the harness changed (see "Harness needed"). Stage 10's files
construct no orchestrator, bridge or server themselves and never touch the orchestrator's Tool
calls: every orchestrator comes from Stage 9's `session_driver` (amended the same day), which builds
it with `harness.orchestrator` on its Tool fake `FakeTools`. So this amendment changes only this
file; no test file, check, ID or expected value changed.

Spec-test folders: `tests/acceptance/10/` (146 host checks in four files plus `stage10_support.py`) and
`tests/characterization/10/` (46 checks on Stage 9's drivers, all passing on today's code). No port
contract suite and no eval set. Everything runs in the host tier, in about 4 minutes with Stage 9's suite:

```
python3 -m pytest tests/acceptance/10 tests/characterization/10 tests/characterization/9 -p no:cacheprovider
```

File names below are in `tests/acceptance/10/` unless they say otherwise.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 Parity (Q3) | `python3 -m pytest tests/characterization/9 -p no:cacheprovider`, and `git diff --stat stage-10-start -- tests/characterization/9` | Green; the diff is empty |
| A2 | Behaviour unchanged (Scope: no new behaviour) | `python3 -m pytest tests/characterization/10 -p no:cacheprovider` | Green before and after: starting a Job and failing to, changes, undo's files, a bundle's contents, what is said after each ending |
| A3 | EC2 Each rule exists once: names | `test_stage10_source.py`: `..._names_a_rule_...`, `..._assigns_the_sessions_state` | No listed name is used or imported in code in `nlp_orchestrator.py`, `ui/`, `ui_nice/` (`generate_job_id` in `box_picker.py` aside); neither field is assigned |
| A4 | EC2 The Session module decides | `test_stage10_session_module.py` | `changed_by`, `change_parameters`, `plan_rerun`, `record_run`, `undo`, `start_job` and `save_session_results` do what "Public interface" says; none prints or asks |
| A5 | EC3 Same files | `test_stage10_front_ends.py`, "EC3" | One sequence (start, change the box, stopped Rerun, refused save, Rerun, save, undo, Rerun, save) leaves equal Parameters, pending keys, Revisions, bundles and Job folder entries; no `docking_box.json` in either Job folder; an older Job's file is untouched and its bundle keeps the source tag |
| A6 | EC4 Draft | `test_stage10_front_ends.py`, "EC4" | `set`, `use vina`, ligand search: the draft is gone and a GUI Load shows the CLI's value. No change: no file changes, the draft stays |
| A7 | EC5 Run verdict | `test_stage10_outcome_comparison_geometry.py`, "EC5"; `test_stage10_front_ends.py`, "EC5" | Every row of the table, with the run's `outcome_notes` however it ended; a CLI Rerun ending `cancelled`, `failed`, unknown or without a status, with no errors, prints neither "successfully" nor ✅ and keeps its change pending |
| A7b | Goal check 5: both CLI summaries | `test_stage10_front_ends.py`: `test_both_cli_summaries_word_an_ending_...` | After a first run and a Rerun ending those four ways without errors: `run_outcome`'s wording and the run's notes are printed; neither "successfully" nor "completed with warnings" |
| A8 | Goal check 5: the merged result | `test_stage10_front_ends.py`: `..._no_longer_counts_as_executed`, `..._keeps_what_the_job_was_asked_to_run` | `services_executed` equals `workflow_results.json`'s; `services_planned` is kept |
| A9 | EC6 Save-gate codes | `test_stage10_session_module.py`: the last two checks; refusal texts: the unamended suites of Stages 8 and 9 | The enum, the tuple and the two maps hold exactly the five codes; every text is unchanged |
| A10 | EC7 Comparison (Q1) | `test_stage10_outcome_comparison_geometry.py`, "EC7" | Fourteen kinds of difference: `compare` prints the GUI's warning once. Eight alike cases: neither warns. Ligand pH 6.5 and 7.4 both named; receptor pH 6.5 and 7.4, with supplied ligands, both named and only the receptor side. Each side holds `ph`, or no such key when none of its entries had a pH applied; values that disagree within a Job are joined, no value as `none`. A bundle's `preparation` equals the Comparison's entry |
| A11 | EC8 Geometry | same file, "EC8"; `test_stage10_source.py`; `test_the_cli_centres_the_box_on_the_receptor` | The hand-computed centre and box; OSError or ValueError; both front ends import the one reader |
| A12 | EC9 CLI adapter (CF-9) | `test_stage10_source.py`: the three `test_the_cli_...` checks | Nothing defined off the list, at most 1760 lines, two private imports at most |
| A13 | EC10 Ratchet (Q6) | `test_stage10_source.py`: the last three checks | No exception but the four remaining ones (any subset of them); `ui_nice` imports neither module; both re-exports are the same functions |
| A14 | EC11, at close | Manual: `lint-imports` in its container; the host, GUI, chemistry and receptor tiers (project CLAUDE.md); `git diff --stat stage-10-start -- tests/acceptance tests/characterization`; `tools/mutate.sh --tag <tag> services/llm_orchestrator/interactive_session.py services/llm_orchestrator/step_outcome.py services/llm_orchestrator/job_comparator.py` | All green; the diff is empty (no spec test amended); the mutation score of the moved rules, `save_results_bundle` and `_write_bundle_contents` is in the close report |
| A15 | EC11, rules tested on the Session module | Manual at close: read the changed unit tests | The rules' tests patch neither `input()` nor `print`; the CLI's tests check wording and questions |
| A16 | Q2 State integrity: no Pose labelled with Parameters that did not produce it | A5's refused save; `test_only_a_completed_run_clears_pending_...` | Only a completed run clears pending; a stopped Rerun cannot be saved |

## Harness needed

Added by `/amend-acceptance 10` (2026-12-14). The checks use the functions of
`docs/stages/13/stage.md` ("Harness functions" and "Harness for the migration") as written, all
through `tests/characterization/9/session_driver.py`, and import nothing Stage 13 adds or removes
(no `call_mcp_tool`, `call_tool`, `orchestrator.services`, port class, fake or adapter). Used, and
the behaviour the checks rely on:

- `harness.orchestrator(root: Path, tools: ToolServices, **kwargs) -> WorkflowOrchestrator`,
  called by `session_driver.make_orchestrator` as `harness.orchestrator(output_base, FakeTools(),
  verbosity=VERBOSITY_LOW, on_message=<drops the message>)`: every run of both drivers and the CLI
  driver's own orchestrator. The checks rely on:
  - the result is the real `WorkflowOrchestrator` on *root*, keyword arguments passed through;
    `execute_workflow` is an instance attribute a test may replace (`test_stage10_front_ends.py`'s
    EC5 and Goal check 5 checks, and the characterisation's
    `test_a_cli_new_whose_run_raises_is_activated_as_failed`, set `cli.orchestrator.execute_workflow`
    on the instance the CLI driver holds, as before);
  - every Tool call of a run, and the CLI's ligand search (`search ligand heme`: EC4 and the
    characterisation's search check), reaches `tools.call(service, tool, arguments, timeout=...)`
    with the Tool's name and the arguments the orchestrator built, and the dict returned is the
    Tool's result unchanged (`char10_support.dock_reports` adds fields to the fake dock's result);
  - an exception raised inside `tools.call` reaches the orchestrator unchanged: a plain
    `RuntimeError("the tool service is down")` fails the run with exactly that text (the
    characterisation's "what is said" rows print it word for word; `failed:prepare_proteins` in
    `test_stage10_front_ends.py`);
  - building it writes nothing under *root* and calls no Tool and no health check.
- `harness.SERVICE_NAMES: tuple[str, ...]`: the four service names, used by `FakeTools.healthy()`.
  No Stage 10 check calls `healthy()`.

Not used: `harness.bridge` (the GUI driver passes its own bridge factory, `_InlineBridge`, to
`run_control`, and `test_10_session_rules_unchanged.py` passes `_NoStart`; both are called with no
arguments today), `harness.cli_tools` (no check runs the CLI's `main()`; `compare` is called as
`_run_compare_command`), `harness.tool_server`, `harness.probe_server` and the HTTP functions. No
function the design lacks.

## Real-data run (performed by the owner)
The stage file's "Real-data example", on a throwaway stack built from this stage.

```
python3 tools/stack_harness.py up --tag <tag>
1. CLI, in the stack's script-runner with the local Ollama (gemma3:4b):
     python3 nlp_orchestrator.py --interactive --llm-provider ollama --llm-model gemma3:4b
     new Download 6lu7 and ATP, prepare and dock with center 10,20,30 and box size 25,25,25
     set center to 12,20,30
     rerun                     (stop the dock from a second container:
                                common.docking_stop.request_docking_stop on the Job's docking_results)
     save results as trial
     rerun                     (let it complete)
     save results as trial
2. GUI: the same Job, centre, stopped redock (Stop), save, completed redock and save.
3. In the script-runner:
     ls <both Job folders> <both saved_results/trial folders>
     python3 nlp_orchestrator.py compare <the CLI Job> <a copy of job_20261001_084546_3747f6>
   and the same two Jobs in the GUI's Comparison.
python3 tools/stack_harness.py down --project <name>
```
Expected:
- The stopped Rerun is not announced as successful. The first save is refused in both, naming `center`.
- The second save works in both. The bundles list the same files (ids apart) with the same box and
  Parameters (`max_workers` aside, the GUI form's own default), and neither Job folder holds `docking_box.json`.
- `compare` prints the warning that the two Jobs were prepared differently, word for word as the GUI shows it.

## Negative and edge cases
- A GUI form that leaves a key out → that key is removed and counts as changed.
- A change set back to what ran → nothing pending.
- A Job asked for two Steps → a Rerun never adds a Step it was not asked for.
- An interrupted run → its Steps are in the next plan, whatever changed.
- Undo to a Step's Revision or an unknown one → refused before anything is written; the draft stays.
- A new Job discarded after a Step ran → the folder stays, the Session is on no Job.
- A run that both completed and reports an error → `completed`; an empty error string → ignored.
- The same mix of ligand preparations in another order, or a ligand or receptor pH that was not applied → no warning.
- A pH that differs for the ligands and the receptor → the warning names both sides.
- Malformed ligand or receptor preparation entries → the Comparison still works.

## Not covered
- A rule re-implemented in a front end under another name: names are a proxy (R10's judgement pass).
- NiceGUI's drawing (the GUI tier's existing checks) and real services (the real-data run).
- The wording of the two `SAVE_REFUSALS` maps' values: their form is the builder's; the texts are checked.
- A CLI `--interactive` process driven end to end: the checks call its dispatch with scripted answers.
