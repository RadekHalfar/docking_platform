# Contract: job folder

| Field | Value |
|---|---|
| Version | 1.4.0 |
| Status | active |
| Producer (owner) | orchestrator (`services/llm_orchestrator`) and `moldina-runner`; the downloader and the ligand preparer write their metadata files |
| Consumers | CLI (`nlp_orchestrator.py`), GUI (`ui/core`, `ui_nice`), Comparison (`job_comparator`), `benchmark_docking.py` |
| Format | JSON and text files in one folder per Job on the shared volume (`OUTPUT_BASE`); the JSON files described in JSON Schema 2020-12 |
| Machine-readable definition | `contracts/job-folder/job-folder.v1.schema.json`: one `$defs` entry per JSON file |
| Examples | `contracts/job-folder/examples/` (`<definition>.<case>.json`) |

## Purpose
A Job's folder holds everything its runs read and write. Both front ends read it, from containers
that mount the shared volume at different paths (`common/path_utils`).

## Mount paths
The shared volume is `<OUTPUT_BASE>`: `/app/orchestrator_output` in the four Tool services and
`chem-runner`, `/workspace/orchestrator_output` in the GUI and in the CLI's `script-runner` (where
the orchestrator runs), and the repository's `orchestrator_output/` on the host. A path written into a file is the writer's own
(the services write `/app/orchestrator_output/...`); `common/path_utils` maps one container's path
to another's, and every reader maps before it opens a path it read from a file. A Job folder is
`<OUTPUT_BASE>/job_<YYYYMMDD>_<HHMMSS>_<6 hex>/` (`common.utils.generate_job_id`); Job clean-up
(`cleanup-jobs`) considers only folders of that form.

## Files
Each file below has one writer, the readers that rely on it, and a schema (`$defs.<name>` of the
v1 schema) for a JSON file or a format statement for a text file. Every write of a JSON file is
atomic (a temporary file moved into place); `job.log` is appended under `.job_log.lock`. Files
starting with `.` are locks.

### `workflow_manifest.json`
The Job's Revision history: `current_revision` and one event per checkpoint (`parameters_update`,
`state_update`, `undo_restore`), oldest first.
- **Writer:** `WorkflowStateManager`, under `.workflow_manifest.lock`, with each checkpoint.
- **Readers:** `WorkflowStateManager` (Revisions, undo, history, whether a run record is stale); the
  Sessions listing through it.
- **Schema:** `$defs.workflow_manifest`.

### `checkpoints/`
`rev_<NNNNNN>_parameters.json` (one Parameters Revision: `revision`, `timestamp`, `source`,
`parameters`) and `rev_<NNNNNN>_state.json` (the runtime state after a Step: `revision`,
`timestamp`, `step`, `state`), numbered by Revision.
- **Writer:** `WorkflowStateManager`, with the manifest event of the same Revision.
- **Readers:** `WorkflowStateManager` (latest Parameters and state, undo, pending Parameters).
- **Schema:** `$defs.checkpoint_parameters` and `$defs.checkpoint_state`.

### `workflow_parameters.json`, `workflow_state.json`, `draft_parameters.json`
Copies of the latest Parameters and state checkpoints, and the Parameter edits not yet
checkpointed (overwritten in place; no Revision).
- **Writer:** `WorkflowStateManager`.
- **Readers:** `WorkflowStateManager` (the draft: the GUI's Setup form, `ui/core/run_control` and
  `ui/core/sessions`, through it).
- **Schema:** `$defs.workflow_parameters`, `$defs.workflow_state`, `$defs.draft_parameters`.

### `workflow_results.json`
What the Job's runs produced: `job_id`, `job_name`, `services_executed`, `results` (one stored
result per Step, merged across runs: a later run's Step replaces the earlier one's), `errors` and
`status` (`completed`, `failed`, `cancelled`). A stored Step result is its Tool's result as the
Tool's contract defines it, with `status` and, for `get_input_files`, `input_renames`, and for
`visualize`, `receptor_pdb`.
- **Writer:** `WorkflowOrchestrator.execute_workflow`, under `.workflow_results.lock`, once when a
  run ends; the Sessions listing's rename (`ui/job_history.rename_job`) rewrites `job_name`.
- **Readers:** every reader goes through `services/llm_orchestrator/workflow_results.read_results`:
  the orchestrator (merging runs), the interactive session (save gate, Load), Comparison
  (`job_comparator`), the Sessions listing (`ui/core/sessions`, `ui/job_history`), the CLI and
  `benchmark_docking.py`.
- **Schema:** `$defs.workflow_results`.

## `run_record.json`
Which runs the Job had, how each ended, and which Parameters each used.

- **Writer:** `WorkflowStateManager`, called by `WorkflowOrchestrator.execute_workflow`: once before
  the first Step, again when a Step finds changed Parameters, and once after `workflow_results.json`
  is written. Each write is atomic and under the lock `.workflow_manifest.lock`.
