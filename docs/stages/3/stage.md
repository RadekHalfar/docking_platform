# Stage 3 — A2: ligand preparation integrity

Status: DONE (2026-12-03)
Accepted 2026-12-03 (owner, `/accept-stage 3 accepted`, no findings)
Design approved 2026-12-02 (owner, no requested changes; the two forks the design put to the
owner were answered during it — metal-coordinated ligands are supported, and ligand `ph` keeps
the input's coordinates)
Spec tests written and committed 2026-12-02: 36 checks (A1-A36) across five tiers;
characterisation 36 passed against the pre-stage code, host-tier acceptance 15 failed / 10
passed, which is the work this stage does.
Acceptance amended 2026-12-02 (owner, /amend-acceptance 3): the metal-ligand criterion's measured
target was the pH-**not**-applied histogram, so it contradicted the criterion above it that requires
the pH to be applied -- at the default pH 7.4 haem's two propionates ionise and no implementation
could satisfy both. Re-measured through the built pipeline: the target is now `TORSDOF 8` with
`{C: 34, N: 4, Fe: 1, OA: 4}` at the default pH, with the old `HD: 2` / `TORSDOF 10` pair kept as a
pH-2.0 case, so the metal check is a pH check as well. Nothing was weakened: 39 checks (A1-A36,
A14 parametrised over both pH values, two added), and the amended set passes against the three
slices built so far (chemistry tier 77 passed / 3 failed, the 3 being the unbuilt pose-conversion
slice). The error was in this design's own text, not in the checks.
Amendment approved 2026-12-02 (owner, no requested changes); the frozen set is the amended one.
Acceptance amended 2026-12-03 (owner, /amend-acceptance 3): EC12's four image baselines were the
sizes of the `:stage2` images on this host, which were built five minutes before Stage 2's own last
commit to `common/` (`6327331`) and so sat one commit behind their own source. Every image inherits
`common/` through `mcp-docking-base`, so all four -- and the base itself, which this stage never
touches -- measured exactly 161 bytes over those baselines, and no build of this stage could match
them. The baselines are now the `stage-2-done` sizes, and three checks were added so the trap cannot
recur: each of the four is also measured against the `mcp-docking-base` image of its own tag (both
sides measured at run time, so nothing can go stale, and an inherited change can neither be charged
to the stage nor hide growth in it), every repository path those images copy must be the same git
object at `stage-2-done` as at HEAD, and no commit of this stage may touch one of those paths -- the
last two parsed out of the Dockerfiles, and host-tier, so they run in CI too. Nothing was weakened:
`after <= before` stands, the owner's 1 958 000 000 ceiling is untouched, and one byte of real
growth still fails. Verified: 10 docker-tier checks pass, and the four images' own layers are
byte-identical across `:stage2` and `:stage3`.
Second acceptance amendment approved 2026-12-03 (owner, no requested changes); the frozen set is
the twice-amended one, and every slice of the stage is already built against it.
Acceptance amended 2026-12-03 (owner, /amend-acceptance 3, from review R1): R1-33 -- the two
host-tier EC12 checks measured "this stage" up to HEAD, so any later commit to `common/` or
`services/protein_preparer/` failed the host tier; they now end at `stage-3-done` (HEAD while the
stage is open) and read the Dockerfiles at that revision, with strictness unchanged. R1-18 -- the
provided-PDBQT characterisation mocked `prepare_molecule`, which this stage made a wrapper, so its
`assert_not_called()` could not fail; it now asserts the output folder holds only the copied PDBQT
and `preparation_meta.json`. The docker-tier byte checks are unchanged.
Third acceptance amendment approved 2026-12-03 (owner, no requested changes); the frozen set is
the thrice-amended one. The stage stays DONE: the amendment changed only checks, all of which
pass against the accepted code, so nothing was rebuilt.
Acceptance amended 2026-12-17 (owner, /amend-acceptance 2 3): A27's "adds no dependency" check
read `after[name]` for every `:stage2` package, so a package removed later (Stage 18 drops the
test tooling from this image) failed it with a KeyError. It now refuses an added package or a
changed version of a package present in both images, and allows removals. The image-size checks
are unchanged.
Acceptance re-frozen 2026-12-17 (owner). The stage stays DONE: no code change was needed.
Acceptance amended 2026-12-24: an SDF record RDKit cannot read is no longer pinned as a silent drop. The characterisation row becomes `test_an_unreadable_record_is_reported_and_the_records_after_it_keep_their_ids` (ids `<stem>_1`/`<stem>_3` by file position, one `errors` entry naming record 2, `status: partial`), and a new row pins that an SDF whose every record is unreadable still fails with `No valid molecules in <path>`. Forced by Stage 24's EC4; the first row is red until Stage 24 is built. (owner, `/amend-acceptance 3 4 6b 12b 16`). Status stays DONE.
Acceptance re-frozen 2026-12-24 (`/approve-stage 3 4 6b 12b 16`)
Acceptance amended 2026-12-25: an unrecognised pose format is no longer pinned as silently replaced by the three this service can write. `test_an_unknown_format_falls_back_to_all_three` becomes `test_an_unrecognised_format_is_reported_and_is_never_replaced_by_the_others` (one `errors` entry naming the format, `status` not `ok`, nothing written, the ligand still in `converted` with none of the three `*_path` keys), and a new row pins the mixed request `("xyz", "sdf")`, which writes the sdf and reports the `xyz`. The row's promise -- that an unrecognised value never produces nothing -- survives as a named reason in place of three unasked-for files. Forced by Stage 24's EC7 (issue r11-06); the conflict reached the build rather than the approval-time sweep because `tests/characterization/3` runs in the chemistry tier only. (owner, `/amend-acceptance 3`). Status stays DONE.
Acceptance re-frozen 2026-12-25 (`/approve-stage 3`); the frozen set is the amended one. The code the amended rows need was built in Stage 24; nothing opened and Stage 24's batch is unaffected.

Kind: **defect** · Module: M1 · Closes: R0-2, R0-27, R0-76 (ligand part), R0-77
(`.scratch/r0-baseline/issues/02-stage-a-chemistry-output-integrity.md`), the R0 standards item
`formats: list = None` (`services/ligand_preparer/server.py:78`), and
`.scratch/stage1-findings/issues/01-hem-fails-rdkit-sanitization.md` (whose diagnosis this design
corrects — see finding 5)

## Goal
Stop the ligand preparer reporting success for output it did not produce: a Meeko failure must
fail, the hand-written fallback must go rather than write a file the docking engine cannot read,
`ph` must be applied through Dimorphite-DL or reported as not applied, and a ligand that fails must
fail with a named reason rather than a third-party library's bare `UnboundLocalError`.

## Scope
- In: `services/ligand_preparer/` — Meeko's `write_string` `(text, success, error)` triple, the
  non-empty-file assertion, the manual PDBQT fallback, broad catches returning
  `rotatable_bonds: 0`-style defaults, the leaked `mkstemp` descriptor and leftover `tmp*.sdf`,
  batch `status: ok` when items failed, skipped pose files missing from `errors`, Dimorphite-DL
  protonation, metal-coordinated ligands (owner decision, 2026-12-02), and `preparation_version` in
  the result and in the Comparison view's cross-version warning.
- Out: receptor preparation (Stage 2); `convert_docked_poses` pose-table parsing (Stage 21); proving
  the scores right (Stage 5); metals outside the eight-element coordination list, and ligands
  needing Meeko templates (Future Work).

## Exit criteria
- Sodium acetate (the verified R0-2 case) fails with a named reason from whichever tool refused it,
  and no 0-byte PDBQT is written and no failed ligand is counted in `successful`. The reason is
  `rdkit`'s fragment count or `meeko`'s `write_string` message: the salt is two fragments and this
  design's one-fragment check runs before Meeko, so a correct implementation refuses it as `rdkit`
  with `"RDKit molecule has 2 fragments. Must have 1."` and never reaches the writer. (An earlier
  draft of this criterion demanded Meeko's message specifically, which contradicted the design's own
  flow; corrected 2026-12-02 after the acceptance-author measured both routes.)
- Separately from the salt, and checked with Meeko's writer returning each shape, a
  `(text, success, error)` triple whose `success` is false **or** whose text is empty is a failure
  whichever way it presents, reported with `tool: "meeko"` and Meeko's own message. Measured on
  sodium acetate when the writer is reached directly: `success=False`, an **empty** string, and an
  error naming `"atom number 4 has None type"` and `"non finite charge ... nan"`.
- With Meeko absent and Open Babel failing, the tool raises "no PDBQT converter available"; it never
  writes a file its own validator rejects. The hand-written writer is **deleted** as a converter,
  because its output is not merely unvalidated but undockable: the real Moldina binary refuses it
  with `PDBQT parsing error: Unknown or inappropriate tag found in flex residue or ligand` (measured
  2026-12-02), and `_use_prepared_pdbqt`'s own `ROOT`/`TORSDOF` check rejects it too.
- A failed MOL2 conversion leaves no `tmp*.sdf` in the output folder and no leaked descriptor
  (checked by file listing and a descriptor count in the test).
- A batch where some ligands failed reports `partial`, with every failure named in `errors`; a batch
  where every ligand failed, or an empty `ligand_paths`, reports `failed`; `ok` means every ligand
  was prepared by Meeko. A ligand supplied as an already-prepared `.pdbqt` keeps the batch `ok` --
  it is the caller's explicit choice and is already labelled `conversion_method: "provided"` with
  its note -- but a ligand that fell through to the Open Babel fallback forces `partial`. The empty
  case is a *result*, `status: "failed"` with the reason in `errors`, not a raised exception: this
  matches Stage 2, whose `prepare_proteins` also appends an error entry and lets `batch_status`
  return `failed` (`services/protein_preparer/__init__.py:608-609`, checked 2026-12-02).
- `ph` changes the ligand's protonation and reports `ph_applied: true` with
  `ph_method: "dimorphite-dl"`. Measured on ibuprofen (`CC(C)Cc1ccc(cc1)C(C)C(=O)O`): at pH 2.0 the
  carboxyl stays neutral and at pH 7.4 it is `[O-]` -- one fewer hydrogen and net formal charge 0
  against -1. The heavy atoms keep the input's coordinates: **exactly** with `optimize=False`
  (measured shift 0.000 Å), and within the MMFF relaxation with the default `optimize=True`
  (measured max 0.68 Å, mean 0.24, against max 9.08 Å for a fresh embedding — the comparison that
  shows the coordinates were transferred rather than regenerated). On ATP four phosphate oxygens
  carry `[O-]` at pH 7.4 against one at pH 2.0; the observable is that count, **not** the net formal
  charge, because at pH 2.0 dimorphite also protonates adenine N1 and the net charge is 0.
  A ligand with no titratable site (benzene) is
  unchanged and still reports `ph_applied: true`, because the method ran and found nothing to do.
  When the protonation step cannot run, the result reports `ph_applied: false` with
  `ph_method: null` and a reason, and claims no method it did not use.
- Metal-coordinated ligands prepare (owner decision, 2026-12-02): today's RCSB `HEM_ideal.sdf`
  prepares, its PDBQT types the iron `Fe`, and the result records
  `repairs: ["metal_ligated_charge"]`. Measured target, pinned versions, **at the default pH 7.4**:
  atom types `{C: 34, N: 4, Fe: 1, OA: 4}` and `TORSDOF 8` — haem's two propionic acid groups ionise
  at physiological pH, which takes their two `HD` hydroxyl hydrogens and the two O–H torsions with
  them. At pH 2.0, and equally with `add_hydrogens=False`, the same file gives
  `{C: 34, N: 4, Fe: 1, OA: 4, HD: 2}` and `TORSDOF 10`. This criterion pins both, so the metal
  check is a pH check as well. (An earlier draft gave the pH-2.0 histogram as the pH-7.4 one,
  because the design measured it with a probe that ran the metal repair but not this stage's own
  protonation step — the step the pH criterion above exists to add. Measured in the image and
  corrected 2026-12-02; the owner amended the acceptance checks to match.) The ionised haem docks:
  exit 0, no `PDBQT parsing error`, best −5.314 kcal/mol at the first box below with `--seed 42`.
  The real Moldina binary docks that file
  without a `PDBQT parsing error`: exit 0, at least one pose, a finite negative affinity. The two
  affinities measured during design are evidence, **not** a threshold, because the number depends on
  the docking box, which this criterion deliberately does not fix: -5.388 kcal/mol with 7 poses at
  box centre (-10, 12, 68), size 20x20x20, exhaustiveness 1, and -6.77 kcal/mol with 7 poses over a
  whole-receptor box. A third run at the *first* box measured 4 poses and -5.318: Moldina is called
  without `--seed` and logs a fresh random seed each run, so at exhaustiveness 1 the pose count and
  the affinity vary between runs of the same input. That is the second reason acceptance asserts
  neither. Whether the number is *right* is Stage 5's business, not this stage's. The
  named negative assertion -- the pre-stage behaviour that must never return -- is the bare
  `UnboundLocalError: cannot access local variable 'charges'` reaching the caller as a ligand error.
- No failure yields a success-shaped default, each clause at the interface where it is reachable:
  a sanitization failure is a typed failure from `read_ligand` (today already
  `No valid molecules in <path>`, because `SDMolSupplier` drops unsanitizable records — it must
  stay a typed failure and not regress into a default); a failed 3D embedding is checked on
  `prepare_molecule`, the only interface where a molecule can arrive without a conformer, and must
  never return a coordinateless molecule; a missing `TORSDOF` gives `rotatable_bonds: null` with a
  `warnings` entry naming it, never a silent `0` — while a real `TORSDOF 0` (water, benzene) stays
  `0`. A pose file that `convert_docked_poses` skips is named in its `errors` (R0-76), and that tool
  gains the same `partial` status.
- Every `prepare_ligands` result records `preparation_version`, the charge method and the pH method,
  and the Comparison view warns when rows differ in **ligand** preparation as well as receptor
  preparation -- this stage changes ligand protonation, so CF-3 applies to it exactly as it applied
  to Stage 2.
- The mutable default `formats: list = None` is gone (`Optional[List[str]] = None` with the tuple
  built inside).
- Characterisation tests over the rest of `ligand_preparer` stay green.
- Image budget (CF-5), as exact byte sizes because this stage adds no dependency:
  `mcp-ligand-preparer` is no larger than **1 958 000 000** bytes (a `stage-2-done` build measures
  1 946 135 551, so the allowance is ~11.8 MB of code and nothing else) and its `pip freeze` is
  unchanged against `:stage2`. `mcp-protein-preparer` (1 948 145 264), `mcp-rcsb-downloader`
  (1 484 443 112), `mcp-moldina-runner` (1 503 442 522) and `mcp-docking-ui` (1 759 000 392) do not
  grow at all; growth of any of those four fails this criterion. Each of those four is **also**
  measured against the `mcp-docking-base` image of its own tag, which charges it for its own layers
  only: that is where a size difference's origin shows, and it is the measurement this stage can
  actually be held to. (The five numbers above were first written as the sizes of the `:stage2`
  images on the owner's host, each 161 bytes lighter. Those images were built five minutes before
  Stage 2's own last commit to `common/` (`6327331`), which every image inherits through the base,
  so they were one commit behind their own source and no build of this stage could match them.
  Re-measured and corrected 2026-12-03; the owner amended the acceptance checks to match.)
- The result-field section of `docs/contracts/ligand-preparer.md` is written in this stage
  (`preparation_version`, `charges`, `ph_applied`, `ph_method`, `repairs`, the `partial` status)
  with one real example, so Stage 14 assembles rather than invents.
- `docs/API.md`, `docs/DOCKING_PARAMETERS.md` and `docs/LIGAND_PREPARATION.md` describe what ligand
  `ph` now does and name its method, and the claim Stage 2 left in
  `docs/DOCKING_PARAMETERS.md:154` ("unlike the ligand's `ph`, which is a functional-group rule" --
  written while the ligand `ph` was applied by nothing at all) is corrected.

## Real-data example
`prepare_ligands` on sodium acetate and on today's RCSB `HEM_ideal.sdf` in the
`mcp-ligand-preparer` image: the salt now fails with a named reason from the tool that refused it
instead of writing a 0-byte "prepared" file, and HEM prepares with its iron typed `Fe`, its torsion
tree intact (`TORSDOF 8` at the default pH 7.4, `TORSDOF 10` at pH 2.0) and
`repairs: ["metal_ligated_charge"]` in its result. The same batch reports
`partial`, not `ok`. A third ligand (ibuprofen) prepared at pH 2.0 and at pH 7.4 differs in
hydrogen count and net formal charge, with its heavy-atom coordinates unchanged.

## Design

### Research findings this design rests on (all measured 2026-12-02 in `mcp-ligand-preparer:stage2`)
Resolved and pinned versions -- CF-12 discharged, and **this stage adds no dependency**, because
Stage 1 already pinned the ligand pH addition:

| Package | Version | Where pinned |
|---|---|---|
| rdkit | 2026.9.1 (`__version__` 2026.09.1) | `requirements/chemistry.in` |
| meeko | 0.8.0 | `requirements/chemistry.in` |
| gemmi | 0.7.5 | `requirements/chemistry.in` |
| openbabel-wheel | 3.1.1.23 | `requirements/chemistry.in` |
| dimorphite-dl | 2.1.0 | `requirements/ligand-preparer.in` |

1. **`PDBQTWriterLegacy.write_string(setup)` returns `(str, bool, str)`** -- text, success, error
   message -- in Meeko 0.8.0, exactly as R0-2 says. The current code takes `[0]` and writes it, so a
   failure writes an empty file and reports success.
2. **R0-2 reproduces on a committed fixture.** `prepare_ligands` on
   `tests/fixtures/sodium_acetate.sdf` returns `{"successful": 1, "failed": 0, "errors": [],
   "status": "ok"}` and leaves a **0-byte** `sodium_acetate.pdbqt` behind, with
   `conversion_method: "meeko"`. Sodium acetate reaches `write_string`, which returns `success=False`, an
   empty string and the error above (the sodium has no AutoDock ligand type and the Gasteiger
   charges come back `nan`). The molecule is also two fragments, which `MoleculePreparation.prepare`
   refuses outright with `ValueError: RDKit molecule has 2 fragments. Must have 1.` when it is not
   laundered through the PDB intermediate.
3. **R0-27's output is undockable, not just unvalidated.** The hand-written writer emits
   `HETATM`/`TORSDOF` with element-symbol atom types and no `ROOT`; the real Moldina binary exits 1
   with `PDBQT parsing error: Unknown or inappropriate tag found in flex residue or ligand`. This is
   why the writer is deleted rather than labelled.
4. **The PDB intermediate is lossless for ordinary ligands and load-bearing for metal ones.**
   `MolToPDBFile` then `MolFromPDBFile` round trips benzene and ibuprofen to identical atom-type
   histograms and the same `TORSDOF` as preparing the RDKit molecule directly, so RDKit's PDB reader
   re-perceives aromaticity and bond orders rather than flattening them -- the round trip is **not**
   the receptor-style defect it looks like, and this design keeps it. For HEM it is the only path
   that works at all: preparing the repaired molecule directly still fails, while the PDB route
   succeeds, because the reader rebuilds the Fe-N coordination.
5. **The stage-1 HEM issue's diagnosis is wrong for today's file (G3).**
   `.scratch/stage1-findings/issues/01-hem-fails-rdkit-sanitization.md` reports
   `No valid molecules in .../HEM.sdf` from RDKit sanitization. Today's RCSB `HEM_ideal.sdf`
   (header `CCTOOLS-1127261119`, regenerated 2026-11-27, 165 lines) **sanitizes fine**; it carries
   `M  CHG  1  39  -1` and `M  CHG  1  41  -1` on the two Fe-coordinated pyrrole nitrogens, which
   makes RDKit's valence model reject those atoms during *Gasteiger charging*, after which Meeko
   0.8 raises `UnboundLocalError: cannot access local variable 'charges'`. The run that produced the
   issue must have read a different revision of the file; the repo's July 2024 cached copy
   (`cache/HEM.sdf`, `CCTOOLS-1004241128`, no `M CHG` block) prepares today without any repair.
   Either way the service reported the failure honestly, so there was never a false success -- the
   defect is an untyped third-party error, and the issue is corrected and closed by this stage.
6. **The metal repair works and its output docks.** Setting the formal charge to 0 on an N/O/S that
   carries a negative charge *and* coordinates one of Fe, Zn, Mg, Mn, Cu, Co, Ni or Ca (for HEM:
   atom indices 38 and 40) makes the molecule sanitize, charge and prepare: types
   `{C: 34, N: 4, Fe: 1, OA: 4, HD: 2}`, `TORSDOF 10`, 4439 bytes. Moldina docked that PDBQT against
   `tests/golden/2/6LU7.receptor.pdbqt` at exhaustiveness 1: exit 0, seven poses, best
   -5.388 kcal/mol. **Those numbers are the repair alone**, measured by a probe that did not run the
   protonation step of finding 8; through the whole pipeline at the default pH 7.4 haem's two
   propionates ionise and the output is `{C: 34, N: 4, Fe: 1, OA: 4}` with `TORSDOF 8`, which also
   docks (exit 0, no parse error, best -5.314 kcal/mol with `--seed 42`). The exit criterion pins
   both pH values. The repair is deliberately narrow -- it does **not** touch alkali counter-ions,
   so sodium acetate still fails, as the first exit criterion requires.
7. **Dimorphite-DL 2.1.0 is SMILES-in / SMILES-out.** Its public surface is
   `protonate_smiles(smiles, ph_min, ph_max, precision, max_variants, ...) -> list[str]`; there is
   no 3D-molecule entry point. Its mol-level internals (`ProtonationSiteDetector.find_sites`,
   `protonate_site`) index into a molecule it builds and canonicalises itself, so their atom indices
   do not match ours -- the SMILES route plus an explicit mapping is the honest path, not a
   shortcut.
8. **`precision=0.0` gives exactly one deterministic state per pH.** At the default `precision=1.0`
   dimorphite enumerates an ensemble (histamine: 2 states at pH 7.4; ATP: 4 at pH 2.0, 2 at pH 7.4);
   at `precision=0.0` every case measured returns exactly one SMILES, the most probable state.
9. **The protonated state maps back onto the input molecule exactly.** Stripping formal charges and
   explicit-H counts from copies of both molecules and canonicalising each yields the *same*
   canonical SMILES, and `_smilesAtomOutputOrder` on the two strippings is an exact index
   correspondence. Verified on ibuprofen (every atom symbol matches; one carboxyl oxygen changes,
   `0 charge / 1 H` to `-1 / 0`) and on ATP (four phosphate oxygens change, nothing else). So the
   protonation can be written onto the input molecule without re-embedding and without a
   substructure search.
10. **Vina ignores the ligand charge column too.** Stage 2 established that the engine is AutoDock
    Vina and that its scoring function has no electrostatic term. So this stage's pH work reaches
    the affinity through the hydrogens, the atom types and the torsion tree, not through the
    charges. Real charges are still produced and asserted, for the same reason as Stage 2 -- a `nan`
    or a fabricated `0.000` is a lie about what was computed, and `ad4`/`vinardo` remain available.
11. **Open Babel is told the wrong pH today.** `convert_to_pdbqt_obabel` passes `-p 7.4`
    hard-coded, so on the fallback path the requested `ph` was ignored twice over. With protonation
    done upstream, `-xh -p` must go entirely, or Open Babel would re-protonate at 7.4 and undo it.

### Approach
```
input .sdf/.mol/.mol2
  |- read (RDKit, sanitization on; a sanitization failure is a typed failure, not a warning)
       |- metal-ligated charge repair          -> repairs: ["metal_ligated_charge"]
            |- one fragment?  (two or more -> typed failure naming the count)
                 |- protonate at ph (dimorphite-dl, precision 0.0, mapped back by canonical order)
                      |- RemoveHs -> AddHs(addCoords) -> embed if no conformer -> MMFF/UFF optimise
                           |- PDB intermediate (finding 4: load-bearing, kept)
                                |- Meeko MoleculePreparation + write_string
                                     -> (text, success, error): success False or empty text = failure
input .pdbqt -> used as-is, unchanged (conversion_method "provided", pH not applied, as today)
```
On `ImportError` from Meeko, and only then, Open Babel runs as a labelled fallback
(`conversion_method: "openbabel"`), without `-p`, and forces the batch to `partial`. When Open Babel
is absent or fails too, the ligand fails with `no PDBQT converter available`. There is no third
fallback: the hand-written writer is deleted (finding 3).

Decisions I took as delegated, with reasons:
- **The PDB intermediate stays.** Finding 4 measured it lossless for ordinary ligands and necessary
  for metal ones. Removing it would look like tidying and would break HEM.
- **`precision=0.0`** (finding 8): one state per pH, deterministic, so the same input and pH always
  give the same PDBQT. An ensemble has no home in a contract that promises one PDBQT per ligand id.
  Sites whose two states are close are listed in `warnings`, so the choice is visible rather than
  hidden.
- **`ph` is applied through the graph, with the input's coordinates kept** (owner decision,
  2026-12-02; finding 9). A ligand handed in at its crystal pose keeps that geometry.
