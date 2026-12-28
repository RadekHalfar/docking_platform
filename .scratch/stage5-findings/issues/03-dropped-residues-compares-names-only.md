# `dropped_residue_names` compares names only, and the validation set is now multi-chain

Status: fixed in Stage 28 (`2490352`)
Found in: Stage 5 build, 2026-12-04. This is R1-24's trigger firing, not a new defect.
Severity: low for this validation set, medium for the general case. The redocking tier asserts
that the native ligand is among `dropped_residues`, and that assertion holds. What a name-only
comparison cannot report is a residue dropped from one chain while a residue of the same name
survives in another.

## Evidence
R1-24 (Future Work, `docs/reviews/R1-2026-12-03.md`) recorded the trigger as "a multi-chain
receptor is docked, or a Stage 5 validation complex is multi-chain". 1HSG is a homodimer: its
`ATOM` records carry chains A and B (read from the file on 2026-12-04), and its ligand MK1 sits
in chain B. So the trigger has fired.

`services/protein_preparer/receptor.py::dropped_residue_names` builds a set of residue *names*
before and after pdb2pqr and returns the difference, so a per-chain drop is invisible. The
Stage 5 runs are unaffected: each validation complex has exactly one ligand instance, and the
measured runs all report it dropped (`MK1`, `X77`, `BTN`).

## Options
Compare `(chain, residue number, name)` triples and report those, with an altloc and a two-chain
test, as R1-24 proposed. The field is part of `prepare_proteins`' published result, so changing
its entries from names to triples is a contract change and needs a compatibility decision; adding
a second field beside it is not. M1 protein-preparer code, outside Stage 5's scope.

## Fix (Stage 28, `2490352`)

`dropped_residue_ids` reports the same loss as `{"chain", "number", "name"}` triples, so a residue
dropped from one chain while a same-named one survives in another is visible; `dropped_residues`
keeps its name-only meaning and its readers. Both are written on one reader of the fixed columns,
so the receptor path's "what did pdb2pqr drop" rule has a single home. On real data 3PTB reports
`[{"chain": "A", "number": "1", "name": "BEN"}, {"chain": "A", "number": "480", "name": "CA"}]`.
