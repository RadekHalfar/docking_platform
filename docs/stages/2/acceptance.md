# Stage 2 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 2`.

Executable checks live in `tests/acceptance/2/` (all marked `acceptance`; the image-budget
ones also carry `docker`). Four tiers, because the receptor pipeline lives in one image and
the Comparison view in another:

- host tier (the default run): `python3 -m pytest tests/acceptance/2 -p no:cacheprovider`
- chemistry tier — the receptor itself, needs pdb2pqr and PROPKA, so the **protein**-preparer
  image, after `./docker_build.sh --tag <tag>`:
  `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace mcp-protein-preparer:<tag> python -m pytest tests/acceptance/2/test_stage2_receptor_chemistry.py tests/characterization/2 -p no:cacheprovider --fail-on-skip`
  (≈30 s: five real 6LU7 runs at ≈4.5 s each. Named file by file because the image carries
  no `jsonschema`, so the host-tier contract module in the same folder cannot import there)
- GUI tier — the Comparison banner:
  `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest -c ui_nice/pytest.ini tests/acceptance/2/test_stage2_comparison_warning.py -p no:cacheprovider --fail-on-skip`
- docker tier — the image budget:
  `DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/2 -m docker -p no:cacheprovider`

CI additions the stage has to make for these to run there — themselves checked, by A26: a
**protein**-preparer leg running the receptor and characterisation checks (today's
`chemistry` leg is `mcp-ligand-preparer`, which has no pdb2pqr), and
`tests/acceptance/2/test_stage2_comparison_warning.py` in the `gui-tier` job's file list.
`tests/characterization/2` needs no leg of its own: it uses RDKit and gemmi only, so the
existing chemistry leg can run it too.

