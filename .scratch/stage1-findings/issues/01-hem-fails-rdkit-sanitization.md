# HEM cannot be prepared: RDKit rejects the RCSB ideal SDF

Status: ready-for-human (owner: take it into Stage 3's design, or decide HEM is out of scope)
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
