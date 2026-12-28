# Contract: saved-bundle

| Field | Value |
|---|---|
| Version | 1.3.0 |
| Status | active |
| Producer (owner) | the save gate: `services/llm_orchestrator/interactive_session.save_results_bundle`, called by the CLI's `save` command and the GUI's Save button (`ui/core/save_results`) |
| Consumers | people, who keep, move or archive a bundle; no code reads a bundle back today (the Results view's file downloads skip `saved_results/`) |
| Format | a folder of JSON and pose files; the JSON files described in JSON Schema 2020-12 |
| Machine-readable definition | `contracts/saved-bundle/saved-bundle.v1.schema.json`: `$defs.metadata` and `$defs.docking_box` |
| Examples | `contracts/saved-bundle/examples/` (`<definition>.<case>.json`) |

## Purpose
A saved bundle is a snapshot of the results of one Job at one Revision, kept inside the Job folder
under a name the user chose, so later runs of the same Job cannot overwrite what was saved. It
says which Parameters and which preparation produced the affinities it holds, so two bundles are
compared only when their preparation matches.

## Operations or messages
| Name | Direction | Request / payload | Response | Errors |
|---|---|---|---|---|
| save | front end → save gate | Job folder, bundle name, scope (`docking`, `visualization` or `all`), the Revision and its Parameters | `saved_results/<bundle name>/` written | refused while the latest run is unfinished or did not complete (the save gate's `save_block`); a name that exists or is not a plain name is refused |

The folder `<job>/saved_results/<bundle name>/` holds:

| Item | Scope | What it is |
|---|---|---|
| `metadata.json` | always | what the bundle holds and how its results were made; `$defs.metadata` |
| `docking_box.json` | always, when the Parameters hold a box | the Docking box the results were docked in; `$defs.docking_box` |
| `docking_results/` | `docking`, `all` | the poses: a copy of the run's `docking_results/` files for the docked ligands (`<ligand_id>_out.pdbqt`, `<ligand_id>_moldina_output.log`, the run's `center_<run_id>.txt`, `parameters_<run_id>.txt`, `docking_progress_<run_id>.json` and `current_docking_run.json`) |
| `visualization/` | `visualization`, `all` | the converted poses (`<ligand_id>_poses.sdf`, `.pdb`, `.mol2`) of the docked ligands |

### `metadata.json`
| Field | Type | Meaning |
|---|---|---|
| `name` | string | the bundle's name |
| `job_id` | string | the Job it was saved from |
| `source_revision` | integer | the Revision whose results it holds |
| `timestamp` | string | when it was saved, ISO 8601 UTC |
| `scope` | `"docking"` / `"visualization"` / `"all"` | what was asked for |
| `artifacts` | array | what was really included: `docking_results`, `visualization`, `docking_box.json` |
| `steps_saved` | array | the Steps whose results it saves, in Workflow order: those the Job's `workflow_results.json` lists as run and the scope keeps; absent before 1.1.0 |
| `parameters` | object | the Parameters of that Revision, with the search numbers the dock really ran with in place of the ones asked for (a run asked for with `exhaustiveness: 1000` that ran at 64 records 64) |
| `applied` | object | those search numbers on their own, as the dock's result reported them (`exhaustiveness`, `population`, `num_modes`, `energy_range`); absent before 1.2.0, and for a Job whose dock reported none |
| `seed` | integer | the random seed the saved run docked with, as its result reported it, so the bundle's poses can be produced again; absent before 1.3.0, and for a Job whose dock recorded none |
| `preparation_version` | integer or null | the receptor **Preparation version** behind the affinities; null for results from before versioning |
| `preparation` | object or null | the receptor provenance (`version`, `method`, `charges`, `ph`) and the ligand's under `ligand`; null when unknown |

### `docking_box.json`
`job_id`, `center`, `box_size` (each three numbers, Å) and `source`: `parameters_snapshot`, or the
`source` of an older Job's own `docking_box.json` when its box matches the Parameters.

## Semantics
- Ordering: a second save under an existing name is refused unless the caller asks to overwrite,
  and the front ends offer `<name>_<HHMMSS>` instead; an overwrite replaces the whole folder.
- Idempotency and retries: a save is written into a staging folder and moved into place, and a
  failed save removes its staging folder (and restores a bundle it was replacing), so a retry
  starts clean.
- Size and rate limits: the bundle copies only the docked ligands' files of the current run.
- Time, ids and units: timestamps ISO 8601 UTC; coordinates in Å.

## Errors
| Code | Meaning | Consumer should |
|---|---|---|
| `preparation_version` null | the results predate preparation versioning | warn that its affinities are not comparable with versioned ones; do not refuse the bundle |
| `docking_box.json` absent | the Parameters held no box and the Job had no `docking_box.json` | read the box from `metadata.json`'s `parameters`, if any |

## Security
A bundle is written inside its Job folder on the shared volume, with the folder's permissions; it
holds paths and chemistry results, no credentials. The name is checked to be a plain name before
anything is written.

## Compatibility policy
- Additive keys only: a new key in `metadata.json` or `docking_box.json`, or a new file in the
  bundle, is a minor version; every reader tolerates unknown keys.
- `preparation_version` is required (null allowed) from the start of versioning; a reader warns
  rather than fails on an older bundle without it or with null.
- A renamed or removed key, or a changed layout, is a major version and needs a compatibility
  review: bundles saved by older builds stay in Job folders.
- The schema and its examples are checked by `tools/check_contracts.py`; a bundle saved from a
  real Job is validated against the schema by `tests/acceptance/14/test_stage14_real_data.py`.

## Changelog
| Version | Date | Change | Deprecation window |
|---|---|---|---|
| 1.3.0 | 2026-12-28 | `seed` in `metadata.json` (additive): the random seed the saved run docked with, so its poses can be produced again | — |
| 1.2.0 | 2026-12-25 | `applied` in `metadata.json` (additive), and `parameters` now carries the search numbers the dock applied rather than the ones requested, so a bundle never records a value that was clamped away (no documented client is affected: no code reads a bundle back, and for the people who keep one a clamped number was wrong wherever it was shown) | — |
| 1.1.0 | 2026-12-24 | `steps_saved` in `metadata.json` (additive) | — |
| 1.0.0 | 2026-12-14 | Initial version: the folder's layout, `metadata.json` and `docking_box.json` with the v1 schema and examples | — |
