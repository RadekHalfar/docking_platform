# Stage 28 - a receptor is prepared trustworthily, or says exactly why (defect)

Status: DONE (2026-12-29)
Accepted 2026-12-29 (with review R14)
Acceptance amended 2026-12-29: the declared `returns` map is read from the server's `tools/list` reply, not from `server.py`'s source; "exactly one `returns=` map in the file" is no longer asserted (A18, R14-6, `/amend-acceptance 23 24 28`)
Acceptance re-frozen 2026-12-29 (`/approve-stage 23 24 28`)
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

## EC7, measured on real data (2026-12-28, `mcp-protein-preparer-test:s27`)
Both receptors downloaded from RCSB and prepared through `ProteinPreparer().prepare_proteins`:

- **3PTB** (trypsin, the insertion-coded family this stage is about) prepared as `conversion_method: meeko_polymer`, `charges: amber`, `ph_applied: true`, `ph_method: propka`, no `fallback_reason`, 2012 atoms.
  Its three deposited insertion codes were renumbered in chain A: `renumbered_residues:
  {"A/184A": 246, "A/188A": 247, "A/221A": 248}`. `dropped_residue_ids` reports the benzamidine inhibitor and the calcium ion by
  their deposited identities, `[{"chain": "A", "number": "1", "name": "BEN"}, {"chain": "A",
  "number": "480", "name": "CA"}]`, the same two names `dropped_residues` reports. Before this
  stage the same input reached only the labelled fallback.
- **3ERT** still takes the fallback, and its reason now carries pdb2pqr's own message in full: `pdb2pqr exited 1: ValueError: Too few atoms present to reconstruct or cap residue PRO A 552 in structure! This error is generally caused by missing backbone atoms in this biomolecule; you must use an external program to complete gaps in the biomolecule backbone. Heavy atoms missing from PRO A 552:  C O CB CG CD OXT CA`. So a real limitation does hide behind its exit 1 — the
  deposited structure's last proline has no backbone — and `.scratch/stage5-findings/issues/02`
  closes: pdb2pqr refuses an incomplete backbone, which is its job, and the receptor path now says
  so instead of answering `RuntimeError`. The fallback entry carries neither new field, as both are
  optional and the fallback does not renumber.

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

## Detailed design (2026-12-28)

### What the code does today
`_prepare_through_polymer` (`services/protein_preparer/__init__.py:540-571`) writes the normalised
input into a scratch folder, calls `run_pdb2pqr` (`:548`), then `dropped_residue_names(source_text,
pqr_text)` (`:555`) and `build_receptor(pqr_text, entry["pdbqt_path"], entry["pdb_path"])` (`:556`),
and finally fills `entry` with `conversion_method`, `charges`, `ph_applied`, `ph_method` and
`dropped_residues`. Nothing between pdb2pqr and Meeko touches the PQR text, which is why an
insertion-coded residue field reaches `Polymer.from_pqr_string` and `int()` raises
(`receptor.py:166-176` turns that into `PolymerBuildFailed`, and `:583-600`'s fallback path
records it as `fallback_reason`).

`dropped_residue_names` (`receptor.py:124-139`) subtracts `_residue_names(pqr_text)` from
`_residue_names(source_text) - WATER_RESIDUES` — name sets, both read by a hand-written
`line[17:20]` slice (`:141-146`). `build_receptor` writes the PDBQT at `receptor.py:201` and the
PDB at `:202`, in that order, with nothing to undo the first if the second raises.

### The step and the numbers it picks
`renumber_insertion_codes(pqr_text)` reads each atom line's residue field as columns 23-27
(`line[22:27].strip()`, digits plus the insertion code, which is where pdb2pqr may put either
form), and rewrites only those five columns: `line[:22] + f"{number:>4d} " + line[27:]`, so
`outside_the_residue_field` (A7) sees byte-identical halves and the non-atom lines, the row order
and the line endings are kept (`splitlines(keepends=True)`, the recipe `plant_insertion_code`
uses).

The free number is chosen **per chain**, as the probe measured (`A/100A → 307`, chain A's deposited
maximum being 306): for each chain, start one above the largest integer residue field that chain
already carries and count up, one number per coded residue in file order. This satisfies EC3's
collision-freedom (A7 pairs every row with its deposited identity and refuses any merge) and keeps
the number inside the four-wide field for every real receptor; a number past 9999 would not fit the
columns, so the step raises `ReceptorPreparationError` rather than writing a corrupt field — no
committed or deposited structure comes near it.

