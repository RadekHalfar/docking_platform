# Stage 2 — A1: receptor preparation integrity

Status: NOT STARTED

Kind: **defect** · Module: M1 · Closes: R0-1, R0-3, R0-9, R0-54, R0-76 (protein part)
(`.scratch/r0-baseline/issues/02-stage-a-chemistry-output-integrity.md`)

## Goal
Make the receptor PDBQT what the docs promise and what Vina-family scoring needs: real AutoDock
atom types and partial charges through Meeko 0.8's `Polymer` receptor path, `ph` really applied
through pdb2pqr/PROPKA, and every result carrying the preparation version, so old and new
affinities can never be compared silently.

## Scope
- In: `services/protein_preparer/` — the `Polymer` receptor path, the labelled manual fallback
  that reports `charges: none`, the same-stem collision guard, broad catches that return
  success-shaped defaults; `common/pdb_geometry`'s element fallback; `preparation_version` plus
  the charge and pH method in the `prepare_proteins` result and in `workflow_results.json`; the
  Comparison view's cross-version warning; `docs/API.md` and `docs/DOCKING_PARAMETERS.md` for `ph`.
- Out: ligand preparation (Stage 3); the docking runner (Stage 4); proving the scores right
  (Stage 5); exotic protonation — metal sites, alternate states, non-standard residues needing
  Meeko templates (Future Work).

## Exit criteria
- A prepared receptor PDBQT from a real structure (6LU7) has non-zero, non-uniform partial
  charges, no blanket `HD`/`NA`/`C` typing, and types Meeko's own receptor reader accepts; the
  golden file records the new expected output, with today's broken output kept in the test as the
  regression it must never return to.
- `ph` changes the output: runs on 6LU7 at pH 5.0 and 8.0 differ in hydrogen count on a named
  titratable residue (the His41 of the catalytic dyad, chosen in the design and written into the
  acceptance check), and the result reports `ph_applied: true` naming the method. When the fallback
  runs instead, the result reports `charges: none` and `ph_applied: false` and claims no method it
  did not use.
- `a/1abc.pdb` + `b/1abc.pdb` (and `.pdb` + `.cif` of the same stem) either both produce distinct
  outputs or fail naming the collision; neither silently overwrites the other.
- A sanitize or charge failure yields `None` plus a warnings list or a `partial` status, never a
  success-shaped default; a batch where 9 of 10 proteins failed does not report `status: ok`.
- Every `prepare_proteins` result and every saved bundle records `preparation_version`, and the
  Comparison view warns when rows come from different versions (shown in a GUI-tier test).
- Characterisation tests written before the stage cover the rest of `protein_preparer` and stay
  green.
- The exact versions of meeko, rdkit, gemmi, pdb2pqr and propka that produced the golden file are
  recorded beside it, and they are the versions Stage 1's per-service pins install; the design
  records the resolved versions before approval (CF-12).
- Image budget (CF-5): `mcp-protein-preparer` grows by no more than the stage's design states, and
  `rcsb-downloader`, `moldina-runner` and the UI image do not grow at all (sizes compared before
  and after; growth of those three fails this criterion).
- The `prepare_proteins` result-field section of `docs/contracts/protein-preparer.md` is written in
  this stage (`charges`, `ph_applied`, `preparation_version`) with one real example, so Stage 14
  assembles rather than invents.
- `docs/API.md` and `docs/DOCKING_PARAMETERS.md` describe what `ph` now does.

## Real-data example
`prepare_proteins` on the real 6LU7 mmCIF at pH 7.4 in the `mcp-protein-preparer` image: the
result names Meeko `Polymer` with PROPKA, the PDBQT's charge column varies per atom, and a diff
against the pre-stage output shows which atom types were wrong.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/2/`
- Characterisation: needed — `tests/characterization/2/` over `protein_preparer` and
  `pdb_geometry`, excluding the named defects
- Port contract suite: not needed
- Eval set: not needed (Stage 5 is the measured check)

## Close report

## Acceptance findings

## Delivered
