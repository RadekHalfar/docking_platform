# Stage 5 — A4: redocking validation harness

Status: NOT STARTED

Kind: **defect** · Module: M1 · Closes: the Q1 quality attribute's measured check (CF-2); no R0
finding alone

## Goal
Make "the docking scores are trustworthy" a number anyone can re-measure: re-dock the native
ligand of three known complexes through the real stack and require the best pose within 2.0 Å
RMSD of the crystal pose, with the affinities recorded as a baseline for later stages.

## Scope
- In: a `validation` test tier (opt-in, `-m validation`) that runs a full Workflow against a
  throwaway compose project; the three complexes 6LU7, 1HSG and 3PTB with their crystal ligands;
  symmetry-corrected RMSD (RDKit `GetBestRMS`) between the best pose and the crystal pose; a
  committed baseline file of affinities and RMSDs with the `preparation_version` that produced
  them; a short `docs/benchmarks/` note on how to re-run it.
- Out: changing any preparation or docking code (Stages 2–4 did that); CI (too slow and it needs
  the binary); tuning search parameters to hit the threshold — a miss is a finding, not a dial.

## Exit criteria
- `python3 -m pytest -m validation` on Stage 1's throwaway-stack harness re-docks all three
  complexes and reports RMSD and affinity per complex.
- All three best poses are within 2.0 Å RMSD of the crystal pose; each run's
  `preparation_version`, charge method and pH method are recorded alongside.
- The baseline file is committed with an explicit affinity tolerance per complex (±0.5 kcal/mol
  unless the stage's design argues another number from the observed spread of three repeats), so a
  later stage can diff against it. RMSD is the hard gate; affinity drift outside the tolerance is a
  finding to explain, not a failure to wave through.
- One full run finishes inside the wall-clock budget the design states for the owner's host (Q7),
  and the budget is recorded in `docs/benchmarks/`.
- The owner's running stack is untouched: the test asserts the project name it created, and that the
  owner's project's container ids and uptimes and the mtimes under the owner's `OUTPUT_BASE` are
  unchanged across the run.
- A complex that misses 2.0 Å fails the test with its measured number and the stage stops for the
  owner with the named options — swap the complex, raise exhaustiveness within the cost budget, or
  accept two of three with the third documented. The threshold is never relaxed to make the stage
  close (G2, owner's decision 2026-12-01).

## Real-data example
This stage *is* the real-data example for the chemistry group: three real complexes docked
end to end, each pose measured against its crystal structure.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/5/`
- Characterisation: not needed (new tier, no behaviour change)
- Port contract suite: not needed
- Eval set: this stage's validation set is the eval tier for docking quality; threshold 2.0 Å RMSD
  on all three complexes

## Close report

## Acceptance findings

## Delivered
