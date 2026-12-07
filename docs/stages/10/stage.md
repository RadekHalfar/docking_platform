# Stage 10 — D1: one Session module for both front ends

Status: IN PROGRESS

Design approved 2026-12-07 (owner, no changes requested).

Kind: **structural** · Module: M3 · Closes: R0-47
(`.scratch/r0-baseline/issues/04-stage-e-one-session-module.md`), the root of R0-8, and 2 of
R0-A1's 6 ratchet lines

## Goal
Put the Session rules — rerun planning, the save gate, parameter persistence with
`docking_box.json` sync, results merge — in one module that the CLI and the GUI both call, so the
two copies can no longer drift (CF-9).

## Scope
- In: one Session module (rerun planning, save gate, parameter persistence, results merge) built
  from the two existing twins; `nlp_orchestrator.py` reduced to a CLI adapter over it;
  `ui/core` calling the same module; the `ui_nice` ratchet lines for `compare_jobs` and
  `describe_rerun_plan` re-exported through `ui.core` and deleted from `.importlinter`;
  the Comparison's cross-preparation verdict moved from `ui/results.py` into `compare_jobs`
  with one provenance reader shared with the saved bundle (R1-8, R1-11, deepening candidate
  R1-A-1; owner 2026-12-03). It reads every entry rather than the first and compares the
  ligand pH value as well as its method, and the receptor's pH value (owner, 2026-12-07).
- Carried in from R3 (`docs/reviews/R3-2026-12-06.md`, owner 2026-12-06): starting a new Job
  (R3-21: build the state manager, checkpoint, start, discard on failure, activate) and the run
  verdict (R3-18: one `run_outcome(results)` in `step_outcome`) join the Session module; the save
  gate's codes become an Enum worded through one exhaustive map, (R3-22; its other half,
  dropping `save_block_reason`'s unused `output_base`, is left out: see "Decided"); one receptor-geometry helper next to `common/pdb_geometry` for both
  front ends (R3-26); the CLI-adapter allow-list covers the private imports
  `_llm_split_command_sequence`/`_deterministic_intent` (R3-27); a CLI undo rewrites
  `docking_box.json` from the restored Parameters (R3-16), and both front ends write (or neither
  writes) `docking_box.json` on a box change, so a Job folder does not depend on the front end
  (R3-51); the surviving mutants in
  `plan_redock`, `_handle_save_results`, `_write_bundle_contents` and `save_results_bundle`
  re-scored after R3's fixes (R3-10).
- Out: Intent recognition (Stage 20, which removes the remaining ratchet lines); the Workflow
  runner (Stage 15); new behaviour of any kind, with one declared exception: the CLI's
  `compare` command gains the cross-preparation warning the GUI already shows (R1-8, a Q3
  parity defect), and the stricter comparability of R1-11.

## Goal check
Both front ends decide as before, with these intended differences:
1. The CLI's `compare` warns about different preparations, as the GUI does (R1-8).
2. A Comparison is stricter: it looks at every prepared entry, and at the pH value of
   the ligands and the receptor (R1-11; receptor: owner, 2026-12-07).
3. No front end writes `docking_box.json` into the Job folder (R3-51; R3-16 goes with it).
4. A Parameters change or ligand choice in the CLI drops an older GUI draft, as a GUI change does.
   Today the GUI's next Load prefers that older draft and hides the CLI's change.
5. A CLI Rerun that was stopped or failed is never announced as "completed successfully" (R3-18),
   and what it did is taken from the result `execute_workflow` already merged, so a Step it was
   asked for and did not finish no longer counts as executed. Both CLI summaries word an ending
   without errors as `run_outcome` does.
6. GUI, in a Job that never ran the dock: a change that needs no Step stays pending, as in the CLI.
   The next Run says "no steps need to be re-executed" instead of "nothing to redock"; a save,
   refused either way, names the changed keys.

## Exit criteria
"The Session module" is `services/llm_orchestrator/interactive_session.py`.

- EC1. **Parity (Q3).** Stage 9's characterisation suite passes unchanged. Every row it runs
  against both drivers gives the same answer, except the one difference it pins: with nothing
  pending, the CLI's bare `rerun` runs every Step, and the GUI runs only unfinished Steps or
  answers "nothing to redock". That difference is one expression in the CLI's `_rerun_pending`.
