# Hybrid Workflow Persistence

## Overview
The workflow uses a hybrid persistence model that combines:
- latest files for simple runtime reloads
- immutable revisioned checkpoints for audit history and in-session undo (`undo <rev>` in the interactive CLI; **Restore revision** / `undo <rev>` in the GUI)

This is implemented in `services/llm_orchestrator/workflow_state_manager.py` and integrated into the parser, the orchestrator, the CLI and the GUI.

The CLI (`nlp_orchestrator.py --interactive`) and the GUI share the same
machinery:

- **Checkpointed parameters.** `ui/orchestrator_bridge.py::start_workflow()`
  accepts and threads through a `state_manager`, and the GUI keeps one
  `InteractiveSession` per browser client (`GuiSession.interactive_session`,
  `ui/core/state.py`) bound to the active job's `WorkflowStateManager`. The
  first **Run Docking** click creates it
  (`save_parameters_checkpoint(..., source="initial_parse")`).
- **Redock after a change.** Every later click while that job is active
  diffs the form against the last checkpoint. If anything changed, it
  checkpoints the new parameters (`InteractiveSession.change_parameters()`),
  plans the rerun (`InteractiveSession.plan_rerun()`) -- the CLI calls the
  same two methods -- and executes it behind
  a **Confirm redock** button (see
  [docs/GUI_GUIDE.md](GUI_GUIDE.md#redocking-after-a-parameter-change)).
- **History and undo.** The GUI's **Revision history** panel and the
  `show history`/`undo N` chat commands use the same
  `list_revisions()`/`restore_revision()` as the CLI (see
  [docs/GUI_GUIDE.md](GUI_GUIDE.md#revision-history-and-undo) and
  [GUI behavior](#gui-behavior) below).
- **Result bundles.** The GUI's **Save results as…** panel and the
  `save results as <name>` chat command use the same
  `save_results_bundle()` (see
  [docs/GUI_GUIDE.md](GUI_GUIDE.md#saving-results-bundles) and
  [Save blocked when parameters are pending](#save-blocked-when-parameters-are-pending)).
- **Session resumption.** The GUI's **Load** button (both Session History
  and Failed Sessions) reconstructs a `WorkflowStateManager` against the
  selected job's existing `job_dir` and calls
  `session.activate(job_id, state_manager, last_results=...)`, so a session
  picked up after a browser refresh (which resets the GUI's in-memory state
  entirely) can be redocked immediately rather than only viewed read-only.
  Load also restores the session's parameters and the parameter widgets
  from that job's saved parameters (draft or checkpoint, see
  `draft_parameters.json` below). See
  [docs/GUI_GUIDE.md](GUI_GUIDE.md#session-history).
- **Stop.** The GUI's **Stop** button cancels cooperatively: it is checked
  between steps (see `WorkflowOrchestrator.execute_workflow`'s
  `cancel_event` parameter) and halts a running dock step within about a
  second via the run's `STOP_REQUESTED_<run_id>` flag file (see
  [docs/MOLDINA_DOCKING.md](MOLDINA_DOCKING.md#stopping-a-run)). The job is
  persisted with a `"cancelled"` workflow status alongside `"completed"` and
  `"failed"`; a cancelled job is not "completed", so it appears in the
  Failed Sessions list, not Session History (see
  [docs/GUI_GUIDE.md](GUI_GUIDE.md#failed-sessions)).

The rest of this document describes the interactive CLI session, except
where a section calls out GUI behavior explicitly.

## Files Written Per Job
For each job directory (`orchestrator_output/job_<id>/`), the system writes:

- `workflow_parameters.json`
  - latest persisted parameter set
  - includes `revision`, `timestamp`, `source`, `parameters`
- `workflow_state.json`
  - latest persisted runtime state
  - includes `revision`, `timestamp`, `step`, `state`
- `workflow_manifest.json`
  - monotonic revision counter and event log
  - includes `current_revision`, `events[]`
- `draft_parameters.json`
  - in-progress parameter edits saved via the GUI's **Save Session**
    button, before any Run Docking/redock. Deliberately outside the
    revision/manifest system: written via
    `save_draft_parameters()`/read via `load_draft_parameters()`/removed
    via `clear_draft_parameters()`, with no `job.log` entry and no
    revision bump — so it can't spam the audit history, and can't
    interfere with the GUI redock's diff (`ui/core/run_control.py::plan_redock()`), which always
    compares against `load_latest_parameters()` (the real checkpoint)
    regardless of whether a draft exists. A GUI Load (`ui/core/sessions.py::resume_session()`) prefers
    this file over `workflow_parameters.json` when both are present; it's
    deleted the next time a real checkpoint is saved for that job, and by
    a **Save Session** that finds no change against the checkpoint (a
    stale draft would otherwise bring back an edit the form was set back
    from). Save Session diffs the form against the checkpoint with
    `compute_changed_params()`, so an unchanged form is reported as
    unchanged.
  - **Defaults are filled in one place.** `WorkflowStateManager` stores
    every parameters checkpoint and draft with all defaults filled in
    (`workflow_definition.with_default_parameters()`), and fills them in
    again on read, so a file that lacks a parameter (e.g. one written by a
    version without `docking_algorithm`) reads as the default it ran with.
    `compute_changed_params()` fills both sides the same way. A key missing
    on one side is therefore never a change: no bogus redock plan, no
    `None -> 'moldina'` line in `job.log`.
- `run_record.json`
  - every run of the Job: how it ended and the Parameters Revisions it used
    ([contract](contracts/job-folder.md)). It decides what is pending
    ([below](#what-is-pending)) and whether a run has not ended
- `checkpoints/rev_XXXXXX_parameters.json`
  - immutable snapshot for each parameter update revision
- `checkpoints/rev_XXXXXX_state.json`
  - immutable snapshot for each runtime state checkpoint revision
- `job.log`
  - append-only, human-readable narration of the whole session timeline
    (parameter diffs, checkpoint/undo events, workflow start/step/finish,
    MCP calls, full tracebacks on failure) -- see `common/job_log.py` and
    [docs/LLM_ORCHESTRATION.md](LLM_ORCHESTRATION.md). Written by
    `WorkflowStateManager` and `WorkflowOrchestrator.execute_workflow()`
    regardless of whether a `state_manager` is attached, so it exists for
    every job. Both the CLI and the GUI attach a `state_manager` to their
    jobs, so the checkpoint/revision files above are written for both.

## Atomic Writes and Locking
All JSON writes are atomic:
1. write the payload to a temp file of its own beside the target
   (`.<name>.<random hex>.tmp`, removed on any failure)
2. replace the target via `os.replace(...)` (retried briefly on Windows,
   where a concurrent replace of the same target raises `PermissionError`)

This prevents partial/corrupt writes if a process crashes mid-save, and
concurrent writers of one file never share a temp file.

- Atomic write/read helpers are centralized in `common/file_io.py`.
- `load_json_dict` returns `None` only for a missing file; a corrupt one
  raises `CorruptJsonError` and an unreadable one `UnreadableJsonError`.
  Readers that can do without the file use `load_json_dict_or_none`.
- The manifest and the checkpoints are the Revision history and are read
  strictly: a corrupt or unreadable manifest, a missing manifest beside
  checkpoint files (`ManifestMissingError`), or a corrupt checkpoint being
  restored raises before anything is written. The GUI's Load reports
  "Could not load <job id>: …" and stays on its Session; the CLI's
  `show history` and `undo` print `❌ Cannot read the revision history: …`.
  Repair the file by hand; nothing rebuilds a manifest from its checkpoints.
  The "latest" and draft files are derived copies and read tolerantly.
- `FileLock` serializes `WorkflowStateManager._commit_revision()`, which
  allocates the next Revision and writes everything it consists of in one
  locked section: the parameters diff, the checkpoint file(s), the
  manifest, the "latest" file(s) and the `job.log` line, in that order, so
  a failed checkpoint write records no Revision. Optimistic concurrency
  checks are unnecessary on top of this: once writers are serialized by
  the lock, there's no race left for a compare-and-swap check to guard
  against.
- The lock file holds its holder's token. A lock older than `stale_after`
  (a crashed holder) is broken only by the waiter that creates
  `<lock>.break-<token>`, which renames the lock away only if that token is
  still there; `release()` removes only its own lock.

## Revision Model
Revisions are global per job and strictly increasing.
Each save operation increments revision and appends an event to manifest:
- `parameters_update` with details `{ "source": ... }`
- `state_update` with details `{ "step": ... }`
- `undo_restore` with details `{ "restored_from_revision": ... }`

This means parameter and state saves share one revision timeline.

## Where It Is Integrated

### 1) Parameter persistence on update
`WorkflowParser` supports a state manager and persists by default on updates.

- constructor accepts optional `state_manager`
- `set_state_manager(...)` to attach/detach persistence for a run
- `update_parameters(..., source=..., persist=True)` saves checkpoint when manager exists

File: `services/llm_orchestrator/workflow_parser.py`

### 2) Disk reload before each service step
`WorkflowOrchestrator.execute_workflow(..., state_manager=...)`:
- reloads latest parameters from disk before each step
- reloads latest runtime state from disk before each step
- saves runtime state checkpoint after each successful step

Path normalization used by orchestrator is centralized in `common/path_utils.py`.

File: `services/llm_orchestrator/orchestrator.py`

This is the key zombie-parameter guard: disk is re-read before step execution.

### 3) CLI run wiring
`process_workflow(...)`:
- creates one `WorkflowStateManager` per job
- persists initial parsed parameters (`source="initial_parse"`)
- attaches manager to parser during clarification
- reloads latest parameters before main execution
- passes manager into prep and execution flows
- detaches manager in `finally`

File: `nlp_orchestrator.py`

## Runtime Behavior Summary
1. Parse request
2. Validate + persist initial parameters
3. Clarification updates persist each parameter change
4. Before every step, reload latest parameters/state from disk
5. Execute step
6. Persist state checkpoint + revision snapshot
7. Continue until completion

## Why This Prevents Zombie Parameters
Without reload-before-step, stale in-memory values can survive longer than intended.
With this design:
- each step re-reads latest disk values
- latest file is source of truth for execution
- immutable checkpoint history preserves provenance

So stale memory is not trusted for step input.

---

## Revision History and Undo/Restore

### `WorkflowStateManager` methods

**`list_revisions() -> List[Dict]`**

Returns all recorded revision events from the manifest in chronological order.
Each entry includes:
- `revision` — integer, monotonically increasing
- `timestamp` — ISO-8601 UTC string
- `event_type` — one of `parameters_update`, `state_update`, `undo_restore`
- `details` — dict (e.g. `{"source": "interactive_update"}` or `{"restored_from_revision": 3}`)
- `has_parameters` — True when a `rev_XXXXXX_parameters.json` checkpoint exists
- `has_state` — True when a `rev_XXXXXX_state.json` checkpoint exists

**`load_checkpoint(revision: int) -> Dict`**

Reads both checkpoint files for `revision` (whichever exist) and returns:
- `revision`, `parameters` (dict or None), `runtime_state` (dict or None)

Raises `ValueError` when neither file exists for that revision.

**`restore_revision(revision: int) -> Dict`**

Promotes a prior checkpoint to the "latest" files:
1. Loads the checkpoint via `load_checkpoint`.
2. Overwrites `workflow_parameters.json` and/or `workflow_state.json` with the checkpoint values.
3. Writes new immutable checkpoint files under the new (incremented) revision number.
4. Records an `undo_restore` event in the manifest so the restore itself is auditable.

Returns the same dict as `load_checkpoint`.

### Interactive Commands

| Command | Behavior |
|---|---|
| `history` | Calls `list_revisions()` and prints a table of all events |
| `undo <revision>` | Calls `InteractiveSession.undo(n)`, updates latest files, marks what the results on disk do not come from as changed |

After `undo`, `session.pending_changed_params` holds the keys that have not run ([What is pending](#what-is-pending)), so `rerun` executes the Steps they affect. After an undo to the Parameters that produced the results, nothing is pending and the results can be saved.

The revision number must follow `undo` directly (`undo 3`, `undo rev 3`);
otherwise the CLI prompts for it and the GUI asks.

### Undo/Restore Flow

```
user: undo 3
  → session.undo(3)
      load_checkpoint(3)         # revision exists and has parameters
      restore_revision(3)        # overwrite latest files, record undo event
      clear_draft_parameters()   # or a GUI Load would prefer the draft
      refresh_pending()          # what differs from what ran
user: rerun
  → session.plan_rerun()         # the Steps to run, and what they are missing
  → execute_workflow(...)
  → session.record_run(results)  # a completed run clears what was pending
```

### GUI behavior

The GUI's **Restore revision** button and `undo N` chat command share
`ui/core/sessions.py::undo_to_revision()`. It calls the same
`InteractiveSession.undo()`, then:

- drops any staged redock plan;
- reloads the form via `load_session_params()`, which resets every `param_*`
  widget first, so a key the revision lacks can't survive.

It refuses while the tab's own bridge is running, because
`execute_workflow()` re-reads the latest parameters before every step. It
also refuses a revision with no parameters checkpoint (a runtime-state-only
revision), *before* restoring anything: restoring only `workflow_state.json`
would roll the runtime state back under results it no longer matches with
nothing marked to rerun, and the panel's dropdown never offers those
revisions either. The CLI's `undo` refuses them too.

`InteractiveSession.plan_rerun()` plans both front ends' Reruns from the changed
keys and `pending_changed_params`, plus the Steps of a run that has not ended
(`steps_to_redo()`). Only a run that **completes** clears it, in both front
ends. `InteractiveSession.activate()` resets
`pending` (the GUI reuses one session object across Loads).

### What is pending

`WorkflowStateManager.pending_parameters()` gives the keys whose latest values
the outputs on disk do not come from. `parameters_ran()` is its negation.

- From the run record: the keys that differ between the latest Parameters and
  any Revision used by the last completed run, by the last run of a Step the key
  affects, or by a run after either. A run that reused a Step's files (a redock
  without preparing the ligands again) therefore does not count for a change
  that Step must run. A failed or stopped run counts because it replaced files.
- When the record cannot say (an older Job, no completed run yet, a damaged or
  stale record): `CORE_PARAMS`, i.e. a full rerun, if no Step ran after the
  latest Parameters, else nothing.

`pending_changed_params` lives in memory only, so a Load (Sessions tab)
refreshes it from there (`InteractiveSession.refresh_pending()`). This keeps a
loaded session consistent: redock and save agree on whether the current
parameters have been docked.

A Rerun also plans the steps the last run was asked for and never reached
(every Step, when it did not complete and records no plan). Otherwise only
Steps the Job has executed are planned. This lets a session stopped during its
first dock step dock again. On the orchestrator side, `execute_workflow()`'s
results merge doesn't count a requested-but-unfinished step as executed, and
drops that step's older (now stale) result unless this run recorded its
own — so a stopped redock doesn't report `dock` as executed next to the
previous run's `visualize`.

### Safety Properties

1. `restore_revision` never silently ignores a missing revision — it raises `ValueError`.
2. The restore itself gets a new revision, so the undo is auditable and can itself be undone.
3. Only fields present in the checkpoint file are restored. If only a parameters checkpoint exists at that revision, runtime state is not touched.
4. `list_revisions` reads the manifest (not the filesystem), so it is consistent with what was actually written.

---

## Interactive Guardrails

### `last_status` reflects pending parameter changes

`InteractiveSession.state_snapshot()` returns `"parameters_changed"` as `last_status` whenever `pending_changed_params` is non-empty, overriding the last run status. Once a successful rerun clears `pending_changed_params`, the actual run status (e.g. `"completed"`) is shown again.

This means `show state` always reflects whether the current parameters match the last docked result.

### Save blocked when parameters are pending

The CLI and the GUI decide whether a save may go ahead with one function, the save gate
`save_block(session, *, running=False)` (`services/llm_orchestrator/interactive_session.py`).
It returns `None` when the save may go ahead, or a `SaveBlock` whose `code` is the first
refusing check, in this order: `no_job`, `running` (the GUI's own run; the CLI passes
`running=False`), a latest run in the run record that has not ended (`last_run_not_completed`
with status `running`) or a damaged record (the same code, status `None`), `pending_changes` (with
the `changed` keys), `parameters_not_run` (with the Parameters' `revision`),
`last_run_not_completed` (with the run's `status`, or `None` when `workflow_results.json` is
missing or unreadable). A run going in another front end and one that was interrupted (Ctrl+C, a
killed container) look the same; a Rerun that completes clears either. It reads `workflow_results.json` from the
Session's own Job folder. Each front end maps the code to its own text; the GUI's texts are
listed below.

`save results as <name>` is refused when `pending_changed_params` is non-empty:

```
❌ Cannot save: parameters changed since last docking (center, box_size).
   Run 'rerun' first, or 'undo' to revert parameters.
```

This prevents saving a bundle where the metadata parameters do not match the docking results on disk.
The pending changes are cleared only by a Rerun that completes; a failed, stopped or declined
Rerun keeps them. The CLI also refuses when the last run did not complete:

```
❌ Cannot save: the last run did not complete (status: failed).
   Run 'rerun' first.
```

The CLI also checks `WorkflowStateManager.parameters_ran()`: its `pending`
is per-process, so a revision restored in the GUI or in an earlier CLI
process would otherwise be saved over results it never produced.

**GUI.** The **Save results as…** panel and the chat `save
results as <name>` share `ui/core/save_results.py`: `plan_save()` (or
`plan_chat_save()`) plans the save on the event loop, `write_bundle()` copies
the files off it, and `finish_save()` reports the result. Like the CLI, it reads
the bundle's revision from `get_current_revision()` and its parameters from
`load_latest_parameters()`. Its guard, `save_block_reason()`, maps the save gate's code to these texts; it refuses:

- with no active session;
- while the tab's own bridge is running;
- while the latest run in the run record has not ended, in any front end;
- when `pending_changed_params` is non-empty;
- when `WorkflowStateManager.parameters_ran()` is False;
- when the session's `workflow_results.json` status is not `completed`.

The last two checks are the on-disk form of the `pending` check, so they
still hold after a Load or a restart, when `pending` (in memory only, see
[GUI behavior](#gui-behavior)) has been reset. Examples: a restore that was
never redocked, a redock plan that was cancelled, or a stopped or failed
redock. Without them, a bundle saved then would record parameters that never
produced its results — e.g. results docked with revision 10's parameters,
followed by five undocked restores, would be labelled revision 20.

**Overwrite and fallback name (CLI + GUI).**
`save_results_bundle(..., overwrite=True)` replaces the whole old bundle, so
a narrower-scope overwrite doesn't keep stale artifacts. The new bundle is
written to a `.<name>.partial` directory next to it and swapped in only once
complete, so a failed overwrite keeps the old bundle. A filesystem error
while writing (`OSError`) gives `success: False`, removes the partial copy
and keeps the old bundle. `timestamped_bundle_name()` gives the
`<name>_HHMMSS` fallback. If that name is taken, it adds `_2`, `_3`, ...,
and it shortens long names to stay within 64 characters. The CLI prints the
final name.

### Pre-flight parameter validation before rerun

Before showing the rerun plan or asking for confirmation, all required parameters for the planned steps are checked against `REQUIRED_PARAMETERS_BY_STEP`. If any are missing or empty:

```
❌ Cannot rerun — required parameters are missing:
   • center (required by 'dock')
   • box_size (required by 'dock')
   Update them with a command like 'set protein to 6lu7' or restore a complete revision.
```

This prevents a `KeyError` crash inside the orchestrator and gives the user a clear remediation path.

---

## Limits

Resuming a killed or crashed *process* is not supported. This is distinct
from the Load-based session resumption above: loading a Job whose run was
interrupted does not continue that run, but the next Rerun plans its Steps again.
Undo/restore only promotes an existing checkpoint file to the "latest"
files; it never re-runs or reloads an interrupted call. If the process
running `execute_workflow()` is killed mid-call (rather than stopped via the
GUI's cooperative Stop button, which always finishes cleanly), no code path
reloads checkpoints to resume that call. The atomic writes guarantee files
on disk are never left half-written, which is a different guarantee from
being able to pick an in-flight workflow call back up after a hard crash.

---

## Job Comparison

### What it reads

`compare_jobs()` (`services/llm_orchestrator/job_comparator.py`) reads each job's
`workflow_results.json` — the same file written at the end of `execute_workflow()` — and
extracts `results.dock.results[].{ligand_id, best_affinity}` for each job. No other
persistence file (parameters, state, checkpoints) is involved; comparison is purely a
read-only operation over completed jobs.

Column headers use each job's top-level `job_name` field when present (the optional,
non-unique display label set from the GUI's **Session name** field or renamed later via the
Sessions tab's **Rename** button — see [docs/GUI_GUIDE.md](GUI_GUIDE.md#naming-a-session)), falling
back to the job directory basename (i.e. the job ID) when a job has no name. Since the
label isn't unique, a label shared by several of the compared jobs gets each one's job ID
appended (`trial_a (job_…)`), in the GUI and the CLI alike, so every column label is distinct.

### CLI usage

```bash
python nlp_orchestrator.py compare orchestrator_output/job_abc orchestrator_output/job_xyz
```

This is handled as a special case at the very top of `main()`, before the LLM client or
orchestrator are constructed — comparing jobs needs no LLM and no MCP services, only
local files, so neither is initialized for this subcommand. `compare --help` prints its
usage and exits 0; `compare` with no folder prints the usage line and exits 1.

### How to interpret the table

Columns are jobs, rows are ligands, cells are best binding affinity in kcal/mol. A ligand
missing from a job's results shows `N/A`. Affinity is more favorable the more negative it
is, so `compare_jobs()`'s `best_per_ligand` picks the *minimum* (most negative) value per
ligand row across jobs.

A co-docked job ("two WWO ligands" with `co_dock`) has one row for its assembly
(`complex_2xWWO`, `affinity_scope: "assembly"`), and `compare_jobs()` reports each job's
`affinity_scope` so both front ends warn when it meets per-ligand rows. If a job's dock result
holds the same `ligand_id` more than once (only jobs from before repeats were refused), each
occurrence after the first is disambiguated as `WWO #2`, `WWO #3`, etc. in dock-result
order, so no duplicate result is silently dropped. These disambiguated rows only align
across jobs that have the same number of occurrences of that ligand — a job with a single
`WWO` has no `WWO #2` row, so that cell reads `N/A`.

Jobs whose receptors or ligands were prepared by another version or method, with other charges
or at another applied pH are not comparable, and both front ends say so
(`job_comparator.preparation_warning()`). Every prepared entry counts; two Jobs that mix the
same methods over different ligands read as alike.

---

## Test Coverage

`tests/test_llm_orchestrator.py`:
- `test_update_parameters_persists_when_state_manager_attached` — parser parameter updates persist through the manager
- `test_execute_workflow_prefers_latest_disk_parameters` — the orchestrator uses disk-loaded parameters over stale workflow input (reload-before-step)
- `test_saves_revisioned_checkpoints_and_latest_files` — revisions increment (`1,2,3`), immutable checkpoint files are created, and the latest parameter/state loaders return the expected payloads

`tests/test_workflow_state_manager.py`:
- `test_list_revisions_empty_initially`
- `test_list_revisions_is_monotonic`
- `test_list_revisions_event_types`
- `test_list_revisions_has_parameters_flag` / `has_state_flag`
- `test_load_checkpoint_parameters` / `_state` / `_both`
- `test_load_checkpoint_invalid_revision_raises`
- `test_restore_revision_updates_latest_parameters`
- `test_restore_revision_records_undo_event`
- `test_restore_revision_increments_current_revision`
- `test_restore_revision_also_restores_state_when_available`
- `test_restore_revision_invalid_revision_raises`
- `test_restore_revision_does_not_resurrect_stale_values`
- `test_available_revisions_returns_sorted`

`tests/test_job_comparator.py` covers `load_job_affinities()` and `compare_jobs()`
directly (missing files, empty dock results, missing-ligand alignment, best-per-ligand
selection). `tests/test_nlp_orchestrator.py` covers the `compare` subcommand's argument
handling and ASCII table formatting.

Run them in the dev container:

```bash
docker compose --profile dev run --rm --no-deps script-runner python -m pytest tests/test_llm_orchestrator.py tests/test_workflow_state_manager.py tests/test_job_comparator.py -q -p no:cacheprovider
```
