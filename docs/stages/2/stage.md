# Stage 2 — A1: receptor preparation integrity

Status: DONE (2026-12-02)
Design approved 2026-12-02 (owner, no requested changes)
Accepted 2026-12-02 (owner, no findings)
Acceptance amended 2026-12-02: `tests/characterization/2` pinned `status == "ok"` for a
synthetic fixture that pdb2pqr refuses on every input route, so it took the labelled fallback
and EC4's rule made the batch `"partial"` — the two frozen sets could not both be satisfied.
One assertion dropped; the status rule stays the acceptance set's.
Amended checks re-approved 2026-12-02 (owner).
Acceptance amended 2026-12-17 (owner, /amend-acceptance 2 3): A18's "adds no dependency" check
read `after[name]` for every `:stage1` package, so a package removed later (Stage 18 drops the
test tooling and `openbabel-wheel` from this image) failed it with a KeyError. It now refuses an
added package or a changed version of a package present in both images, and allows removals.
Acceptance re-frozen 2026-12-17 (owner). The stage stays DONE: no code change was needed.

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
  regression it must never return to. Measured target (design probe, pinned versions): 2918 atoms,
  types `{C: 1300, HD: 529, OA: 449, N: 398, A: 213, SA: 22, NA: 7}`, 121 distinct charge values in
  [-0.549, +0.345]. The named negative assertions — the pre-stage shape that must never return —
  are: every charge `+0.000`, zero atoms typed `A`, and backbone amide N typed `NA`. The golden set
  is `tests/golden/2/`: the committed real input `6LU7.cif`, the expected `6LU7.receptor.pdbqt`, a
  `versions.json` holding the five pinned versions, a `summary.json` with at least `atoms` and
  `atom_types` (agreeing with the receptor file), and a `REGENERATE.md` recording the exact command
  that reproduces the set. `cache/` is git-ignored, so the input is committed under
  `tests/golden/2/` or the golden file could never be reproduced in CI.
- `ph` changes the output: runs on 6LU7 at pH 5.0 and 8.0 differ in hydrogen count on a named
  titratable residue — **His172 of the S1 pocket**, which carries `HE2` at pH 5.0 and not at pH 8.0
  (chosen on measured evidence; see "pH evidence" below) — and in total hydrogen count (2345 at
  pH 5.0, 2339 at pH 8.0). Both counts are observed on `pdb_path` (the `Polymer.to_pdb()` output),
  **not** on the receptor PDBQT, which keeps only the polar hydrogens after Meeko's non-polar merge
  (535 at pH 5.0, 529 at pH 8.0); this is why `pdb_path` coming from the same `Polymer` is
  load-bearing, not cosmetic. The pair must stay **5.0 against 8.0**: pH 7.4 and pH 8.0 produce
  byte-identical output, so a 7.4-against-8.0 comparison would prove nothing. The result reports
  `ph_applied: true` naming the method. When the fallback runs instead, the result reports
  `charges: "none"` and `ph_applied: false` and claims no method it did not use.
- `a/1abc.pdb` + `b/1abc.pdb` (and `.pdb` + `.cif` of the same stem) either both produce distinct
  outputs or fail naming the collision; neither silently overwrites the other.
- No failure yields a success-shaped default. A batch where 9 of 10 proteins failed does not report
  `status: ok`; a batch where every protein failed reports `status: failed`; an empty
  `protein_paths` is an error, not `status: ok` on zero work. A receptor that fell back to the
  hand-written writer forces the batch to `status: "partial"` — the batch did not deliver the
  trustworthy receptor it was asked for, and Q1 forbids calling that `ok`. A structure-reading or
  charge-assignment failure produces either a typed failure in `errors` or a labelled fallback
  entry with a non-empty `fallback_reason`, never a silent default.
- Every `prepare_proteins` result and every saved bundle records `preparation_version`, and the
  Comparison view warns when rows come from different versions (shown in a GUI-tier test).
- Characterisation tests written before the stage cover the rest of `protein_preparer` and stay
  green.
- The exact versions of meeko, rdkit, gemmi, pdb2pqr and propka that produced the golden file are
  recorded beside it, and they are the versions Stage 1's per-service pins install; the design
  records the resolved versions before approval (CF-12).
- Image budget (CF-5), as exact byte sizes because this stage adds no dependency:
  `mcp-protein-preparer` is no larger than **1 960 000 000** bytes (`:stage1` measures
  1 948 202 734, so the allowance is ~11.8 MB of code and nothing else) and its `pip freeze` is
  unchanged against `:stage1`. `rcsb-downloader` (1 484 523 104), `moldina-runner` (1 503 542 766)
  and the UI image (1 759 059 288) do not grow at all; growth of any of those three fails this
  criterion.
- The `prepare_proteins` result-field section of `docs/contracts/protein-preparer.md` is written in
  this stage (`charges`, `ph_applied`, `preparation_version`) with one real example, so Stage 14
  assembles rather than invents.
- `docs/API.md` and `docs/DOCKING_PARAMETERS.md` describe what `ph` now does.
- A receptor whose non-standard residues are dropped says so: the result lists `dropped_residues`,
  and a non-empty `keep_residues` produces a warning that it was not honoured (owner decision,
  2026-12-02).

## Real-data example
`prepare_proteins` on the real 6LU7 mmCIF at pH 7.4 in the `mcp-protein-preparer` image: the
result names Meeko `Polymer` with PROPKA, the PDBQT's charge column varies per atom, and a diff
against the pre-stage output shows which atom types were wrong.