- EC2. **Each rule exists once.** The Session module decides Rerun planning, the save gate,
  Parameter changes, undo, starting a Job and recording a run's result. `nlp_orchestrator.py`,
  `ui/` and `ui_nice/` do not name any of: `compute_rerun_steps`, `missing_required_params`,
  `compute_changed_params`, `save_parameters_checkpoint`, `restore_revision`, `steps_to_redo`, `save_results_bundle`,
  `generate_job_id` (except `ui/core/box_picker.py`, whose preparation is not a Session's Job),
  `discard_unstarted_job`; and none assigns `pending_changed_params` or `last_results`.
- EC3. **Same files.** The same commands in both front ends (start, change the box, Rerun, undo,
  save) leave the same Parameters (`max_workers` aside: the GUI form has its own
  default), the same pending keys, and a bundle whose `docking_box.json`,
  `metadata.json` Parameters, `source_revision`, scope and artifacts agree. Neither Job folder
  holds a `docking_box.json`. A bundle of an older Job that has one is saved as before.
- EC4. **Draft.** With a GUI draft saved, a CLI `set`, `use vina` or ligand search that changes a
  value removes the draft, so a GUI Load shows the CLI's values. One that changes nothing writes
  no Revision and keeps the draft.
- EC5. **Run verdict.** `run_outcome` gives the table in "Public interface". A CLI Rerun ending
  `cancelled`, or with an unknown status, with no errors listed, does not print "successfully".
- EC6. **Save-gate codes.** `SaveBlockCode` has the five codes; `SAVE_BLOCK_CODES`, `SaveBlock` and
  every refusal text are unchanged. Each front end words the codes through a mapping holding
  exactly the five.
- EC7. **Comparison.** For Jobs prepared differently, `nlp_orchestrator.py compare` prints the
  warning text the GUI shows for the same folders; for alike Jobs neither warns. Two Jobs whose
  ligands were protonated at pH 6.5 and 7.4 are warned about, naming both. So are two Jobs whose
  receptors were, with ligands supplied already prepared; that warning names the receptor side
  only. A pH that was not applied does not count. A difference only in
  a second or later ligand's preparation is warned about. The warning is decided in
  `job_comparator`, and a saved bundle's `preparation` equals the Comparison's entry for that Job.
- EC8. **Geometry.** Both front ends read a receptor's centre and box through
  `common.pdb_geometry.read_protein_geometry`; neither calls `compute_protein_center_and_box`.
- EC9. **CLI adapter (CF-9).** `nlp_orchestrator.py` defines no function or class outside the list
  in "Public interface", has at most 1760 lines (1857 today), and imports no underscore name but
  `_llm_split_command_sequence` and `_deterministic_intent` (R3-27; Stage 20 removes both).
- EC10. **Ratchet.** `.importlinter` has 4 exceptions: the `ui_nice.sessions_tab -> job_comparator`
  and `ui_nice.setup_tab -> rerun_planner` lines are gone, and `ui_nice` imports neither module.
- EC11 (checked at close). The rules are tested on the Session module, with no patched `input()` or
  `print`; CLI tests cover wording and questions only. `lint-imports` passes; every earlier spec
  test is green and unamended. Mutation testing re-scores the rules moved here,
  `save_results_bundle` and `_write_bundle_contents` (R3-10).

## Real-data example
On a throwaway stack, the same sequence in the CLI (`script-runner`, local Ollama) and the GUI
(headless browser), each on its own new Job (6LU7 with ATP):
1. Start the Job and let it complete. Move the box centre. Rerun, and stop the dock: the GUI's Stop,
   and for the CLI (which has no Stop command) `common.docking_stop.request_docking_stop` on its
   `docking_results` from a second container. Save: both refuse, naming `center`.
2. Rerun to completion, and save as `trial`. Both bundles list the same files (ids apart), with the
   same box and Parameters (`max_workers` aside), and neither Job folder holds `docking_box.json`.
3. `nlp_orchestrator.py compare` on that CLI Job and a copy of
   `job_20261001_084546_3747f6` (prepared before versioning) prints the warning the GUI shows.

## Design
### Approach
Today `InteractiveSession` holds the Session's data, and each front end carries the rules around it.
The rules become its methods; the front ends keep questions, wording and (GUI) the form and bridge.

Behaviour the two twins share is moved as it is. Where they differ:

| Rule | CLI today | GUI today | One rule |
|---|---|---|---|
| Parameter change | keeps a draft; writes `docking_box.json` | clears the draft; writes no box file | clears the draft, no box file |
| Steps to rerun | the run's own plan, else every Step | every Step not executed | the run's plan if known, else every Step (equal wherever both apply) |
| Result of a Rerun | merged by hand | the merged result | the merged result, keeping the CLI's `services_planned` |
| Nothing pending | every Step | unfinished Steps only | kept, in the CLI's one expression (Stage 9's frozen rows) |

