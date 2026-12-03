# Stage 4 — A3: docking runner and RCSB result integrity

Status: IN PROGRESS

Design approved 2026-12-03 (owner, no changes requested).
Acceptance amended 2026-12-03: the characterisation stop-flag check writes and docks under a run id (`charstop`) instead of the legacy flag, which the design no longer honours; the RCSB good-body check gained the `assert` Stage 1's assertion-free guard requires (Build notes, items 1 and 2).
Design re-approved 2026-12-03 after the acceptance amendment (owner, no changes requested).

Kind: **defect** · Module: M1 (with the consumers of the renamed per-run files in M2, M3 and
M4, see Files) · Closes: R0-23, R0-24, R0-25, R0-26, R0-28, R0-29, R0-30
(`.scratch/r0-baseline/issues/02-stage-a-chemistry-output-integrity.md`)

## Goal
Every docking run reaches a terminal state, two runs can never mix their Docking boxes in one
output folder, and a truncated or wrong RCSB download can never become a permanent cache hit.

## Scope
- In: `services/moldina_runner/` — try/finally with a terminal progress snapshot, per-ligand
  errors instead of an aborted batch, "no poses produced" when Moldina exits 0 with nothing
  parseable, refusing duplicate ligand stems, run-id-suffixed per-run files (Docking box,
  parameters, progress, stop flag) and refusing a second live run per `output_dir`;
  `common/mcp_base`'s timeout path stopping the live run; `common/docking_stop` naming the
  per-run files; the dock step of the orchestrator minting the run id and stopping its run when
  the call does not return a result; the GUI progress reader, the GUI stop request and
  `benchmark_docking.py` reading the new names (old job folders keep working);
  `services/rcsb_downloader/` — atomic download and cache copy, body validation, `max_results`
  coercion, falling back to search on a 404.
- Out: the rest of the Workflow runner loop (Stage 15); the pose-table parser and the
  `<stem>_out.log` fallback it owns (Stage 21); the `StructureSource` port (Stage 22); the two
  RCSB defects found while designing this stage (`.scratch/stage4-findings/issues/`).

## Exit criteria
1. **Terminal states.** A missing Moldina binary fails every ligand with a named per-ligand
   error, the call fails listing them all, and the run's progress file ends `failed`. A
   log-write `PermissionError` on one ligand fails that ligand only: the others are docked, the
   result is `status: "partial"` with the failure in `failed_ligands`, and the progress file
   ends `completed` with `failed: 1`. Both hold in sequential and in parallel mode, and any
   other exception raised inside the batch ends the progress file `failed`. Nothing stays at
   `running` (checked by reading the file after the call returns or raises).
2. **No poses.** Moldina exiting 0 with no parseable mode, or with no non-empty output PDBQT,
   is a per-ligand "no poses produced" error, never a success with `best_affinity: None`.
3. **Duplicate stems.** Two ligand paths with the same stem (from different folders, or the
   same path twice) make `run_docking` refuse the whole call before any file is written, naming
   the stem and both paths, in sequential and in parallel mode.
4. **Timeouts and live runs.** A `run_docking` call that hits the server's tool timeout writes
   the stop flag of the run it started, and that run then stops. A second `run_docking` into an
   `output_dir` whose run is still live is refused with a message naming the live run id. When
   the orchestrator's own `run_docking` call raises (HTTP timeout or any other failure), it
   writes the stop flag of the run id it passed.
5. **Per-run files.** Every per-run file carries the run id in its name
   (`center_<run_id>.txt`, `parameters_<run_id>.txt`, `docking_progress_<run_id>.json`,
   `STOP_REQUESTED_<run_id>`), so two runs into one folder, one after the other, leave both
   runs' Docking boxes intact, and a stop flag written for one run never stops another. The GUI
   progress view, the GUI stop button and `benchmark_docking.py --job` find the current run
   through `current_docking_run.json`, and still read a job folder written before this stage
   (fixed names, no pointer).