Text without a coded field returns **the same object** and `{}` (A4, and the guard for Stage 2's
byte-exact golden receptor).

### The identity triple both dropped-residue fields read
One private reader, `_residue_triples(text)`, answers `{(chain, field, name)}` from the fixed
columns (21, 23-27, 18-20), and both public steps are written on it: `dropped_residue_names` keeps
its name-only meaning by projecting the names (`sorted({name for ...})`), and
`dropped_residue_ids(source_text, pqr_text)` returns the lost triples as
`[{"chain", "number", "name"}]`, sorted by chain, then number, then name. `number` is the residue
field **as the deposited file carries it**, a string, so an insertion-coded residue keeps its
deposited identity (`100A`) rather than being forced through `int()` — which is also what A9 and
A12 compare (`str(item["number"])`). Waters are excluded on the source side exactly as the
name-only step excludes them (A11). This is R2-9's narrow half and R1-29's remainder in one: the
two hand-sliced readers become one.

### Build order

1. **The renumbering step** — `renumber_insertion_codes` in `services/protein_preparer/receptor.py`,
   with its own unit tests beside the frozen host checks. Files: `receptor.py`,
   `tests/test_protein_preparer.py`. Drives A4, A6, A7. Depends on nothing.
2. **The identity triple** — `_residue_triples` and `dropped_residue_ids`, `dropped_residue_names`
   rewritten on top of it (its result unchanged, A14). Files: `receptor.py`,
   `tests/test_protein_preparer.py`. Drives A9-A11, A14. Depends on nothing.
3. **The wiring** — `_prepare_through_polymer` renumbers between pdb2pqr and Meeko, passes the
   renumbered text to `build_receptor`, computes both dropped fields from the **pre-renumber** PQR,
   and adds `dropped_residue_ids` and `renumbered_residues` to `entry`. Files:
   `services/protein_preparer/__init__.py`, `tests/test_protein_preparer.py`. Drives A1, A2, A5,
   A8, A12, A13 (receptor tier). Depends on 1 and 2. The monkeypatched pair at
   `tests/test_protein_preparer.py:612` feeds a one-line stub PQR through this path, so the step
   must tolerate text with no atom line at all.
4. **The paired write** (R1-23 fold-in) — `build_receptor` writes both files under temporary names
   in the destination folder and renames them, so an `OSError` on the second leaves neither.
   Files: `receptor.py`, `tests/test_protein_preparer.py`. Depends on nothing; kept apart from 1
   so a failure here cannot be mistaken for the renumbering.
5. **The contract** — `dropped_residue_ids` and `renumbered_residues` in
   `$defs.preparedProtein.properties` (neither `required` list), both committed
   `prepare_proteins` examples, `docs/contracts/protein-preparer.md` 1.3.0 → 1.4.0 with a
   changelog row and a per-receptor table row each, and the nested `returns` map in
   `services/protein_preparer/server.py:84-102`. Drives A15-A18. Depends on 3 (the examples show
   what a real run produces).
