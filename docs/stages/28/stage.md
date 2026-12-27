# Stage 28 - a receptor is prepared trustworthily, or says exactly why (defect)

Status: NOT PLANNED (the design comes from `/plan-stage 26 27 28`)

## Goal
A receptor with residue insertion codes reaches the Meeko `Polymer` path with real atom types,
partial charges and applied pH, and a dropped residue is reported per chain.

## Scope
- In:
  - `.scratch/stage5-findings/issues/01`: pdb2pqr writes insertion-coded residues (3PTB's 184A,
    188A, 221A) into the PQR residue-number field unchanged, and Meeko 0.8 parses that field with
    `int()`, so every chymotrypsin-numbered serine protease can only reach the labelled fallback
    (`charges: none`, `ph_applied: false`). Renumber between pdb2pqr and Meeko and report the
    mapping, which is what `keep_residues` and `dropped_residues` then speak in.
  - `.scratch/stage5-findings/issues/03`: `dropped_residue_names` compares residue names only, so a
    residue dropped from one chain while a same-named one survives in another is unreported. A
    second, additive field carries (chain, number, name) triples (owner, 2026-12-27).
  - `.scratch/stage5-findings/issues/02`'s remainder: the reason now carries pdb2pqr's own message
    (`_last_meaningful_line`), so 3ERT is re-measured once to see whether a real limitation hides
    behind its exit 1, and the issue closes.
- Out: Meeko residue templates for cofactor-bearing receptors, and receptor pH beyond PROPKA's
  defaults (both Future Work); `dropped_residues`' own name-only meaning, which does not change.

## Contracts
Additive to `prepare_proteins` v1: the per-chain dropped-residue field and the renumbering map.
`docs/contracts/protein-preparer.md` changes; R14 carries the compatibility check of both sides.

## Risks
- Renumbering changes the residue identity the 2026-12-02 cofactor decision speaks in.
- 3PTB becomes a trustworthy-path case for the first time, which Stage 5's recorded numbers do not
  cover. It is measured once and recorded; the redocking gate stays at 1HSG, 6W63 and 1STP (owner,
  2026-12-27). If trypsin then redocks badly, that is a stop-and-decide, never a relaxed gate (G2).
- `tests/acceptance/2` and `tests/characterization/2` call the preparer's wide methods; whether a
  frozen check pins the exact result keys is settled before approval.

## Exit criteria
Set by `/plan-stage 26 27 28`.
