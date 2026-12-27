# Stage 9 — D3: persisted Job run record

Status: DONE (2026-12-07)
Acceptance amended 2026-12-24: the rerun rows take the one rerun rule - a bare `rerun` with nothing changed replies "nothing to rerun" and calls no Tool, "dock with vina" when already Vina and nothing pending replies "already", and a run that did not complete resumes from the Step that did not finish (R10-12, R10-16, Stage 23 EC1); the CLI's `CORE_PARAMS` fallback goes with it. `GUI_RUNNING` says "job", not "session" (R10-18). `session_driver.CliDriver.change` scripts the LLM reply and lets the CLI's real reader run instead of patching `extract_updates_from_command_with_llm`, so the driver names no reader and its public surface is unchanged for Stages 10, 12 and 23 (R10-22). The `interrupted_job` fixture interrupts the Rerun a changed `protein_id` plans, since a bare rerun now plans nothing; starting that Rerun consumes the change, so the Job has nothing pending and the replan comes from the un-ended run alone. **Loosened:** the interrupted-run plans are asserted as a band (every Step of the run from the one that did not complete, none the run was not asked for, in Workflow order) rather than an exact list, so a builder resuming exactly from Step *k* passes too, as Stage 23 EC1 allows. Nothing removed (owner, `/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`). Status stays DONE.
Acceptance re-frozen 2026-12-24 (`/approve-stage 6b 7 8 9 10 11 12 12b 17 22`)
Acceptance amended 2026-12-27: wording only: docstrings and comments that told history now say what the checks hold (R13-7); no check changed (owner, `/amend-acceptance 4 8 9 10 12 23 24`)
Acceptance re-frozen 2026-12-27 (`/approve-stage 4 8 9 10 12 23 24`)