- **`ph_applied: true` for a ligand with no titratable site.** The method ran; reporting `false`
  would make a correct, complete run look skipped. The distinction the caller needs is "did the
  requested pH reach this molecule", and it did.
- **`add_hydrogens=False` means `ph_applied: false`** with the reason, because a protonation state
  that cannot place its hydrogens is not applied.
- **The repair is limited to N/O/S with a negative formal charge bonded to Fe, Zn, Mg, Mn, Cu, Co,
  Ni or Ca.** Wide enough for the biological cofactors, narrow enough that counter-ion salts still
  fail (finding 6). Every applied repair is named in `repairs`; nothing is repaired silently.
- **`preparation_version` is the integer `2`**, the version of *this* ligand pipeline, with an
  absent key reading as version 1 -- the same convention and the same precedents as Stage 2.
- **Empty `ligand_paths` is `failed`**, not `ok` on zero work, matching Stage 2.
- **`provided` ligands do not make a batch `partial`.** The caller asked for their file to be used
  as-is and the entry says so; Stage 2's partial rule exists for output the tool *degraded*, which
  this is not.

### Public interface (used by the acceptance checks)

`prepare_ligands(ligand_paths, output_dir="./data/prepared", ph=7.4, add_hydrogens=True,
generate_3d=True, optimize=True)` -- **signature unchanged**. `convert_docked_poses(pose_results,
output_dir, formats=None)` -- the MCP handler's `formats: list = None` becomes
`Optional[List[str]] = None`; the tool's parameter list is unchanged except for descriptions, and
the `returns=` map gains the new fields.