6. **The tier manifest** — `tests/acceptance/28/test_stage28_receptor_chemistry.py` into
   `tools/tiers.py`, the CI `receptor-chemistry` job, CLAUDE.md's "Receptor tier" bullet and
   `docs/DOCKER_DEPLOYMENT.md`, in one commit (Stage 25's frozen checks hold the four in step).
   Drives A21. Depends on nothing.
7. **The real-data record** (EC7, A20) — 3PTB and 3ERT measured on a throwaway stack at close, and
   written into this file. Depends on everything above.

### Seams the checks drive
- `services.protein_preparer.receptor.renumber_insertion_codes(text) -> (text, {identity: int})`
  and `dropped_residue_ids(source_text, pqr_text) -> [{"chain","number","name"}]`, both imported
  lazily by `tests/acceptance/28/stage28_support.py`.
- `ProteinPreparer().prepare_proteins(...)`'s per-receptor entry, for the two new fields.
- `tools.tiers.TIERS["receptor"].files` for A21, and `stage28_support.declared_returns()`, which
  reads `server.py`'s single `returns=` map with `ast`, for A18.

### Risks taken in this design
- The renumbering runs on **every** polymer-path receptor, so its inert case is load-bearing for
  Stage 2's frozen golden bytes and its His172 check. Slice 1 lands with A4's two checks and the
  real 6LU7 text before anything is wired in (slice 3).
- `number` as a string in `dropped_residue_ids` differs from the integer a reader might expect from
  the name; the contract row and the page say so, and it is the only form that can carry a
  deposited `100A`.
- Renumbering before Meeko means the prepared PDBQT and PDB speak numbers the deposited file does
  not. Nothing downstream resolves a residue number (`common/receptor_files.receptor_atoms` reads
  coordinates), and `renumbered_residues` is the map back; A8 pins that the map names the deposited
  identity and that the receptor carries the new number.


## Working notes
- 2026-12-28 — slices 1-7 built in this session, one commit each. Nothing was blocked and no
  approach had to be abandoned; two corrections came from the real binary rather than from a
  design change (below).
- The real pdb2pqr output corrected two things slice 1 had guessed: the per-chain maximum must be
  computed once (the first version incremented it per row, so chain A's coded residue was numbered
  4661 instead of 307), and the number must be written **right-aligned across the whole residue
  field** (columns 23-27), not into the four digit columns, because Meeko reads a PQR row by
  splitting it on whitespace and `LYS A4661` leaves no separator — the symptom was
  `invalid literal for int() with base 10: '-31.343'`, a coordinate read as a residue number.
- The paired write (slice 4) promised more than renaming gives: a failure while moving the
  *second* file leaves the first already in place. It keeps a receptor already there aside until
  both moves have succeeded and puts it back on failure, and the order of the undo matters (take
  the new files away first, then restore) — a test with an injected `os.replace` failure pins it.
- EC7 needed one code change, not just a measurement: 3ERT's reason really was the bare
  `pdb2pqr exited 1: RuntimeError`, because the picker took the last marked line of the traceback,
  which is the exception class pdb2pqr raises `from err`. It now takes the last marked line that
  carries a message of its own, so the reason names the missing backbone atoms. The committed
  `prepare_proteins.fallback.json` keeps its old reason text, which `tests/acceptance/6b` quotes
  as a fixture.
- Left as it is: a fallback entry carries neither new field. Both are optional, the fallback does
  not renumber, and its dropped-residue report is the RDKit arm the design left out of scope.
- Current slice: none. The stage is CLOSED; review R14 ends the batch.

## Close report (2026-12-28)

**Delivered:** A deposited insertion code no longer confines a receptor to the charge-free
fallback. Between pdb2pqr and Meeko the prepared text now renumbers every insertion-coded residue
to a free number in its own chain, and the receptor entry reports the map back by deposited
identity (`renumbered_residues`) beside a per-chain account of what was dropped
(`dropped_residue_ids`, chain + number + name), both additive and optional in protein-preparer
1.4.0. A refusal from pdb2pqr now carries the message pdb2pqr wrote rather than the bare exception
class, and the receptor PDBQT and its PDB are written together or not at all. On real data 3PTB —
chymotrypsin-numbered, three coded residues — prepares on the trustworthy path for the first time.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `9277 passed, 189 skipped, 267
deselected in 1645.83s` (re-run after the close's seven new tests; `9270 passed` before them) · spec tests: `tests/acceptance/28` (host) 29 passed 2 skipped; receptor
tier `test_stage28_receptor_chemistry.py` 8 passed; receptor + live tier
`test_stage28_real_receptors.py -m integration` 2 passed; no characterisation, contract or eval
set of its own · other tiers on `s28`/`s27` images: chemistry 257 passed, gui 297 passed, receptor
119 passed, real-dock 6 passed, redocking validation `15 passed in 180.71s` (every RMSD gate held,
measuring run 155.0 s) · lint / types / architecture: `pre-commit run --all-files` Passed (ruff,
mypy, import-linter, gitleaks) · `python3 tools/check_contracts.py` exit 0.
**Rewires:** none — `git diff stage-28-start..HEAD -- tests/acceptance/28
docs/stages/28/acceptance.md` is empty, so the frozen checks are exactly as approved · **Harness:**
`git diff --stat stage-28-start..HEAD -- tests/harness` → no files changed · `harness-ok` lines:
none added.
**Build mode:** in this session, 7 slices, no slice subagents.
**Mutation testing:** `DOCKING_REPO_WRITE_GUARD=off tools/mutate.sh --tag s28 --acceptance 28
services/protein_preparer/receptor.py` (mutmut 3.9.0 in `mcp-docking-base-test:s28`, judged by the
host tier plus `tests/acceptance/28`) → after the close's new tests **194/333 killed**, 36 reached
by no test, 103 survived · not covered: `services/protein_preparer/server.py` — mutmut rewrites it
into one module of ~200 mutant variants, and the frozen `stage28_support.declared_returns` asserts
the source registers exactly one `returns=` map, so the run dies in its baseline pass
(`.scratch/stage28-findings/issues/02`); `tools/tiers.py` had no survivor in the first run · triage
(survivors in the functions this stage changed; 31 of the 103, the other 72 are in
`run_pdb2pqr`, `tool_versions`, `unhonoured_request_warnings` and `keep_residues_warning`, which
the stage did not change and the base image cannot exercise — counts only):

| Survivor | Verdict |
|---|---|
| `_last_meaningful_line` `marked[-1]` → `marked[+1]` (1) | killed by `test_the_last_bare_class_is_the_fallback_when_nothing_carries_a_message` (`3dfc760`) |
| `renumber_insertion_codes` `highest.get(chain, 0)` → `get(None, 0)` (1) | killed by `test_the_chains_maximum_is_its_largest_number_not_its_last_one` (`3dfc760`) |
| `renumber_insertion_codes` `number > _MAX_RESIDUE_NUMBER` → `>=` (1) | killed by `test_the_last_number_the_residue_columns_hold_is_still_given` (`3dfc760`) |
| `renumber_insertion_codes` / `_residue_order` `lstrip("-")` → `rstrip`, `lstrip(None)` in the *classifying* reads (2) | killed by `test_a_negative_residue_number_is_a_number_and_is_not_renumbered` (`3dfc760`) |
| `_atom_line` `len(line) >= 27` → `> 27`, `>= 28` (2) | killed by `test_a_file_that_ends_mid_row_without_a_newline_is_read_to_its_last_residue` (`ea0f00d`): the step reads lines with their newlines kept, so only a file's last line can be exactly 27 characters |
| `_write_receptor_pair` `_remove_quietly(aside)` → `(None)` (1) | killed by `test_a_rerun_over_an_earlier_receptor_leaves_nothing_beside_the_pair` (`3dfc760`) |
| `renumber_insertion_codes` `field.lstrip("-")` → `rstrip("-")`, `lstrip(None)` in the *maximum* loop (2) | equivalent: a negative field can never raise a chain's maximum (`max(0, -5) == 0`), so including or skipping it gives the same number |
| `lstrip("-")` → `lstrip("XX-XX")` (3, in both functions) | equivalent: the strip set gains `X`, and no residue field begins with `X` |
| `renumber_insertion_codes` `highest.get(chain, 1)` (1) | equivalent under the promised behaviour: it differs only for a chain with no integer field at all, or whose integers are all ≤ 0, and then both numbers are free — A7 pins collision-freedom, deliberately not which free number |
| `_residue_order` `else 0` → `else 1`, and its `lstrip` variants (4) | equivalent under the promised behaviour: the key only orders the report list, and A9-A12 pin which residues `dropped_residue_ids` names, not their order; no caller reads it in order |
| `_residue_triples` `line[17:20]` → `line[17:21]` (1) | equivalent: column 21 is blank in both formats, and a four-character residue name does not exist in PDB or PQR |
| `_write_receptor_pair` `.tmp`/`.bak` suffix spelling, `encoding="utf-8"` → `None`/absent/`"UTF-8"`, and the two `newline="\n"` variants (10) | equivalent in the container: the temporary names are internal and removed either way, the files are ASCII under a UTF-8 default locale, and on Linux `newline=None` writes `\n`. `test_the_files_are_written_with_unix_line_endings` kills the newline pair on a Windows host, where the difference is real |
| log-message text and arguments in `_write_receptor_pair`'s restore warning and `_remove_quietly` (11) | equivalent by policy: no test asserts log prose, and neither line changes what is on disk |

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| Stage 24's changelog-row check reads the row of whatever version a page currently publishes, so every new minor version has to repeat Stage 24's empty-request rule in its own row | `tests/acceptance/24/test_stage24_sdf_records.py` `test_the_two_remaining_pages_get_their_minor_row_for_the_empty_request_rule[protein-preparer]` | Full host suite after publishing 1.4.0: `1 failed, 9269 passed …`; green again (`9270 passed`) once 1.4.0's row also said what stays as it was | `/amend-acceptance 24` at the batch's acceptance, so the check reads the row of the version that introduced the rule; the prose fix is honest but the next minor version hits it again | `.scratch/stage28-findings/issues/01` |
| `services/protein_preparer/server.py` cannot be mutation-tested with `--acceptance 28`: mutmut's mutant module makes the frozen contract check see 200 `returns=` maps | `tests/acceptance/28/stage28_support.py:326` (`assert len(found) == 1`) | `tools/mutate.sh … --acceptance 28 … server.py` died in the baseline pass: `AssertionError: server.py registers 200 returns= maps`, `failed to collect stats` | Leave: the file's two changed lines are a declaration, pinned by A18, and loosening the "exactly one" assertion would need `/amend-acceptance 28` for no behavioural gain. A source-reading spec check and `--acceptance` do not mix for the file it reads | `.scratch/stage28-findings/issues/02` |
| `prepare_proteins.fallback.json` still shows `pdb2pqr exited 1: RuntimeError`, a bare refusal the code now writes only when no marked line of pdb2pqr's stderr carries a message of its own, which is not what 3ERT produces | `contracts/protein-preparer/examples/prepare_proteins.fallback.json` | Deliberate in slice 6: `tests/acceptance/6b/stage6b_support.py:45` quotes that string verbatim as a fixture, so changing it reddens a done stage | Defer to the next `/amend-acceptance 6b`: move the string into the support file, then update the example to a reason the code really writes | `.scratch/stage28-findings/issues/03` |
| A fallback entry reports neither new field, so what the RDKit arm dropped is still only a list of names | `services/protein_preparer/__init__.py` (`_prepare_through_polymer` only) | The 3ERT real-data run: both keys absent from the fallback entry | Defer: both fields are optional and the fallback renumbers nothing; reading the RDKit arm's own loss is a stage of its own | `docs/plan.md` Future Work |

Fixed in this stage, with their commits: `.scratch/stage5-findings/issues/01` (insertion codes,
`2cfb759` + `f1a6c0e`), `02` (the bare refusal, `aa8e105`), `03` (the per-chain drop report,
`2490352`) — all three closed in `0e4f5db`.

**3. Docs updated:** `docs/PROTEIN_PREPARATION.md`, `docs/API.md`,
`docs/contracts/protein-preparer.md` (1.4.0), `CLAUDE.md` and `docs/DOCKER_DEPLOYMENT.md` (the
receptor tier's new file), `docs/stages/28/stage.md`, `docs/plan.md` · pre-existing drift fixed:
none found in this stage's keywords · GLOSSARY: **Deposited residue identity**, **Renumbered
residue**.

**4. Acceptance run sheet** (the manual rows of `acceptance.md`; A1-A23 are executable and are in
section 1):

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| Step 0 | "Build the stage's images, including the -test images (never touching :latest)" | `./docker_build.sh --tag s28 --test` built all six images and their `-test` images; `:latest` untouched (the owner's live stack kept running on it throughout) |
| Step 1 | "The host tier (hermetic: the renumbering, the per-chain field, the contract)"; green with `git status --porcelain` unchanged | `PLAYBOOK_RUN_ALL_SPECS=1 python3 -m pytest tests/acceptance/28` → 29 passed, 2 skipped (the two image-tier modules, which the host cannot run); `git status --porcelain` empty before and after |
| Step 2 | "The receptor tier: the insertion-coded 6LU7 really prepared"; green with no skips | `mcp-protein-preparer-test:s28 … test_stage28_receptor_chemistry.py --fail-on-skip` → 8 passed |
| Step 3 | "EC7, on the two receptors the defects were found on (downloads from RCSB)"; green with no skips | the same image with `test_stage28_real_receptors.py -m integration` → 2 passed |
| Step 4 | "prints 3PTB with `conversion_method: "meeko_polymer"`, `charges: "amber"`, `ph_method: "propka"`, a `renumbered_residues` naming `A/184A`, `A/188A` and `A/221A`, and a `dropped_residue_ids` carrying chain-and-number triples; those values and 3ERT's `fallback_reason` in full go into `docs/stages/28/stage.md`" | ran verbatim; output in section 5. All four values as expected, `renumbered_residues` `{A/184A: 246, A/188A: 247, A/221A: 248}`, `dropped_residue_ids` `[{A, 1, BEN}, {A, 480, CA}]`, no `fallback_reason`, batch `ok`. 3ERT's reason in full is in "EC7, measured on real data" above, which A20 reads |
| Step 5 | "green — in particular the byte-exact golden 6LU7 receptor and the pH 5.0/8.0 His172 pair … and the redocking gate at 1HSG, 6W63 and 1STP" | the receptor image on Stage 2's chemistry, `tests/characterization/2` and `tests/test_protein_preparer.py` → 75 passed; the whole receptor tier → 119 passed; `DOCKING_IMAGE_TAG=s28 python3 -m pytest tests/validation -m validation` → `15 passed in 180.71s`, every RMSD gate held |
| A24 | "The host-tier modules open no socket, start no subprocess but `tools/check_contracts.py`, and write nothing … `git status --porcelain` unchanged and no "test-suite guards" section" | the host run above printed no "test-suite guards" section and left the tree clean; the suite's own socket, docker and repo-write guards were active (the default `pytest` plugin) |

Executable acceptance tests: `python3 -m pytest tests/acceptance/28` → 29 passed, 2 skipped (host)
+ 8 passed (receptor tier) + 2 passed (live tier) · acceptance files unchanged since approval: yes
(`git diff stage-28-start..HEAD -- tests/acceptance/28 docs/stages/28/acceptance.md` is empty).

**5. Real-data example:** step 4 of `acceptance.md`, run verbatim in
`mcp-protein-preparer-test:s28` (3PTB and 3ERT downloaded from RCSB):
```
{
 "id": "3PTB",
 "conversion_method": "meeko_polymer",
 "charges": "amber",
 "ph_applied": true,
 "ph_method": "propka",
 "dropped_residues": ["BEN", "CA"],
 "dropped_residue_ids": [
  {"chain": "A", "number": "1", "name": "BEN"},
  {"chain": "A", "number": "480", "name": "CA"}
 ],
 "renumbered_residues": {"A/184A": 246, "A/188A": 247, "A/221A": 248},
 "final_atoms": 2012,
 "atoms_removed": 72,
 "checksum": "d8a7b0e44143b8aa49bf4adbbbbace1e",
 "warnings": ["non-standard residues were dropped from the receptor: ['BEN', 'CA']. …"],
 "fallback_reason": null
}
BATCH STATUS ok

3ERT: status "partial", conversion_method "manual_rigid", charges "none", ph_applied false,
fallback_reason "pdb2pqr exited 1: ValueError: Too few atoms present to reconstruct or cap
residue PRO A 552 in structure! This error is generally caused by missing backbone atoms in this
biomolecule; you must use an external program to complete gaps in the biomolecule backbone. Heavy
atoms missing from PRO A 552:  C O CB CG CD OXT CA"
```
3PTB is the stage's point: a chymotrypsin-numbered serine protease, three deposited insertion
codes, prepared with AMBER charges at PROPKA's pH for the first time. 3ERT still falls back — its
deposited file really is missing PRO A 552's backbone — but now says so in pdb2pqr's own words.

**6. Secrets scan:** `gitleaks detect --log-opts="stage-28-start..HEAD"` → 11 commits scanned, no
leaks found; `git diff stage-28-start..HEAD | grep -nE 'key|token|secret|password|BEGIN .*PRIVATE
KEY|Authorization:|sk-|ghp_|glpat-|AKIA'` → every hit is the word `monkeypatch` or doc prose about
the envelope's shared secret, no values. `.gitignore` still covers the secret-bearing files
(`.env`, `.stack-secret`); the stage added none.

**7. Commits in this stage:**
```
ea0f00d test(receptor): a file cut off at the residue field is still read
3dfc760 test(receptor): the renumbering's edges are pinned by tests
8bc6f35 docs(contract): the 1.4.0 row says what stays as it was
0e4f5db docs(28): close the three Stage 5 receptor findings
dd20361 docs(28): the renumbering and the per-chain drop report
aa8e105 fix(receptor): a refusal names what pdb2pqr refused
9241f2e feat(contract): protein-preparer 1.4.0 declares the two additive fields
d025749 ci(receptor): the insertion-code check runs in the tier that has pdb2pqr
17a9ed0 fix(receptor): the receptor PDBQT and its PDB are written together or not at all
f1a6c0e feat(receptor): the renumbering runs between pdb2pqr and Meeko
2490352 feat(receptor): a dropped residue is reported by chain and number too
2cfb759 feat(receptor): a deposited insertion code becomes a free residue number
67ca71f docs(28): detailed design
```
Status: CLOSED (a stage of batch 26 27 28; nothing is pushed, the start tag stays, and review R14
ends the batch).
