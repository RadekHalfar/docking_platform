# Stage 10 — D1: one Session module for both front ends

Status: NOT STARTED

Kind: **structural** · Module: M3 · Closes: R0-47
(`.scratch/r0-baseline/issues/04-stage-e-one-session-module.md`), the root of R0-8, and 2 of
R0-A1's 6 ratchet lines

## Goal
Put the Session rules — rerun planning, the save gate, parameter persistence with
`docking_box.json` sync, results merge — in one module that the CLI and the GUI both call, so the
two copies can no longer drift (CF-9).

## Scope
- In: one Session module (rerun planning, save gate, parameter persistence, results merge) built
  from the two existing twins; `nlp_orchestrator.py` reduced to a CLI adapter over it;
  `ui/core` calling the same module; the `ui_nice` ratchet lines for `compare_jobs` and
  `describe_rerun_plan` re-exported through `ui.core` and deleted from `.importlinter`;
  the Comparison's cross-preparation verdict moved from `ui/results.py` into `compare_jobs`
  with one provenance reader shared with the saved bundle (R1-8, R1-11, deepening candidate
  R1-A-1; owner 2026-12-03). It reads every entry rather than the first and compares the
  ligand pH value as well as its method.
- Carried in from R3 (`docs/reviews/R3-2026-12-06.md`, owner 2026-12-06): starting a new Job
  (R3-21: build the state manager, checkpoint, start, discard on failure, activate) and the run
  verdict (R3-18: one `run_outcome(results)` in `step_outcome`) join the Session module; the save
  gate's codes become an Enum worded through one exhaustive map, and `save_block_reason` loses its
  unused `output_base` (R3-22); one receptor-geometry helper next to `common/pdb_geometry` for both
  front ends (R3-26); the CLI-adapter allow-list covers the private imports
  `_llm_split_command_sequence`/`_deterministic_intent` (R3-27); a CLI undo rewrites
  `docking_box.json` from the restored Parameters (R3-16), and both front ends write (or neither
  writes) `docking_box.json` on a box change, so a Job folder does not depend on the front end
  (R3-51); the surviving mutants in
  `plan_redock`, `_handle_save_results`, `_write_bundle_contents` and `save_results_bundle`
  re-scored after R3's fixes (R3-10).
- Out: Intent recognition (Stage 20, which removes the remaining ratchet lines); the Workflow
  runner (Stage 15); new behaviour of any kind, with one declared exception: the CLI's
  `compare` command gains the cross-preparation warning the GUI already shows (R1-8, a Q3
  parity defect), and the stricter comparability of R1-11.

## Exit criteria
- Stage 9's both-front-ends characterisation suite passes unchanged, and every row gives the same
  answer through the CLI and the GUI (Q3).
- Rerun planning, the save gate, parameter persistence and the results merge each exist once;
  a grep for the old twin functions finds no second implementation.
- Session tests no longer patch `input()` or `print` to exercise the rules.
- `.importlinter` loses the `compare_jobs` and `describe_rerun_plan` ratchet lines; `lint-imports`
  passes with the smaller list.
- Mechanical proxy for "the CLI holds no Session rule of its own" (CF-9, since import-linter cannot
  see a top-level module): `nlp_orchestrator.py` defines no function outside a committed allow-list
  of CLI-adapter names, and its line count is at or below the number the design states. R10 does the
  judgement pass on top of this.

## Real-data example
The same five-command sequence (`new` → `set box` → `rerun` → stop → `save results`) typed in the
CLI and clicked in the GUI against two real Jobs gives the same outcome and the same files on
disk.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/10/`
- Characterisation: `tests/characterization/10/`, which imports Stage 9's table as a parametrised
  base and runs every row against both front ends. Stage 9's frozen suite is not edited; if a row
  there must change, this stage's design says so and the owner runs /amend-acceptance on Stage 9
  first.
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
