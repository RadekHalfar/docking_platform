# Stage 6b — B1b: orchestrator inputs, config bounds and tolerant readers

Status: NOT STARTED

Kind: **defect** · Module: M2 · Closes: R0-22, R0-53, R0-55, R0-60, R0-63, R0-65, R0-67
(`.scratch/r0-baseline/issues/03-stage-b-session-and-state-integrity.md`)

## Goal
Inputs cannot overwrite each other on the way in, bad configuration fails at startup instead of per
call, and one damaged file cannot take out a whole listing.

## Scope
- In: `services/llm_orchestrator/orchestrator` — local inputs and RCSB downloads no longer sharing
  `downloads/`, a full collision check, and a missing `protein_path` failing at the first Step
  instead of Step 3; `common/config` range checks for `MAX_JOB_RUNTIME_SECONDS` and
  `MCP_SERVER_THREADS` (validated at startup, not parsed at import with a bare `ValueError`);
  `common/job_log.append_job_log` using `ensure_shared_directory`; `PARAM_INVALIDATION_MAP`
  completeness for `add_hydrogens`, `remove_waters`, `generate_3d`, `optimize`, `formats`; the
  `except Exception: pass` around `docking_box.json` and the unguarded `rename` inside an `OSError`
  handler; utf-8 and `.get` in `job_comparator`, `job_history.rename_job` and
  `prepare_affinity_data`; settings honouring `key in saved` so a cleared value can override env;
  the orchestrator surfacing the preparers' outcome (R1-4, owner 2026-12-03): a step `status`
  other than `ok`, each `errors` entry (a refused ligand is named, not only counted) and a
  receptor's `fallback_reason` reach both front ends instead of a plain "prepared successfully",
  through one interpreter of a step's outcome next to `skipped_ligand_notes` (deepening
  candidate R1-A-3, which also moves the duplicated `ok`/`partial`/`failed` rule to one place).
  R2 adds two findings to that interpreter:
  - R2-28: the dock step's `status: "partial"` and `failed_ligands`, and the download's
    `name_resolutions`, reach the user too.
  - R2-30: moldina-runner is a third producer of the rule, and `tools/redocking_run.py` a
    consumer reading it three ways.
- Out: `file_io` and the Revision allocation (Stage 6); GUI guards (Stage 7); CLI gates (Stage 8).

## Exit criteria
- A local `ATP.sdf` and a downloaded ATP both reach the dock distinctly — neither overwrites the
  other, and a protein and ligand sharing a basename no longer collide (both reproduced first).
- A missing `protein_path` fails at the first Step naming it, with nothing checkpointed as `None`.
- `MAX_JOB_RUNTIME_SECONDS=0` and a non-numeric `MCP_SERVER_THREADS` are refused at startup with the
  variable named; no range error surfaces per call.
- A Job folder created by a root writer is still writable by uid 1000 (`append_job_log` goes through
  `ensure_shared_directory`), asserted on the permission bits.
- Every default parameter key is either in `PARAM_INVALIDATION_MAP` or explicitly exempt, asserted
  by a test over the defaults so a new key cannot be forgotten.
- A damaged results file, a missing `ligand_id` and `"results": null` no longer break the Sessions
  listing, the Comparison or the affinity chart; each malformed entry is skipped and logged.
- Clearing a saved `base_url` or `model` overrides the env value instead of falling back to it.
- Narrow catches replace the broad ones, with the swallowed error logged.
- Characterisation tests over the orchestrator's input copying, the comparator and job history stay
  green.

## Real-data example
A real Workflow mixing a local `ATP.sdf` with a downloaded ATP and a protein named `ATP.pdb`: all
three arrive distinctly and the run docks the ligands it was asked to. Then a hand-damaged results
file in one of the owner's Sessions: the Sessions list still renders, with that one Session marked.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/6b/`
- Characterisation: needed — `tests/characterization/6b/` over `orchestrator._copy_local_inputs`,
  `config`, `job_comparator` and `job_history`, excluding the named defects
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