Kind: **structural** · Module: M2 · Enables Stage 10; absorbs the archive's
`pending_changed_params` vs `parameters_ran()` item (two sources of truth for "have these
parameters run")

## Goal
Record, per Job, the Revision each completed run actually used, so "which parameters produced
these Poses" is a stored fact instead of a `CORE_PARAMS` over-approximation derived in two places.

## Goal check
Sessions, Reruns and saves decide as before, with three intended differences (owner, 2026-12-07
for the first; R3 triage for the third), each only in a Job that has a run record:
1. `undo` and Load mark exactly what differs from what ran, instead of all of `CORE_PARAMS`.
2. Parameters changed and then changed back count as run again.
3. Saving is refused while the latest run has not ended.

## Scope
- In: a run record written by `WorkflowStateManager` at the end of each completed run (job id,
  revision, services executed, outcome, `preparation_version`); `parameters_ran()` and
  `pending_changed_params` derived from it; the Load path seeding from the record instead of the
  over-approximation; a migration-tolerant read for job folders written before this stage.
- Carried in from R3 (`docs/reviews/R3-2026-12-06.md`, owner 2026-12-06), for this stage's design:
  - R3-3 and R3-5: the run record is also written when a run *starts*, and the shared save gate
    (`save_block`) refuses while the latest record has not ended. That closes an interrupted
    Rerun (Ctrl+C, a killed process) leaving the previous `completed` on disk, and a save from
    the other front end during a run. Proposed exit criterion; the Revisit comment is on
    `save_block`.
  - R3-19: `WorkflowStateManager` gains a read-only open (`open_existing`) and
    `discard_if_unstarted`, so `job_cleanup` and `ui/core/sessions` stop re-spelling the Revision
    file layout before the run record becomes a fourth module that knows it.
- Out: unifying the CLI and GUI Session logic (Stage 10); the Workflow runner loop (Stage 15).

## Exit criteria
"Recorded Job" below means a Job with a run record holding at least one completed run.

- EC1. **Record.** A run started through `WorkflowOrchestrator.execute_workflow` with a
  `WorkflowStateManager` is in `<job>/run_record.json` as `running` before its first Step calls a
  tool, and as `completed`, `failed` or `cancelled`, with the fields of "Data shapes", after it
  returns. Each call appends one run. A run without a `WorkflowStateManager` (the box picker's
  preparation) writes no record.
- EC2. **One answer.** `parameters_ran()` is `not pending_parameters()`, and neither front end
  (`nlp_orchestrator.py`, `ui/`, `ui_nice/`) uses `CORE_PARAMS` to say what is pending. The only
  use left in `nlp_orchestrator.py` is the bare `rerun` command's "every Step"; `ui/` and
  `ui_nice/` have none.
- EC3. **Exact Load.** In a recorded Job, after a GUI Load: nothing changed since the completed
  run → nothing pending, Run Docking answers "nothing to redock"; a redock plan for a new `center`
  that was cancelled → exactly `{center}` pending, and the plan is dock + visualize.
- EC4. **Exact undo, both front ends.** In a recorded Job whose Revision A completed: after a
  change of `center` completed too, `undo A` leaves exactly `{center}` pending. After a change of
  `center` that never ran, `undo A` leaves nothing pending and a save is allowed.
- EC5. **A run that did not complete still counts.** Revision A completed; then `protein_id`
  changed and that Rerun failed or was stopped after its download Step. `undo A` leaves
  `protein_id` pending: the files on disk are the other protein's.
- EC6. **Save gate, R3-3 and R3-5.** While the latest run in the record has not ended, `save_block`
  returns `last_run_not_completed` with status `running`, although `workflow_results.json` says
  `completed`. This holds (a) after a run that died with `KeyboardInterrupt` or whose process was
  killed, and (b) for a second Session on the same Job while a run is going. Both front ends
  refuse and write no bundle. `SAVE_BLOCK_CODES` is unchanged.
- EC7. **An interrupted run can be redone.** After EC6(a) with no Parameters change, both front
  ends plan the interrupted run's Steps again (the GUI does not answer "nothing to redock"), and
  once that Rerun completes a save is allowed.
- EC8. **Old Jobs.** With no `run_record.json`, or one with no completed run, `parameters_ran()`,
  Load and undo answer as before this stage (`CORE_PARAMS` pending when the latest Parameters have
  no Step after them). Deleting `run_record.json` from a recorded Job restores exactly that
  (rollback, P-5.6).
- EC9. **A record an older build ran past.** A Step checkpoint in the manifest newer than the last
  ended run makes the record stale: the answers are EC8's.
- EC10. **Damaged record.** An unreadable or malformed `run_record.json` never raises from Load or
  the gate: pending is EC8's answer, a save is refused (`last_run_not_completed`), and the next
  run starts a fresh record, after which saving works. While it is damaged, both front ends plan
  every Step again, even with no Parameters change, so that run can always be started.
- EC11. **R3-19.** `WorkflowStateManager.open_existing(job_dir)` returns None and writes nothing
  for a folder without Revision history. `discard_unstarted_job` keeps its behaviour, and the
  Revision file names (`workflow_manifest.json`, `rev_*`) are no longer spelled in `job_cleanup.py` or
  `ui/core/sessions.py`. A folder holding
  `run_record.json` is never discarded.
- EC12. **Characterisation** of both front ends (rerun after a change, after a stop, after a
  failure, after a cancel; undo then rerun; the save gate; Load; chained commands) is green before
  and after, unchanged.
- EC13. `docs/contracts/job-folder.md` describes `run_record.json`: writer, readers, fields, one
  example. `GLOSSARY.md` defines **Run record**.
- EC15. **Changed back.** In a recorded Job whose Revision A completed: `center` changed, not run,
  then set back to A's value leaves nothing pending in both front ends, and a save is allowed.
- EC14 (checked at close, not a spec test). `lint-imports` unchanged; no new ratchet exception;
  all earlier stages' spec tests green and unamended.

## Real-data example
1. Load `job_20261001_084546_3747f6` (written before this stage, last action an undo): it loads, and
   Run Docking plans all five Steps, as today.
2. Dock a new Job, change the box centre, confirm the redock and let it complete. Undo to
   Revision 1: Run Docking plans dock + visualize only. Cancel it, undo to the second centre's
   Revision: Run Docking says there is nothing to redock and the results can be saved.
3. On a throwaway stack: start a redock of a completed Job and restart the GUI container mid-dock.
   Load the Job: saving is refused. Run Docking plans the Steps again; after it, saving works.

## Design
### Approach
Today "have these Parameters run?" has two answers: an in-memory set that a Load loses, and
`parameters_ran()`, which only knows that some Step followed. The run record stores the fact, and
`WorkflowStateManager` derives both answers from it.

**The rule** (`recorded_pending_parameters`). Let C be the last completed run in the record.
Pending is the union, over every Parameters Revision used by C *or by any run after C*, of the keys
that differ between that Revision and the latest Parameters. Runs after C count even though they
did not complete, because their Steps overwrote files (EC5). It returns None, "the record cannot
say", when the record is missing, unreadable, stale (EC9), has no completed run, or names a
Revision whose checkpoint cannot be read. `pending_parameters()` then uses today's rule, the one
place it survives: `CORE_PARAMS` when no Step followed the latest Parameters, else nothing.

**The Session's set stays** as `pending_changed_params`, a plain settable field (frozen spec tests
of Stages 7 and 8 set it), but is refreshed from the record through one method, `refresh_pending`.
A completed run clears it, as today.

