# Stage 8 — B3: CLI gates and Session commands

Status: NOT STARTED

Kind: **defect** · Module: M3 · Closes: R0-8, R0-33, R0-34, R0-35, R0-48, R0-88, R0-89
(`.scratch/r0-baseline/issues/03-stage-b-session-and-state-integrity.md`)

## Goal
The CLI must not save Poses under Parameters that never ran, must not leave the prompt pointing at
the wrong Job after a failure, and must not prompt forever for a file it has already rejected.

## Scope
- In: `nlp_orchestrator.py` — `_rerun_pending` clearing pending changes only on `completed` and
  the save gate shared with `ui/core/save_results.plan_save`; a failed `new` Workflow activating
  or deactivating instead of silently keeping the previous Job, with the result propagated; the
  clarification loop exiting 1 on an invalid `--protein-file`/`--ligand-*`; free-text ligand
  answers validated with `_is_probable_chem_comp_id` through one helper; the default Docking box
  moved into checked-in config (or derived from the protein centre); `CLARIFICATION_MODE`
  validated at startup; `logging.basicConfig` moved into `main()`; stdout reconfigured for
  non-UTF-8 pipes; `compare` parsed with argparse.
- Out: the shared Session module itself (Stage 10) — this stage shares only the save gate; the
  Intent recognition module (Stage 20).

## Exit criteria
- After a failed or cancelled Rerun, `save results` is refused with the reason; the pending
  changes are still pending (reproduces R0-8 and then fails on the old behaviour).
- The CLI and the GUI give the same save decision for the same Session state, asserted by one
  shared test table run against both gates.
- A failed `new` leaves the prompt on no Job or on the failed Job, never on the previous one; a
  following `set`/`rerun`/`save` cannot act on the old Job.
- An invalid `--protein-file` reports the file problem and exits 1, with no clarification loop and
  no LLM call (the reproduced 21-prompt case becomes one message).
- A free-text ligand answer that is not a plausible component ID is rejected with a message, and
  the search/select code exists once.
- The default Docking box comes from checked-in config or the protein centre, in one place.
- An unknown `CLARIFICATION_MODE` fails at startup naming the variable; logging is configured in
  `main()`, not at import.
- CLI output survives a cp1250 pipe (the reproduced `UnicodeEncodeError` case), and
  `compare --help` prints help instead of treating it as a Job folder.
- Characterisation tests over the CLI's dispatch, rerun and save paths stay green.

## Real-data example
On a real Session: change a parameter, start a Rerun and stop it, then type `save results` — the
CLI refuses with the run's status, and `show history` shows the pending change still pending. The
same sequence in the GUI gives the same answer.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/8/`
- Characterisation: needed — `tests/characterization/8/` over the CLI's intent dispatch, rerun and
  save paths on temp Jobs, excluding the named defects
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