- **Readers:** `WorkflowStateManager` only, for the save gate, Load, undo and Rerun planning of both
  front ends. Other code asks it (`list_runs`, `pending_parameters`, `unended_run`, `steps_to_redo`).

- **Schema:** `$defs.run_record`.

Top level: `version` (1), `job_id`, and `runs`, oldest first. Each run:

| Field | Type | Meaning |
|---|---|---|
| `run` | integer | Number of the run in this Job, from 1 |
| `status` | string | `running`, `completed`, `failed` or `cancelled` |
| `started_at` | string | ISO 8601, UTC |
| `ended_at` | string or null | ISO 8601, UTC; null while `running` |
| `services` | list of strings | The Steps the run was asked for |
| `services_executed` | list of strings | The Steps this run finished itself; empty while `running` |
| `parameters_revisions` | list of integers | The Parameters Revisions its Steps read; empty only when the Job has no Parameters checkpoint |
| `end_revision` | integer or null | The Job's current Revision when the run ended; null while `running` |
| `preparation_version` | object or null | `receptor` and `ligand` preparation versions behind the Job's results, each null when unknown; null while `running` |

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

### Semantics
- A latest run that is `running` is going or was interrupted (Ctrl+C, a killed process); the file
  does not tell which (`.run.lock` does). Saving is refused until a later run ends.
- **Missing file, or no completed run:** the Job counts as one without a record. What is pending is
  then estimated from the Revision history.
- **Stale:** a Step checkpoint (`state_update` in the manifest) newer than the last `end_revision`
  was written by a build without the record. Treated as a missing file.
- **Damaged:** treated as a missing file, except that saving is refused and a Rerun includes every
  Step. The next run replaces it.

## `.run.lock`
An empty file whose OS lock (`fcntl.flock` on Linux, `msvcrt.locking` on Windows) a live run holds
for as long as it runs.
- **Writer:** `WorkflowOrchestrator.execute_workflow`, through `services/llm_orchestrator/job_run.held_run`,
  before the run is recorded or any Tool is called; the file is created when missing and never
  removed.
- **Readers:** every `execute_workflow` on the Job: a second run while the lock is held is refused
  with `JobAlreadyRunning`, and records and calls nothing. The OS frees the lock when the run's
  process dies, so a Job whose run was interrupted runs again at once.
- **Format:** no content; only the lock means anything. Its name ends in `.lock`, like the other
  locks, so the unstarted-Job check and folder listings skip it.

## Docking files
### `docking_box.json`
An older Job's Docking box: `job_id`, `center`, `box_size`, `source`. Only Jobs from before the box
moved into the Parameters have one; no code writes it today.
- **Writer:** none today (the interactive PyMOL box helper of older builds).
- **Readers:** the saved-bundle writer (`save_results_bundle`), which keeps its `source` tag when its
  box matches the Parameters.
- **Schema:** `$defs.docking_box`.

### `docking_results/current_docking_run.json`
The live-run pointer: `run_id` and `started_at` of the Job's current docking run.
- **Writer:** the orchestrator, before it calls `run_docking` (`common/docking_stop.write_current_run`).
- **Readers:** `common/docking_stop` (`read_current_run`, `current_run_file`), used by the Results
  view's progress, the GUI's Stop button (`ui/orchestrator_bridge`), the save gate when it copies a
  run's outputs (`interactive_session._copy_run_outputs`), the orchestrator (which points it back
  after a failed dock) and `benchmark_docking.py`.
- **Schema:** `$defs.current_docking_run`.

### `docking_results/docking_progress_<run_id>.json`
A docking run's progress: `run_id`, `seed` (the random seed the run docked with), `total`,
`completed`, `failed`, `status` and the ligands `in_progress`; `error` on a failed run. `status` is `running` until the run ends, then
`completed`, `failed` or `stopped`, and a terminal state is final.
- **Writer:** `moldina-runner`, atomically, on every start and finish.
- **Readers:** the Results view (`ui/core/results_view.read_docking_progress`), through the pointer;
  readers treat anything but `running` as finished.
- **Schema:** `$defs.docking_progress`.