6. **RCSB bodies.** An empty, HTML, or truncated body (an SDF without `M  END`, a PDB without
   its final `END` record, an mmCIF that does not start with `data_` or end with `#`) is a
   download failure and is never written to `save_dir` or the cache; after a simulated
   truncation the next call downloads again. A file already in the cache that fails the same
   check is not served and is replaced by a fresh download. A write interrupted mid-file
   leaves neither a partial file at the final path nor a temporary file behind.
7. **`max_results`.** `search_ligands(name, max_results=5.0)` returns the same five candidates
   on the first call and on the identical cached call; a non-numeric `max_results` is a
   `ValueError` on both.
8. **Name fallback.** With `enable_name_resolution: true`, `"urea"` downloads `URE` (the
   search's top hit) instead of failing as `UREA`, and the result's `name_resolutions` lists
   `{"query": "urea", "component_id": "URE", "via": "search_after_not_found"}`. With name
   resolution off, `"urea"` still fails as not found, and the error says that name resolution
   is off.
9. Characterisation tests over the rest of both services stay green.
10. `docs/contracts/moldina-runner.md` and `docs/contracts/rcsb-downloader.md` exist with their
    result-field sections (the terminal progress states, the run-id-suffixed per-run files and
    the pointer, `failed_ligands`, `name_resolutions`, the body-validation rule) and one real
    example each, and `docs/API.md` matches them.

## Real-data example
In the `mcp-moldina-runner` image with the real binary, against `tests/golden/2/6LU7.receptor.pdbqt`:
a two-ligand run where one ligand's log path is blocked (a directory already sits at
`<stem>_moldina_output.log`) finishes with one docked pose and one named per-ligand failure,
`status: "partial"`, and `docking_progress_<run_id>.json` ends `completed` with `failed: 1`;
the same run with `MOLDINA_PATH=/nonexistent` fails with both ligands named and the progress
file ends `failed`, never `running`. Against the real RCSB (integration tier, one call each):
`download_structures(ligand_ids=["urea"], enable_name_resolution=true)` returns `URE`.

## Design

### Research findings this design rests on (checked 2026-12-03)
1. **R0-23 reproduces in the code as described.** `_dock_one_ligand` catches only
   `subprocess.TimeoutExpired`. A missing binary raises `FileNotFoundError` from `Popen`, and a
   blocked log path raises from `open(log_file, "w")`. Either escapes `run_moldina_docking`
   before `progress.done()`, leaving `docking_progress.json` at `running`, and in parallel mode
   `future.result()` re-raises the first one and abandons the batch
   (`services/moldina_runner/__init__.py:517-558,719-760`).
2. **R0-24:** `_build_ligand_result` returns `best_affinity: None`, `modes: []`,
   `output_path: None` for exit 0 with empty stdout, and that counts as `successful`. About 20
   docking tests in `tests/test_moldina_runner.py` fake Moldina as exit 0 with empty or
   table-less stdout (`stdout=''`, `'Moldina completed'`) and no output file, and most of them
   assert something about a "successful" run. They encode the defect. Slice 2 gives them one
   shared fake that prints a real mode table and writes an output PDBQT, and the few that assert
   success on no poses are rewritten to assert the failure. These are my own unit tests, not
   spec tests, and approving this design approves the change (G2).
3. **Who reads the per-run files.** `docking_progress.json`: `ui/core/results_view.read_docking_progress`,
   used by `ui_nice/setup_tab.py`, which compares `status` only against `"running"` (no reader
   tests `"done"`, so the terminal names can change safely). `STOP_REQUESTED`: written by
   `ui/orchestrator_bridge.request_stop` and cleared by the orchestrator's dock step before the
   call. `center.txt`: read by `benchmark_docking.py --job` to auto-detect the box.
   `parameters.txt`: nobody reads it. The per-ligand `<stem>_out.pdbqt` and
   `<stem>_moldina_output.log` are reached through the result's `output_path` or by stem in the
   orchestrator's log line, and stay unchanged here. The one-live-run refusal protects them.
