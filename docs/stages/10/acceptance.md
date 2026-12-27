# Stage 10 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 10`.

Amended 2026-12-28 (`/amend-acceptance 4 10 20 24`, owner), for the approved-pending design of Stage 27
(`docs/stages/27/stage.md`, "Conflicts with frozen checks" item 3; owner's decision of 2026-12-27 in
`docs/plan.md`): a dock's seed is minted per run and recorded in the saved bundle's `metadata.json`,
so two runs that agree in every other way still differ in it. The EC3 parity check now treats the
seed as a per-run value, like `job_id` and `timestamp`, and holds both front ends to recording it
alike (see "Conflicts with frozen checks"). One test file changed; the checks of A5 are the only ones
touched, and they are green both before and after Stage 27 is built.

Amended 2026-12-24 (`/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`, owner), for the approved-pending
design of Stage 23 (`docs/stages/23/stage.md`, "Conflicts with frozen checks"): the one rerun rule
(EC1 of Stage 23, R10-12/R10-16), `RerunPlan`'s new `reason`, the CLI losing its
`services_planned`/`last_results` assembly (R10-21), Stage 10's source proxy giving way to Stage 23's
rule check (R10-34), the GUI's word for a stopped run (R10-18) and the one reader of a parameter
change (`read_change`). What changed is listed under "Conflicts with frozen checks" below; the
amended rows now fail until Stage 23 is built.

Amended 2026-12-14 (`/amend-acceptance 10`, owner): construction moves into `tests/harness/` so
the checks survive Stage 13 with only the harness changed (see "Harness needed"). Stage 10's files
construct no orchestrator, bridge or server themselves and never touch the orchestrator's Tool
calls: every orchestrator comes from Stage 9's `session_driver` (amended the same day), which builds
it with `harness.orchestrator` on its Tool fake `FakeTools`. So this amendment changes only this
file; no test file, check, ID or expected value changed.

