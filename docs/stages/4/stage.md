# Stage 4 — A3: docking runner and RCSB result integrity

Status: NOT STARTED

Kind: **defect** · Module: M1 · Closes: R0-23, R0-24, R0-25, R0-26, R0-28, R0-29, R0-30
(`.scratch/r0-baseline/issues/02-stage-a-chemistry-output-integrity.md`)

## Goal
Every docking run reaches a terminal state, two runs can never mix their Docking boxes in one
output folder, and a truncated or wrong RCSB download can never become a permanent cache hit.

## Scope
- In: `services/moldina_runner/` — try/finally with a terminal `docking_progress.json` snapshot,
  per-ligand errors instead of an aborted batch, "no poses produced" when Moldina exits 0 with
  nothing parseable, duplicate ligand stems, per-run file names (`center.txt`, `parameters.txt`,
  progress, stop flag) and refusing a second live run per `output_dir`; `common/mcp_base`'s
  timeout path setting the stop flag; `services/rcsb_downloader/` — atomic download and cache
  copy, body validation, `max_results` coercion, falling back to search on a 404.
- Out: the Workflow runner loop (Stage 15); the pose-table parser (Stage 21); the
  `StructureSource` port (Stage 22).

## Exit criteria
- A missing Moldina binary and a log-write `PermissionError` each leave
  `docking_progress.json` in a terminal failed state and the other ligands still docked; nothing
  stays at "running" (checked by reading the file after the run).
- Moldina exiting 0 with no parseable modes and no output file reports a "no poses produced"
  error, not a success with `best_affinity: None`.
- Two ligands with the same stem from different folders produce distinct outputs or are refused,
  in sequential and in parallel mode.
- A tool call that times out sets the stop flag, and a retry into the same `output_dir` while a
  run is live is refused; per-run files cannot be shared by two runs.
- A truncated, empty or HTML RCSB body is never cached: after a simulated truncation the next
  call re-downloads (shown with a stub server), and the cache file appears atomically.
- `search_ligands` with `max_results: 5.0` behaves identically on the first and the cached call.
- "urea" resolves by name instead of 404ing as `UREA`.
- Characterisation tests over the rest of both services stay green.
- The result-field sections of `docs/contracts/moldina-runner.md` and `rcsb-downloader.md` are
  written in this stage (the required terminal `docking_progress.json` state, the per-run filenames
  this stage makes unique) with one real example each.

## Real-data example
In the `mcp-moldina-runner` image: a two-ligand run where one ligand's binary is missing finishes
with one docked pose and one named per-ligand failure, and `docking_progress.json` ends
`failed`/`completed`, never `running`.

## Design
### Approach
### Public interface (used by the acceptance checks)
### Slices, ports and adapters touched (A4 category for each dependency)
### Level check (does this stage fire an A0 trigger?)
### Data shapes and contract changes
### Files
### Test seams (unit, contract/integration, live, evals)
### Dependencies added (with reasons)
### Risks and open questions

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/4/`
- Characterisation: needed — `tests/characterization/4/` over `moldina_runner` and
  `rcsb_downloader`, excluding the named defects
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
