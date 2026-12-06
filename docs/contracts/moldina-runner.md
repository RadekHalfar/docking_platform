# Contract: moldina-runner

| Field | Value |
|---|---|
| Version | 1.0.0 |
| Status | draft (result fields; Stage 14 assembles the full tool contract) |
| Producer (owner) | `services/moldina_runner` |
| Consumers | `services/llm_orchestrator`, the GUI's progress view and Stop button (`ui/core/results_view`, `ui/orchestrator_bridge`), `benchmark_docking.py`, the pose converter in `ligand-preparer`, the redocking validation tier (`tools/redocking_run.py`) |
| Format | JSON (the tool result) and files in the job's docking folder |
| Machine-readable definition | none yet — Stage 14 writes `contracts/moldina-runner/` |
| Examples | the real example below; Stage 14 moves it to `contracts/moldina-runner/examples/` |

## Purpose
Docks prepared **Ligands** against a prepared **Receptor** inside a **Docking box**, with the
**Docking engine** in either **Docking algorithm**, and reports every **Pose** with its
**Affinity**. The orchestrator needs each ligand's poses or the reason it has none; the GUI
needs live progress and a way to stop the run; every reader needs to know which **Docking
box** produced which result.

This page covers the `run_docking` result fields and the per-run files the run writes.
Stage 14 assembles the full tool contract (request schema, the JSON-RPC envelope, error
codes) from this and its siblings.

## Operations or messages
| Name | Direction | Request / payload | Response | Errors |
|---|---|---|---|---|
| `run_docking` | orchestrator → moldina-runner | `receptor_path`, `ligand_paths`, `output_dir`, `center`, `box_size` (required); `docking_algorithm`, `cpu`, `population`, `exhaustiveness`, `num_modes`, `energy_range`, `parallel`, `max_workers`, `run_id` (optional) | the result object below | the call fails (`-32000`) when every ligand failed, on duplicate ligand stems, on a live run in `output_dir`, on an invalid `run_id` or algorithm, or on an invalid `center` or `box_size` (each must be three finite numbers, no bools, the sizes > 0; nothing is written); `-32003` on the server's tool timeout |

### Result
| Field | Type | Meaning |
|---|---|---|
| `status` | `"ok"` / `"partial"` / `"stopped"` | `ok` when every ligand docked; `partial` when some ligand failed and some docked; `stopped` after a stop request. When none docked and nothing stopped the run, the call fails instead |
| `stopped` | bool | true only with `status: "stopped"` |
| `run_id` | string | the **Docking run id** that names this run's per-run files: the caller's `run_id`, or one generated (`uuid4().hex[:12]`) |
| `docking_algorithm` | `"moldina"` / `"vina"` | the search that ran |
| `workers` | int | ligands docked at a time, after the CPU clamp |
| `total`, `successful`, `failed`, `skipped` | int | `skipped` counts ligands never docked because of a stop |
| `errors` | array of string | one `"<ligand_id>: <reason>"` per failed ligand |
| `failed_ligands` | array | one `{ligand_id, ligand_path, error}` per failed ligand, `error` without the id prefix |
| `results` | array | one per docked ligand, best `best_affinity` first: `{ligand_id, ligand_path, output_path, log_path, best_affinity, modes, num_modes_found, checksum}`; `log_path` is `<ligand_id>_out.log` when that file exists and otherwise `null`, which is what the runner produces today (the per-ligand log is `<ligand_id>_moldina_output.log`) |
| `config_file` | string | `<output_dir>/center_<run_id>.txt`, the Docking box this run used |
| `parameters_file` | string | `<output_dir>/parameters_<run_id>.txt` |
| `progress_file` | string | `<output_dir>/docking_progress_<run_id>.json` |
| `receptor`, `output_dir` | string | as given |

A ligand in `results` always has at least one parsed mode, a non-null `best_affinity` and
an `output_path` naming a non-empty PDBQT. A ligand fails, without stopping the others,
when Moldina cannot be run (a missing binary), its log cannot be written, Moldina exits
non-zero, or it exits 0 with `no poses produced (<reason>)`: `no mode table in Moldina's
output`, `no output file` or `empty output file`.

