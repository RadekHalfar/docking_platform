# Stage 28 - a receptor is prepared trustworthily, or says exactly why (defect)

Status: IN PROGRESS
Batch: 26 27 28 → review R14
Design approved 2026-12-28 (`/approve-stage 26 27 28`; no owner notes, no stop-after)

## Drift check (2026-12-28, at the stage's start)
Code changed since the design commit (`575e753`): `common/docking_seed.py`, the moldina-runner and
orchestrator files of Stage 27, `tools/redocking_run.py`, `tools/tiers.py` and three contracts.
Nothing under `services/protein_preparer/` or `contracts/protein-preparer/` changed, so every seam
the design names is as it found it: `_prepare_through_polymer` (now at `__init__.py:540`, its
`run_pdb2pqr` at `:548` and `build_receptor` at `:556`), `dropped_residue_names`
(`receptor.py:124`), `_residue_names` (`:141`), `build_receptor` (`:149`), `_dropped_atom_count`
(`__init__.py:84`), `tests/service_stubs.py:183`'s `_prepare_through_polymer` override and
`tests/test_protein_preparer.py:612`'s monkeypatched pair. `tools/redocking_run._receptor_facts`
(`:106`), which the design keeps untouched, is still there and still reads `dropped_residues`.
Only line numbers moved, by five at most; no design change needed.

## Goal
A receptor with residue insertion codes reaches the Meeko `Polymer` path with real atom types,
partial charges and applied pH, and a dropped residue is reported per chain.

## Scope
- In:
  - `.scratch/stage5-findings/issues/01`: pdb2pqr writes insertion-coded residues into the PQR
    residue-number field unchanged and Meeko 0.8 parses that field with `int()`, so every
    chymotrypsin-numbered serine protease (trypsin among them) can only reach the labelled fallback.
    Renumber between pdb2pqr and Meeko and report the mapping.
  - `.scratch/stage5-findings/issues/03`: `dropped_residue_names` compares residue names only
    (`receptor.py:124-138`, its docstring names this issue), so a residue dropped from one chain
    while a same-named one survives in another is unreported. A second, additive field carries
    (chain, number, name) triples (owner, 2026-12-27).
  - `.scratch/stage5-findings/issues/02`'s remainder: the reason already carries pdb2pqr's own
    message (`_last_meaningful_line`, `receptor.py:115-121`), so 3ERT is re-measured once to see
    whether a real limitation hides behind its exit 1, and the issue closes.
- Out: Meeko residue templates for cofactor-bearing receptors, and receptor pH beyond PROPKA's
  defaults (both Future Work, neither trigger fired); `dropped_residues`' own name-only meaning,
  which does not change; the fallback writer's wide public RDKit steps (narrowing them needs
  `/amend-acceptance 2`).

## The approach, settled by measurement
Measured on 2026-12-27 in `mcp-protein-preparer-test:r13`, by planting an insertion code on chain A
residue 100 of the committed `docs/stages/22/rcsb-fixtures/6LU7.pdb` (9 atoms) and running the real
`run_pdb2pqr` + `build_receptor`:

| Input | pdb2pqr | PQR rows whose residue field is not an integer | `build_receptor` |
|---|---|---|---|
| the committed file | ok | 0 | **OK**, 2918 atoms |
| with the planted insertion code | ok | 22 (e.g. `ATOM 1541 N LYS A 100A`) | **FAILED**: `PolymerBuildFailed: … invalid literal for int() with base 10: '100A'` |
| the same, renumbered before Meeko | ok | 22 | **OK**, 2918 atoms, one residue renumbered (`A/100A → 307`) |

So the defect reproduces exactly as `.scratch/stage5-findings/issues/01` recorded it on 3PTB, the
renumbering is the fix, and **the stage needs no new committed structure**: a hermetic fixture is
derived from a committed one at test time. (pdb2pqr preserves the code and adds hydrogens, which is
why 9 atoms become 22 rows.)

## Public interface
1. **A new public step in `services/protein_preparer/receptor.py`**:

   ```python
   def renumber_insertion_codes(pqr_text: str) -> Tuple[str, Dict[str, int]]:
       """*pqr_text* with every non-integer residue field replaced by a free integer, and the
       map from the deposited identity ("<chain>/<field>") to the number it was given.

       Returns the text unchanged and an empty map when every residue field is already an
       integer, so a receptor without insertion codes is byte-identical to before."""
   ```

