# HEM cannot be prepared: RDKit rejects the RCSB ideal SDF

Status: closed (fixed by Stage 3)
Found in: Stage 1 build, 2026-12-01 (the live Stop test asked for 8 ligands; 7 reached docking)
Severity: medium — reported honestly (no false success), but a common cofactor cannot be docked,
and Stage 3's planned real-data example assumes it can.

## What happens
`prepare_ligands` on `HEM` (RCSB `HEM_ideal.sdf`, downloaded by `download_structures`) returns
`status: failed`, `errors: [{"error": "No valid molecules in .../HEM.sdf"}]`. RDKit logs:

    ERROR: Could not sanitize molecule ending on line 166
    ERROR: Explicit valence for atom # 13 O, 2, is greater than permitted

`services/ligand_preparer` reads the SDF with sanitization on, gets `None`, and reports the file as
having no valid molecules.

## Evidence
- Same result in `mcp-ligand-preparer:latest` (the owner's current image) and in
  `mcp-ligand-preparer:stage1`, both RDKit 2026.9.1: not a regression of Stage 1.
- Reproduced in a throwaway stack: of ATP, ADP, GTP, NAD, FAD, SAM, COA and HEM, all eight
  download and seven prepare; HEM fails as above.
- `docs/stages/3/stage.md` real-data example: "... and HEM still prepares" — currently false.

## Not yet known
- Whether the cause is the SDF's iron coordination and charges (RDKit's handling of the dative
  Fe–N bonds and the carboxylate oxygens) or how the preparer reads it; unverified.
- Whether Meeko can prepare HEM at all once RDKit accepts it (metal atoms need Meeko templates;
  the plan's Future Work row on exotic receptor sites is related).

## Suggested home
Stage 3 (ligand preparation integrity), at design time: either a documented path that prepares
metal-containing ligands (e.g. reading with partial sanitization and Meeko's metal handling), or an
explicit "unsupported: contains a metal" error and a changed real-data example.

## Resolution
Stage 3 took it into its design: the preparer reads an SDF without sanitization and repairs a
metal-ligated ligand's charges (`repair_metal_ligated_charges`), and EC7 pins the outcome --
today's `HEM_ideal.sdf` prepares, its PDBQT types the iron `Fe`, the result records
`repairs: ["metal_ligated_charge"]`, and the atom types and `TORSDOF` are pinned at pH 7.4 and
pH 2.0 (`tests/acceptance/3/test_stage3_ligand_chemistry.py`
`test_the_metal_coordinated_ligand_prepares_with_its_iron_typed`). Re-verified in review R11:
the chemistry tier passes on image tag `r11`, 240 checks, no skips.
