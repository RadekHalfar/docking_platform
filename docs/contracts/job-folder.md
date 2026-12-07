# Contract: job folder

| Field | Value |
|---|---|
| Version | 1.0.0 |
| Status | draft: only `run_record.json` is described so far |
| Producer (owner) | orchestrator (`services/llm_orchestrator`) |
| Consumers | CLI (`nlp_orchestrator.py`), GUI (`ui/core`) |
| Format | JSON files in `<OUTPUT_BASE>/<job id>/` on the shared volume |

## Purpose
A Job's folder holds everything its runs read and write. Both front ends read it, from containers
that mount the shared volume at different paths (`common/path_utils`).

## `run_record.json`
Which runs the Job had, how each ended, and which Parameters each used.

- **Writer:** `WorkflowStateManager`, called by `WorkflowOrchestrator.execute_workflow`: once before
  the first Step, again when a Step finds changed Parameters, and once after `workflow_results.json`
  is written. Each write is atomic and under the lock `.workflow_manifest.lock`.
- **Readers:** `WorkflowStateManager` only, for the save gate, Load, undo and Rerun planning of both
  front ends. Other code asks it (`list_runs`, `pending_parameters`, `unended_run`, `steps_to_redo`).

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
  does not tell which. Saving is refused until a later run ends.
- **Missing file, or no completed run:** the Job counts as one without a record. What is pending is
  then estimated from the Revision history.
- **Stale:** a Step checkpoint (`state_update` in the manifest) newer than the last `end_revision`
  was written by a build without the record. Treated as a missing file.
- **Damaged:** treated as a missing file, except that saving is refused and a Rerun includes every
  Step. The next run replaces it.

## Compatibility policy
Additive keys only. Readers ignore unknown keys. The file can be deleted: the Job then behaves as one
without a record.

## Changelog
| Version | Date | Change | Deprecation window |
|---|---|---|---|
| 1.0.0 | 2026-12-07 | `run_record.json` | — |