2. **It is called between pdb2pqr and Meeko**, in `_prepare_through_polymer`
   (`services/protein_preparer/__init__.py:545-571`): after `run_pdb2pqr` returns at `:553` and
   before `build_receptor` at `:556`. `dropped_residue_names` keeps reading the **pre-renumber**
   text, so the reported identity stays the deposited one.

3. **A second public step beside `dropped_residue_names`**, the triple-producing counterpart the
   per-chain field is built from:

   ```python
   def dropped_residue_ids(source_text: str, pqr_text: str) -> List[Dict[str, str]]:
       """The dropped residues as {"chain", "number", "name"} triples, waters excluded as
       `dropped_residue_names` excludes them."""
   ```

4. **Two additive per-receptor result fields**:
   - `dropped_residue_ids`: the dropped residues as `{"chain", "number", "name"}` objects, the
     identity triple `tools/redocking.crystal_ligand_block` already speaks;
   - `renumbered_residues`: the map `renumber_insertion_codes` returned, empty for a receptor
     without insertion codes.

   `dropped_residues` keeps its name-only meaning and its readers (`_dropped_atom_count:84-103`,
   `tools/redocking_run._receptor_facts`, the Stage 5 checks) are untouched.

4. **The contract**: `docs/contracts/protein-preparer.md` 1.3.0 → 1.4.0 with both field rows and a
   changelog row; the two new properties go in `$defs.preparedProtein.properties` of
   `contracts/protein-preparer/protein-preparer.v1.schema.json` but **not** in its `required` list,
   because `tests/service_stubs.py::stub_protein_preparer` overrides `_prepare_through_polymer`
   wholesale and would otherwise fail the frozen contract-tier producer check. The committed
   examples gain the fields; `services/protein_preparer/server.py`'s nested `returns` map gains
   them too (acceptance 14 pins the top-level `returns` by set equality, and these are per-entry
   fields, but the page's rule is that `returns` names the schema's fields).

### Harness functions the spec tests use
`tests/harness/` has no receptor builder; `tests/acceptance/2/stage2_support.py` holds the shape
(`prepare`, `only_entry`, `receptor_text`, `atom_types`, `charges`, `residue_of`, `lf_bytes`) but
cannot be imported across spec folders without an amendment. A `tests/acceptance/28/stage28_support.py`
carries its own `prepare(...)` wrapper plus `plant_insertion_code(text, chain, res_num)` — the
probe's recipe — and `pqr_residue_fields(text)`.

## Exit criteria
1. **EC1** A receptor whose PQR carries an insertion-coded residue reaches the trustworthy path:
   `conversion_method == "meeko_polymer"`, `charges == "amber"`, `ph_applied is True`,
   `ph_method == "propka"`, and no `fallback_reason` — measured on the planted-code 6LU7, whose
   2918 atoms match the clean run's.
2. **EC2** The renumbering is inert without insertion codes:
   `renumber_insertion_codes(text) == (text, {})` for a PQR whose residue fields are all integers,
   and the golden 6LU7 receptor stays byte-identical.
3. **EC3** Every renumbered residue is named in `renumbered_residues` by its deposited identity,
   and the number it was given collides with nothing: after the step no two residues of the PQR
   share a (chain, number) pair, and no residue field is left that `int()` cannot read. Whether the
   free numbers are chosen per chain or across the file is the builder's choice; either satisfies
   this.
4. **EC4** `dropped_residue_ids` reports (chain, number, name) per dropped residue, so a residue
   dropped from one chain while a same-named one survives in another is visible; a receptor with
   nothing dropped reports an empty list.
5. **EC5** `dropped_residues` is unchanged: the same names, in the same order, for the 6LU7 case
   that pins `["010", "02J", "PJE"]`.
6. **EC6** The contract declares both fields optional, every example validates,
   `tools/check_contracts.py` passes, and the contract page names them with a real example.
7. **EC7** 3PTB prepares on the trustworthy path and 3ERT's fallback reason carries pdb2pqr's own
   message — both measured once on real data and recorded in this stage file (owner, 2026-12-27:
   the redocking gate stays at 1HSG, 6W63 and 1STP).

## Real-data example
A throwaway stack: `prepare_proteins` on 3PTB (insertion codes 184A, 188A, 221A) and on 3ERT,
downloaded through `rcsb-downloader`. Recorded in this file at close: 3PTB's `conversion_method`,
`charges`, `ph_method`, `renumbered_residues` and `dropped_residue_ids`; 3ERT's `fallback_reason`
in full, and whether it prepares once the message is visible.