**A run in progress.** `execute_workflow` records the start as the first thing in its `try`: if
that write fails, the run fails rather than running unrecorded. Each Step that re-reads the
Parameters adds their Revision if it is new, so a change made mid-run is seen. The end is recorded
only after `workflow_results.json` was written; if either write fails the run stays `running` and
saving stays refused (fail closed). `KeyboardInterrupt` and a killed process leave it `running` by
the same route. The gate cannot tell "going" from "interrupted" and refuses both; the message names
both. To avoid a dead end, Rerun planning adds an un-ended run's Steps to the unfinished Steps (EC7),
and every Step when the record is damaged (EC10).

Slices, each test-first and committed on its own: (1) the record's write side and
`execute_workflow`; (2) the derived answers and their fallbacks; (3) Load, undo and parameter
changes in both front ends; (4) the gate and replanning; (5) R3-19; (6) contract page, glossary,
removal of the "known design debt" and Revisit comments and the Future Work row.

Rejected:
- *Only the last completed run's Revision* (the old design note): unsafe after a stopped Rerun
  plus undo (EC5).
- *Provenance per Step*: more exact by a few Steps in rare cases, for a second dependency model
  beside `PARAM_INVALIDATION_MAP`.
- *A heartbeat or pid to tell going from interrupted*: containers do not share pids, and a refusal
  that a Rerun clears is enough.
- *A new save-block code*: `SAVE_BLOCK_CODES` is frozen by Stage 8 and `last_run_not_completed`
  with status `running` says it.

### Public interface (used by the acceptance checks)
`services/llm_orchestrator/workflow_state_manager.py`, class `WorkflowStateManager`:
- `run_record_file: Path` — `<job_dir>/run_record.json`.
- `begin_run(services: List[str]) -> int` — appends a `running` run with the current Parameters
  Revision; returns its number `run` (1, 2, …).
- `note_run_parameters(run: int) -> None` — adds the current Parameters Revision to that run when
  it is not listed; otherwise writes nothing.
- `end_run(run: int, status: str, services_executed: List[str], preparation_version: Dict[str, Optional[int]]) -> None`
  — `status` is `completed`, `failed` or `cancelled`. `services_executed` is this run's own Steps,
  not the merged list.
- `list_runs() -> List[dict]` — the record's runs, oldest first; `[]` when missing or damaged.
- `steps_to_redo() -> List[str]` — the Steps Rerun planning must add: an un-ended run's `services`,
  every Workflow Step when the record is damaged, else `[]`.
- `unended_run() -> Optional[dict]` — the latest run while its status is `running`, else None.
- `recorded_pending_parameters() -> Optional[Set[str]]`, `pending_parameters() -> Set[str]`,
  `parameters_ran() -> bool` — as in "The rule".
- `open_existing(job_dir) -> Optional[WorkflowStateManager]` (classmethod) — None, writing nothing,
  when the folder has neither a manifest nor a checkpoint; otherwise as the constructor, errors
  included.
- `discard_if_unstarted(job_dir) -> bool` (static) — the body of
  `job_cleanup.discard_unstarted_job`, which stays as the public name and delegates.

`services/llm_orchestrator/interactive_session.py`:
- `InteractiveSession.refresh_pending(changed: Optional[Set[str]] = None) -> None` — sets
  `pending_changed_params` to `recorded_pending_parameters()`; when that is None, adds *changed*,
  or `pending_parameters()` when *changed* is not given.
- `save_block(session, *, running=False)` — order: `no_job`; `running`; **latest run not ended or
  record damaged → `SaveBlock("last_run_not_completed", status="running")`** (a damaged record:
  `status=None`); `pending_changes`; `parameters_not_run`; `last_run_not_completed`.

Front ends (same functions, new source): CLI `_dispatch_intent` (`update_parameters`,
`set_docking_algorithm`, `set_protein_geometry`, `search_ligand`, `undo_revision`, `rerun_steps`,
`save_results`); GUI `sessions.resume_session`, `sessions.undo_to_revision`,
`run_control.plan_redock`, `save_results.save_block_reason`/`plan_save`. New texts:
- CLI save, status `running`: `❌ Cannot save: a run of this job has not finished (it is still going, or was interrupted).`
  then `   Wait for it, or run 'rerun'.`