4. **Timeouts.** The server's tool timeout is `MAX_JOB_RUNTIME_SECONDS` (default 3600 s;
   `common/config.py:32`). The orchestrator's HTTP timeout is
   `docking_timeout_seconds(...)` (at least 300 s), so the client side usually times out first.
   `common/mcp_client.call_mcp_tool(wrap_connection_errors=True)` turns it into a `RuntimeError`
   whose cause is `requests.Timeout`. The client's retry session retries connection
   establishment only, never a read timeout (`common/mcp_client.py:8`), so a retry is always a
   later, separate call: a rerun or a redock.
5. **The real RCSB (curl, 2026-12-03).** `files.rcsb.org` answers a missing file with
   **HTTP 404, `text/html`**, a ~1.2 kB HTML page (`UREA_ideal.sdf`, `ZZZZ.pdb`). A good
   `HEM_ideal.sdf` is `text/plain` ending `M  END` / `$$$$`. `1HSG.pdb`, `6LU7.pdb` and
   `3PTB.pdb` end with an `END` record. `1HSG.cif`, `6LU7.cif` and `3PTB.cif` start `data_` and
   their last non-empty line is `#`. The search API resolves `"urea"` to `URE` at score 1.0, and
   `URE_ideal.sdf` is 200.
6. **Two defects found and left out of scope** (filed under `.scratch/stage4-findings/issues/`):
   `formats.ligand = "mol"` can never work, because `HEM_ideal.mol` is a 404 (the ideal
   coordinates are published as SDF only); and RCSB now issues five-character component ids
   (`A1I98` is the third hit for "urea"), which `_is_probable_chem_comp_id` (1–4 characters)
   rejects.
7. **`atomic_write_json` uses a fixed `<name>.tmp`**, so two threads writing the same path can
   collide. The RCSB cache is written by up to 8 tool threads, so this stage uses
   `tempfile.mkstemp` in the target directory instead of that helper.

### Approach
Seven slices, each test-first, in this order:

1. **Terminal progress and per-ligand errors (R0-23).** `_dock_one_ligand` catches `OSError`
   and `subprocess.SubprocessError` around the process run and the log write (the I/O boundary)
   and turns them into a per-ligand error. Anything else propagates. `run_moldina_docking` wraps
   everything after creating the progress tracker in `try/except BaseException` and writes a
   `failed` snapshot (with the exception text in `error`) before re-raising, so no path leaves
   `running`. Terminal snapshots: `completed` (at least one ligand docked), `failed` (none
   docked, or an exception), `stopped`. The snapshot gains `failed: <int>`. The result gains
   `failed_ligands: [{ligand_id, ligand_path, error}]` beside the existing `errors` strings, and
   `status` becomes `"partial"` when some ligand failed and some docked (as `prepare_ligands`
   already does). When every ligand fails the call still raises, listing every per-ligand error.
2. **No poses (R0-24).** After exit 0 a ligand is a success only if at least one mode was parsed
   **and** its output PDBQT exists and is non-empty. Otherwise it fails with
   `"<stem>: no poses produced (<no mode table in Moldina's output | no output file | empty output file>)"`.
3. **Duplicate stems (R0-25).** Before anything is written, `run_moldina_docking` groups
   `ligand_paths` by stem and raises `DuplicateLigandStemError(ValueError)` naming each
   duplicate stem with its paths. I chose to refuse rather than add a suffix: a suffix would
   change the ligand id that every result, pose file and Comparison row is keyed by. The
   workflow never produces duplicates (its prepared ligands share one folder), so only a direct
   caller can hit this.
4. **Run ids and per-run files (R0-26, owner decision 2026-12-03).** `run_docking` takes an
   optional `run_id` (`^[A-Za-z0-9_-]{1,64}$`; generated as `uuid4().hex[:12]` when absent) and
   names its per-run files after it. `common/docking_stop` becomes the one place that knows these
   names. The orchestrator mints the run id, writes `current_docking_run.json`
   (`{"run_id": ..., "started_at": ...}`, atomically) **before** the call, so a stop pressed
   before the runner's first progress write still reaches the right run, and passes `run_id`.
   The orchestrator no longer clears a stale flag before the call, because a new run id has no
   flag. The GUI reads the pointer to find the progress file and to write the stop flag. Without
   a pointer it falls back to the fixed pre-Stage-4 names, so old job folders keep working.
