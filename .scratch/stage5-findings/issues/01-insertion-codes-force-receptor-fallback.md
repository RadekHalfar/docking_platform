# A receptor with residue insertion codes falls back to the untrustworthy writer

Status: fixed in Stage 28 (`2cfb759`, `f1a6c0e`)
Found in: `/plan-stage 5` prototype, 2026-12-03.
Severity: medium. The result is honest (`charges: none`, `ph_applied: false`, a `warnings` entry
and `fallback_reason`), and the batch reports `partial`. But a whole protein family — the
chymotrypsin-numbered serine proteases, trypsin among them — can never get real atom types,
charges or applied pH, and a caller who does not read `conversion_method` sees a docking score
built on the fallback receptor.

## Evidence
Measured against `mcp-protein-preparer:stage4` in a throwaway stack on 2026-12-03, on
`3PTB.pdb` as RCSB serves it:

    "conversion_method": "manual_rigid",
    "charges": "none",
    "ph_applied": false,
    "fallback_reason": "Meeko could not build a receptor Polymer:
                        invalid literal for int() with base 10: '184A'"

3PTB carries three insertion-coded residues (184A, 188A, 221A — read from the file: column 27
non-blank). pdb2pqr writes them into the PQR residue-number field unchanged, and Meeko 0.8's
`Polymer.from_pqr_string` parses that field with `int()`. Tool versions in the same result:
gemmi 0.7.5, meeko 0.8.0, pdb2pqr 3.8.0, propka 3.5.1, rdkit 2026.09.1.

The same prototype on 1HSG, 6W63 and 1STP (no insertion codes) reached `meeko_polymer` with
`charges: amber` and `ph_method: propka`, so insertion codes are the trigger, not the path.

## Options
Renumber insertion-coded residues to unique sequential numbers between pdb2pqr and Meeko, and
report the mapping (it changes the identity that `dropped_residues` and `keep_residues` speak in).
Or carry the insertion code in a Meeko-acceptable field. Either way the fix is M1
protein-preparer code, which Stage 5 is scoped out of; Stage 5's validation set uses complexes
without insertion codes instead (owner, 2026-12-03).

## Fix (Stage 28, `2cfb759` + `f1a6c0e`)

`renumber_insertion_codes` (`services/protein_preparer/receptor.py`) runs between pdb2pqr and
Meeko and gives every residue whose field `int()` cannot read the next number free in its own
chain, reporting the map back as the result's `renumbered_residues`. Measured on real data
(2026-12-28, `mcp-protein-preparer-test:s27`): 3PTB prepares as `meeko_polymer` with `amber`
charges and PROPKA pH, its `184A`, `188A` and `221A` renumbered to 246, 247 and 248. Text whose
residue fields are all integers comes back unchanged, so no other receptor moved.