### Per-run files in `output_dir`
| File | Written by | Contents |
|---|---|---|
| `center_<run_id>.txt` | moldina-runner | the Docking box: `center_x/y/z`, `size_x/y/z` |
| `parameters_<run_id>.txt` | moldina-runner | `run_id`, algorithm, receptor, ligands and search settings (informational) |
| `docking_progress_<run_id>.json` | moldina-runner | the progress snapshot below |
| `STOP_REQUESTED_<run_id>` | any stopper (`common/docking_stop.request_docking_stop`) | empty; its presence stops that run |
| `current_docking_run.json` | the orchestrator, before each call | `{"run_id": str, "started_at": ISO-8601 UTC}`: which run is current in this folder |
| `<ligand_id>_out.pdbqt`, `<ligand_id>_moldina_output.log` | moldina-runner | per ligand; one live run per folder keeps them unshared |

The progress snapshot is
`{"run_id", "total", "completed", "failed", "status", "in_progress", "error"?}`.
`status` is `running` while docking and always ends in one of three terminal states:
`completed` (at least one ligand docked; `failed` counts the rest), `failed` (no ligand
docked, or the run raised — `error` then says why) or `stopped`. `completed` counts every
ligand that finished, failed ones included. `in_progress` lists
`{ligand, index, started_at}` for each ligand docking now and is empty in a terminal
snapshot.

Job folders written before run ids use fixed names — `center.txt`, `parameters.txt`,
`docking_progress.json` (whose last state may be `done`) and `STOP_REQUESTED`. Readers
find the current run through `current_docking_run.json` and fall back to those fixed names
when it is absent.

## Semantics
- **Ordering**: `results` is sorted by `best_affinity`, best first. `errors` and
  `failed_ligands` are in completion order (input order when sequential).
- **Idempotency and retries**: a call is not idempotent — it docks again. A second call into
  an `output_dir` whose run is still live is refused (`a docking run is already live in
  <dir> (run <id>)`), and writes nothing; a retry after the run ended is a new run with its
  own per-run files.
- **Stopping**: the run polls its own `STOP_REQUESTED_<run_id>` before each ligand and every
  0.5 s while one docks; no further ligand starts and a running Moldina process is killed.
  The server's tool timeout writes the flag of the run the call started (the `-32003`
  message then ends `; stop requested`), and the orchestrator writes it when its own call
  fails. A flag for one run never stops another; nobody deletes a flag, so a run id is
  single-use: a run started with an id whose flag exists stops at its first check.
  `request_docking_stop(dir)` without an id stops the run `current_docking_run.json` names;
  with no readable pointer it writes only the fixed `STOP_REQUESTED`, which no current run
  polls. No caller-facing stop exists without the pointer: the service's only MCP tool is
  `run_docking`, and `MoldinaRunner.stop_live_run` is called only by its own timeout hook, so a
  caller that starts runs without the orchestrator must write the pointer or pass the run id.
- **Duplicate stems**: two ligand paths with the same stem are refused before anything is
  written, naming the stem and both paths, because their pose and log files would collide.
- **Size and rate limits**: one Moldina process per ligand; `parallel` docks up to
  `max_workers` at once, clamped to the container's CPU budget.
- **Time, ids and units**: `run_id` matches `^[A-Za-z0-9_-]{1,64}$`. Affinities are
  kcal/mol, coordinates and box sizes ångström, `started_at` ISO-8601 UTC, `checksum` MD5.

## Errors
| Code | Meaning | Consumer should |
|---|---|---|
| entry in `failed_ligands` | that ligand produced no pose; `error` says why | report it as not docked, never substitute an affinity |
| `status: "partial"` | some ligand failed | keep the docked results and show the failures beside them |
| `-32000 ... failed for all ligands: ...` | nothing docked | stop the workflow; the message lists every ligand's reason |
| `-32000 ... duplicate ligand stem ...` | two ligands would share files | rename one input |
| `-32000 ... already live in ...` | another run is docking into this folder | wait for it, or stop it |
| `-32003 ...; stop requested` | the call outlived the tool timeout and its run was told to stop | treat the dock step as failed; the run ends `stopped` within seconds |