## Design

### Research findings this design rests on (all measured, 2026-12-02)
Probes ran in `mcp-protein-preparer:stage1` against the repo's real `cache/6LU7.pdb` and
`cache/6LU7.cif`. Resolved and pinned versions (CF-12 discharged — Stage 1 already pinned the whole
chemistry stack in `requirements/protein-preparer.in`, so **this stage adds no dependency**):

| Package | Version | Where pinned |
|---|---|---|
| meeko | 0.8.0 | `requirements/chemistry.in` |
| rdkit | 2026.9.1 (`__version__` 2026.09.1) | `requirements/chemistry.in` |
| gemmi | 0.7.5 | `requirements/chemistry.in` |
| pdb2pqr | 3.8.0 | `requirements/protein-preparer.in` |
| propka | 3.5.1 | `requirements/protein-preparer.in` |

1. **Meeko 0.8 has `Polymer.from_pqr_string(...)`**, so pdb2pqr's PQR output feeds Meeko directly —
   no hand-rolled bridge. Export is `PDBQTWriterLegacy.write_string_from_polymer(polymer)`, which
   returns a tuple whose `[0]` is the PDBQT string.
2. **The pipeline works end to end on real 6LU7** and produces the numbers in the exit criteria.
   `Polymer.from_pqr_string` succeeds **without** `allow_bad_res` (309 valid monomers, 0 ignored),
   so the strict path is the default and a residue Meeko cannot template becomes a typed failure
   rather than a silent drop.
3. **Meeko's own receptor reader accepts the output**: `PDBQTReceptor(pdbqt_string)` parses 2918
   atoms with the same type histogram. (It takes the PDBQT *string*, not a path.)
4. **The pipeline is deterministic**: two runs in one container gave identical sha256 for both the
   PQR and the 233,440-byte PDBQT. A byte-exact golden file is therefore viable.
5. **Runtime ≈ 4.5 s per receptor** (pdb2pqr+PROPKA 2.5 s, `Polymer` build 1.9 s, write < 0.1 s) for
   306 residues. `tests/test_docker_integration.py`'s 60 s timeout stays comfortable.
6. **pdb2pqr drops every non-standard residue.** On 6LU7 the N3 inhibitor (`PJE`, `02J`, `010`) is
   dropped entirely; only water is controllable (`--drop-water`). This is *required* for Stage 5
   redocking (the native ligand must leave the pocket), but it means `remove_heteroatoms=False` and
   `keep_residues=['HEM','NAD']` cannot be honoured on the trustworthy path. Owner decision below.
7. **pdb2pqr reads mmCIF directly**, and the two routes agree: both the raw `.cif` and the
   gemmi-converted PDB give **4728** ATOM records at pH 7.4. (An earlier draft of this design
   claimed 4728 against 4731; that compared ATOM records with the PQR's total *line* count and was
   wrong — corrected 2026-12-02 after the acceptance-author failed to reproduce it.) The route is
   therefore chosen on the single-normalisation argument alone, not on an output difference.
8. **`Polymer.to_pdb()` works** and yields 4728 ATOM records with a populated element column, so the
   `pdb_path` the 3Dmol viewer and the box picker read can come from the same `Polymer` as the
   PDBQT instead of a separately built RDKit molecule.
9. **The manual writer's column slices survive.** `tests/test_protein_preparer.py:347-376` pins
   `line[70:76]` (charge) and `line[77:]` (type); both parse correctly on the real Meeko output, so
   that test is not a blocker.
10. **A reproducible fallback trigger exists in-repo**: pdb2pqr exits 1 on
    `tests/fixtures/mini_protein.pdb`, so the fallback branch is testable without mocking.

**pH evidence (why His172, not His41).** The stage text named "the His41 of the catalytic dyad".
That is **wrong and is corrected here** (G3): His41's protonation is identical at pH 5.0, 7.4 and
8.0 (`H, HA, HB2, HB3, HD1, HD2, HE1` in all three) because PROPKA predicts its pKa below 5. A
full diff of the pH 5.0 and pH 8.0 runs shows exactly six residues changing, all in chain A:

| Residue | pH 5.0 → pH 8.0 |
|---|---|
| HIS64, HIS80, **HIS172** | loses `HE2` (HIP+ → neutral) |
| HIS246 | loses `HD1` |
| GLU240, GLU290 | loses `HE2` (protonated → carboxylate) |

Total hydrogens: 2345 → 2339. **His172** is chosen because it lines the S1 pocket of SARS-CoV-2
Mpro, so it is both measurably titratable and relevant to the docking site; the total-hydrogen count
is asserted alongside it as a robust aggregate.

**Scoring honesty (owner decision, 2026-12-02).** The docking engine is AutoDock Vina
(`moldina --help`: `--scoring arg (=vina)`), and the Vina scoring function has no electrostatic
term — it reads atom types and distances only, and **ignores the PDBQT charge column**. Charges
reach the score only under `--scoring ad4`. So the affinity change this stage causes comes from the
atom types (aromatic `A`: 0 → 213; backbone N: `NA` → `N`), not from the charges. Real charges are
still produced and still asserted, because a zero-filled column is a lie about what was computed and
because `ad4`/`vinardo` remain available — but the design, the contract and `docs/API.md` say this
plainly, so Stage 5's redocking result is not read as evidence about charges.

