# Contract: moldina-runner

| Field | Value |
|---|---|
| Version | 1.5.0 |
| Status | active |
| Producer (owner) | `services/moldina_runner` |
| Consumers | `services/llm_orchestrator`, the GUI's progress view and Stop button (`ui/core/results_view`, `ui/orchestrator_bridge`), `benchmark_docking.py`, the pose converter in `ligand-preparer`, the redocking validation tier (`tools/redocking_run.py`) |
| Format | JSON Schema 2020-12 (the Tool's arguments and result); files in the job's docking folder |
| Machine-readable definition | `contracts/moldina-runner/moldina-runner.v1.schema.json`: `$defs.run_docking` is the result, `$defs.run_docking_request` the arguments |
| Examples | `contracts/moldina-runner/examples/` (`<definition>.<case>.json`) |

## Purpose
Docks prepared **Ligands** against a prepared **Receptor** inside a **Docking box**, with the
**Docking engine** in either **Docking algorithm**, and reports every **Pose** with its
**Affinity**. The orchestrator needs each ligand's poses or the reason it has none; the GUI
needs live progress and a way to stop the run; every reader needs to know which **Docking
box** produced which result.

This page covers the `run_docking` Tool (its arguments and result) and the per-run files the
run writes. The JSON-RPC envelope around it, with the error codes, is
[mcp-envelope](mcp-envelope.md); the Job folder the files live in is [job-folder](job-folder.md).
`tools/list` declares the result's top-level fields in the Tool's `returns` map, the same names
as the schema's.

## Operations or messages
| Name | Direction | Request / payload | Response | Errors |
|---|---|---|---|---|
| `run_docking` | orchestrator → moldina-runner | `receptor_path`, `ligand_paths`, `output_dir`, `center`, `box_size` (required); `docking_algorithm`, `cpu`, `population`, `exhaustiveness`, `num_modes`, `energy_range`, `parallel`, `max_workers`, `run_id`, `co_dock`, `seed` (optional) | the result object below | the call fails (`-32000`) when every ligand failed, on duplicate ligand stems without `co_dock`, on a co-dock call past `MAX_CO_DOCK_LIGANDS` or past `MAX_JOB_RUNTIME_SECONDS`, on a live run in `output_dir`, on an invalid `run_id` or algorithm, on a `seed` that is not a whole number from 0 to 2147483647 (nothing is written), on an invalid `center` or `box_size` (each must be three finite numbers, no bools, the sizes > 0; nothing is written), or on a box that holds no atom of the receptor (nothing is written); `-32003` on the server's tool timeout |

### Co-docking (`co_dock`)
`co_dock: true` docks every path in `ligand_paths` **together in one Docking box, in one
Moldina invocation** (all paths on one `--ligand` flag); a repeated path is one more copy of that
ligand, so `["ATP.pdbqt", "ATP.pdbqt"]` docks two ATP at once. The default, `false`, docks one
invocation per ligand, as before. A co-dock call:

- reports **one** result entry for the **assembly**, whose `ligand_id` is the assembly id:
  `complex_` and each distinct stem in first-appearance order joined with `_`, a stem given n
  times written `<n>x<stem>` (`complex_2xATP`, `complex_2xATP_HEM`); longer than 64 characters it
  is `complex_<N>ligands`. Its files are named after that id (`complex_2xATP_out.pdbqt`,
  `complex_2xATP_moldina_output.log`);
- reports `best_affinity` and every mode's `affinity` for the **assembly as a whole**
  (`affinity_scope: "assembly"`): the engine's estimate for all copies at once, **not
  comparable** with a per-ligand affinity and not decomposed per copy. Every pose holds one
  placement per copy;
- ignores `parallel` and `max_workers` and reports `workers: 1`, `total: 1`;
- is refused before any file is written (`-32000`) with more ligands than
  `MAX_CO_DOCK_LIGANDS` (checked-in default 4, bounds 2–16; an out-of-bounds value stops the
  service at startup): `co_dock asked for 5 ligands; at most 4 fit one box (MAX_CO_DOCK_LIGANDS)`;
- is refused before any file is written (`-32000`) when its time estimate
  (`common/docking_budget.co_dock_seconds`: `max(300, per_ligand × n²)` for PSO,
  `max(300, per_ligand × n³)` for Vina) is past the service's own `MAX_JOB_RUNTIME_SECONDS`,
  naming the estimate and the limit. A call breaking both rules is refused by the cap. The
  orchestrator's HTTP timeout for the call is the same estimate;
- with a single ligand is a no-op: the result says `co_dock: false`, `affinity_scope: "ligand"`.

The copies must fit the box: the service bounds their number but does not judge whether an
assembly fits (four ATP in a 24 Å box scored −0.1 kcal/mol and still exited 0).

### Result
| Field | Type | Meaning |
|---|---|---|
| `status` | `"ok"` / `"partial"` / `"stopped"` | `ok` when every ligand docked; `partial` when some ligand failed and some docked; `stopped` after a stop request. When none docked and nothing stopped the run, the call fails instead |
| `stopped` | bool | true only with `status: "stopped"` |
| `run_id` | string | the **Docking run id** that names this run's per-run files: the caller's `run_id`, or one generated (`uuid4().hex[:12]`) |
| `docking_algorithm` | `"moldina"` / `"vina"` | the search that ran |
| `co_dock` | bool | true when the call docked its ligands together (two or more ligands with `co_dock` asked for) |
| `workers` | int | ligands docked at a time, after the CPU clamp; 1 for a co-dock call |
| `seed` | int | the random seed this run was given: the caller's `seed`, or a minted one when the request names none or names 0. Re-docking the same inputs with it gives the same poses |
| `applied` | object | the search numbers this dock ran with, after clamping: `exhaustiveness`, `population`, `num_modes`, `energy_range` |
| `total`, `successful`, `failed`, `skipped` | int | `skipped` counts ligands never docked because of a stop |
| `errors` | array of string | one `"<ligand_id>: <reason>"` per failed ligand |
| `failed_ligands` | array | one `{ligand_id, ligand_path, error}` per failed ligand, `error` without the id prefix; a failed co-dock call has one entry keyed by the assembly id, with `ligand_ids` and `ligand_paths` instead of `ligand_path` |
| `results` | array | one per docked ligand (or one for a co-docked assembly), best `best_affinity` first: `{ligand_id, ligand_path, co_dock, affinity_scope, output_path, log_path, best_affinity, modes, num_modes_found, checksum}`; `affinity_scope` is `"ligand"` (`co_dock: false`) or `"assembly"` (`co_dock: true`, with `ligand_ids` — each copy's stem, in input order — and `ligand_paths` in place of `ligand_path`). `log_path` is `<ligand_id>_out.log` when that file exists; otherwise `null` for a ligand (the per-ligand log is `<ligand_id>_moldina_output.log`) and that `_moldina_output.log` for an assembly. A reader that meets no `affinity_scope` (a result from before 1.1.0) reads it as `"ligand"` |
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
| `parameters_<run_id>.txt` | moldina-runner | `run_id`, algorithm, receptor, ligands, the run's `seed` and its search settings (informational) |
| `docking_progress_<run_id>.json` | moldina-runner | the progress snapshot below |
| `STOP_REQUESTED_<run_id>` | any stopper (`common/docking_stop.request_docking_stop`) | empty; its presence stops that run |
| `current_docking_run.json` | the orchestrator, before each call | `{"run_id": str, "started_at": ISO-8601 UTC}`: which run is current in this folder |
| `<ligand_id>_out.pdbqt`, `<ligand_id>_moldina_output.log` | moldina-runner | per ligand, or per assembly under the assembly id (`complex_2xATP_out.pdbqt`); one live run per folder keeps them unshared |

The progress snapshot is
`{"run_id", "seed", "total", "completed", "failed", "status", "in_progress", "error"?}`.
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
- **An empty request**: `ligand_paths: []` is refused before anything is written (`-32000`
  naming the input). This result has no `failed` status, and a dock with no ligand has nothing
  to report on; every other Tool answers an empty request with `failed` and one `tool:
  "request"` entry instead (GLOSSARY: **Partial**).
- **The box and the receptor**: the Docking box must hold at least one ATOM of the receptor,
  an atom on a face counting as inside. The atoms are read from the prepared
  `<base>_prepared.pdb` beside `receptor_path`, or from the PDBQT when there is none. A box
  that holds none is refused before anything is written (a dock there scored empty space as
  0.000). A receptor whose ATOM records cannot be read (no file, no parseable record) is not
  refused by this rule.
- **Duplicate stems**: without `co_dock`, two ligand paths with the same stem are refused
  before anything is written, naming the stem and both paths, because their pose and log
  files would collide. With `co_dock` a repeated path is a copy, and the copies share the
  assembly's files.
- **Size and rate limits**: one Moldina process per ligand; `parallel` docks up to
  `max_workers` at once, clamped to the container's CPU budget. A co-dock call is one process
  holding every ligand, bounded by `MAX_CO_DOCK_LIGANDS` and by its time estimate against
  `MAX_JOB_RUNTIME_SECONDS`.
- **Clamping**: a search number outside its range is brought into range rather than refused,
  and the reply reports what ran: `applied` carries `exhaustiveness`, `population`,
  `num_modes` and `energy_range` as the dock used them. The ranges live in one checked-in
  config, `common/docking_bounds.json` (today `population` 5-5000, `exhaustiveness` 1-64,
  `num_modes` 1-50, `energy_range` 0.1-1000), which the GUI form and the CLI read too and
  refuse a value outside; `cpu` is clamped to the container's CPU budget and `workers`
  reports that clamp. `parameters_<run_id>.txt` records the same applied values. A number an
  algorithm ignores (`cpu` under PSO, `population` under Vina) is not reported as ignored.
- **Time, ids and units**: `run_id` matches `^[A-Za-z0-9_-]{1,64}$`. Affinities are
  kcal/mol, coordinates and box sizes ångström, `started_at` ISO-8601 UTC, `checksum` MD5.

## Errors
| Code | Meaning | Consumer should |
|---|---|---|
| entry in `failed_ligands` | that ligand produced no pose; `error` says why | report it as not docked, never substitute an affinity |
| `status: "partial"` | some ligand failed | keep the docked results and show the failures beside them |
| `-32000 ... failed for all ligands: ...` | nothing docked | stop the workflow; the message lists every ligand's reason |
| `-32000 ... duplicate ligand stem ...` | two ligands would share files | rename one input, or ask for `co_dock` if they are copies |
| `-32000 co_dock asked for <n> ligands; at most <cap> fit one box (MAX_CO_DOCK_LIGANDS)` | the assembly is larger than the deployment allows | co-dock fewer ligands, or raise `MAX_CO_DOCK_LIGANDS` |
| `-32000 co-docking <n> ligands with the <algorithm> search needs about <s> s, past this service's MAX_JOB_RUNTIME_SECONDS of <limit>; ...` | the call would be cut off by the tool timeout | co-dock fewer ligands, use the moldina search, or raise `MAX_JOB_RUNTIME_SECONDS` |
| `-32000 ... already live in ...` | another run is docking into this folder | wait for it, or stop it |
| `-32000 ... the Docking box (center [x, y, z], size [x, y, z]) holds no atom of the receptor <path>` | the box lies off the receptor; nothing is written | move the box onto the protein (the GUI's box picker, or the ligand's or the protein's centre) |
| `-32000 ... ligand_paths is empty: nothing to dock` | the request held no ligand; nothing is written | fix the request; zero work is not success (`tool: "request"` in the other services) |
| `-32003 ...; stop requested` | the call outlived the tool timeout and its run was told to stop | treat the dock step as failed; the run ends `stopped` within seconds |

## Security
The tool reads the receptor and ligand files it is given and writes under `output_dir` on
the shared output volume, mounted at a different path per container (`common/path_utils`
maps between them). `run_id` becomes part of file names, so anything outside the pattern is
refused. It holds only the shared secret, which authenticates its callers (see
[mcp-envelope](mcp-envelope.md)), and makes no outbound calls. `receptor_path`, `ligand_paths`
and `output_dir` are confined: Each path argument must be absolute and lie, with symbolic links followed and `..` collapsed, in one work folder (a first-level folder under the service's path roots: `/app/orchestrator_output`, `/app/demo_output`, `/app/cache/validation`, or `MCP_PATH_ROOTS`), the same one for every path of the call; otherwise the call is answered -32602 naming the argument before the Tool runs, and nothing is written ([security](../security.md), "Path confinement").

## Compatibility policy
- Additive change (new optional field, new operation): minor version; consumers keep working.
- Removal, rename or changed meaning: major version, with a deprecation window agreed with
  every consumer.
- A tightening (a request refused that used to be accepted, no documented client affected): minor version, described in its changelog row ([ADR 0004](../adr/0004-contract-tightening-as-a-minor-version.md)).
- Adding a value to `status` or to the progress `status` is a minor version; consumers must
  tolerate an unknown one. Readers of the progress file treat anything but `running` as
  finished.
- A terminal progress state is **required**: a run never leaves its progress file at
  `running` while the process lives.
- The schema and its examples are checked by `tools/check_contracts.py` (each example against
  the definition its name names); the producer is checked against them by
  `tests/contract/14/`, and its `tools/list` `returns` map names exactly the schema's result
  fields.

## Changelog
| Version | Date | Change | Deprecation window |
|---|---|---|---|
| 1.5.0 | 2026-12-28 | Additive: the optional request field `seed`, the random seed both searches honour, and the result's top-level `seed`, the one the run was given (minted when the request names none or names 0, which is the binary's own choose-one seed and not reproducible). The run's `parameters_<run_id>.txt` and progress snapshot record it too; `center_<run_id>.txt` is unchanged. A seed the field does not allow is refused before anything is written. The summary names `cpu` in Vina mode only, as PSO ignores it | — |
| 1.4.0 | 2026-12-25 | Additive: the result's `applied` names the search numbers the dock ran with after clamping (they were only logged and written into `parameters_<run_id>.txt`), and the ranges move into the checked-in `common/docking_bounds.json` that the GUI form and the CLI read. `ligand_paths: []` is refused with `-32000` naming the input, where the reply was `ok` with no results (no documented client is affected: the orchestrator skips the dock Step when it has no ligand, and the GUI and CLI refuse a run without one). A box that holds no ATOM of the receptor (its prepared PDB, else the PDBQT) is refused with `-32000` before anything is written; a receptor whose atoms cannot be read is let through (no documented client is affected: the orchestrator, the GUI and the CLI dock in a box drawn on the protein or the ligand, `benchmark_docking.py` and the redocking validation in the crystal ligand's box, and the pose converter reads results only) | — |
| 1.3.0 | 2026-12-17 | `receptor_path`, `ligand_paths` and `output_dir` are confined to one work folder (-32602 otherwise) | — |
| 1.2.0 | 2026-12-14 | Active. The schema (arguments and result) and examples; `tools/list` declares the result's fields in a `returns` map | — |
| 1.1.0 | 2026-12-09 | Additive: the optional request field `co_dock`; the result's top-level `co_dock` and each entry's `co_dock` and `affinity_scope`; an assembly entry's `ligand_ids` and `ligand_paths`; the assembly id as a file stem; two new `-32000` refusals (the cap and the time budget) | — |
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
  "co_dock": false,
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
      "co_dock": false,
      "affinity_scope": "ligand",
      "error": "cannot write log: [Errno 21] Is a directory: '/tmp/tmp7rov156e/docking_results/lig_b_moldina_output.log'"
    }
  ],
  "results": [
    {
      "ligand_id": "lig_a",
      "ligand_path": "/tmp/tmp7rov156e/ligands/lig_a.pdbqt",
      "co_dock": false,
      "affinity_scope": "ligand",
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
{"run_id": "3f9c0a1b2c4d", "total": 2, "completed": 2, "failed": 1, "status": "completed", "in_progress": [], "seed": 1739284051}
```