Per-ligand result entry (new keys marked **+**):

```json
{
  "id": "HEM_ideal",
  "input_path": "/app/downloads/HEM_ideal.sdf",
  "pdb_path": "/app/prepared/HEM_ideal_prepared.pdb",
  "pdbqt_path": "/app/prepared/HEM_ideal.pdbqt",
  "checksum": "...",
  "rotatable_bonds": 8,
  "conversion_method": "meeko",
  "preparation_version": 2,
  "charges": "gasteiger",
  "ph_applied": true,
  "ph_method": "dimorphite-dl",
  "repairs": ["metal_ligated_charge"],
  "warnings": [],
  "tool_versions": {"rdkit": "2026.09.1", "meeko": "0.8.0", "dimorphite-dl": "2.1.0"},
  "preparation_params": {"ph": 7.4, "add_hydrogens": true, "generate_3d": true, "optimize": true}
}
```

- `conversion_method`: `"meeko"` | `"openbabel"` | `"provided"` (was `"meeko"` | `"openbabel"` |
  `"manual"`; `"manual"` is retired with the writer).
- `charges`: `"gasteiger"` | `"unknown"` (a `provided` PDBQT, whose charges we did not compute).
- `ph_applied`: bool. `ph_method`: `"dimorphite-dl"` | `null`.
- `repairs`: list of applied repair names, `[]` when none; `"metal_ligated_charge"` is the only
  value this stage defines.