### Approach
Replace the hand-written zero-charge writer as the *primary* path with:

```
input (.pdb/.cif/.mmcif)
  └─ gemmi normalise (existing cif_to_pdb_text: first model, shortened chains)   [.cif only]
       └─ pdb2pqr --ff=AMBER --titration-state-method=propka --with-ph=<ph>
          [--drop-water] --keep-chain                                → <stem>.pqr
            └─ Polymer.from_pqr_string(pqr, chem_templates, mk_prep)  (strict)
                 ├─ PDBQTWriterLegacy.write_string_from_polymer()     → <stem>.pdbqt
                 └─ Polymer.to_pdb()                                  → <stem>_prepared.pdb
```

On any typed failure of that chain, and only then, the existing `convert_to_pdbqt_manual` writer
runs as a **labelled fallback** reporting `charges: "none"`, `ph_applied: false`, `ph_method: null`
and a `fallback_reason`. It never claims a method it did not use.

Decisions I took as delegated, with reasons:
- **`--ff=AMBER`**: the AutoDock-family standard, giving per-atom charges on the same force field
  AD4's electrostatic term expects. PARSE targets Poisson–Boltzmann electrostatics and CHARMM a
  different atom-naming convention; neither buys anything here.
- **gemmi normalises mmCIF, rather than handing `.cif` to pdb2pqr** (finding 7): the existing
  `cif_to_pdb_text` already has tested first-model and chain-shortening behaviour, and keeping one
  normalisation route means `.pdb` and `.cif` of the same structure go through identical chemistry.
- **Strict `Polymer`** (no `allow_bad_res`, finding 2): an untemplatable residue is a named failure,
  not a silent drop — Q1.
- **`pdb_path` comes from `Polymer.to_pdb()`** (finding 8): the viewer and box picker then see the
  same atoms and the same protonation as the receptor that was docked. Today's `_prepared.pdb` comes
  from a separate RDKit path, so the two could disagree.