- GUI save, status `running`: `A run of this session has not finished — wait for it, or if it was interrupted, click **Run Docking** again.`
- Undo with nothing left pending: CLI `  The results on disk come from these parameters: nothing to rerun.`;
  GUI reply `Restored revision <n>. The results come from these parameters — nothing to rerun.`

Real runs in tests: `WorkflowOrchestrator(output_base=…, verbosity=VERBOSITY_LOW, on_message=…)`
with its `call_mcp_tool` replaced by an in-process fake, as `tests/acceptance/6b/stage6b_support.py` does.

### Slices, ports and adapters touched (A4 category for each dependency)
Job folder on the shared volume: local-substitutable, used directly with temp dirs; no port.
Everything else is in-process. The record is written under the existing manifest lock with
`atomic_write_json`, so either uid can update it.

### Level check (does this stage fire an A0 trigger?)
No.

### Data shapes and contract changes
New file `<job>/run_record.json` (additive, no reader breaks, so no compatibility review; Stage 14
completes the page):

```json
{
  "version": 1,
  "job_id": "job_20261207_101500_ab12cd",
  "runs": [
    {
      "run": 1,
      "status": "completed",
      "started_at": "2026-12-07T10:15:02+00:00",
      "ended_at": "2026-12-07T10:19:40+00:00",
      "services": ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"],
      "services_executed": ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"],
      "parameters_revisions": [1],
      "end_revision": 6,
      "preparation_version": {"receptor": 2, "ligand": 2}
    }
  ]
}
```
While `running`: `ended_at`, `end_revision` and `preparation_version` are null and
`services_executed` is `[]`. `parameters_revisions` is empty only when no Parameters were ever
checkpointed. `end_revision` is the manifest's `current_revision` at the end; a `state_update` event
above it makes the record stale (EC9; not checked while the latest run is `running`).
`preparation_version` comes from the Job's merged results (null where the Step never ran or
predates versioning). The manifest, the checkpoints and Revision numbering are untouched.

### Files
Changed: `services/llm_orchestrator/{workflow_state_manager,interactive_session,orchestrator,job_cleanup}.py`,
`ui/core/{sessions,run_control,save_results}.py`, `nlp_orchestrator.py`, `GLOSSARY.md`,
`docs/plan.md`, and their unit tests. New: `docs/contracts/job-folder.md`.

### Test seams (unit, contract/integration, live, evals)
- `WorkflowStateManager` on a temp folder: catches the rule, the fallbacks and damage; misses
  whether a real run writes the record.
- `execute_workflow` with a fake `call_mcp_tool` (including one that raises `KeyboardInterrupt`, and
  one that inspects the folder mid-run): catches start, end and interruption; misses real services.
- CLI dispatch with scripted `input()`, and `ui/core` with a plain `GuiSession`: catches both front
  ends' decisions; misses NiceGUI drawing.
- GUI tier in its image: existing tests only. Live: the real-data example at close.

### Dependencies added (with reasons)
None.

### Risks and open questions
- A save that started before another front end's run can still copy files the run is rewriting: the
  gate is checked once, before the copy. Narrower than R3-5; left.
- Two overlapping runs of one Job: only the latest decides. `moldina-runner` refuses a second dock
  in the same folder, so the later run fails and the gate refuses.
