# Stage 7 — B2: GUI form and run guards

Status: NOT STARTED

Kind: **defect** · Module: M3 · Closes: R0-5, R0-6, R0-7, R0-31, R0-32, R0-36, R0-68, R0-69, R0-70,
R0-71
(`.scratch/r0-baseline/issues/03-stage-b-session-and-state-integrity.md`)

## Goal
What the GUI shows is what runs: the input mode decides the source, a cleared field cannot keep
its old value, a run cannot start on top of a running one, and a failed run always ends visibly.

## Scope
- In: `ui/core/form` — input mode deciding `protein_file`/`ligand_files`, `sync_form_into_params`
  removing cleared keys or returning an error naming the field, the summary following the
  orchestrator's precedence, the `max_workers` None compare; `ui/orchestrator_bridge` and
  `ui/core/run_control` — `logger.exception`, a separate failed flag, "not running and no result"
  treated as failure, `BaseException`, run state assigned only after a successful start, the
  run-in-progress guard moved into core; `ui/core/sessions` — loading a Job without saved
  Parameters; `ui/core/box_picker` — validating prep with its own parser; `ui_nice/setup_tab` —
  Save Session disabled while a delete runs; the broad catches that hide programming errors.
- Out: the CLI (Stage 8); one shared Session module (Stage 10); `ui_nice` ratchet lines (Stage 10).

## Exit criteria
- Switching to RCSB mode after an upload docks the PDB ID: the Parameters no longer carry the
  upload, and the summary and the orchestrator agree on the source (GUI-tier test plus a probe).
- Clearing the Docking box, pH or exhaustiveness field either removes the key or returns an
  `Outcome.error` naming the field; no cleared field silently keeps its previous value.
- An exception with an empty message ends the run as failed, with the traceback logged and a chat
  reply posted; a `BaseException` is caught at the thread boundary. No run can hang as "running"
  with no outcome.
- Run, Confirm redock and Save Session are refused while a run or a delete is in progress — the
  guard lives in `ui/core`, not only in `ui_nice` (tested through core, not the view).
- Loading a Job without saved Parameters resets the form or refuses to resume; it can no longer
  checkpoint the previous Session's Parameters into the loaded Job.
- A validation or rename failure shows a domain message, while a programming error is logged with
  its traceback instead of appearing as "Validation error".
- Characterisation tests over `ui/core/form`, `run_control` and `sessions` stay green.

## Real-data example
In the live GUI (headless browser check): upload a protein, switch to RCSB and enter 6LU7, clear
the Docking box centre, press Run — the run is refused naming the empty field; with the box filled
it docks 6LU7, not the upload, and the summary matches the run's own parameters.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/7/`
- Characterisation: needed — `tests/characterization/7/` over `ui/core` form, run control, uploads
  and sessions, excluding the named defects
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