5. **One live run per folder (R0-26).** A module-level registry in `services/moldina_runner`
   maps `os.path.realpath(output_dir)` to the live run id, guarded by a lock. A run registers
   before writing anything and unregisters in `finally`. A second call into a live folder raises
   `DockingRunInProgressError(RuntimeError)` naming the live run id and writes nothing. The
   registry is per process, which is enough because one `moldina-runner` process owns the
   folders it docks into. A lock file would outlive a crashed container and refuse every later
   run.
6. **Stop on timeout (R0-26).** `MCPTool` and `register_mcp_tool` gain an optional
   `on_timeout: Callable[[dict], None]`, which `mcp_base` calls with the call's arguments when
   `future.result` times out. A failure inside the hook is logged and does not change the
   timeout response. The response message gains "; stop requested" when the hook ran.
   `moldina-runner` registers `on_timeout=lambda args: runner.stop_live_run(args["output_dir"])`,
   which writes the stop flag of the run registered for that folder, if any. On the client side,
   the orchestrator's dock step wraps `call_mcp_tool("run_docking", ...)`: on any exception it
   calls `request_docking_stop(docking_dir, run_id)` and re-raises (owner decision 2026-12-03).
   The flag is harmless when the run is no longer live.
7. **RCSB integrity (R0-28, R0-29, R0-30).**
   - `validate_structure_body(content: bytes, file_format: str) -> None` raises
     `InvalidStructureBody(RuntimeError)` with the reason (`empty`, `html`, or
     `truncated: <what is missing>`). The rules are those in exit criterion 6.
   - `_write_atomically(path, content)` writes `mkstemp(dir=parent, prefix="." + name + ".", suffix=".part")`,
     then `os.replace`, and unlinks the temp file on any failure. The download writes the
     validated body to `save_dir` this way, and the cache copy goes into `cache_dir` the same
     way. A cache hit reads the cached bytes, validates them, and on failure logs, treats it as a
     miss and downloads again (the fresh body then replaces the bad entry).
   - `search_ligands` coerces `max_results` once at the top: `int(float(x))` clamped to 1–50,
     `None` → 10, anything else `ValueError`. Both the fresh and the cached path slice with
     that value.
   - `download_ligand` raises `LigandNotFound(RuntimeError)` on a 404 (its message is
     unchanged). In `download_structures`, when name resolution is on and an id-shaped token
     raises `LigandNotFound`, the token is searched. If the top hit differs from the token, that
     hit is downloaded and recorded in `name_resolutions` with `via: "search_after_not_found"`.
     A name resolved up front (not id-shaped) is recorded with `via: "search"`. With name
     resolution off, the `failed_ligands` error gains
     `"; name resolution is off (enable_name_resolution or search_ligands)"`.

### Public interface (used by the acceptance checks)

**`run_docking`** (MCP tool, `moldina-runner`) and
`MoldinaRunner.run_moldina_docking(...)`: existing parameters unchanged, plus
`run_id: str | None = None` (tool parameter `run_id`, string, optional). Result (new keys
marked **+**, changed marked **~**):

```json
{
  "status": "partial",              // ~ "ok" | "partial" | "stopped"
  "stopped": false,
  "run_id": "3f9c0a1b2c4d",         // +
  "docking_algorithm": "moldina",
  "workers": 1, "skipped": 0,
  "receptor": "/app/.../6LU7.receptor.pdbqt",
  "total": 2, "successful": 1, "failed": 1,
  "errors": ["lig_b: cannot write log: [Errno 21] Is a directory: '.../lig_b_moldina_output.log'"],
  "failed_ligands": [               // +
    {"ligand_id": "lig_b", "ligand_path": "/app/.../lig_b.pdbqt", "error": "cannot write log: ..."}
  ],
  "results": [ { "ligand_id": "lig_a", "best_affinity": -6.1, "modes": [...], "output_path": "...", ... } ],
  "config_file": ".../center_3f9c0a1b2c4d.txt",          // ~ name
  "parameters_file": ".../parameters_3f9c0a1b2c4d.txt",  // ~ name
  "progress_file": ".../docking_progress_3f9c0a1b2c4d.json", // +
  "output_dir": "..."
}
```