## Security
The tool reads the receptor and ligand files it is given and writes under `output_dir` on
the shared output volume, mounted at a different path per container (`common/path_utils`
maps between them). `run_id` becomes part of file names, so anything outside the pattern is
refused. It holds no credentials and makes no outbound calls. Path confinement of
`output_dir` is Stage 17's; authentication of the caller is the envelope's, from Stage 13.

## Compatibility policy
- Additive change (new optional field, new operation): minor version; consumers keep working.
- Removal, rename or changed meaning: major version, with a deprecation window agreed with
  every consumer.
- Adding a value to `status` or to the progress `status` is a minor version; consumers must
  tolerate an unknown one. Readers of the progress file treat anything but `running` as
  finished.
- A terminal progress state is **required**: a run never leaves its progress file at
  `running` while the process lives.
- Stage 14 adds the schema and pinned consumer copies (`tests/fixtures/contracts/`), checked
  by `tools/check_contracts.py`.

## Changelog
| Version | Date | Change | Deprecation window |
|---|---|---|---|
| 1.0.0 | 2026-12-03 | Result fields written. Adds `run_id`, `failed_ligands`, `progress_file` and `status: "partial"`; per-run files carry the run id and `current_docking_run.json` points at the current run; progress gains `run_id`, `failed`, `error` and the terminal states `completed`/`failed` (replacing `done`); "no poses produced" is a failure | — |

## One real example
`run_docking` with the real binary (`mcp-moldina-runner`, Vina mode, exhaustiveness 1)
against `tests/golden/2/6LU7.receptor.pdbqt`, two benzene ligands, with `lig_b`'s log path
blocked by a directory — the stage's real-data run of 2026-12-03:

```json
{
  "status": "partial",
  "stopped": false,
  "run_id": "3f9c0a1b2c4d",
  "docking_algorithm": "vina",
  "workers": 1,
  "skipped": 0,
  "receptor": "/workspace/tests/golden/2/6LU7.receptor.pdbqt",
  "total": 2,
  "successful": 1,
  "failed": 1,
  "errors": [
    "lig_b: cannot write log: [Errno 21] Is a directory: '/tmp/tmp7rov156e/docking_results/lig_b_moldina_output.log'"
  ],
  "failed_ligands": [
    {
      "ligand_id": "lig_b",
      "ligand_path": "/tmp/tmp7rov156e/ligands/lig_b.pdbqt",
      "error": "cannot write log: [Errno 21] Is a directory: '/tmp/tmp7rov156e/docking_results/lig_b_moldina_output.log'"
    }
  ],
  "results": [
    {
      "ligand_id": "lig_a",
      "ligand_path": "/tmp/tmp7rov156e/ligands/lig_a.pdbqt",
      "output_path": "/tmp/tmp7rov156e/docking_results/lig_a_out.pdbqt",
      "log_path": null,
      "best_affinity": -3.317,
      "modes": [
        {"mode": 1, "affinity": -3.317, "rmsd_lb": 0.0, "rmsd_ub": 0.0},
        {"mode": 2, "affinity": -2.442, "rmsd_lb": 12.33, "rmsd_ub": 13.84}
      ],
      "num_modes_found": 2,
      "checksum": "1574d91cd6ca14319b63f104db37aedd"
    }
  ],
  "config_file": "/tmp/tmp7rov156e/docking_results/center_3f9c0a1b2c4d.txt",
  "parameters_file": "/tmp/tmp7rov156e/docking_results/parameters_3f9c0a1b2c4d.txt",
  "progress_file": "/tmp/tmp7rov156e/docking_results/docking_progress_3f9c0a1b2c4d.json",
  "output_dir": "/tmp/tmp7rov156e/docking_results"
}
```

Its progress file at the end of the run:

```json
{"run_id": "3f9c0a1b2c4d", "total": 2, "completed": 2, "failed": 1, "status": "completed", "in_progress": []}
```