- `rotatable_bonds`: integer, or `null` with a `warnings` entry when no `TORSDOF` could be read
  (never a fabricated `0`).
- An entry that fell back adds `"fallback_reason": "<typed failure, one line>"`, as Stage 2's does.
- A `provided` entry keeps its existing `note` and reports `ph_applied: false`, `ph_method: null`
  and `charges: "unknown"`.

Batch result:

```json
{"status": "ok" | "partial" | "failed", "prepared_ligands": [], "errors": [],
 "successful": 9, "failed": 1, "total": 10, "total_ligands": 9, "preparation_version": 2}
```

`status` rule (replaces `"ok" if prepared_ligands else "failed"`): every ligand prepared by Meeko or
supplied as a `provided` PDBQT gives `"ok"`; some failed, **or any ligand took the Open Babel
fallback**, gives `"partial"`; none succeeded, or `ligand_paths` was empty, gives `"failed"`. Each
error entry keeps today's `{"ligand", "error"}` shape and gains `"tool"` naming what refused
(`"meeko"`, `"openbabel"`, `"rdkit"`, `"dimorphite-dl"`), so the caller can tell a chemistry refusal
from a missing converter.

`convert_docked_poses` result: `status` gains `"partial"` by the same rule, and a pose entry that is
skipped (no `output_path`, or the file is absent) is now named in `errors` with its reason instead of
being dropped. `converted` entries are unchanged, so `ui/core/results_view.py:95-151` keeps working.

