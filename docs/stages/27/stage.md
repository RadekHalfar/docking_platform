# Stage 27 - a dock can be reproduced (defect)

Status: NOT PLANNED (the design comes from `/plan-stage 26 27 28`)

## Goal
Every dock records the seed it ran with, so the same inputs give the same Poses and a saved bundle
can be re-docked from its metadata.

## Scope
- In:
  - R10-14: docking is unseeded and no seed is recorded. The orchestrator mints a seed per run, the
    runner passes it to the binary, and the result, `docking_progress_<run_id>.json` and the saved
    bundle record it (owner, 2026-12-27).
  - `.scratch/stage17-findings/issues/02`: `tools/redocking_run.py` records only four expected
    exception types, so a report that stops mid-set hides its cause; the validation fixture prints
    the container's output only when no report exists at all. Cheap in a file this stage opens.
- Out: a caller-supplied seed in the request and the front ends (rejected, owner 2026-12-27); the
  other Vina-only options (`--scoring`, `--min_rmsd`, `--max_evals`), which stay Future Work.

## Open fork, settled before approval
Whether the product-default PSO search honours `--seed`, or only Vina mode does. The in-repo
evidence is Stage 3's design, which ran the binary with `--seed 42` and recorded that without it
Moldina logs a fresh random seed each run; `docs/MOLDINA_DOCKING.md` says the option is not
exposed, not that it is absent. A probe settles it. If PSO ignores the seed, the stage records the
seed the binary logs and the owner decides what else to do (G8).

## Contracts
Additive to v1: an optional `seed` in the `run_docking` request, and the seed used in its result,
in the job folder's progress file and in the saved bundle. `docs/contracts/moldina-runner.md`,
`docs/contracts/job-folder.md` and `docs/contracts/saved-bundle.md` change; R14 carries the
compatibility check of both sides.

## Exit criteria
Set by `/plan-stage 26 27 28`.