## Open defects and triggers
| Item | Where | Recommendation |
|---|---|---|
| R1-29's remainder: hand-sliced PDB columns beside `common/pdb_geometry` | `__init__.py:98-103` (`_dropped_atom_count`), `receptor.py:141-146` (`_residue_names`) — the only two in the repo | **Fold in** (~10 lines). The triple comparison is written here anyway. Caveat: `parse_pdb_atom_line` discards column 27, so either `PdbAtomRecord` gains an insertion-code field (check `tests/characterization/2/test_pdb_geometry_unchanged.py` first) or the PQR reader keeps its own slice |
| R1-23: `build_receptor` writes the PDBQT, then the PDB, so an `OSError` on the second leaves a lone PDBQT | `receptor.py:198-202` | **Fold in** (~10 lines, write both to temporary names and rename). The trigger is "the next change to `build_receptor`", which this stage makes; no caller or test changes |
| R2-9 / R1-A-2: the receptor-cleaning rule is stated three times | `__init__.py:280-294` (`clean_protein`, RDKit), `__init__.py:119-127` (`fallback_dropped_residue_names`), `receptor.py:136-138` (`dropped_residue_names`) | **Fold in the narrow half** (~30 lines): one triple-producing function behind the two text-based rules, which the per-chain field needs regardless. **Leave** the RDKit arm — it is pinned by four characterisation 2 rows and is a 60-90 line refactor |
| R11-28 / R11-30: both preparation paths fill in a caller's `entry` dict | `__init__.py:540-571` and `:573-600`, both `-> None` mutating `entry` | **Leave**. The trigger fires, but `tests/service_stubs.py:180-190` overrides `_prepare_through_polymer` by exactly this signature and feeds the frozen contract tier, so it needs its own pass |
| R11-32..37: `ph=7.4` repeated in four signatures here, thresholds in code, a duplicated `"manual_rigid"` literal | `server.py:50`, `__init__.py:309,462,606`; `receptor.py:43,46`; `__init__.py:436` | **Leave**. A shared `DEFAULT_PH` touches both preparers, and the duplicated literal's dict is pinned byte-exactly by characterisation 2 |
| Future Work: cofactor-bearing receptors; receptor pH beyond PROPKA | Stage 2 design; `docs/contracts/protein-preparer.md:76-82` | **Leave** (neither trigger fires), but the 2026-12-02 cofactor decision is written in residue *names*; this stage adds a sentence saying which identity the new field speaks (~5 lines of prose) |

## Risks
- The renumbering must be provably inert on input without insertion codes, or the byte-exact golden
  receptor check and the His172 pH check (which reads chain A residue 172 of the prepared PDB) both
  fail on 6LU7 for a non-chemistry reason — and neither can be touched without
  `/amend-acceptance 2`. EC2 is that guard, and the probe above already measured the inert case.
- A renumbered residue's number reaches the written PDBQT and PDB, so the prepared receptor speaks
  numbers the deposited file does not. `renumbered_residues` is the map back; the box picker and the
  runner's box check read coordinates only (`common/receptor_files.receptor_atoms`), so nothing
  downstream resolves a residue number.
- 3PTB becomes a trustworthy-path case for the first time, which Stage 5's recorded numbers do not
  cover. If trypsin then redocks badly, that is a stop-and-decide, never a relaxed gate (G2).
- The renumber step sits between two functions that `tests/test_protein_preparer.py:602-617`
  monkeypatches with a one-line stub PQR; it must tolerate that.

## Conflicts with frozen checks
None expected: the renumbering is inert on every committed fixture, and both result fields are
additive and optional. The acceptance author confirms that no row asserts set-equality on a
`prepared_proteins` entry's keys (none found in the design research) and that
`tests/characterization/2/test_pdb_geometry_unchanged.py` does not pin `PdbAtomRecord`'s field set,
which would make the insertion-code field an amendment of Stage 2.

## Spec tests this stage needs
- **Acceptance** `tests/acceptance/28/`: EC1-EC7, with EC1, EC5 and EC7 in the receptor tier
  (`mcp-protein-preparer-test`, the only image with pdb2pqr and PROPKA) and EC2-EC4, EC6 hermetic.
  Adding a receptor-tier file updates `tools/tiers.py`, the CI job, `CLAUDE.md` and
  `docs/DOCKER_DEPLOYMENT.md` in one change — four places pinned by frozen Stage 25 checks.
- **Characterisation**: none of its own; the receptor path's current behaviour is recorded in
  characterisation 2, which this stage leaves green.