Slices, each test-first and committed on its own:
1. `run_outcome`, used by the orchestrator, both CLI summaries and the GUI.
2. Rerun planning and `record_run`.
3. Parameter changes and undo.
4. Starting a Job.
5. Save: `save_session_results`, the code Enum and the wording maps.
6. Comparison and the two ratchet lines.
7. Geometry, then the CLI clean-up to EC9, docs, and removal of the resolved debt comments.

Decided (agent):
- *Neither front end writes `docking_box.json`.* The scope allows both or neither. Only the bundle
  writer reads it, and only for a `source` tag; R3-16's "GUI viewer" reads no such file. The bundle
  keeps its own `docking_box.json`, from the Parameters.
- *R3-22's `output_base` argument stays* on `save_block_reason` and `plan_save`. The frozen
  suites of Stages 8 and 9 pass it; dropping it would amend both for no behaviour.
- *The preparation warning is a function in `job_comparator`, not a key of `compare_jobs`' result.*
  Frozen Stage 2 and 3 tests pass hand-built comparisons, so a stored verdict would be a second one.

Rejected:
- *A new module beside `interactive_session`*: two Session modules, which the stage exists to end.
- *Moving the CLI into a package so import-linter sees it*: changes every documented command.
- *Making a bare `rerun` the same in both front ends*: new behaviour, and an amendment of Stage 9.

### Public interface (used by the acceptance checks)
`services/llm_orchestrator/interactive_session.py`, `InteractiveSession` methods; all need an active
Job, and none prints or asks:
- `changed_by(parameters: dict) -> Set[str]` — keys of these full Parameters that differ from the
  latest checkpoint (defaults filled in on both sides). Writes nothing.
