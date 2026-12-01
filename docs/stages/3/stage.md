# Stage 3 — A2: ligand preparation integrity

Status: NOT STARTED

Kind: **defect** · Module: M1 · Closes: R0-2, R0-27, R0-76 (ligand part), R0-77
(`.scratch/r0-baseline/issues/02-stage-a-chemistry-output-integrity.md`), and the R0 standards item
`formats: list = None` (`services/ligand_preparer/server.py:78`)

## Goal
Stop the ligand preparer reporting success for output it did not produce: a Meeko failure must
fail, the manual fallback must refuse rather than write an untorsioned file its own validator
rejects, and `ph` must be applied through Dimorphite-DL or reported as not applied.

## Scope
- In: `services/ligand_preparer/` — Meeko's `write_string` `(text, success, error)` triple, the
  non-empty-file assertion, the manual PDBQT fallback, broad catches returning
  `rotatable_bonds: 0`-style defaults, the leaked `mkstemp` descriptor and leftover `tmp*.sdf`,
  batch `status: ok` when items failed, skipped pose files missing from `errors`, Dimorphite-DL
  protonation, and `preparation_version` in the result.
- Out: receptor preparation (Stage 2); `convert_docked_poses` pose-table parsing (Stage 21).

## Exit criteria
- Sodium acetate (the verified R0-2 case) fails with the Meeko error reported; no 0-byte PDBQT is
  written and no failed ligand is counted in `successful`.
- With Meeko absent and Open Babel failing, the tool raises "no PDBQT converter available"; it
  never writes a file its own validator rejects.
- A failed MOL2 conversion leaves no `tmp*.sdf` in the output folder and no leaked descriptor
  (checked by file listing and a descriptor count in the test).
- A batch where some ligands failed reports `partial`, with every failure named in `errors`.
- `ph` either changes the ligand's protonation (shown on a titratable ligand) and reports
  `ph_applied: true` naming the method, or reports `ph_applied: false`.
- The mutable default `formats: list = None` is gone (`None` default with the list built inside).
- Characterisation tests over the rest of `ligand_preparer` stay green.
- Image budget (CF-5): only `mcp-ligand-preparer` grows, by no more than the design states; the
  other service images and the UI image do not grow.
- The result-field section of `docs/contracts/ligand-preparer.md` is written in this stage
  (`preparation_version`, `ph_applied`, the `partial` status) with one real example.

## Real-data example
`prepare_ligands` on sodium acetate and on HEM in the `mcp-ligand-preparer` image: the salt now
fails with Meeko's message instead of writing a 0-byte "prepared" file, and HEM still prepares
with its torsion tree intact.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/3/`
- Characterisation: needed — `tests/characterization/3/` over `ligand_preparer`, excluding the
  named defects
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