- Ctrl+C in the CLI still leaves the runner docking (part of R3-3's text); the gate now refuses
  until a Rerun, and the runner refuses that Rerun's dock until it is done. Not changed here.
- The GUI's save caption refreshes on its own client's changes only; the click re-checks the gate.
- The frozen Stage 6b spy state manager has no run methods: `execute_workflow` records only for a
  real `WorkflowStateManager`.
- A second tab or process keeps its own in-memory pending set: if another front end runs the change,
  that Session still refuses a save (`pending_changes`) until it Loads the Job again. Today's
  behaviour, and on the safe side; Stage 10 owns the Session rules.
- Setting a value back in the GUI form and clicking Run Docking still stages a dock plan (the form
  differs from the last checkpoint). Cancelling it leaves nothing pending (EC15).
- Open questions: none.

Design approved 2026-12-07 (by /approve-stage).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/9/`
- Characterisation: needed — `tests/characterization/9/`, the both-front-ends Session table on
  temp Jobs (this suite is reused by Stage 10). It must pass on today's code and after, so it leaves
  out the three intended differences in "Goal check"
- Port contract suite: not needed
- Eval set: not needed

## Close report

(2026-12-07)

**Delivered:** see "Delivered" below.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `3474 passed, 126 skipped, 103
deselected in 608.54s` (includes `tests/acceptance/9`, `tests/characterization/9` and every earlier
spec test).
· GUI tier (`mcp-docking-ui:latest`, the repo mounted) → `239 passed`, run before the last two
commits (a type annotation and unit tests). Chemistry and receptor tiers: not run; no chemistry
code changed.
· Lint and architecture: `pre-commit run --all-files` → all passed (ruff, import-linter); ratchet
`ruff_baseline: 106 -> 106`, `importlinter_ignores: 6 -> 6`; `tools/check_contracts.py` all valid;
`tools/ci_guard.py` ok.
· Types: mypy in a container with `requirements.txt` → `Found 26 errors in 6 files`. The stage had
added two (63); annotating the run's `results` dict removed them and 35 older ones, so the baseline
in `pyproject.toml` went from 61 to 26.
· Spec files: `git diff stage-9-start..HEAD -- tests/acceptance/9 tests/characterization/9
docs/stages/9/acceptance.md` is empty.

**Mutation testing:** a scratch copy of `tools/mutate.sh --tag stage9` that also runs
`tests/acceptance/9`, on all of `workflow_state_manager.py` and the functions the stage changed in
six other files → `1303/1512 killed`, 208 survived, 1 timeout. The five functions whose survivors
had logic in them were re-run after the new tests (`9ff044c`): their survivors fell from 125 to 71.
Combined: **1357/1512 killed (89.7%)**, 154 survived, 1 timeout.
Not measured: `execute_workflow` and `_handle_search_ligand` (the stage changed a few lines of each).
- Killed by the new tests (54): the CLI's merge of a Rerun's results, the CLI's save refusal after
  an unfinished run, `_is_unstarted`, the record rule with no latest Parameters, and the GUI's plan
  after a completed partial run.
- Equivalent (no behaviour differs): `cast(None, …)` in `refresh_pending` and `save_block`, and the
  other spelling of the manifest file name in `open_existing` (its checkpoints decide too).
- Not killed, text only: log lines and the CLI's and GUI's printed sentences.
- Not killed, defaults for fields every writer sets: the `.get(key, default)` mutants in
  `list_revisions`, `get_current_revision`, `_step_after` and the CLI merge.
- Not killed, small logic older than the stage: the lock file's name, `list_revisions`' timestamp,
  a draft that is not a dict, the checkpoint's `source` in `plan_redock`, the viewed Job in
  `resume_session`, and the list `undo` prints. Recorded in Future Work.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| A GUI save failed in a test run, twice, each time once | `tests/characterization/9`, `tests/acceptance/9` | design phase; not in either full run at close | Leave until it repeats with its text, because the cause is unverified | `.scratch/stage9-findings/issues/01` |
| The GUI page reloaded once by itself after the container restart and lost the loaded Session | `ui_nice/app.py` (suspect) | real-data step 3, first try; the second try was fine | Leave until it repeats, because nothing on disk is affected | `.scratch/stage9-findings/issues/02` |
| Ctrl+C in the CLI leaves moldina-runner docking | CLI, `orchestrator.py` | known from the design | Defer: the gate now refuses the save and the runner refuses a second dock | Future Work (new row) |
| After a value is set back, the CLI still prints "Type 'rerun'" and the GUI still stages a dock plan | `nlp_orchestrator.py`, `ui/core/run_control.py` | known from the design | Defer to Stage 10: harmless, nothing stays pending | Future Work (new row) |
| A second tab keeps its own pending set; a save already copying is not stopped by a run that starts | `interactive_session.py` | known from the design | Defer to Stage 10, which owns the Session rules | Future Work (new row) |
| About 150 mutation survivors | as listed above | mutation run | Defer: text and defaults, mostly older than the stage | Future Work (new row) |

Deviation from the build rules: slices 5 (R3-19) and 6 (docs) each also carry clean-up that could
have been a commit of its own.

**3. Docs updated:** new `docs/contracts/job-folder.md`; `docs/STATE_PERSISTENCE_STRATEGY.md`,
`docs/GUI_GUIDE.md`, `docs/LLM_ORCHESTRATION.md`, `docs/plan.md` · pre-existing drift fixed: what the
CLI's `undo` does with a Revision that holds only state, and when it clears pending changes ·
GLOSSARY: **Run record** (new), **Save gate** (updated).

**4. Acceptance run sheet:**

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A1–A15, A17 | executable, see acceptance.md | all passed in the full suite |
| A16 | No new exception; every earlier spec test green | import-linter passed (pre-commit); ratchet `6 -> 6` and `106 -> 106`; every earlier spec test green |
| Real-data 1 | it loads, and the plan is all five Steps, as today. | loaded a copy of the Job; plan: Get input files, Prepare ligands, Prepare protein, Run docking, Generate visualization |
| Real-data 2 | after `undo 1` the plan is dock + visualize only. After the second undo: "The results come from these parameters — nothing to rerun.", Run Docking says there is nothing to redock, and the save works. | as expected; the second centre's Revision was 7 |
| Real-data 3 | the first save is refused ("A run of this session has not finished …") and writes no folder in `saved_results/`; Run Docking plans the Steps again; after it completes, the save works. | as expected on the second try; on the first the page reloaded by itself (issue 02) |

Executable acceptance tests: `python3 -m pytest tests/acceptance/9 tests/characterization/9 -p
no:cacheprovider` (run as part of the full suite above) · acceptance files unchanged since
approval: yes

**5. Real-data example:** the three steps above, driven by a headless browser on the throwaway stack
`dockingtest-2d4187d3` (images `:stage9`, no LLM), removed afterwards.
```
1  Rerun plan: 1. Get input files 2. Prepare ligands 3. Prepare protein 4. Run docking 5. Generate visualization
2  undo 1  -> Restored revision 1. The results panel still shows the last run — click Run Docking to rerun ...
              Rerun plan: 1. Run docking 2. Generate visualization   (cancelled)
   undo 7  -> Restored revision 7. The results come from these parameters — nothing to rerun.
   Run Docking -> No parameter changes detected — nothing to redock.
   save results as second -> Saved bundle second (scope: all) to .../saved_results/second.
3  UI restarted at "1 / 25 ligands docked"; run_record.json: run 1 completed, run 2 running
   save results as during -> Cannot save: A run of this session has not finished — wait for it, or if it
              was interrupted, click Run Docking again.        (no saved_results folder)
   Run Docking -> Rerun plan: 1. Run docking 2. Generate visualization   (completed in 65 s)
   save results as after -> Saved bundle after (scope: all) to .../saved_results/after.
              run_record.json: run 1 completed, run 2 running, run 3 completed
```

**6. Secrets scan:** `gitleaks detect --log-opts="stage-9-start..HEAD"` → 8 commits scanned, no leaks found; the keyword grep
matches only ordinary words ("keys", "monkeypatch"); `.env` is ignored.

**7. Commits in this stage** (and this close commit):
```
9ff044c test: cover the Rerun merge, the save refusal and the record's edges
954ae3c fix(types): annotate the run's results and lower the mypy baseline to 26
94603f5 docs: describe the run record
652ce97 refactor(orchestrator): keep the Revision file layout in WorkflowStateManager
8f7d05a feat(session): refuse a save while the latest run has not ended, and redo its Steps
b43f397 feat(session): undo, Load and parameter changes follow the run record
ac6393c feat(orchestrator): derive the pending parameters from the run record
acae3e6 feat(orchestrator): record each run of a Job in run_record.json
```
Status: AWAITING ACCEPTANCE

## Acceptance findings
Accepted 2026-12-07 (owner, `/accept-stage 9 accepted`, no findings).
Acceptance amended 2026-12-14: the session driver (`tests/characterization/9/session_driver.py`) builds the orchestrator through `harness.orchestrator`, and its `FakeTools` takes the tool-call port's shape (`call`, `healthy`), keeping its old callable form only until Stages 11 and 12 are amended ("Harness needed" in acceptance.md), so Stage 13's changes touch only the harness; no check changed meaning (owner, /amend-acceptance 9).
Acceptance re-frozen 2026-12-14 (owner, /approve-stage 9; `FakeTools.__call__` kept, unused since Stages 11 and 12 were amended).

## Delivered
Every run started through `execute_workflow` was recorded in the Job's `run_record.json`: `running`
before its first Step, then how it ended and which Parameters Revisions it used.
`WorkflowStateManager` derived from it which parameters still had to run, so Load and undo in both
front ends marked exactly what differed from what ran, and a value changed back counted as run. The
save gate refused while the latest run had not ended or the record was damaged, and Run Docking and
`rerun` planned such a run's Steps again. Jobs without a record behaved as before. The Revision file
layout was kept in `WorkflowStateManager` alone (R3-19), and the record was documented as a contract.