- `change_parameters(updates: dict, source: str = "interactive_update", *, replace: bool = False) -> Set[str]`
  — merges *updates* onto the latest Parameters, or with *replace* makes them the full Parameters (the
  GUI's form, where a key left out is removed). Returns the changed keys. If any: one new Revision, the
  draft removed, pending refreshed. If none: writes nothing.
- `plan_rerun(changed: Set[str] = frozenset(), parameters: Optional[dict] = None) -> RerunPlan` —
  for *changed* plus what is pending, plus unfinished Steps. *parameters* (default: the latest) is
  checked for missing values. Writes nothing.
- `record_run(results: dict) -> None` — the ended run's merged result becomes `last_results`
  (an earlier `services_planned` is kept); `completed` clears pending, anything else keeps it.
- `undo(revision: int) -> dict` — restores Parameters, removes the draft, refreshes pending; returns
  what `restore_revision` returns. Raises this module's `NoParametersError` (a ValueError), before
  writing, for a
  Revision without Parameters; other errors as `restore_revision`.

Same module:
- `RerunPlan(steps: List[str], missing: List[str])`, a frozen dataclass: `steps` in Workflow order,
  `missing` as `missing_required_params` words it. Empty `steps`: nothing to run.
- `start_job(output_base, parameters: dict) -> NewJob` — new id, folder and first Revision
  (source `initial_parse`). `NewJob` has `job_id`, `state_manager`,
  `activate(session, last_results=None)` and `discard(session=None)` (removes the folder if no Step
  ran in it, and leaves a given Session on no Job).
- `save_session_results(state_manager, name, scope, *, overwrite=False) -> dict` —
  `save_results_bundle` with that Job's current Revision and latest Parameters.
- `SaveBlockCode` — a `StrEnum`: `NO_JOB`, `RUNNING`, `PENDING_CHANGES`, `PARAMETERS_NOT_RUN`,
  `LAST_RUN_NOT_COMPLETED`, with today's strings as values. `SAVE_BLOCK_CODES` is its values in
  that order.

Wording maps, keyed by `SaveBlockCode`: `nlp_orchestrator.SAVE_REFUSALS`,
`ui.core.save_results.SAVE_REFUSALS`.

`services/llm_orchestrator/step_outcome.py`:
`run_outcome(results, error: Optional[str] = None) -> RunOutcome(verdict, notes, errors)`, where
`verdict` is a `RunVerdict` StrEnum and `notes`/`errors` are tuples of strings. `notes` is always
`outcome_notes(results)`, however the run ended. First match wins for the rest:

| Given | `verdict` | `errors` |
|---|---|---|
| status `completed` | `completed`, or `completed_with_warnings` when `outcome_notes` has any | `()` |
| *error* not empty | `failed` | `(error,)` |
| status `cancelled` | `cancelled` | the result's errors, may be empty |
| status `failed` | `failed` | the result's errors, else `("unknown error",)` |
| no result | `failed` | `("the run ended without a result.",)` |
| any other status | `failed` | `("the run ended with status <repr>.",)` |

`services/llm_orchestrator/job_comparator.py`: `preparation_warning(comparison) -> Optional[str]`,
also importable as `ui.results.comparison_preparation_warning`. Each preparation side keeps its
keys; both sides gain `ph`, the receptor's at the top level and the ligand's under `ligand` (the entry's `preparation_params.ph` when `ph_applied` is true; the
key is absent when no entry of that side had a pH applied), worded `pH 7.4` in the warning. Where a Job's entries disagree on a field, it is their
distinct values as text, sorted and joined with ` + ` (no value reads `none`). The CLI prints the warning on its own line.

`common/pdb_geometry.py`: `read_protein_geometry(path) -> (center, box_size)`; raises OSError or
ValueError. Still importable from `ui.core.box_picker`.

Re-exports for `ui_nice`: `ui.core.sessions.compare_jobs`, `ui.core.run_control.describe_rerun_plan`.

Every function earlier spec tests call keeps its name and signature. `nlp_orchestrator.py` may
define only these (methods not counted): `VerbosityFilter`, `configure_cli_logging`,
`_reconfigure_streams`, `_print_interactive_help`, `_change_parameters`,
`_handle_update_parameters`, `_handle_set_protein_geometry`, `_unrecognised_algorithm_message`,
`_handle_set_docking_algorithm`, `_rerun_pending`, `_hint_rerun`, `_handle_search_ligand`,
`_is_probable_chem_comp_id`, `_search_and_select_ligand_id`,
`_auto_resolve_named_ligands_for_workflow`, `_execute_partial_rerun`, `_print_outcome_notes`,
`_print_run_outcome`, `_handle_show_history`, `_handle_undo_revision`, `_print_save_refusal`,
`_handle_save_results`, `_dispatch_intent`, `_run_command_chain`, `_run_interactive_loop`,
`_format_comparison_table`, `_run_compare_command`, `_run_cleanup_jobs_command`, `main`,
`_local_input_problems`, `_check_health`, `_ask_yes_no`, `_parse_coordinate_triplet`,
`_print_clarification_state`, `_collect_missing_parameters_hybrid`, `_docking_box_offer`,
`_collect_missing_parameters`, `_end_unstarted_new`, `process_workflow`.

### Slices, ports and adapters touched (A4 category for each dependency)
Job folder: local-substitutable, used directly on temp dirs. Everything else is in-process. No port.

### Level check (does this stage fire an A0 trigger?)
No.

### Data shapes and contract changes
Additive: a saved bundle's `metadata.json` gains `preparation.ph` and `preparation.ligand.ph`. The Job folder no longer
gets `docking_box.json`; its only reader already handles a missing file. No compatibility review;
Stage 14 writes both contracts from the new shape.

### Files
Changed: `services/llm_orchestrator/{interactive_session,step_outcome,job_comparator,orchestrator,__init__}.py`,
`common/pdb_geometry.py`, `nlp_orchestrator.py`,
`ui/core/{run_control,save_results,sessions,box_picker}.py`, `ui/results.py`,
`ui_nice/{sessions_tab,setup_tab}.py`, `.importlinter`, and their unit tests. Docs:
`docs/architecture.md`, `docs/LLM_ORCHESTRATION.md` (with the bare `rerun` difference of EC1),
`docs/LIGAND_PREPARATION.md`, `docs/PROTEIN_PREPARATION.md`, `docs/plan.md`.

### Test seams (unit, contract/integration, live, evals)
- The Session module on a temp Job folder: catches every rule; misses whether a front end calls it.
- Both front ends through Stage 9's drivers (real `execute_workflow`, fake tools): catches parity and
  files on disk; misses NiceGUI drawing and real services.
- Pure functions (`run_outcome`, `preparation_warning`, `read_protein_geometry`): catch their tables.
- Source checks (EC2, EC9, EC10): catch a rule coming back by name; miss one re-implemented under
  other names, which is R10's judgement pass.
- GUI tier in its image: existing tests, unchanged. Live: the real-data example, at close.

### Dependencies added (with reasons)
None.

### Risks and open questions
- Names are a proxy: EC2 and EC9 cannot prove that the CLI holds no rule.
- Two Jobs that mix the same preparation methods over different ligands compare as alike.
- Stage 9's rough edges in Future Work (Ctrl+C leaves the runner docking, the hint after a value is
  set back, a second tab's pending set, a save overtaken by a run) are new behaviour; left there.
- R3-25's rest (the setup tab's extension strings) stays in Future Work: only an import changes there.
- Open questions: none.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/10/`
- Characterisation: `tests/characterization/10/`, on Stage 9's drivers: what both front ends do
  today that Stage 9's table does not pin and this stage moves (a new Job that fails to start, undo's
  files, a bundle's metadata, the replies after each way a run ends). It passes on today's code and
  after, so it leaves out the differences in "Goal check". Stage 9's suite is not edited.
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