`compare_jobs(job_dirs)` (`services/llm_orchestrator/job_comparator.py`) -- the `preparation` list
Stage 2 added gains the ligand side, built the same way:

```python
"preparation": [{"receptor": {"version": 2, "method": "meeko_polymer", "charges": "amber"},
                 "ligand":   {"version": 2, "method": "meeko", "ph_method": "dimorphite-dl"}}]
```

`build_comparison_html(comparison)` (`ui/results.py`) warns when **either** side differs across
jobs, still reading through `.get()` so hand-built comparison dicts in tests keep working. The
existing `.mark("compare-version-warning")` mount in `ui_nice/results_tab.py` is unchanged.

### Slices, ports and adapters touched (A4 category for each dependency)
No slices (the parts stay flat-module inside, CF-11). **No new port.**

| Dependency | A4 category | Treatment |
|---|---|---|
| dimorphite-dl (library, same image) | In-process | Call directly; no port. Nothing varies across it and no quality attribute asks for swapping it |
| Meeko `MoleculePreparation`, `PDBQTWriterLegacy`, RDKit | In-process | Direct |
| Open Babel `obabel` (CLI subprocess, same image) | In-process / local-substitutable | Call directly, as today |

### Level check (does this stage fire an A0 trigger?)
No. No new deployable part, no new inbound adapter, no new external system -- dimorphite-dl runs
inside the existing `mcp-ligand-preparer` container. The level stays L3 and no level-change stage is
needed.

### Data shapes and contract changes
Contract change: **yes, additive**, plus the `status` enum gaining `"partial"` on both tools, which
is a minor version under the plan's stated policy for `ligand-preparer`. Checked on the consumer
side: `orchestrator.py:513-517` reads only `prepared_ligands[*]["pdbqt_path"]` and never the ligand
`status`, and `ui/core/results_view.py:95-151` reads only `visualize.converted[*]`, so nothing
breaks. The compatibility review stays X1 at Stage 14; this stage writes
`contracts/ligand-preparer/ligand-preparer.v1.schema.json`, its producer examples, a consumer pin
under `tests/fixtures/contracts/ligand-preparer/`, and the result-field section of
`docs/contracts/ligand-preparer.md`, following the pattern `contracts/README.md` describes and
Stage 2 set.

Backward-compatibility traps to design around:
- `orchestrator.py:787-806` merges an older run's `prepare_ligands` block into a newer
  `workflow_results.json`, so one file can hold steps from two preparation versions; the version
  check reads the step result, never the run's timestamp.
- Real pre-fix data is already on disk (`orchestrator_output/job_2026*/workflow_results.json` with
  no ligand `preparation_version`), so the "older bundle, warn rather than fail" fixtures come free.
- `tests/test_ui_comparison.py` builds comparison inputs with no preparation keys at all, so every
  lookup stays `.get()`-based.

### Files
| File | Change |
|---|---|
| `services/ligand_preparer/chemistry.py` | **new** -- the metal-ligated charge repair, the pH protonation with its canonical-order mapping, and this stage's typed failures. Needs RDKit and dimorphite-dl, so it is a chemistry-tier module |
| `services/ligand_preparer/status.py` | **new** -- pure batch-status aggregation for both tools (no RDKit import, so host-testable), mirroring `protein_preparer/naming.py`'s role in Stage 2 |
| `services/ligand_preparer/__init__.py` | `write_string`'s triple honoured and the non-empty-file assertion; `convert_to_pdbqt_manual` deleted; Open Babel called without `-p`; the repair and protonation wired in; swallowed sanitize / embed / Gasteiger / `TORSDOF` failures become typed failures or warnings; the `mkstemp` descriptor in `_write_poses_meeko` moved into `try/finally`; skipped pose files recorded in `errors`; the new result fields and the status rule |
| `services/ligand_preparer/server.py` | `formats: Optional[List[str]] = None`; the `returns=` maps gain the new fields; the `ph` and `formats` descriptions say what they now do |
| `services/llm_orchestrator/job_comparator.py` | the `preparation` entry gains the ligand side |
| `ui/results.py` | the mixed-preparation banner triggers on a ligand difference too |
| `contracts/ligand-preparer/ligand-preparer.v1.schema.json` + `examples/` | **new** (an `ok`, a `partial` and a failure example) |
| `tests/fixtures/contracts/ligand-preparer/` + `PINNED_VERSION` | **new** consumer pin, and the first in the repo: Stage 2 shipped none, and `tools/check_contracts.py` tolerates its absence, so this is an addition rather than a required slot |
| `docs/contracts/ligand-preparer.md` | **new** (result-field section + one real example) |
| `docs/API.md` | the `prepare_ligands` parameter table (`:201`), the response examples (`:220-260`), and the ligand-preparation promise |
| `docs/DOCKING_PARAMETERS.md` | the ligand `ph` block (`:77`, `:84-95`) and the correction at `:154` |
| `docs/LIGAND_PREPARATION.md` | the pipeline, the return shapes, conversion methods, and a metal-ligand section |
| `GLOSSARY.md` | **Ligand preparation method** and **Ligand protonation**, beside Stage 2's **Preparation version** |
| `tests/golden/3/HEM_ideal.sdf` | **new** -- the committed real input (`cache/` is git-ignored, so CI could not otherwise reproduce the check); 165 lines, ~6 KB |
| `tests/golden/3/summary.json`, `versions.json`, `REGENERATE.md` | **new** -- the expected atom-type histogram, `TORSDOF`, the pinned versions and the exact regeneration command. **Deliberately not byte-exact**, unlike Stage 2's receptor golden: this pipeline runs an MMFF geometry optimisation, whose last floating-point digits are not a promise this stage should make. The invariants are |
| `tests/fixtures/sodium_acetate.sdf` | **new** -- the R0-2 case as a committed 3D SDF (`CC(=O)[O-].[Na+]`) |
| `.github/workflows/tests.yml` | the `chemistry` job (already `mcp-ligand-preparer`, already a named file list) gains `tests/acceptance/3/...` and `tests/characterization/3`; the `gui-tier` job gains this stage's comparison-warning acceptance file. The contract-tier checks stay on the host leg, because this image has no `jsonschema` |

### Test seams (unit, contract/integration, live, evals)
Per the `tdd` skill -- each seam with what it catches and what it misses. Approving this design
confirms these seams.