### `docking_results/center_<run_id>.txt` and `parameters_<run_id>.txt`
The Docking box the run used and its parameter summary.
- **Writer:** `moldina-runner`, before the first ligand.
- **Readers:** `moldina-runner` (the binary's `--config`); `benchmark_docking.py` and people read the
  box from `center_<run_id>.txt`.
- **Format:** text. `center_<run_id>.txt` is six `key = value` lines (`center_x`, `center_y`,
  `center_z`, `size_x`, `size_y`, `size_z`, in Å); `parameters_<run_id>.txt` is a `#` comment line
  and one `key = value` line per setting (`run_id`, `docking_algorithm`, `receptor`, one `ligand`
  per ligand, `config`, `seed`, `exhaustiveness`, ...; `cpu` in Vina mode, which is the mode that
  uses it), plus `population` and a bare `search_alg_PSO` line in PSO mode.

### `docking_results/STOP_REQUESTED_<run_id>`
The stop flag of one run; its presence is the signal, its content is not read.
- **Writer:** `common/docking_stop.request_docking_stop`, from the GUI's Stop button, from
  `moldina-runner`'s tool timeout and from the orchestrator when its `run_docking` call fails.
- **Readers:** `moldina-runner`, polling while it docks. Nobody deletes a flag; a new run has a new
  id.
- **Format:** an empty file (or any content); only its name matters.

### `docking_results/<ligand_id>_out.pdbqt` and `<ligand_id>_moldina_output.log`
Each docked unit's poses and the Moldina invocation's output (see Per-ligand file names below).
- **Writer:** `moldina-runner`, one pair per unit.
- **Readers:** the pose converter (`convert_docked_poses`) reads the PDBQT; the save gate copies both
  into a bundle; people read the log.
- **Format:** the PDBQT is the engine's multi-model file; `_moldina_output.log` is `=== STDOUT ===`,
  the binary's stdout (its mode table), a blank line, `=== STDERR ===` and its stderr. Only this
  framing is part of the contract; the mode table inside it is the engine's own output.

### Fixed-name fallbacks
Jobs from before run ids have `docking_results/center.txt`, `parameters.txt`,
`docking_progress.json` and `STOP_REQUESTED` instead of the run-id names, and no pointer. Readers
fall back to the fixed names when there is no pointer (`common/docking_stop.current_run_file`);
`$defs.docking_progress` describes both progress files.

## Logs and metadata
### `job.log`
The Job Log: one line per event, appended.
- **Writer:** `common/job_log.append_job_log`, from the orchestrator (each Step's start, end and
  warnings, a failure's traceback), `WorkflowStateManager` (each checkpoint) and the save gate.
- **Readers:** the GUI's Job Log viewer (`ui/core/results_view.job_log_if_changed`, the last 500
  lines) and people.
- **Format:** UTF-8 text, one line per entry: `<ISO 8601 UTC timestamp> [<LEVEL>] <message>`;
  a traceback continues over the following lines.

### `downloads/<protein_id>_download_meta.json` and `prepared/preparation_meta.json`
The download's and the ligand preparation's results as the Tools returned them.
- **Writer:** `rcsb-downloader` (`ligands_download_meta.json` when no protein was asked for) and
  `ligand-preparer`.
- **Readers:** people; no code reads them back.
- **Schema:** `$defs.download_meta` and `$defs.preparation_meta`.

## Per-ligand file names
Each docked ligand's files are named after its `ligand_id`: `docking_results/<id>_out.pdbqt`,
`docking_results/<id>_moldina_output.log` (moldina-runner) and
`visualization/<id>_poses.{sdf,pdb,mol2}` (the pose converter). A **co-docked** run (`co_dock`)
has one id for the whole assembly, `complex_` and each distinct ligand in first-appearance order,
a repeated one written `<n>x<ligand>` (`complex_2xATP`, `complex_2xATP_HEM`, or
`complex_<N>ligands` past 64 characters), so its files are `complex_2xATP_out.pdbqt`,
`complex_2xATP_moldina_output.log` and `complex_2xATP_poses.sdf`. The id is a value, not a new
shape: readers that strip the `_out` / `_poses` suffixes map these files back to the assembly's
entry in `workflow_results.json`, whose `ligand_ids` name the copies. A reader never parses the
copies out of the id.

## Compatibility policy
- Additive keys only: a new key in a JSON file, or a new file, is a minor version. Every reader
  tolerates unknown keys and missing optional ones (checked per file by `tests/contract/14/`).
- A changed shape, a renamed or moved file, or a changed meaning is a major version and needs a
  compatibility review: Jobs written by older builds stay on the volume and are read by newer ones.
- `run_record.json` can be deleted: the Job then behaves as one without a record.
- The schema and its examples are checked by `tools/check_contracts.py`; the consumers are run on
  the examples by `tests/contract/14/test_14_consumers.py`, and a real Job folder is validated
  against the schema by `tests/acceptance/14/test_stage14_real_data.py`.

## Changelog
| Version | Date | Change | Deprecation window |
|---|---|---|---|
| 1.4.0 | 2026-12-28 | Additive: `seed` in `docking_progress_<run_id>.json`, the random seed the run docked with, and a `seed` line in `parameters_<run_id>.txt`; its `cpu` line is written in Vina mode only, the mode that uses it | — |
| 1.3.0 | 2026-12-24 | `.run.lock`: the lock a live run holds, so a Job runs once at a time | — |
| 1.2.0 | 2026-12-14 | Active: every file of the folder with its writer, readers and schema or format; the mount paths; the live-run protocol (pointer, progress, stop flag) and the fixed-name fallbacks; the v1 schema with examples | — |
| 1.1.0 | 2026-12-09 | Per-ligand file names, and the co-docked assembly id as one of their values | — |
| 1.0.0 | 2026-12-07 | `run_record.json` | — |