Spec-test folders: `tests/acceptance/10/` (four files plus `stage10_support.py`) and
`tests/characterization/10/` (on Stage 9's drivers). No port contract suite and no eval set.
Everything runs in the host tier, in about 4 minutes with Stage 9's suite:

```
python3 -m pytest tests/acceptance/10 tests/characterization/10 tests/characterization/9 -p no:cacheprovider
```

File names below are in `tests/acceptance/10/` unless they say otherwise.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 Parity (Q3) | `python3 -m pytest tests/characterization/9 -p no:cacheprovider` | Green. (The "diff is empty" half held at Stage 10's close; `/amend-acceptance 9` has since amended Stage 9's rerun rows for the one rerun rule) |
| A2 | Behaviour unchanged (Scope: no new behaviour) | `python3 -m pytest tests/characterization/10 -p no:cacheprovider` | Green: starting a Job and failing to, changes, undo's files, a bundle's contents, what is said after each ending. Two rows hold only once Stage 23 is built — the one change reader and the GUI's reply to a stopped run (see "Conflicts with frozen checks") |
| A3 | EC2 Each rule exists once: names | `test_stage10_source.py`: `..._names_a_rule_...`, `..._assigns_the_sessions_state` | No listed name is used or imported in code in `nlp_orchestrator.py`, `ui/`, `ui_nice/` (`generate_job_id` in `box_picker.py` aside); neither field is assigned |
| A4 | EC2 The Session module decides | `test_stage10_session_module.py` | `changed_by`, `change_parameters`, `plan_rerun`, `record_run`, `undo`, `start_job` and `save_session_results` do what "Public interface" says; none prints or asks. A plan is checked by its `steps` and `missing` (an empty plan also carries Stage 23's `reason`); with nothing changed since the Job's completed run the plan is empty, whether or not the Session holds that run's result |
| A5 | EC3 Same files | `test_stage10_front_ends.py`, "EC3" | One sequence (start, change the box, stopped Rerun, refused save, Rerun, save, undo, Rerun, save) leaves equal Parameters, pending keys, Revisions, bundles and Job folder entries; no `docking_box.json` in either Job folder; an older Job's file is untouched and its bundle keeps the source tag. Of `metadata.json`, every key but the three a run mints for itself (`job_id`, `timestamp`, `seed`) is compared by value; of the seed, both ends agree on whether one is recorded, and a recorded seed is a whole number in each (`_seed`) |
| A6 | EC4 Draft | `test_stage10_front_ends.py`, "EC4" | `set`, `use vina`, ligand search: the draft is gone and a GUI Load shows the CLI's value. No change: no file changes, the draft stays |
| A7 | EC5 Run verdict | `test_stage10_outcome_comparison_geometry.py`, "EC5"; `test_stage10_front_ends.py`, "EC5" | Every row of the table, with the run's `outcome_notes` however it ended; a CLI Rerun ending `cancelled`, `failed`, unknown or without a status, with no errors, prints neither "successfully" nor ✅ and keeps its change pending |
| A7b | Goal check 5: both CLI summaries | `test_stage10_front_ends.py`: `test_both_cli_summaries_word_an_ending_...` | After a first run and a Rerun ending those four ways without errors: `run_outcome`'s wording and the run's notes are printed; neither "successfully" nor "completed with warnings" |
| A8 | Goal check 5: the merged result | `test_stage10_front_ends.py`: `..._no_longer_counts_as_executed`, `..._keeps_what_the_job_was_asked_to_run` | `services_executed` equals `workflow_results.json`'s; the Rerun of a pending change runs the Steps it invalidates and the merged result is the Session's, after which nothing is left to rerun |
| A9 | EC6 Save-gate codes | `test_stage10_session_module.py`: the last two checks; refusal texts: the unamended suites of Stages 8 and 9 | The enum, the tuple and the two maps hold exactly the five codes; every text is unchanged |
| A10 | EC7 Comparison (Q1) | `test_stage10_outcome_comparison_geometry.py`, "EC7" | Fourteen kinds of difference: `compare` prints the GUI's warning once. Eight alike cases: neither warns. Ligand pH 6.5 and 7.4 both named; receptor pH 6.5 and 7.4, with supplied ligands, both named and only the receptor side. Each side holds `ph`, or no such key when none of its entries had a pH applied; values that disagree within a Job are joined, no value as `none`. A bundle's `preparation` equals the Comparison's entry |
| A11 | EC8 Geometry | same file, "EC8"; `test_stage10_source.py`; `test_the_cli_centres_the_box_on_the_receptor` | The hand-computed centre and box; OSError or ValueError; both front ends import the one reader |
| A12 | EC9 CLI adapter (CF-9) | `test_stage10_source.py`: `test_the_cli_imports_no_private_name_but_the_two_allowed` | Two private imports at most. The other two checks of EC9 — the allow-list of what the CLI may define and the 1760-line cap — are **removed**: they were a proxy, and Stage 23 replaces them with a check that names the Session rules the CLI must not hold (`tests/acceptance/23/test_stage23_structure.py::test_the_cli_holds_no_session_rule`, R10-34) |
| A13 | EC10 Ratchet (Q6) | `test_stage10_source.py`: the last three checks | No exception but the four remaining ones (any subset of them); `ui_nice` imports neither module; both re-exports are the same functions |
| A14 | EC11, at close | Manual: `lint-imports` in its container; the host, GUI, chemistry and receptor tiers (project CLAUDE.md); `tools/mutate.sh --tag <tag> services/llm_orchestrator/interactive_session.py services/llm_orchestrator/step_outcome.py services/llm_orchestrator/job_comparator.py` | All green; the mutation score of the moved rules, `save_results_bundle` and `_write_bundle_contents` is in the close report. (The "no spec test amended" diff check held at Stage 10's close; `/amend-acceptance 10` has since changed this folder for Stage 23) |
| A15 | EC11, rules tested on the Session module | Manual at close: read the changed unit tests | The rules' tests patch neither `input()` nor `print`; the CLI's tests check wording and questions |
| A16 | Q2 State integrity: no Pose labelled with Parameters that did not produce it | A5's refused save; `test_only_a_completed_run_clears_pending_...` | Only a completed run clears pending; a stopped Rerun cannot be saved |

## Conflicts with frozen checks

### Stage 27's minted seed (`/amend-acceptance 4 10 20 24`, 2026-12-28)

Nothing removed and nothing retargeted. One check **loosened in one key and tightened in another**:

- `test_stage10_front_ends.py::test_the_same_commands_leave_the_same_files_in_both_front_ends`
  compared a CLI bundle's whole `metadata.json` with the GUI's after popping `job_id` and
  `timestamp`. Stage 27 records a seed minted per run there (public interface 3, owner 2026-12-27),
  so two bundles that prove the front ends agree would differ in it. **Loosened:** the seed's
  *value* is no longer compared between the front ends, nor between two runs of one Job.
  **Tightened in its place:** the comparison carries, per bundle, whether `metadata.json` named a
  seed and whether it is a whole number (`_seed`), so a front end that stopped recording a seed the
  other records, or recorded one in another shape (a string, a float, `null`, a bool), reddens the
  check. Nothing else about parity changed: Parameters, `applied`, `source_revision`, scope,
  artifacts, `steps_saved`, `preparation`, the box file and both file listings are still compared by
  value.
- Green before and after Stage 27: a bundle with no `seed` key answers `"none"`, which both ends give
  today. Checked by running the suite with a stand-in that injects a fresh random seed into every
  bundle's `metadata.json` (190 passed), a seed into the GUI's bundles only (red on the parity
  comparison) and a string seed (red on the shape assert).
- `tests/characterization/10/…::test_a_bundle_holds_the_parameters_revision_and_box_of_the_run`
  needed **no change**: it reads the keys as a superset (`set(metadata) >= {...}`) and indexes the
  keys it checks, so an additive `seed` leaves it green (confirmed under the same stand-in). Nor did
  `test_stage10_session_module.py` or `test_stage10_outcome_comparison_geometry.py`, which index
  `metadata.json` keys rather than compare the whole file.

### Stage 23's rule check (`/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`, 2026-12-24)

Each row below followed from an owner decision in Stage 23 and was changed by
`/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22` (2026-12-24). Stage 23's expected strings and shapes
come from `tests/acceptance/23/`; nothing new was invented here.

**Removed** (a removed check is a behaviour change: the CLI may again define names off Stage 10's
list and grow past 1760 lines; Stage 23's rule check is what holds it to being an adapter):
- `test_stage10_source.py::test_the_cli_defines_only_what_the_design_lists` (with its `CLI_MAY_DEFINE`
  list) and `::test_the_cli_has_at_most_1760_lines` — Stage 23 EC3 (R10-34) replaces Stage 10's proxy
  with a check naming the Session rules (`services_planned`/`last_results` assembly, the rerun
  fallback, the component-id rule, update validation, the folder precheck).

**Retargeted or loosened:**
- `test_stage10_front_ends.py::test_a_cli_rerun_keeps_what_the_job_was_asked_to_run` — pinned
  `last_results["services_planned"] == ALL_STEPS`, which R10-21 takes out of the CLI. It now pins the
  merged result (`status`, `services_executed`) and the one rerun rule: with nothing left pending, a
  second bare `rerun` plans nothing (today it plans every Step).
- `test_stage10_session_module.py::test_a_plan_adds_the_unfinished_steps_and_never_one_the_job_was_not_asked_for`
  — the "no result" row expected every Step (the CLI's `CORE_PARAMS` fallback). With the one rerun
  rule it expects an empty plan: nothing changed since the Job's completed run.
- `…::test_record_run_keeps_the_earlier_plan`, renamed
  `test_record_run_makes_the_merged_result_the_last_and_leaves_nothing_to_rerun` — that an earlier
  `services_planned` survives `record_run` is no longer pinned (R10-21 moves that assembly, and
  Stage 23 gives "what has not run" one home). The merged result becoming `last_results` and an empty
  plan after it are.
- `…::test_a_plan_is_the_steps_a_change_invalidates_in_order_and_writes_nothing` — compared a whole
  `RerunPlan`. `reason` defaults to `None`, but Stage 23's
  `test_stage23_rerun_rule.py::test_an_empty_plan_says_why` requires a truthy `reason` on exactly
  this call and Job state (a completed run, nothing changed), so the empty row cannot hold as a
  whole-object comparison. It now compares `steps` and `missing`.
  `::test_a_plan_is_a_frozen_dataclass` and the whole-plan comparison in
  `::test_a_plan_names_the_missing_values_…` hold unamended (`reason` defaults to `None` and a plan
  with Steps carries none).
- `tests/characterization/10/…::test_what_the_cli_prints_for_a_change_and_for_no_change` — patched
  `nlp_orchestrator.extract_updates_from_command_with_llm`. It now goes through
  `char10_support.read_change_as`, which builds a `ParameterChange` with the real
  `read_change(user_input, *, llm, current)` on a fake LLM reply, so no field of `ParameterChange`
  (undesigned, Stage 23 gap 5) is pinned. The typed command gained the centre's numbers, because
  R9-14 drops a box number the user's text does not hold. Printed wording unchanged.
- `…::test_a_cli_job_of_two_steps_never_runs_a_step_it_was_not_asked_for` — started its Job with the
  CLI's `new` on a two-Step LLM reply, which Stage 23 EC1 ends (the CLI plans all five Steps). The
  Job is now opened from disk (`char10_support.job_ran`). The rule it pins is unchanged; its wording
  for a plan with no Step is no longer pinned, because an empty plan now prints Stage 23's `reason`.
- `…::test_what_is_said_after_a_rerun[cancelled]` — split off as
  `test_what_is_said_after_a_rerun_that_was_stopped`. The GUI's `"Session stopped."` calls a stored
  Job a session (R10-18, Stage 23 EC7 forbids it). Stage 23 pins no replacement wording, so the row
  now asks that the reply names the stop or the cancellation and holds no "session"; the CLI's
  wording stays word for word.
- `…::test_a_bundle_holds_the_parameters_revision_and_box_of_the_run` — compared `metadata.json`'s
  keys exactly. Stage 23 adds `steps_saved` (additive in the saved-bundle contract), so the keys are
  now a superset.

**Assumed, not pinned:** Stage 23's run lock is a file in the Job folder whose name ends in `.lock`.
Stage 10's `files()` and Job-folder listings skip those names, so a lock left behind does not change
their results. A lock file named otherwise would redden A5 and A6.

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
- A docking seed's value, and that two runs of one Job get different seeds: Stage 27's EC3 and EC5
  own both. Stage 10 checks only that the two front ends record a seed alike (A5) — comparing two
  minted numbers for inequality here would pin Stage 27's minting rule in the wrong stage, and risk
  a flake when two draws collide.
- Whether these runs record a seed at all. Both drivers run the real orchestrator over the Tool fake
  `FakeTools` (`tests/characterization/9/session_driver.py`), whose dock result names no seed, so
  after Stage 27 their bundles may still answer `"none"`; A5's rule holds either way. Assumed with
  it: the seed is a top-level `metadata.json` key, not a member of `applied` (Stage 27's public
  interface 3) — a per-run value inside `applied` would redden A5, which is the right answer.
- A rule re-implemented in a front end under another name: names are a proxy (R10's judgement pass).
- What `nlp_orchestrator.py` may define, and how long it is: removed with Stage 10's proxy
  (see "Conflicts with frozen checks"); Stage 23's rule check stands in its place.
- The reason a plan with no Step gives the user, and the GUI's wording for a stopped run: Stage 23
  owns both (`RerunPlan.reason`, R10-18). Stage 10 checks only that no Step runs and that no reply
  calls a stored Job a "session".
- `ParameterChange`'s fields: undesigned at Stage 23's approval (its gap 5).
- NiceGUI's drawing (the GUI tier's existing checks) and real services (the real-data run).
- The wording of the two `SAVE_REFUSALS` maps' values: their form is the builder's; the texts are checked.
- A CLI `--interactive` process driven end to end: the checks call its dispatch with scripted answers.