Errors (raised, so the JSON-RPC response is `-32000 Tool execution failed: <message>`):
`ValueError` for an unknown algorithm (unchanged) or an invalid `run_id`;
`DuplicateLigandStemError(ValueError)` → `"duplicate ligand stem 'x': /a/x.pdbqt, /b/x.pdbqt"`;
`DockingRunInProgressError(RuntimeError)` → `"a docking run is already live in <dir> (run <id>)"`;
`RuntimeError("Moldina execution failed for all ligands: ...")` (unchanged wording).
The server-timeout error `-32003` message gains `"; stop requested"` when the run was stopped.

**Progress file** `docking_results/docking_progress_<run_id>.json`:
`{"run_id", "total", "completed", "failed", "status", "in_progress": [...], "error"?}`, where
`status` is `"running" | "completed" | "failed" | "stopped"` and `error` is present only on an
exception-terminated `failed`. Readers tolerate the pre-Stage-4 `"done"`.

**Pointer** `docking_results/current_docking_run.json`: `{"run_id": str, "started_at": ISO-8601 UTC}`,
written by the orchestrator before each `run_docking` call.

**`common/docking_stop`** (signatures):
```python
RUN_POINTER_NAME = "current_docking_run.json"
def new_run_id() -> str
def validate_run_id(run_id: str) -> str                      # ValueError if not ^[A-Za-z0-9_-]{1,64}$
def run_file_path(docking_dir, kind: Literal["center", "parameters", "progress", "stop"], run_id: str) -> Path
def write_current_run(docking_dir, run_id: str) -> None      # atomic
def read_current_run(docking_dir) -> str | None              # None when absent or unreadable
def request_docking_stop(docking_dir, run_id: str | None = None) -> bool
    # run_id None -> the pointer's run; with neither, the legacy STOP_REQUESTED; False if the dir is missing
def docking_stop_requested(docking_dir, run_id: str) -> bool
```
`clear_docking_stop` is deleted (its only caller goes away).

**`ui/core/results_view.read_docking_progress(output_base, job_id)`**: same signature. It reads
the pointer's progress file, falling back to `docking_progress.json`.

**`MoldinaRunner.stop_live_run(output_dir) -> str | None`**: writes the stop flag of the live
run in that folder and returns its id, or `None` when no run is live.

**`common/mcp_base.MCPTool(..., on_timeout=None)`** and **`register_mcp_tool(..., on_timeout=None)`**.

**`download_structures`** result: existing keys unchanged, plus
`name_resolutions: [{"query", "component_id", "via": "search" | "search_after_not_found"}]`
(always present, `[]` when none). **`search_ligands(name, max_results=10)`**: same signature.
`max_results` accepts int, float or numeric string; anything else is a `ValueError`.
**`validate_structure_body(content: bytes, file_format: str) -> None`** is module-level in
`services/rcsb_downloader`, with `InvalidStructureBody` and `LigandNotFound` exported beside it.

### Slices, ports and adapters touched (A4 category for each dependency)
- Moldina binary: **local executable** in the image. No port; tests patch `subprocess` in the
  module as today, and the real binary runs in the image tier.
- Shared output volume: **local-substitutable**. Tests use `tmp_path`.
- RCSB file and search APIs: **true external**. The `StructureSource` port remains Stage 22's
  (R0-45). This stage keeps the existing seam: host tests patch
  `services.rcsb_downloader.requests`, and the integration tier makes one real call.
- `moldina-runner` called by the orchestrator: **remote but owned**. The new `run_id` field is
  additive on the request and the result.
No new port, slice or adapter.

### Level check (does this stage fire an A0 trigger?)
No. No new deployed part, inbound adapter or external system; L3 stands.

### Data shapes and contract changes
- `run_docking` request: optional `run_id` (additive). Result: `run_id`, `progress_file` and
  `failed_ligands` added; `status` gains `"partial"`; `config_file`/`parameters_file` keep their
  keys, but their file names change.