File names below are relative to `tests/acceptance/2/`; `C` =
`test_stage2_receptor_chemistry.py`, `V` = `test_stage2_version_reporting.py`,
`D` = `test_stage2_docs_and_contract.py`, `G` = `test_stage2_comparison_warning.py`,
`I` = `test_stage2_images.py`.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 "A prepared receptor PDBQT from a real structure (6LU7) has non-zero, non-uniform partial charges … 121 distinct charge values in [-0.549, +0.345]" | `C::test_receptor_charges_are_non_zero_and_non_uniform` | 6LU7 at the default pH 7.4: the charge column (`line[70:76]`) holds 121 distinct values, min `-0.549`, max `+0.345`, not every atom `+0.000`; the entry reports `charges: "amber"` |
| A2 | EC1 "… no blanket `HD`/`NA`/`C` typing … 2918 atoms, types `{C: 1300, HD: 529, OA: 449, N: 398, A: 213, SA: 22, NA: 7}`" and the named negatives "zero atoms typed `A`" / "backbone amide N typed `NA`" | `C::test_receptor_atom_types_are_the_measured_target_with_no_blanket_typing` | 2918 atom lines; the type histogram is exactly the measured one; the three independently defined counts are `initial_atoms == 2500`, `final_atoms == 2918`, `atoms_removed == 113` (84 waters + 29 inhibitor atoms) — **no subtraction is asserted**, as the design requires; `A` > 0; every atom named `N` is typed `N` (309 of them, none `NA`); every `HD` is a hydrogen and `HD` (529) is far below the structure's 2339 hydrogens; neither the atom count nor the histogram is the pre-stage one |
| A3 | EC1 "… and types Meeko's own receptor reader accepts" | `C::test_meekos_own_receptor_reader_accepts_the_output` | `PDBQTReceptor(<receptor string>)` parses and reports 2918 atoms |
| A4 | EC1 "The golden set is `tests/golden/2/`: the committed real input `6LU7.cif`, the expected `6LU7.receptor.pdbqt`, a `versions.json` …, a `summary.json` with at least `atoms` and `atom_types` …, and a `REGENERATE.md` recording the exact command that reproduces the set" | `C::test_the_receptor_is_byte_identical_to_the_golden_file`, `C::test_the_golden_file_itself_carries_the_measured_shape`, `D::test_the_whole_golden_set_is_committed`, `D::test_the_golden_set_is_kept_at_lf`, `D::test_regenerate_md_records_the_exact_reproduction_command` | The produced PDBQT equals `tests/golden/2/6LU7.receptor.pdbqt` byte for byte (233 440 bytes); the committed golden file alone carries 2918 atoms, the type histogram and 121 charge values, and `summary.json` records `atoms` and `atom_types` agreeing with it; all five files are tracked by git (`cache/` is ignored, so CI cannot read the owner's copy); `.gitattributes` keeps them at LF and `git ls-files --eol` shows no `w/crlf`; `REGENERATE.md` names `docker run`, `mcp-protein-preparer`, both filenames and `versions.json` |
| A5 | EC1 "today's broken output kept in the test as the regression it must never return to" | `C::test_receptor_charges_are_non_zero_and_non_uniform`, `C::test_receptor_atom_types_are_the_measured_target_with_no_blanket_typing` (the pre-stage constants in `stage2_support.py`) | The pre-stage shape — 4798 atoms, one charge value `+0.000` for every atom, types `{NA: 408, C: 1534, OA: 452, SA: 22, HD: 2382}`, no `A` — fails every one of those assertions |
| A6 | EC2 "runs on 6LU7 at pH 5.0 and 8.0 differ in hydrogen count on … His172 … which carries `HE2` at pH 5.0 and not at pH 8.0 … and in total hydrogen count (2345 at pH 5.0, 2339 at pH 8.0). Both counts are observed on `pdb_path` …, **not** on the receptor PDBQT, which keeps only the polar hydrogens … (535 at pH 5.0, 529 at pH 8.0)" | `C::test_ph_changes_the_protonation_of_his172_and_the_total_hydrogen_count` | Chain A residue 172 is `HIS`; its atom names include `HE2` at pH 5.0 and do not at pH 8.0; `pdb_path` holds 2345 hydrogens at pH 5.0 and 2339 at pH 8.0; the two receptor PDBQTs differ and their `HD` counts are exactly 535 and 529 |
| A6b | EC2 "The pair must stay 5.0 against 8.0: pH 7.4 and pH 8.0 produce byte-identical output, so a 7.4-against-8.0 comparison would prove nothing" | `C::test_the_ph_pair_has_to_be_five_against_eight` | The pH 7.4 and pH 8.0 receptors are byte-identical and both prepared PDBs hold 2339 hydrogens — so switching the pair to 7.4/8.0 would make A6 vacuous, and this check says so out loud |
| A7 | EC2 "The result reports `ph_applied: true` naming the method"; EC4's status rule; EC5 "Every `prepare_proteins` result … records `preparation_version`" | `C::test_every_result_names_the_method_that_really_ran` | For the pH 7.4 and pH 5.0 runs: batch `status: "ok"` (every receptor came through `meeko_polymer`), `conversion_method: "meeko_polymer"`, `ph_applied: true`, `ph_method: "propka"`, `charges: "amber"`, `preparation_version: 2` on the entry and on the batch, a `warnings` list, `tool_versions` for all five packages, and no `fallback_reason` |
| A8 | EC2 "When the fallback runs instead, the result reports `charges: "none"` and `ph_applied: false` and claims no method it did not use"; EC4 "A receptor that fell back to the hand-written writer forces the batch to `status: "partial"`" | `C::test_the_labelled_fallback_claims_no_method_it_did_not_use` | `tests/fixtures/mini_protein.pdb` (pdb2pqr exits 1): batch `status: "partial"`, entry `charges: "none"`, `ph_applied: false`, `ph_method: null`, `conversion_method: "manual_rigid"`, a non-empty `fallback_reason`, `preparation_version: 2`. A refusal instead is accepted only when the batch is `failed` and the protein is named in `errors` |
| A9 | EC3 "`a/1abc.pdb` + `b/1abc.pdb` (and `.pdb` + `.cif` of the same stem) either both produce distinct outputs or fail naming the collision; neither silently overwrites the other" | `C::test_the_same_stem_never_silently_overwrites[two-directories-same-extension]`, `[pdb-and-cif-of-the-same-stem]` | Both entries exist with distinct `pdbqt_path` **and** distinct `pdb_path`, both files present; or fewer than two entries, the batch not `ok`, and the collision named (`1abc` or "collision") in `errors`. Both inputs hold the same real structure on purpose, so a silent overwrite cannot hide behind equal checksums |
| A10 | EC4 "A structure-reading or charge-assignment failure produces either a typed failure in `errors` or a labelled fallback entry with a non-empty `fallback_reason`, never a silent default" | `C::test_a_structure_reading_or_charge_failure_is_never_a_silent_default`, `C::test_every_reported_success_has_a_receptor_a_reader_could_use` | A one-residue structure whose N has six neighbours (RDKit: "Explicit valence for atom # 0 N, 6, is greater than permitted", swallowed today) gives a non-`ok` batch: either `failed` with the protein named in `errors`, or `partial` with an entry carrying `charges: "none"`, `ph_applied: false`, `ph_method: null` and a non-empty `warnings`/`fallback_reason`. Every entry reported as a success has a non-empty PDBQT with at least one atom line and an existing `pdb_path` |
| A11 | EC4 "a batch where 9 of 10 proteins failed does not report `status: ok`" | `C::test_a_batch_where_nine_of_ten_failed_is_not_ok`, `C::test_every_protein_failing_is_failed_and_an_empty_batch_is_an_error` | 1 real + 9 missing → `status: "partial"`, `successful: 1`, `failed: 9`, `total: 10`, 9 errors; all failing → `status: "failed"`; `protein_paths=[]` → `ValueError`, or a non-`ok` status with a named error (never `ok` on zero work) |
| A12 | EC5 "Every … saved bundle records `preparation_version`" | `V::test_a_saved_bundle_records_the_preparation_version`, `V::test_a_bundle_from_a_pre_stage_job_never_claims_the_new_version` | A bundle saved from a job whose `workflow_results.json` carries `preparation_version: 2` has `preparation_version: 2` in `metadata.json`; one saved from a real pre-fix job (`conversion_method: "manual_rigid"`, no version key) records `None` or `1`, never `2` |
| A13 | EC5 "the Comparison view warns when rows come from different versions" — the data | `V::test_compare_jobs_names_each_jobs_preparation`, `V::test_compare_jobs_of_two_version_two_runs_is_uniform`, `V::test_compare_jobs_tolerates_a_job_with_no_prepare_protein_step` | `compare_jobs` returns one `preparation` entry per job, aligned with `jobs`: `{"version": 2, "method": "meeko_polymer", "charges": "amber"}` for a new run, `version` `None`/`1` with `method: "manual_rigid"` for a pre-stage run, and the two differ; two version-2 runs give equal entries; a results file with no `prepare_protein` step still compares, with the affinity table unaffected |
| A14 | EC5 "… (shown in a GUI-tier test)" | `G::test_the_banner_warns_when_rows_come_from_different_preparation_versions`, `G::test_a_comparison_that_is_not_mixed_shows_no_warning[*]`, `G::test_the_banner_escapes_what_it_shows`, `G::test_the_comparison_warning_is_visible_in_the_gui`, `G::test_no_warning_is_mounted_for_a_uniform_comparison` | Mixed preparation → the HTML names the preparation and warns; uniform, both-pre-stage and no-preparation-data comparisons contain none of "warn/⚠/not comparable/differ(ent)" and still render the table; a `method` holding `<script>` is escaped. In the running GUI, `compare-version-warning` is mounted and visible beside `compare-table` for a mixed comparison, and absent for a uniform one |
| A15 | EC6 "Characterisation tests written before the stage cover the rest of `protein_preparer` and stay green" | `V::test_the_characterisation_set_for_this_stage_exists`; Manual: the host and chemistry runs below | `tests/characterization/2/` holds test modules naming both `protein_preparer` and `pdb_geometry`. The two runs are green: 27 host tests and 57 in the chemistry image (measured on today's code) |
| A15b | The spec tests are the owner's contract, "written by the acceptance-author only, frozen at approval, changed only after the owner types `/amend-acceptance`" | `V::test_only_an_amendment_may_change_the_spec_tests_while_the_stage_builds` | Once `stage-2-start` is tagged: **every** commit in `stage-2-start..HEAD` that touched `tests/acceptance/2`, `tests/characterization/2` or this file has a subject matching `test(acceptance)!?:`, and `git status --porcelain` over those paths is empty. A builder's `fix:`/`feat:`/`refactor:` commit touching them fails the check, and so does an uncommitted edit or a new untracked file in those folders — including one stacked under a later amendment, because the whole range is checked, not only the newest commit |
| A16 | EC7 "The exact versions of meeko, rdkit, gemmi, pdb2pqr and propka that produced the golden file are recorded beside it, and they are the versions Stage 1's per-service pins install" (CF-12) | `D::test_the_golden_sets_versions_are_the_versions_stage_1_pins_install`, `C::test_the_installed_versions_are_the_versions_recorded_beside_the_golden_file` | `tests/golden/2/versions.json` names all five tools; each version equals the pin in `requirements/chemistry.in` / `requirements/protein-preparer.in` **and** in the hashed `requirements/protein-preparer.txt` (meeko 0.8.0, rdkit 2026.9.1, gemmi 0.7.5, pdb2pqr 3.8.0, propka 3.5.1, compared PEP 440-style so `2026.09.1` matches `2026.9.1`); inside the image the installed versions and the result's `tool_versions` equal the recorded ones |
| A17 | EC8 "`rcsb-downloader`, `moldina-runner` and the UI image do not grow at all (sizes compared before and after; growth of those three fails this criterion)" (CF-5) | `I::test_the_three_non_chemistry_images_do_not_grow[mcp-rcsb-downloader,mcp-moldina-runner,mcp-docking-ui]` (docker) | `docker image inspect --format {{.Size}}` of each at the stage tag is ≤ its `stage1` size (1 484 523 104 / 1 503 542 766 / 1 759 059 288 bytes) |
| A18 | EC8 "`mcp-protein-preparer` is no larger than **1 960 000 000** bytes … and its `pip freeze` is unchanged against `:stage1`" | `I::test_the_protein_preparer_adds_no_dependency`, `I::test_the_protein_preparer_stays_under_its_stated_ceiling` (docker) | `pip freeze` inside `mcp-protein-preparer:<tag>` adds no package and changes no version of a package present in both, against `:stage1` (removed packages are allowed: later stages slim the runtime images); `docker image inspect --format {{.Size}}` ≤ 1 960 000 000 (baseline 1 948 202 734) |
| A19 | EC9 "The `prepare_proteins` result-field section of `docs/contracts/protein-preparer.md` is written in this stage (`charges`, `ph_applied`, `preparation_version`) with one real example" (CF-6) | `D::test_the_protein_preparer_schema_describes_the_new_result_fields`, `D::test_a_real_producer_example_validates_against_the_schema`, `D::test_the_contract_checker_passes_on_this_repository`, `D::test_the_human_contract_page_documents_the_result_fields_with_a_real_example`, `V::test_the_mcp_tool_declares_what_prepare_proteins_returns` | `contracts/protein-preparer/protein-preparer.v1.schema.json` is a valid Draft 2020-12 schema naming `charges`, `ph_applied`, `preparation_version`, `conversion_method`, `ph_method`, `dropped_residues` and the `partial` status; every producer example validates against it and together they show `meeko_polymer`, `amber` and `preparation_version: 2`; `python3 tools/check_contracts.py` exits 0; `docs/contracts/protein-preparer.md` names the three fields, both conversion methods and a real 6LU7 JSON example, with no template placeholder; `server.py` registers the tool with a `returns=` map naming the new fields |
| A20 | EC10 "`docs/API.md` and `docs/DOCKING_PARAMETERS.md` describe what `ph` now does" (R0-9) | `D::test_api_doc_describes_the_receptor_pipeline_and_what_ph_does`, `D::test_docking_parameters_doc_no_longer_defers_ph_to_the_ligand_section`, `D::test_no_preparation_doc_still_claims_the_receptor_has_no_charges` | API.md's `prepare_proteins` section names pdb2pqr and PROPKA, no longer says "charges written as 0.000", has a `ph` row saying what pH does, and a response example with `preparation_version`; DOCKING_PARAMETERS.md's receptor `ph` section no longer says "Same as ligand preparation" and names the titration method; in API.md, DOCKING_PARAMETERS.md and PROTEIN_PREPARATION.md, every line that still mentions a `0.000` charge names the fallback |
| A21 | EC11 "the result lists `dropped_residues`, and a non-empty `keep_residues` produces a warning that it was not honoured" | `C::test_dropped_non_standard_residues_are_listed`, `C::test_keep_residues_that_cannot_be_honoured_produces_a_warning` | For 6LU7, `dropped_residues == ["010", "02J", "PJE"]` and none of those residue names appears in the receptor; with `keep_residues=["PJE", "HEM"]` the entry carries a warning naming `keep_residues` (or "not honoured"/"not kept") and `PJE`, and `preparation_params.keep_residues` still echoes the request |
| A22 | Q1 Scientific integrity: "the receptor PDBQT carries real AutoDock atom types and partial charges"; "a parameter that is not applied says so in the result"; "No tool reports success for output its own validator would reject" | A1–A3, A6–A8, A10, A20 | as above |
| A23 | CF-3 "a silent comparison across preparation versions is a new scientific defect" | A7, A12, A13, A14, and `V::test_the_glossary_defines_the_stages_two_new_terms` (GLOSSARY defines **Preparation version** and **Receptor preparation method**) | as above |
| A24 | CF-5 image budget, CF-12 pinned versions | A16–A18 | as above |
| A25 | Q6 "The default `pytest` invocation opens no socket and writes no repo state" | Manual: the host run below | `python3 -m pytest -p no:cacheprovider` ends with no "test-suite guards" section and `git status --porcelain` unchanged; every acceptance and characterisation test writes only to `tmp_path` |
| A26 | The stage's Files table and its risk row: "a check that never runs in CI is not a check" (Q6) — the `mcp-protein-preparer` CI leg and the `gui-tier` entry | `D::test_a_protein_preparer_ci_leg_runs_the_receptor_and_characterisation_checks`, `D::test_the_gui_tier_job_runs_this_stages_comparison_warning_checks` | A job in `.github/workflows/tests.yml` runs pytest in an `mcp-protein-preparer` image it builds, naming `tests/acceptance/2/test_stage2_receptor_chemistry.py` and `tests/characterization/2`, with `--fail-on-skip`; the `gui-tier` job's commands name `tests/acceptance/2/test_stage2_comparison_warning.py` and carry `--fail-on-skip` |

## Real-data run (performed by the owner)

```
# 0. Build the stage's images (never touching :latest)
./docker_build.sh --tag stage2

# 1. The receptor, on the real 6LU7 mmCIF, in the image that owns the pipeline
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-protein-preparer:stage2 python -m pytest \
  tests/acceptance/2/test_stage2_receptor_chemistry.py tests/characterization/2 \
  -p no:cacheprovider --fail-on-skip

# 2. The real-data example by hand: prepare 6LU7 at pH 7.4 and look at the result
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-protein-preparer:stage2 python -c "
import json
from services.protein_preparer import ProteinPreparer
r = ProteinPreparer().prepare_proteins(['/workspace/tests/golden/2/6LU7.cif'], '/tmp/out')
print(json.dumps(r['prepared_proteins'][0], indent=1))
print(open('/tmp/out/6LU7.pdbqt').read()[:300])
"

# 3. The atom types of the new receptor, to compare with the pre-stage ones
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  mcp-protein-preparer:stage2 sh -c \
  "cut -c78- /workspace/tests/golden/2/6LU7.receptor.pdbqt | sort | uniq -c | sort -rn"

# 4. The GUI banner and the host tier
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-docking-ui:stage2 \
  python -m pytest -c ui_nice/pytest.ini \
  tests/acceptance/2/test_stage2_comparison_warning.py -p no:cacheprovider --fail-on-skip
python3 -m pytest -p no:cacheprovider
git status --porcelain

# 5. The image budget
DOCKING_IMAGE_TAG=stage2 python3 -m pytest tests/acceptance/2 -m docker -p no:cacheprovider

# 6. That Moldina can really read the new receptor (the existing docker-tier integration)
DOCKING_IMAGE_TAG=stage2 python3 -m pytest tests/test_docker_integration.py -m docker -p no:cacheprovider
```

Expected: step 1 green with 0 skipped. Step 2 prints a result naming
`conversion_method: "meeko_polymer"`, `charges: "amber"`, `ph_applied: true`,
`ph_method: "propka"`, `preparation_version: 2`,
`dropped_residues: ["010", "02J", "PJE"]` and `final_atoms: 2918`, and the first PDBQT lines
show a charge column that changes per atom (`+0.276`, `-0.272`, `+0.291`, …) instead of
`+0.000`. Step 3 prints `1300 C`, `529 HD`, `449 OA`, `398 N`, `213 A`, `22 SA`, `7 NA` —
compare with the pre-stage `2382 HD`, `1534 C`, `452 OA`, `408 NA`, `22 SA` and no `A`.
Step 4 green, the host run with no guard section and `git status` unchanged. Steps 5 and 6
green.

## Negative and edge cases

- Every charge `+0.000`, zero atoms typed `A`, backbone amide N typed `NA`, 4798 atoms: the
  pre-stage shape, each of which fails A1/A2/A5.
- The fallback claiming `charges: "amber"`, `ph_applied: true` or a `ph_method` it did not
  run → A8/A10 fail. The fallback is a *labelled* outcome, so its batch status is the
  implementation's choice; its labels are not.
- `a/1abc.pdb` + `b/1abc.pdb` with identical content → distinct output paths or a named
  collision (A9); equal checksums cannot hide an overwrite.
- `.pdb` + `.cif` of one stem → same rule (A9).
- 10 proteins, 9 failing → `partial`; all failing → `failed`; `protein_paths=[]` → an error,
  never `ok` on zero work (A11).
- A structure RDKit cannot sanitize → named in `errors` or labelled with warnings (A10).
- A job with no `prepare_protein` step at all, and a comparison dict with no `preparation`
  key → no exception and no warning banner (A13/A14).
- A pre-stage bundle → never labelled version 2 (A12).
- Two version-2 runs, two pre-stage runs → no banner (A14), so the warning cannot fire on
  every comparison.
- A `method` string from a job folder containing `<script>` → escaped (A14).
- `keep_residues` naming a residue that is dropped anyway (`PJE`) and one that is not there
  (`HEM`) → a warning naming what was not kept (A21).
- A golden file checked out with CRLF → caught by A4's `.gitattributes` and
  `git ls-files --eol` check rather than by a confusing byte diff.
- A version pin changed without regenerating the golden file → A16 fails naming the tool.

## Not covered

- **Whether the affinities are right.** This stage proves the receptor's charges and atom
  types, not that docking against it scores correctly; that is Stage 5's redocking
  (2.0 Å RMSD on 6LU7, 1HSG, 3PTB). Note the design's scoring-honesty paragraph: Vina
  ignores the charge column, so the affinity change comes from the atom types.
- **Whether PROPKA's prediction is correct chemistry.** A6 proves `ph` reaches the output and
  changes His172 and the hydrogen total; it says nothing about the predicted pKa being right.
- **Determinism beyond this host and image.** The byte-exact comparison (A4) was verified on
  x86-64 with the pinned versions. A different CPU or BLAS build could differ; the
  invariants (A1–A3, A6) would still hold, and the design's risk row says a pin change
  regenerates the golden file in its own commit.
- **A charge-assignment failure inside the primary path.** pdb2pqr → Meeko `Polymer` never
  calls `Chem.SanitizeMol`, so no input file can make the primary path fail that way; A10
  reaches the honesty requirement through the structure-reading failure, the labelled
  fallback and the batch-status rule instead.
- **Cofactor-bearing receptors** (HEM, NAD, ATP, metal sites, alternate states,
  non-standard residues needing Meeko templates): out of scope by the stage's own Scope and
  the owner's 2026-12-02 decision; A21 proves only that the loss is reported.
- **`keep_residues` actually keeping a cofactor** — by design it cannot on the trustworthy
  path; only the warning is checked.
- **The 51 atoms whose charge really is 0.000** (of 2918, measured): A1 checks the spread
  and that `+0.000` is not the only value, not that every atom is charged.
- **`Polymer.to_pdb()`'s absolute atom count** (4728 at pH 7.4 and 8.0, 4734 at pH 5.0, the
  same by either input route). A6 pins the hydrogen totals, which is what EC2 promises; the
  total is left free so a correct implementation cannot fail on it.
- **The three atom counts' arithmetic.** A2 pins each count independently (2500 / 2918 /
  113) because the design states they have no arithmetic relation.