- **`preparation_version` is the integer `2`**, the version of *this pipeline*; `conversion_method`
  and `charges` say which branch produced a given result. A result with no `preparation_version` key
  is the pre-stage pipeline and reads as version 1 (`ui/core/form.py:151` and
  `common/docking_algorithm.py:57` are the in-repo precedents for tolerating an older key's absence).
- **Empty `protein_paths` is an error**, not `status: ok` on zero work.

**Owner decision (2026-12-02) — cofactors and `keep_residues`.** Non-standard residues are dropped
and reported: every result carries `dropped_residues` (for 6LU7: `["010","02J","PJE"]`), and a
non-empty `keep_residues` adds a warning naming the residues that were *not* kept. Nothing is
silently lost and the receptor stays trustworthy. Cofactor-bearing receptors (HEM, NAD, ATP, metal
sites) need Meeko residue templates and become a Future Work row. Rejected: falling back to the
manual writer when `keep_residues` is set (it would hand back an untrustworthy receptor precisely
when the caller asked for more chemistry, not less), and failing outright (it removes a documented
parameter's only behaviour without need).

### Public interface (used by the acceptance checks)

`prepare_proteins(protein_paths, output_dir, ph=7.4, add_hydrogens=True, remove_waters=True,
remove_heteroatoms=False, keep_residues=None)` — **signature unchanged**. The MCP tool's parameter
list in `services/protein_preparer/server.py:51-65` is unchanged except for descriptions; it gains
the `returns=` map it is currently missing (the only preparer service without one — the
`ligand_preparer` flat `{field: "type"}` map at `services/ligand_preparer/server.py:64-72` is the
convention to match).

Per-protein result entry (new keys marked **+**):

```json
{
  "id": "6LU7",
  "input_path": "/app/downloads/6LU7.cif",
  "pdb_path": "/app/prepared/6LU7_prepared.pdb",
  "pdbqt_path": "/app/prepared/6LU7.pdbqt",
  "initial_atoms": 2500,
  "final_atoms": 2918,
  "atoms_removed": 113,
  "conversion_method": "meeko_polymer",
  "checksum": "…",
  "preparation_version": 2,
  "charges": "amber",
  "ph_applied": true,
  "ph_method": "propka",
  "dropped_residues": ["010", "02J", "PJE"],
  "warnings": [],
  "tool_versions": {"meeko": "0.8.0", "rdkit": "2026.09.1", "gemmi": "0.7.5",
                    "pdb2pqr": "3.8.0", "propka": "3.5.1"},
  "preparation_params": {"ph": 7.4, "add_hydrogens": true, "remove_waters": true,
                         "remove_heteroatoms": false, "keep_residues": []}
}
```

**The three atom counts promise no arithmetic relation to each other**, and the contract says so.
Each is defined independently: `initial_atoms` is the input as read (2500 for `6LU7.cif` — an
earlier draft wrongly showed 4797, which is the post-`AddHs` count of the old pipeline),
`final_atoms` is the atom count of the written receptor PDBQT (2918), and `atoms_removed` counts the
atoms dropped during cleaning (waters and non-standard residues). `final_atoms` is not
`initial_atoms - atoms_removed`, because the pipeline also *adds* hydrogens and then merges the
non-polar ones into their carbons. No check should assert the subtraction.

- `conversion_method`: `"meeko_polymer"` | `"manual_rigid"` (was always `"manual_rigid"`).
- `charges`: `"amber"` | `"none"`. `ph_applied`: bool. `ph_method`: `"propka"` | `null`.
- Fallback entries add `"fallback_reason": "<typed failure, one line>"`.

Batch result:

```json
{"status": "ok" | "partial" | "failed", "prepared_proteins": [...], "errors": [...],
 "successful": 9, "failed": 1, "total": 10, "preparation_version": 2}
```

`status` rule (replaces `"ok" if len(results) > 0`): **all** succeeded on the `meeko_polymer` path →
`"ok"`; some failed, **or any receptor fell back to `manual_rigid`** → `"partial"`; none succeeded,
or `protein_paths` was empty → `"failed"`. `"partial"` is a new enum value, and the same convention
Stage 3 uses for ligands.

`compare_jobs(job_dirs)` (`services/llm_orchestrator/job_comparator.py`) gains one key, built the
same way as the existing `algorithms` list at `:77`:

```python
"preparation": [{"version": 2, "method": "meeko_polymer", "charges": "amber"}, {"version": None, …}]
```

`build_comparison_html(comparison)` (`ui/results.py:69-122`) renders a warning banner when those
entries are not all equal, reading `comparison.get("preparation")` so hand-built comparison dicts in
tests keep working (the established convention, `ui/results.py:92-93`). Mounted in
`ui_nice/results_tab.py::_sync_compare` with `.mark("compare-version-warning")`.

`metadata.json` of a saved bundle gains `"preparation_version"` (additive; `tests/test_save_bundle.py`
asserts specific keys, not exact equality, so it passes unchanged).

### Slices, ports and adapters touched (A4 category for each dependency)
No slices (the parts stay flat-module inside, CF-11). **No new port.** Dependency categories:

| Dependency | A4 category | Treatment |
|---|---|---|
| pdb2pqr (CLI subprocess, same image) | In-process / local-substitutable | Call directly; no port. Nothing varies across it and no quality attribute asks for swapping it |
| propka (library, driven by pdb2pqr) | In-process | Direct |
| Meeko `Polymer`, `PDBQTWriterLegacy`, RDKit, gemmi | In-process | Direct |

### Level check (does this stage fire an A0 trigger?)
No. No new deployable part, no new inbound adapter, no new external system — pdb2pqr and PROPKA run
inside the existing `mcp-protein-preparer` container. The level stays L3 and no level-change stage is
needed.

### Data shapes and contract changes
Contract change: **yes, additive**. Under the plan's stated policy for `protein-preparer`
("additive fields; a removed or retyped field is a major version"), every change above is additive
except the `status` enum gaining `"partial"`, which is a minor version. No consumer reads protein
`status` today (`orchestrator.py:553-560` checks `prepared_proteins[0]["pdbqt_path"]`), so nothing
breaks. The compatibility review stays X1 at Stage 14; this stage writes
`contracts/protein-preparer/protein-preparer.v1.schema.json`, its producer examples and the
result-field section of `docs/contracts/protein-preparer.md` — the **first real contract in the
repo**, so it sets the pattern `contracts/README.md` describes.

Backward-compatibility traps to design around (from the consumer-side map):
- `orchestrator.py:787-806` merges an older run's `prepare_protein` block into a newer
  `workflow_results.json`, so one file can hold steps from two preparation versions. The version
  check reads the step result, never the run's timestamp.
- `tests/test_ui_comparison.py:11-18` and `:144-148` build comparison inputs with no
  `prepare_protein` key at all, so every lookup is `.get()`-based.
- Real pre-fix data is already on disk (`orchestrator_output/job_2026*/workflow_results.json`, with
  `conversion_method: "manual_rigid"` and no version key) — the "older bundle, warn rather than
  fail" fixtures come free.

### Files
| File | Change |
|---|---|
| `services/protein_preparer/receptor.py` | **new** — the pdb2pqr → `Polymer` → PDBQT/PDB pipeline and its typed failures |
| `services/protein_preparer/naming.py` | **new** — pure output-path allocation with the collision guard (no RDKit import, so host-testable) |
| `services/protein_preparer/__init__.py` | primary path switched to `receptor.py`; `convert_to_pdbqt_manual` kept as the labelled fallback; `status` rule; result fields; swallowed sanitize/charge failures become warnings |
| `services/protein_preparer/server.py` | add the missing `returns=` map; parameter descriptions for `ph`, `remove_heteroatoms`, `keep_residues` |
| `common/pdb_geometry.py` | element fallback (R0-9): fall back when columns 77–78 are *blank*, not only when the line is short, and derive the element from the atom name properly instead of `atom_name[0]` |
| `services/llm_orchestrator/job_comparator.py` | `preparation` list per job |
| `ui/results.py` | mixed-preparation warning banner, escaped, theme-independent |
| `ui_nice/results_tab.py` | mount the banner with `.mark("compare-version-warning")` |
| `services/llm_orchestrator/interactive_session.py` | `preparation_version` into `metadata.json` |
| `ui/core/save_results.py` | thread the version to the bundle writer |
| `contracts/protein-preparer/protein-preparer.v1.schema.json` + `examples/` | **new** |
| `docs/contracts/protein-preparer.md` | **new** (result-field section + one real example) |
| `docs/API.md` | §3 Preparation Steps (`:398-406`), the `ph` row (`:410`), the response example (`:445-473`) |
| `docs/DOCKING_PARAMETERS.md` | `:142`, `:149-151` ("Same as ligand preparation" → what `ph` now does), `:181` |
| `docs/PROTEIN_PREPARATION.md` | return-format examples (`:184-212`) and Conversion Methods (`:214+`) |
| `GLOSSARY.md` | **Preparation version** and **Receptor preparation method** |
| `tests/golden/2/6LU7.cif` | **new** — the committed real input (`cache/` is git-ignored, so CI could not otherwise reproduce the golden file); 326 KB |
| `tests/golden/2/6LU7.receptor.pdbqt`, `versions.json`, `summary.json`, `REGENERATE.md` | **new** golden set |
| `.gitattributes` | **new rule** `tests/golden/** text eol=lf`: this tree has `core.autocrlf=true`, so without it a Windows checkout hands the container CRLF and the byte-exact golden comparison fails for a line-ending reason. Scoped to the golden set deliberately — a repo-wide `*.pdb` rule would also renormalise `tests/fixtures/*.pdb` in the working tree, which nothing here needs |
| `.github/workflows/*.yml` | the `chemistry` job runs in `mcp-ligand-preparer`, which has no pdb2pqr/PROPKA, so the receptor checks need a `mcp-protein-preparer` leg; the `gui-tier` job lists test files explicitly and needs `tests/acceptance/2/test_stage2_comparison_warning.py` added. `jsonschema` is absent from the preparer image, so the contract-tier checks stay on the host leg and the chemistry commands name files rather than the whole directory |

### Test seams (unit, contract/integration, live, evals)
Per the `tdd` skill — each seam with what it catches and what it misses. Approving this design
confirms these seams.

| Seam | Tier | Catches | Misses |
|---|---|---|---|
| `naming.allocate_output_paths(paths, output_dir)` — pure, no RDKit | host unit | Same-stem collisions across directories and across `.pdb`/`.cif`; deterministic disambiguation; empty input | Nothing about chemistry or whether the file is written |
| `batch status` aggregation — pure | host unit | 9-of-10-failed is not `"ok"`; all-ok; all-failed; empty input | Whether a "success" entry is really valid output |
| `common/pdb_geometry.parse_pdb_atom_line` | host unit | Blank element column no longer types everything `C`; two-letter elements (`FE`, `CL`, `ZN`); digit-leading atom names | Whether the *geometry* consumers then behave |
| `receptor.py` typed failures, with pdb2pqr stubbed to fail | host unit | The fallback fires only on a typed failure; the labels (`charges: "none"`, `ph_applied: false`, `fallback_reason`); no method claimed that did not run | Whether the real pdb2pqr fails the same way |
| Real 6LU7 through the whole pipeline vs the golden set | chemistry tier (`mcp-protein-preparer`) | Charges non-zero and non-uniform; type histogram; `PDBQTReceptor` accepts the output; byte-exact golden | Whether the affinities are *right* (that is Stage 5) |
| Real 6LU7 at pH 5.0 vs 8.0 | chemistry tier | `ph` is really applied: His172 `HE2` present/absent, total H 2345 vs 2339 | Whether PROPKA's prediction is correct chemistry |
| `tests/fixtures/mini_protein.pdb` (pdb2pqr exits 1) | chemistry tier | The real fallback path end to end, with real labels | Only one failure mode of many |
| Characterisation of `protein_preparer` and `pdb_geometry` | chemistry + host | That `read_protein`, `clean_protein`, multi-model handling, mmCIF equivalence and the manual writer's byte format are unchanged | The named defects (deliberately excluded) |
| `compare_jobs` with mixed/absent `prepare_protein` | host unit | The version lookup tolerates missing keys; mixed versions detected | Whether the banner renders |
| `build_comparison_html` present-and-mixed / absent pair (copying `tests/test_ui_comparison.py:135-148`) | host unit (pandas) | Banner appears only on mixed; escaping | What the GUI shows |
| `.mark("compare-version-warning")` via the NiceGUI harness (copying `tests/test_nicegui_results.py:663-680`) | GUI tier | The warning is really visible in the GUI | Real-browser rendering |
| `prepare_proteins` result vs the JSON Schema; `tools/check_contracts.py` | contract tier | Producer examples and consumer fixtures agree with the schema | Semantics the schema cannot express |
| Live stack `prepare_proteins` → `run_docking` (`tests/test_docker_integration.py:188-194`) | docker tier | That Moldina can actually read the new receptor PDBQT | Pose quality |

### Dependencies added (with reasons)
**None.** Stage 1 already pinned `pdb2pqr==3.8.0` and `propka==3.5.1` into
`requirements/protein-preparer.in` (and the chemistry stack into `requirements/chemistry.in`), and
both are present in `mcp-protein-preparer:stage1` (probe finding, 2026-12-02). The image-budget
criterion (CF-5) therefore expects **zero growth from dependencies** in all five images; any growth
in `mcp-protein-preparer` is code only, and `rcsb-downloader`, `moldina-runner` and the UI image must
not grow at all. Baseline sizes at `:stage1`: protein-preparer 1.95 GB, ligand-preparer 1.95 GB,
rcsb-downloader 1.48 GB, moldina-runner 1.50 GB, ui 1.76 GB, base 1.48 GB.

### Risks and open questions
| Risk | Mitigation |
|---|---|
| The golden file is byte-exact and determinism is verified only in this image on this host (x86-64) — another CPU or BLAS build could differ | The acceptance checks assert *invariants* (charge spread, type histogram, His172, `PDBQTReceptor` accepts); the byte-exact comparison is a separate chemistry-tier check with its pinned `versions.json` beside it and a recorded regeneration command. A pin change regenerates it in its own commit |
| pdb2pqr rebuilds missing heavy atoms (it reported 29 "missing lines" on 6LU7), so the receptor differs from the input beyond protonation | Count and report it in `warnings`; the contract says the receptor is a *prepared* structure, and `docs/PROTEIN_PREPARATION.md` states it |
| +4.5 s per receptor; Stage 5 pays it three times per validation run | Within `test_docker_integration.py`'s 60 s timeout (measured 4.5 s); recorded in Stage 5's wall-clock budget (Q7) |
| Every affinity the platform has produced becomes incomparable (CF-3) | Exactly what `preparation_version` and the Comparison banner exist for; pre-fix data on disk is the test fixture |
| `keep_residues` silently stops doing anything for cofactors | Owner decision above: `dropped_residues` plus an explicit not-honoured warning; Future Work row for Meeko templates |
| The chemistry-tier and GUI-tier acceptance checks could run only on the owner's host, because the `chemistry` CI job uses `mcp-ligand-preparer` (no pdb2pqr/PROPKA) and `gui-tier` lists files explicitly | Adding the CI legs is a slice of this stage, not an afterthought — see the Files table. Q6 means a check that never runs in CI is not a check |

**Open questions:** none blocking approval.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/2/`
- Characterisation: needed — `tests/characterization/2/` over `protein_preparer` and
  `pdb_geometry`, excluding the named defects
- Port contract suite: not needed (no new port — see the A4 table)
- Eval set: not needed (Stage 5 is the measured check)

## Close report (2026-12-02)

**Delivered:** The receptor PDBQT now carries real AutoDock atom types and real AMBER partial
charges, produced by pdb2pqr/PROPKA protonation at the requested pH followed by Meeko 0.8's
`Polymer` path; the hand-written writer survives only as a labelled fallback that reports
`charges: "none"`, `ph_applied: false` and the typed failure that caused it. Every result records
`preparation_version`, the charge and pH method, and the non-standard residues that were dropped,
and the Comparison view warns when it is asked to put differently-prepared runs side by side. Two
inputs sharing a stem can no longer overwrite each other, a batch is `ok` only when every receptor
got the trustworthy path, and `common/pdb_geometry` derives an element correctly instead of typing
every blank-element atom as carbon. The stage also wrote the repository's first interchange
contract and the CI leg that actually runs the receptor checks.

On the real 6LU7 structure the receptor went from 4798 atoms, every charge `+0.000` and a blanket
typing (`NA` 408, `C` 1534, `HD` 2382, no aromatic carbons at all) to 2918 atoms typed
`{C: 1300, HD: 529, OA: 449, N: 398, A: 213, SA: 22, NA: 7}` with 121 distinct charges in
[-0.549, +0.345]. `ph` now really applies: His172 of the S1 pocket carries `HE2` at pH 5.0 and not
at pH 8.0.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `1743 passed, 101 skipped, 42
deselected` · spec tests: acceptance **22 passed, 2 skipped** on the host (`tests/acceptance/2`),
**18 passed** in `mcp-protein-preparer:stage2`, **7 passed** in `mcp-docking-ui:stage2`, **5 passed,
2 skipped** in the docker tier; characterisation **27 passed** host / **57 passed** chemistry, all
green before and after · contract tier `python3 tools/check_contracts.py` → `contracts: all valid` ·
lint `pre-commit run --all-files` → all 6 hooks pass · types `mypy` → **69 errors** against a
baseline of 71 (reporting only until Stage 15; down 2) · architecture `lint-imports` → `7 kept, 0
broken`, ratchet unchanged at `ruff_baseline=106 importlinter_ignores=7` · CI legs run as written:
`mcp-protein-preparer:stage2` **105 passed**, `mcp-docking-ui:stage2` **221 passed**,
`mcp-ligand-preparer:stage1` **103 passed**.

Spec files since approval: `git diff --name-only stage-2-start..HEAD` lists
`docs/stages/2/acceptance.md`, `tests/acceptance/2/test_stage2_version_reporting.py` and
`tests/characterization/2/test_protein_preparer_unchanged.py`; `git log` over those paths shows a
single commit, `4856c49 test(acceptance): amend stage 2`, the recorded amendment.

**Mutation testing:** `tools/mutate.sh --tag stage1 services/protein_preparer/naming.py
common/pdb_geometry.py services/llm_orchestrator/job_comparator.py ui/results.py` on 4 of the 8
changed source files → **378/461 killed (82% of tested mutants)**; 558 mutants, 82 survived, 97 "no
tests", 1 timeout. Survivors fell from 130 to 82 during the close, and in this stage's own code from
44 to 4.

Three findings came out of it and are fixed, not just tested around:

- `element_from_atom_name`'s conditional could never change an answer (a one-letter element is
  indented, so columns 13-14 strip to the same letter an explicit branch would pick). Simplified.
- `parse_pdb_atom_line`'s length guard before the element slice was dead (a slice past the end of a
  short line is already empty), and nothing pinned that columns 79-80 — the formal charge, `FE` plus
  `2+` — must not be read as part of the element. Guard removed, both cases tested.
- `compare_jobs` assumed every results file has a `results` key, because every fixture had one; a
  malformed file would have raised `AttributeError` instead of comparing.

Surviving mutants, all recorded:

| Where | Count | Disposition |
|---|---|---|
| `ui/results.py::make_affinity_chart_figure` | 57 | Pre-existing, untouched by this stage: the whole plotly figure (axis titles, colours, hover text, the height formula) is unasserted. Future Work row added |
| `common/pdb_geometry.py::parse_pdb_atom_line` | 11 | Column slices for fields this stage does not touch (`res_name`, `chain`, `res_num`, the coordinate widths), pinned only via the characterisation set's conforming lines |
| `::compute_protein_center_and_box` | 5 | Pre-existing padding arithmetic, untouched |
| `job_comparator::compare_jobs`, `::_load_results` | 5 | Pre-existing display-name dedup and the `FileNotFoundError` message |
| `ui/results.py::comparison_preparation_warning` | 3 | Equivalent: the `len(preparation) < 2` short-circuit and the `or` default for absent job names, each reachable only through a state another assertion already forbids |
| `common/pdb_geometry.py::element_from_atom_name` | 1 | Equivalent: `ljust(4)` → `ljust(5)`; extra trailing padding cannot change `field[:2]` or `field.strip()[:1]` |

The 97 "no tests" mutants are `ui/results.py`'s plotly and pandas paths, which do not import in the
base image. The two chemistry modules this stage changed most (`services/protein_preparer/__init__.py`
and `receptor.py`) could not be scored at all: `tools/mutate.sh` runs in `mcp-docking-base`, which
has no RDKit, Meeko, pdb2pqr or PROPKA. Future Work row added.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| The chemistry modules cannot be mutation-scored | `services/protein_preparer/__init__.py`, `receptor.py` | `tools/mutate.sh` runs in `mcp-docking-base`; their tests skip, so every mutant reads "no tests" | Defer: give `mutate.sh` an image argument when a stage needs the score | Future Work |
| 57 surviving mutants in the affinity chart | `ui/results.py::make_affinity_chart_figure` | mutation run above | Leave: presentation with no decision in it, and this stage did not touch it | Future Work |
| Byte-exact golden determinism is unverified across CPU architectures | `tests/golden/2/6LU7.receptor.pdbqt` | Verified identical across repeated runs in this image on this host only | Leave: the acceptance checks assert invariants as well as bytes, and `REGENERATE.md` says to check line endings and versions before suspecting chemistry | Stage file, Risks |

No defect was left unfixed, so the issue tracker has no new entry.

**3. Docs updated:** `docs/API.md` (the Preparation Steps promise, the `ph` row, the response
example), `docs/DOCKING_PARAMETERS.md` (the receptor `ph` block, which deferred to the ligand
section, plus a new block on `remove_heteroatoms`/`keep_residues`), `docs/PROTEIN_PREPARATION.md`
(pipeline, the example PDBQT line, the return shapes, Conversion Methods),
`docs/contracts/protein-preparer.md` (new) · pre-existing drift fixed: the module and class
docstrings of `services/protein_preparer/__init__.py` still described the Gasteiger pipeline and
"multiple conversion methods (Meeko, OpenBabel, manual)", and the pH log line still said protonation
was "not implemented" without saying only the fallback reaches it · GLOSSARY: **Receptor preparation
method**, **Preparation version**.

**4. Acceptance run sheet** (every row run by the agent first; the owner repeats them):

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| Step 0 | `./docker_build.sh --tag stage2` builds without touching `:latest` | Built all five images twice (once more after the `.dockerignore` fix). `:latest` untouched |
| Step 1 | The receptor and characterisation checks green with 0 skipped | `105 passed` in `mcp-protein-preparer:stage2` with `--fail-on-skip` |
| Step 2 | A result naming `conversion_method: "meeko_polymer"`, `charges: "amber"`, `ph_applied: true`, `ph_method: "propka"`, `preparation_version: 2` | All five exactly as expected, plus `dropped_residues: ["010","02J","PJE"]`, `initial_atoms: 2500`, `final_atoms: 2918`, `atoms_removed: 113`, `warnings: []`. Full output under item 5 |
| Step 3 | The new type histogram, unlike the pre-stage one | New: `C 1300, HD 529, OA 449, N 398, A 213, SA 22, NA 7`. Pre-stage, from the owner's own old job folder: `HD 2382, C 1534, OA 452, NA 408, SA 22` — no `A` at all, and `N` only ever as `NA` |
| Step 4 | The GUI banner green; the host tier green with a clean `git status` | GUI tier `221 passed`; host `1743 passed, 101 skipped`; `git status --porcelain` shows only the owner's own two untracked files (`before.txt`, `docs/docking_platform.lnk`), which this stage never touched |
| Step 5 | The image budget holds | `5 passed, 2 skipped`. **Failed on the first attempt** and was fixed, not excused — see below |
| Step 6 | Moldina can really read the new receptor | `tests/test_docker_integration.py -m docker` → `1 passed` against a throwaway stack: real services prepared 6LU7 and docked against the new PDBQT |

Step 5 is the one worth your attention. It failed first time: `mcp-rcsb-downloader`,
`mcp-moldina-runner` and `mcp-docking-ui` had each grown 48-77 KB, against a criterion of "do not
grow at all". The cause was not this stage's code. `.dockerignore`'s `__pycache__/` pattern matches
only the build-context root, so `common/__pycache__` and `services/*/__pycache__` were being copied
into every image — 36 `.pyc` files in `mcp-rcsb-downloader` — which also made image size depend on
whether the tests had been run before the build. Adding `**/__pycache__/` fixed it, and all four
images are now **smaller** than their `:stage1` baselines: rcsb-downloader −80 KB, moldina-runner
−100 KB, ui −59 KB, protein-preparer −58 KB (1 948 145 103 bytes against a 1 960 000 000 ceiling).

Executable acceptance tests: `python3 -m pytest tests/acceptance/2` → `22 passed, 2 skipped, 5
deselected` (host); all tiers listed under item 1 · acceptance files unchanged since approval:
amended on 2026-12-02, one commit, recorded above.

**5. Real-data example:** `prepare_proteins` on the real 6LU7 mmCIF at pH 7.4 in
`mcp-protein-preparer:stage2`:

```
batch status: ok | preparation_version: 2
{
 "id": "6LU7",
 "input_path": "/workspace/tests/golden/2/6LU7.cif",
 "pdb_path": "/tmp/out/6LU7_prepared.pdb",
 "pdbqt_path": "/tmp/out/6LU7.pdbqt",
 "preparation_version": 2,
 "initial_atoms": 2500,
 "preparation_params": {"ph": 7.4, "add_hydrogens": true, "remove_waters": true,
                        "remove_heteroatoms": false, "keep_residues": []},
 "tool_versions": {"meeko": "0.8.0", "rdkit": "2026.09.1", "gemmi": "0.7.5",
                   "pdb2pqr": "3.8.0", "propka": "3.5.1"},
 "conversion_method": "meeko_polymer",
 "charges": "amber",
 "ph_applied": true,
 "ph_method": "propka",
 "dropped_residues": ["010", "02J", "PJE"],
 "final_atoms": 2918,
 "atoms_removed": 113,
 "checksum": "455bf526937f4538f0480e7294bd1a0a",
 "warnings": []
}
ATOM      1  C   SER A   1     -30.857   8.000  35.536  1.00  0.00    +0.276 C
ATOM      2  O   SER A   1     -30.047   8.926  35.507  1.00  0.00    -0.272 OA
ATOM      3  CA  SER A   1     -32.156   8.073  34.741  1.00  0.00    +0.291 C
```

The charge column varies per atom, which it never did before, and the three dropped residues are the
N3 inhibitor — which is what redocking 6LU7 in Stage 5 requires.

**6. Secrets scan:** `gitleaks git --log-opts="stage-2-start..HEAD"` (in
`zricethezav/gitleaks:latest`, since gitleaks is not on this host's PATH) → **12 commits scanned, no
leaks found**; the pre-commit `Detect hardcoded secrets` hook also passed on every commit and on
`--all-files`. The pattern grep over the whole stage diff returns **0** matches for `sk-`, `ghp_`,
`glpat-`, `AKIA`, `BEGIN .* PRIVATE KEY` or `Authorization:`; every `key`/`token` hit is prose or
code (`sort_keys`, a dict key, the mmCIF's `_struct_keywords`). `.gitignore` still covers `.env`,
and the two new committed-data exceptions are scoped to `tests/golden/**` and `tests/fixtures/**`.

**7. Commits in this stage:**
```
6327331 fix: ship no bytecode in images; close the gaps mutation testing found
63d97fc fix(protein-preparer): a swallowed sanitize failure reaches the caller
63e0e6b feat: contract, docs and CI legs for the receptor pipeline
2a79b00 test(protein-preparer): assert the batch status the new rule produces
6fbd9dd feat(protein-preparer)!: real atom types, real charges and an applied pH
679e945 docs(plan): approve stage 2
4856c49 test(acceptance): amend stage 2
f85f2d6 feat: record the preparation version in bundles and declare the tool's result
30ce50b feat(ui): warn when a comparison mixes receptor preparations
4cf8cea feat(comparator): carry each job's receptor preparation into a comparison
7bbd415 feat(protein-preparer): the pdb2pqr + Meeko Polymer receptor path
61aa52e fix(pdb-geometry): derive the element from the atom name correctly
06b3ecd fix(protein-preparer): a failed or fallback receptor is never status ok
fdf7747 fix(protein-preparer): never let two inputs share one output PDBQT
```
Status: AWAITING ACCEPTANCE

## Acceptance findings
None: accepted on 2026-12-02 with no findings.

## Delivered
Receptor preparation now goes through pdb2pqr/PROPKA and Meeko 0.8's `Polymer` path, so the
PDBQT carries real AutoDock atom types and real AMBER partial charges and `ph` is really
applied. The hand-written writer remained as a labelled fallback that reports `charges:
"none"`, `ph_applied: false` and the typed failure that caused it, and a batch containing one
reports `partial` rather than `ok`. Every result and every saved bundle records
`preparation_version`, and the Comparison view warns rather than silently placing
differently-prepared runs side by side. Output paths are allocated up front, so two inputs
sharing a stem no longer overwrite each other; `common/pdb_geometry` derives an element from
the atom-name alignment instead of typing every blank-element atom as carbon; and a swallowed
sanitize failure now reaches the caller. The stage added no dependency -- Stage 1 had already
pinned the chemistry stack -- and wrote the repository's first interchange contract plus the
CI leg that runs the receptor checks in the only image that can.

Closes R0-1, R0-3, R0-9, R0-54 and the protein part of R0-76.