- Job-folder tree: `center.txt`, `parameters.txt`, `docking_progress.json` and `STOP_REQUESTED`
  become `*_<run_id>` names, plus the pointer `current_docking_run.json`. Progress `status`
  `"done"` becomes `"completed"`, and `"failed"` and `failed` are added. **This is a filename
  change in the job-folder contract.** That contract has no document or schema yet (Stage 14
  writes v1), so this stage defines what v1 records rather than breaking a published version.
  Every reader in the repo is updated in this stage and keeps a fallback for old folders. The
  compatibility review is X1's, which already covers the job folder. No earlier review is
  scheduled, because no consumer outside this repository reads these files.
- `download_structures` result: `name_resolutions` added (additive).
- New docs: `docs/contracts/moldina-runner.md` and `docs/contracts/rcsb-downloader.md`, written
  from `_template.md` with the result-field sections and one real example each. Their
  machine-readable schemas stay Stage 14's, so the `Machine-readable definition` row reads
  "Stage 14".

### Files
- `services/moldina_runner/__init__.py`: slices 1–5; `stop_live_run`; the typed errors.
- `services/moldina_runner/server.py`: the `run_id` parameter and the `on_timeout` hook.
- `common/mcp_base.py`, `common/mcp_tooling.py`: `on_timeout`.
- `common/docking_stop.py`: per-run names, the pointer and the run-id helpers.
- `services/llm_orchestrator/orchestrator.py` (M2): mint and pass `run_id`, write the pointer,
  stop on a failed call, drop `clear_docking_stop`.
- `ui/core/results_view.py`, `ui/orchestrator_bridge.py` (M3): read the pointer.
  `ui_nice/setup_tab.py` needs no change, because it reads through `read_docking_progress` and
  compares against `"running"`.
- `benchmark_docking.py` (M4): read the box from the pointer's `center_<run_id>.txt`, falling
  back to `center.txt`.
- `services/rcsb_downloader/__init__.py`: slice 7. `services/rcsb_downloader/server.py`: the
  `returns` map gains `name_resolutions` and `failed_ligands`.
- Docs: the two new contracts; `docs/API.md` (`run_docking`, `download_structures`,
  `search_ligands`); `docs/architecture.md` (the per-run file row, if it names the files);
  `GLOSSARY.md` gains **Docking run id**; `CHANGELOG.md`.
- Tests (mine, test-first): `tests/test_moldina_runner.py`, `tests/test_docking_stop.py`,
  `tests/test_mcp_base.py`, `tests/test_rcsb_downloader.py`, `tests/test_llm_orchestrator.py`,
  `tests/test_ui_core_results_view.py`, `tests/test_ui_orchestrator_bridge.py`, and the docker
  stop test `tests/test_docking_stop_integration.py` updated for the run-id names.
  `tests/test_nicegui_setup.py` and `tests/test_workflow_state_manager.py` are checked and
  updated only where they name the old files.

### Test seams (unit, contract/integration, live, evals)
| Tier | Seam | Catches | Misses |
|---|---|---|---|
| Host unit | `MoldinaRunner.run_moldina_docking` with `services.moldina_runner.subprocess` patched (existing fixture) and `tmp_path` | terminal states, per-ligand errors, no-poses, duplicate stems, file names, the live-run refusal (two threads, one blocked in a fake `Popen`) | real Moldina output formats; real process kill |
| Host unit | `MCPServer._handle_tool_call` with a handler that blocks and `tool_timeout_seconds` small | the `on_timeout` hook runs with the arguments; hook failure does not change the response | waitress/HTTP |
| Host unit | `common/docking_stop` on `tmp_path` | names, pointer, legacy fallback, run-id validation | cross-container mount paths |
| Host unit | orchestrator dock step with `call_mcp_tool` patched to raise / return | run id passed, pointer written before the call, stop flag on failure | a real HTTP timeout |
| Host unit | `RCSBDownloader` with `services.rcsb_downloader.requests` patched to return empty, HTML, truncated or good bodies, and `os.replace`/the write patched to fail mid-file | validation, no cache poisoning, atomicity, `max_results`, 404 fallback | the live RCSB's real bodies |
| Docker (`-m docker`, throwaway stack) | the existing stop test via `run_docking` with a `run_id`; a server-timeout run with `MAX_JOB_RUNTIME_SECONDS` small | stop by run id across containers; the timeout really stops the process and frees the slot | — |
| Image (`-m image`, `mcp-moldina-runner`) | the real binary: the real-data example | real stdout parsing, real `FileNotFoundError` path, real log-write failure | — |
| Integration (`-m integration`) | one real RCSB call for `"urea"` and one for a good SDF | today's RCSB 404 shape and the search ranking | — |
No LLM prompt changes, so no eval set.