- **The batch `status` is not the characterisation set's subject.** EC4's status rule is new
  behaviour, owned by A7, A8, A10 and A11. `tests/characterization/2` pins only the
  per-protein counts, the naming and the `errors` entries — every structure it builds is
  small enough that pdb2pqr refuses it, so after the stage they all take the labelled
  fallback and their batches read `"partial"`.
- **The MCP transport.** A19 reads the `returns=` map out of `server.py`; that the running
  service reports it over JSON-RPC is `tests/test_mcp_contract.py`'s job.
- **That Moldina can read the new receptor**: step 6 of the real-data run
  (`tests/test_docker_integration.py`, docker tier), not an acceptance test of this stage.
- **Runtime budget.** The ≈4.5 s per receptor is recorded in the design, not asserted; only
  the 60 s timeout in `tests/test_docker_integration.py` would catch a regression.
- **The docker-tier checks are not run in CI** (plan deviation 2); they run at close on this
  host. A26 checks that the *other* three tiers do have a CI leg.
- **The image-size ceiling is a ceiling, not a measurement of what the stage added.** A18
  fails on growth past 1 960 000 000 bytes; 11.8 MB of code growth below it passes silently.

## Gaps in the stage design

None open. The five the author raised at planning — EC8's missing growth number, the
git-ignored real-data input, `summary.json`'s undefined shape, the missing CI legs, and the
`.gitattributes` rule the byte-exact golden file needs — are all answered in the stage file
(2026-12-02), and these checks point at the answers. Two further corrections the author
could not reproduce are also fixed there: the "4728 against 4731" route difference (both
routes give 4728) and the example's `initial_atoms: 4797` (the input reads as 2500).

Where a check is narrower than the criterion's words, it says so in its own docstring: A10
(no input can make the primary path fail at charge assignment) and A6 (the hydrogen totals
live on `pdb_path`, which the criterion now states).