| Seam | Tier | Catches | Misses |
|---|---|---|---|
| `status.batch_status(entries, errors)` -- pure, no RDKit | host unit | `ok`/`partial`/`failed` for: all ok, 1-of-10 failed, all failed, empty input, one Open Babel fallback, one `provided` entry | Whether a "success" entry is really valid output |
| `chemistry.repair_metal_ligated_charges(mol)` | chemistry tier | HEM's two pyrrole nitrogens repaired and named; a plain carboxylate and an alkali counter-ion left alone (so sodium acetate still fails) | Whether the repaired molecule is the right chemistry for every metal |
| `chemistry.protonate_at_ph(mol, ph)` | chemistry tier | Ibuprofen neutral at 2.0 and anionic at 7.4; ATP's four phosphate oxygens at 7.4; benzene unchanged; heavy-atom coordinates identical before and after; a molecule whose charge-stripped form will not canonicalise raises instead of silently skipping | Whether dimorphite's pKa rules are the right chemistry |
| `write_string` returning `(text, False, err)` and `("", True, "")`, with Meeko stubbed | host unit | Both failure shapes become typed failures; no 0-byte file is left behind; the error text reaches `errors` with `tool: "meeko"` | Whether real Meeko fails this way |
| Real sodium acetate through `prepare_ligands` | chemistry tier | R0-2 end to end: `successful: 0`, `status: "failed"`, Meeko's message in `errors`, no 0-byte PDBQT on disk | Only one of Meeko's failure modes |
| Real `tests/golden/3/HEM_ideal.sdf` against the golden summary | chemistry tier | The metal path end to end: types, `TORSDOF` (8 at pH 7.4, 10 at pH 2.0), `Fe` present, `repairs` reported | Whether the pose is chemically sensible (Stage 5's business) |
| Meeko absent (`ImportError`) with `obabel` failing | host unit + chemistry tier | "no PDBQT converter available"; nothing written; the batch `failed` | Only the two converter-absence modes |
| `_write_poses_meeko` with `_sdf_to_mol2` raising, mol2 requested without sdf | host unit (tmp dir) | R0-77: no `tmp*.sdf` left, descriptor count unchanged | Other leak sites |
| `convert_docked_poses` with a missing and an absent pose file | host unit | R0-76: both named in `errors`; `partial` when some converted | Whether the viewer then behaves |
| Characterisation of `ligand_preparer` | chemistry + host | That `read_ligand`, multi-molecule SDF expansion, the `claimed` collision guard, `_use_prepared_pdbqt`'s refusals and the Open Babel pose fallback are unchanged | The named defects (deliberately excluded) |
| `compare_jobs` and `build_comparison_html` with mixed / absent ligand preparation | host unit (pandas) | The banner fires on a ligand-only difference and tolerates missing keys | What the GUI shows |
| `.mark("compare-version-warning")` via the NiceGUI harness | GUI tier | The warning is really visible | Real-browser rendering |
| `prepare_ligands` result vs the JSON Schema; `tools/check_contracts.py` | contract tier | Producer examples and the consumer pin agree with the schema | Semantics the schema cannot express |
| A real dock of a prepared metal ligand (`tests/test_real_docking.py`-style, `-m image`) | real-dock tier | That Moldina accepts the new ligand PDBQT, including `Fe` | Pose quality |

Existing unit tests that **pin the defect** and change with it, each for a stated reason (G2 -- these
are my tests, not the frozen spec tests):

| Test | Why it changes |
|---|---|
| `test_prepare_ligands_with_failure:251` asserts `status == "ok"  # Partial success` | The new rule makes 1-of-2 failed `"partial"` -- the whole point of R0-76 |
| `test_prepare_molecule_different_ph:418` asserts only "not None", with a comment that pH is not applied | `ph` is applied now; the test asserts the measured change |
| `test_convert_docked_poses_skips_missing_or_absent_pose_files:676` asserts `errors == []` | R0-76 requires those skips in `errors` |
| `test_convert_to_pdbqt_meeko_*:452-500` mock `write_string` as returning a **plain string** | The real API returns a triple (finding 1); the fake being wrong about it is why the bug survived its own tests. The mocks return `(text, True, "")` |
| `test_convert_to_pdbqt_manual:115` and `test_convert_to_pdbqt_obabel_falls_back_to_manual_on_nonzero_exit:137` | The manual writer is deleted; the second becomes "a failing obabel is a typed failure" |

### Dependencies added (with reasons)
**None.** Stage 1 already pinned `dimorphite-dl==2.1.0` into `requirements/ligand-preparer.in` and
the chemistry stack into `requirements/chemistry.in`, and all of them are present and importable in
`mcp-ligand-preparer:stage2` (probe, 2026-12-02). The image-budget criterion therefore expects
**zero growth from dependencies**: any growth in `mcp-ligand-preparer` is code only, and the other
four images must not grow at all.

### Risks and open questions
| Risk | Mitigation |
|---|---|
| Ligand `ph` is applied by functional-group SMARTS and pKa tables, not by the local environment -- it is weaker evidence than the receptor's PROPKA titration | Say so plainly in `docs/DOCKING_PARAMETERS.md`, `docs/LIGAND_PREPARATION.md` and the contract, and name the method in every result, so nobody reads ligand `ph` as equivalent to the receptor's |
| The metal-ligated charge repair is a chemistry judgement: it moves the charge bookkeeping off the coordinating nitrogen, which is how the same component's July 2024 revision was written | Narrow by construction (finding 6), reported in `repairs` so it is never silent, asserted on a committed real input, and its output proven dockable with the real binary. A metal the list does not cover fails with a typed error rather than being mis-repaired |
| `precision=0.0` picks one state where the chemistry is genuinely ambiguous | The choice is dimorphite's most probable state, it is deterministic, and a close site is listed in `warnings`. An ensemble has no place in a contract promising one PDBQT per ligand id |
| Protonation changes every ligand's hydrogens, so affinities move again (CF-3) | `preparation_version` on the ligand side and the Comparison banner extended to it -- the same mechanism Stage 2 built, which is why extending it is a slice of this stage and not Future Work |
| The golden set is invariant-based, so a real regression in the floating-point geometry could pass | The invariants are the ones that decide docking (atom types, `TORSDOF`, the metal's type) plus the real-dock check; byte-exactness over an MMFF optimisation would be a promise this stage cannot keep across CPUs -- Stage 2's own risk row says as much about its byte-exact file |
| The chemistry-tier and GUI-tier acceptance checks could run only on the owner's host | The `chemistry` CI job already runs in `mcp-ligand-preparer` with a named file list, so adding this stage's files is a slice of it, not an afterthought (Q6) |

**Open questions:** none blocking approval.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/3/`
- Characterisation: needed — `tests/characterization/3/` over `ligand_preparer`, excluding the
  named defects
- Port contract suite: not needed
- Eval set: not needed

## Close report (2026-12-03)

**Delivered:** `prepare_ligands` stopped reporting refusals as successes. Meeko's
`(text, success, error)` triple is honoured, so a refused ligand fails with Meeko's own
message instead of being written as a 0-byte PDBQT and counted in `successful`; the
hand-written writer was deleted, because the real Moldina binary refuses its output outright;
and Open Babel is a labelled fallback that no longer re-protonates at a hard-coded pH. The
ligand `ph` is now really applied, by dimorphite-dl, to the bonding and charges only, so a
3D input keeps its heavy-atom coordinates — and metal-coordinated cofactors prepare, haem
included, with each repair named in `repairs`. Every result carries its provenance
(`preparation_version`, `charges`, `ph_applied`, `ph_method`, `repairs`, `warnings`,
`tool_versions`), a batch that lost a ligand reports `partial`, and `convert_docked_poses`
names the pose files it cannot read instead of dropping them silently. The Comparison view
warns on a ligand-preparation difference as it already did for the receptor, naming the side.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `1802 passed, 111 skipped,
52 deselected` · spec tests: acceptance 29 passed host-tier + 5 chemistry + 8 GUI + 10 docker
+ 2 real-dock, characterisation 36 passed, contract `tools/check_contracts.py` clean (schema,
3 producer examples, 2 consumer copies) · chemistry tier (`mcp-ligand-preparer:stage3`) 198
passed · GUI tier (`mcp-docking-ui:stage3`) 230 passed · lint `pre-commit run --all-files` all
6 hooks passed · architecture `lint-imports` 7 contracts kept, 0 broken (119 files, 496
dependencies) · ratchet unchanged, 106 → 106 ruff baseline and 7 → 7 import-linter ignores ·
`tools/ci_guard.py` clean. **Types: not run** — mypy is not installed on this host; it is
reporting-only until Stage 15 and the CI `types` job covers it.

Spec files unchanged since approval except the two recorded amendments:
`git log stage-3-start..HEAD -- tests/acceptance/3 tests/characterization/3
docs/stages/3/acceptance.md` lists only `674f8be` and `f06330f`, both `test(acceptance):`.

**Mutation testing:** `tools/mutate.sh --tag stage3` on the 4 host-testable of the 6 changed
source files → **777 mutants, 312 killed, 79 survived, 386 with no covering test** — 40% of all
mutants killed, or 80% of the 391 that any test reaches. The run
is host-tier-only with `tests/acceptance/` excluded, which shapes the result:

- **17 survivors killed by new tests** (`68ef58d`, `18b209a`), each verified dead by applying
  its mutation to a copy of the module: `batch_status`'s `total <= 0` guard (no test prepared
  a single ligand with `total=1`, the commonest batch there is); `skipped_pose_error`'s
  no-`output_path` message, which survived wholesale replacement because the assertion only
  looked for "no" and "path"; ten mutants of the ligand-side lookup in `job_comparator`
  (`ph_method` hard-wired to `None`, step and entry keys misspelled or case-changed), all ten
  of which the **frozen acceptance checks already caught** — verified by applying the
  mutation and watching `test_job_comparator.py` stay green while A-level
  `test_compare_jobs_distinguishes_runs_that_differ_only_in_ligand_preparation` fails, so
  these added unit coverage of defended behaviour rather than fixing a defect;
  `_ligand_side`'s `isinstance` guard and three mutants of the unnamed-`jobs` fallback in
  `ui/results.py`, one of which (`range(None)`) would have raised `TypeError` in production.
- **5 left, message text only, in pre-existing code**: `_load_results`'s
  `FileNotFoundError` string and four case/text mutants of `compare_jobs`' `ValueError("At
  least one job directory is required")`. The exception type and the raise are preserved;
  only the prose differs. Pinning exception wording was judged not worth a test.
- **57 left in `make_affinity_chart_figure`** (`ui/results.py`), a pre-existing Plotly
  function this stage did not touch: it needs plotly, which lives only in the UI image, so
  the host-tier mutation run reaches none of it. Same cause as the 386 "no covering test"
  mutants. Recorded as Future Work, not fixed here.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| Image contents depend on who checked the repo out: no eol policy on the paths images copy, and the working tree is itself mixed (21 of 55 text files CRLF, 34 LF). A fresh Windows checkout builds every image 1–3 kB larger | `.gitattributes`; `common/**`, `requirements/*.txt`, `services/**` | Built all six images from a `git worktree` at `stage-2-done`: each 1–3 kB larger than a main-tree build of the same commit, every difference localised by `docker history` to the `COPY` layers. `requirements/base.txt`: 0 CR bytes in the working tree, 768 in the worktree | Defer to its own `/approve-fix`: normalising re-renders 21 files outside this stage's scope **and changes the bytes of every image**, so EC12's recorded baselines move with it and the fix needs a rebuild of all six as verification | `.scratch/image-reproducibility/issues/01-image-input-line-endings.md` |
| Mutation testing cannot reach chemistry-, GUI- or plotly-dependent code: `tools/mutate.sh` runs the host tier only, so `chemistry.py`, the RDKit half of `ligand_preparer/__init__.py` and `ui/results.py`'s chart code are unmeasured (386 "no covering test" mutants, 57 surviving in one chart function) | `tools/mutate.sh`; `services/ligand_preparer/chemistry.py`, `ui/results.py` | The full run above: 386 of 777 mutants have no covering test, and `make_affinity_chart_figure` alone accounts for 57 survivors | Defer: a per-image mutation run (mutmut inside `mcp-ligand-preparer` / `mcp-docking-ui` against that tier's tests) is a tooling stage, not a defect | `docs/plan.md` Future Work (Stage 2's two existing rows updated in place, not duplicated) |
| `CLAUDE.md` gives the whole-stage secrets command as `gitleaks git --log-opts=…`, but the binary pre-commit pins only accepts `gitleaks detect --log-opts=…` | `CLAUDE.md`, Commands → Secrets scan | `gitleaks git` → `Error: unknown command "git" for "gitleaks"`; `gitleaks detect` ran and scanned 14 commits | Leave to the owner: CI may run a newer gitleaks (≥ 8.19) where `git` is correct, so the right fix is a version note rather than a replacement | `docs/plan.md` Future Work |
| `before.txt` and `docs/docking_platform.lnk` are untracked in the working tree and are not this stage's | repository root, `docs/` | `git status --porcelain` throughout the stage | Owner's call: commit or ignore them. Left untouched — they are not mine to delete | this row |

**3. Docs updated:** `docs/API.md` (what ligand `ph` does and its method; the provenance
fields in the response example; its error example reported `status: "ok"` with one ligand
failed, the very defect this stage removes, now `partial` with the error's `tool`),
`docs/DOCKING_PARAMETERS.md` (the ligand `ph` method and its measured effect; the Stage 2
claim that the ligand's `ph` "is a functional-group rule", written while it was applied by
nothing, corrected to name both methods), `docs/LIGAND_PREPARATION.md` (the pipeline as it now
is: the metal repair and the pH as steps 2 and 3, Open Babel without `-p`, the hand-written
writer described as what it was rather than offered as a third method, and the three "use
specialised tools for pH" passages removed), `docs/contracts/ligand-preparer.md` (**new**),
`contracts/ligand-preparer/` (**new**: schema + 3 real producer examples),
`tests/golden/3/REGENERATE.md` (**new**). Pre-existing drift fixed:
`docs/SERVICE_SELECTION_AND_DEPENDENCIES.md` showed both tools' outputs abbreviated with `...`
and none of the new fields. GLOSSARY: **Ligand preparation method** and **Ligand protonation**
added; **Preparation version** now says the two pipelines are versioned separately.

**4. Acceptance run sheet** (rows from `acceptance.md`, run by the agent first; the owner
repeats them):

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| 0 | Build the stage's images, never touching `:latest` | `./docker_build.sh --tag stage3` → all six images built; `:latest` untouched |
| 1 | green with 0 skipped | `198 passed` in `mcp-ligand-preparer:stage3` with `--fail-on-skip` |
| 2 | `status: "partial"`, `successful: 1`, `failed: 1`, an error naming `sodium_acetate` with its tool and reason, **no** `sodium_acetate.pdbqt` (or a non-empty one), and a HEM entry with `repairs: ["metal_ligated_charge"]`, `rotatable_bonds: 8`, `charges: "gasteiger"`, `ph_applied: true`, `ph_method: "dimorphite-dl"`, `preparation_version: 2`; the printed PDBQT head shows `ROOT`, a charge column that changes per atom, and an `Fe` type | All of it. `status: "partial"`, 1/1, error `tool: "rdkit"` with the 2-fragments reason; the output folder holds only `HEM_ideal.pdbqt` (4206 B), `HEM_ideal_prepared.pdb` (6867 B) and `preparation_meta.json` — **no file at all** for the refused salt; HEM entry exactly as expected; PDBQT has `ROOT`, `TORSDOF 8`, `FE1` typed `Fe`, and 17 distinct charge values (+0.008 … −0.550) |
| 3 | `2.0 True dimorphite-dl H: 18 charge: 0 TORSDOF: 5` and `7.4 True dimorphite-dl H: 17 charge: -1 TORSDOF: 4` | Both lines reproduced character for character |
| 4 | green, the host run with no guard section and `git status` unchanged | GUI `230 passed`; host `1802 passed, 111 skipped` with no guard section; `git status --porcelain` shows only the two pre-existing untracked files named in §2 |
| 5 | green | `10 passed, 4 skipped` at `DOCKING_IMAGE_TAG=stage3` |
| 6 | green: exit 0, at least one pose and no `PDBQT parsing error` | `2 passed` in `mcp-ligand-preparer:stage3` with the repo's Moldina binary |

Executable acceptance tests: `python3 -m pytest tests/acceptance/3 tests/characterization/3`
→ `29 passed, 6 skipped` (host tier; the skips are the chemistry/GUI modules that run in their
own images) · acceptance files unchanged since approval: **amended on 2026-12-02** (the
metal-ligand pH targets) **and 2026-12-03** (EC12's image baselines), both recorded above and
in `acceptance.md`.

**5. Real-data example:** `prepare_ligands` on sodium acetate and today's RCSB `HEM_ideal.sdf`
in one batch, in `mcp-ligand-preparer:stage3`:

```
{ "total": 2, "total_ligands": 1, "successful": 1, "failed": 1,
  "errors": [ { "ligand": "/workspace/tests/fixtures/sodium_acetate.sdf",
                "error": "the ligand is 2 fragments. Must have 1: a salt or counter-ion
                          pair has no single-molecule PDBQT; split it or give the
                          ion-free molecule",
                "tool": "rdkit" } ],
  "status": "partial", "preparation_version": 2 }
[ { "id": "HEM_ideal", "pdbqt_path": "/tmp/out/HEM_ideal.pdbqt",
    "checksum": "5cdba934487048859b2968d48ea9d072", "rotatable_bonds": 8,
    "conversion_method": "meeko", "preparation_version": 2, "charges": "gasteiger",
    "ph_applied": true, "ph_method": "dimorphite-dl",
    "repairs": [ "metal_ligated_charge" ], "warnings": [],
    "tool_versions": { "rdkit": "2026.09.1", "meeko": "0.8.0",
                       "dimorphite-dl": "2.1.0" },
    "preparation_params": { "ph": 7.4, "add_hydrogens": true,
                            "generate_3d": true, "optimize": true } } ]
FILES [('HEM_ideal.pdbqt', 4206), ('HEM_ideal_prepared.pdb', 6867),
       ('preparation_meta.json', 1212)]
REMARK SMILES C=CC1=C(C)C2=CC3=[N+]4C(=CC5=[N+]6C(=CC7=[N+]8C(=CC1=[N+]2[Fe@SP3]486)
              C(C)=C7C=C)C(C)=C5CCC(=O)[O-])C(CCC(=O)[O-])=C3C
ATOM      1  C1  UNL     1      -2.247   0.162   0.792  1.00  0.00    +0.158 C
TORSDOF 8
```

Both propionates are `[O-]` and the iron is `[Fe@SP3]`: the pH really ran, and the metal
survived it. The ionised haem docks — exit 0, no `PDBQT parsing error`.

**6. Secrets scan:** `gitleaks detect --log-opts="stage-3-start..HEAD"` (the pinned binary
rejects the `git` subcommand — see §2) → **14 commits scanned, no leaks found**. The pattern
sweep `git diff stage-3-start..HEAD | grep -nE 'key|token|secret|password|BEGIN .*PRIVATE
KEY|Authorization:|sk-|ghp_|glpat-|AKIA'` returned 20 hits, every one the English word "key"
(`sort_keys`, `keyword`, "the receptor's keys"). `.gitignore` covers `.env`, `.env.*`,
`*.key` and `.claude/settings.local.json`.

**7. Commits in this stage:**
```
18b209a test: kill thirteen more mutants the close run found
68ef58d test(ui): kill the four mutants the close run found
c791f20 docs: the ligand result fields in the service reference
c36a7fc docs(plan): approve stage 3
5b43730 docs(issues): image contents depend on who checked the repo out
f06330f test(acceptance): amend stage 3
1bd299b test(golden): the measured ligand targets, at both pinned pH values
30aeb83 docs: the ligand pipeline as it now is, and its CI legs
3e22d98 docs(contracts): the ligand-preparer result contract, v1
71d5a46 feat(ui): the Comparison view warns on a ligand-preparation difference
fb5d4d2 fix(ligand-preparer)!: the MCP tools declare the fields they now return
c2e5dc4 fix(ligand-preparer): a skipped pose file is reported, and its temp file removed
a8aeaf2 docs(plan): approve stage 3
674f8be test(acceptance): amend stage 3
7b440b2 fix(ligand-preparer)!: a refused ligand fails instead of being written as 0 bytes
2f7aa14 feat(ligand-preparer): the metal-charge repair and the pH protonation
0cc2c99 feat(ligand-preparer): a pure batch-status rule that cannot call 9-of-10-failed ok
```
Status: AWAITING ACCEPTANCE

## Acceptance findings

## Delivered
The ligand pipeline reports what it really did. A refused ligand fails with the refusing
tool's own message instead of being written as a 0-byte PDBQT and counted as prepared; the
hand-written PDBQT writer was deleted, because the real docking binary refuses its output
with `PDBQT parsing error: Unknown or inappropriate tag found in flex residue or ligand`
while the service called it a success. Open Babel remains as a labelled fallback carrying its
reason, with its hard-coded `-p 7.4` removed so it can no longer overwrite the protonation
that was already decided. With neither converter available a ligand fails, because there is
no third converter.

The `ph` parameter, previously applied by nothing at all, is applied by dimorphite-dl to the
bonding and formal charges only: a 3D input keeps its heavy-atom coordinates, so a pose stays
comparable with its input geometry. Ibuprofen at pH 2.0 and pH 7.4 differs in hydrogen count
and net formal charge; haem's two propionic acid groups ionise at physiological pH, which is
why its `TORSDOF` is 8 there and 10 at pH 2.0. `add_hydrogens: false` suppresses the step and
the result then says `ph_applied: false` with a reason, claiming no method it did not use.

Metal-coordinated cofactors prepare. A negatively charged N, O or S that coordinates one of
Fe, Zn, Mg, Mn, Cu, Co, Ni or Ca is neutralised — the shape RCSB writes for haem, which
RDKit's valence model rejects and which made Meeko 0.8 raise a bare `UnboundLocalError` — and
every repair is named in `repairs`. The rule is narrow enough that a counter-ion salt still
fails, since a salt has no single-molecule PDBQT.

Every result now carries its provenance: `preparation_version`, `charges`, `ph_applied`,
`ph_method`, `repairs`, `warnings`, `tool_versions`, and `fallback_reason` when a fallback
ran. `rotatable_bonds` is `null` with a warning when the written PDBQT carries no `TORSDOF`,
never a silent `0`, while a genuinely rigid ligand's real `TORSDOF 0` stays `0`. A batch that
lost a ligand or took the fallback reports `partial`; an empty request reports `failed` with a
reason rather than an exception. `convert_docked_poses` gained the same status rule, names
every pose file it cannot read, and no longer leaks the descriptor or leaves a `tmp*.sdf`
behind when a MOL2 conversion is refused.

The Comparison view warns when runs differ in ligand preparation as it already did for the
receptor, naming which side differs, because this stage changed ligand protonation and two
runs at different pH values docked different molecules. The service's MCP tools declare the
fields they return, the result contract exists as a schema with three real producer examples,
and the three documents that described a pipeline with no applied pH describe the one that
now runs.