### Dependencies added (with reasons)
None.

### Risks and open questions
- **The pointer has one writer per call, not per folder.** If a refused retry writes the
  pointer, the GUI shows that refused run's (absent) progress while the earlier run finishes.
  The earlier run already has its stop flag set (the orchestrator stopped it when its call
  failed), so it ends within seconds. Accepted.
- **A killed container** still leaves a progress file at `running`. `finally` cannot cover
  SIGKILL. The GUI shows it only while that job is the polled one. Recorded in Future Work
  (a heartbeat or a pid in the snapshot), not fixed here.
- **mmCIF truncation is checked by the trailing `#`.** That holds for every wwPDB file
  measured (three) and is the PDBx/mmCIF archive's convention, but it is not a format
  guarantee. A false "truncated" is a visible failure, not a silent one.
- **Old job folders** are read through the fixed-name fallback. A job folder that mixes an old
  `docking_progress.json` with a new pointer reads the pointer's file.
- Open questions: none.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/4/`
- Characterisation: needed — `tests/characterization/4/` over `moldina_runner` and
  `rcsb_downloader`, excluding the named defects and the per-run filenames this stage changes
- Port contract suite: not needed (no new port)
- Eval set: not needed

## Build notes (2026-12-03)
Built in three commits: `f01e5a3` (runner, per-run files, orchestrator, readers), `7a67e31`
(RCSB), `0519e98` (contracts and docs). Host suite: 2015 passed, 2 failed (below). GUI tier
(`mcp-docking-ui:r1close`, repo mounted): 215 passed. Image tier (`mcp-moldina-runner:r1close`,
real binary): 2 passed. Live RCSB tier: 2 passed.

Found while building and fixed in this stage: on Windows, `os.replace` onto a progress file
that a reader holds open raises `PermissionError`, and the terminal snapshot was silently
lost (the timeout acceptance check failed about 2 runs in 3). The write now retries for up
to 2 s and a snapshot only counts as terminal once written; regression tests in
`tests/test_moldina_runner.py::TestProgressWrite`.

**Two frozen spec tests need `/amend-acceptance 4` (G2; proposed, not applied):**
1. `tests/characterization/4/test_moldina_runner_unchanged.py::test_a_stop_flag_present_before_the_run_leaves_every_ligand_skipped`
   writes `request_docking_stop(out)` with no run id and no pointer, which is the legacy
   `STOP_REQUESTED`, then docks without a `run_id`. Under the approved design a run polls only
   its own `STOP_REQUESTED_<run_id>`. Honouring the legacy flag would bring back the
   stale-flag defect that EC5 and the acceptance check
   `test_a_stop_flag_written_for_one_run_never_stops_another` forbid: an old job folder's
   leftover flag would stop every new run. Proposed change: dock with `run_id="charstop"`
   and write `request_docking_stop(out, "charstop")`. The behaviour it pins (the stopped
   result's shape) is unchanged.
2. `tests/acceptance/4/test_stage4_rcsb_integrity.py::test_validate_structure_body_accepts_todays_real_rcsb_bodies`
   calls the function without an `assert`, so Stage 1's frozen guard
   `tests/acceptance/1/...::test_no_test_in_the_suite_is_assertion_free` fails. Proposed
   change: `assert validate_structure_body(GOOD_BODIES[file_format], file_format) is None`.

## Close report

## Acceptance findings

## Delivered
