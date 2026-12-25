# Stage 3 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 3`.

**Amended 2026-12-02 (`/amend-acceptance 3`) — EC7's metal-ligand numbers.** The frozen A14
required `{C: 34, N: 4, Fe: 1, OA: 4, HD: 2}` with `TORSDOF 10` from a run at the default
pH 7.4. Those are the **pH-not-applied** numbers: at pH 7.4 dimorphite-DL ionises haem's two
propionic acid groups — correctly, that is how haem exists at physiological pH — which takes
their two `HD` hydroxyl hydrogens and the two O–H torsions with them. No implementation could
satisfy both A14 and EC6, which requires pH to be applied. The numbers came from a design
probe that ran the metal repair but not the pipeline's own protonation step, and the author
took them from the stage file as written. The stage file now pins both pH values, and A14
follows it: the pH-7.4 state is the target of the default run, the pH-2.0 state is a second
case, and A14b pins the pH-not-applied state under its own name so it can never again be read
as the pH-7.4 target. The metal check is now a pH check as well — strictly better evidence
than the frozen version, because it proves the requested pH reaches a real cofactor and not
only ibuprofen. Re-measured in `mcp-ligand-preparer:stage2` against the committed
implementation (2026-12-02):

| Run | Atom types | `TORSDOF` | `ph_applied` |
|---|---|---|---|
| default (pH 7.4) | `{C: 34, N: 4, Fe: 1, OA: 4}` | 8 | true |
| `ph=7.4` | `{C: 34, N: 4, Fe: 1, OA: 4}` | 8 | true |
| `ph=5.0` | `{C: 34, N: 4, Fe: 1, OA: 4}` | 8 | true |
| `ph=2.0` | `{C: 34, N: 4, Fe: 1, OA: 4, HD: 2}` | 10 | true |
| `ph=7.4, add_hydrogens=False` | `{C: 34, N: 4, Fe: 1, OA: 4, HD: 2}` | 10 | false |

The ionised haem still docks: at EC7's recorded box the author measured `status: "ok"`,
7 poses, best −5.302 kcal/mol and no `PDBQT parsing error` (A17, which asserts no number).
Nothing else changed: A1–A13, A15–A36 are the frozen checks, and no check was weakened.

**Amended 2026-12-03 (`/amend-acceptance 3`) — EC12's four "do not grow at all" baselines.**
The frozen numbers were the sizes of the `mcp-*:stage2` images on the owner's host, and all
four were **161 bytes too low**, so `I::test_the_four_other_images_do_not_grow_at_all` failed
for all four by exactly +161. The fault was in the measurement, not in the code: the `:stage2`
images were built at 13:36 +0100 on 2026-12-02, five minutes *before* commit `6327331` ("ship
no bytecode in images ...") last changed `common/` — a **Stage 2** commit, and `stage-2-done`
was only tagged at 14:13. Every image gets `common/` through `mcp-docking-base`, so each
`:stage2` image was one commit behind its own source. Verified, 2026-12-03:

| Evidence | Measurement |
|---|---|
| Where the 161 bytes are | the base's `COPY common/ /app/common/` layer: 50.3 kB at `:stage2`, 50.5 kB at `:stage3`. `docker history` shows every other layer — the 1.33 GB apt layer and the 36.1 MB pip layer included — at an identical size in both builds |
| That the delta is inherited, not this stage's | `mcp-docking-base`, which no Stage 3 change goes near, grew by the same 161 bytes (1 484 423 389 → 1 484 423 550) |
| That the `:stage3` sizes are a sound `stage-2-done` baseline | all nine repository paths the four images copy are the **same git object** at `stage-2-done` and at `HEAD` (`common/` `95b7bcbe`, `requirements/base.txt` `12c0b162`, `Moldina/moldina`, `services/__init__.py`, the three service packages, `requirements/protein-preparer.txt`, `requirements/ui.txt`), and `git log stage-3-start..HEAD` over them is empty |
| Each image's own layers | identical across the two builds once the shared base is subtracted: 463 721 714 / 19 562 / 19 018 972 / 274 576 842 bytes |

So the four baselines are now the `stage-2-done` sizes, measured from the `:stage3` build of
the same source: `mcp-protein-preparer` 1 948 145 264, `mcp-rcsb-downloader` 1 484 443 112,
`mcp-moldina-runner` 1 503 442 522, `mcp-docking-ui` 1 759 000 392. Nothing was weakened: the
comparison is still `after <= before`, and one byte of growth still fails all four (checked by
running the test with the baselines lowered by one byte). Two host-tier checks were **added**
so a stale baseline cannot pass as a code defect again (A27c), and a fourth docker check
measures the same four against the base image they are built `FROM`, which charges each one
only for its own layers. `LIGAND_PREPARER_BASELINE_BYTES` carried the same 161 bytes and is
now the like-for-like figure 1 946 135 551 (the measured `:stage2` size plus the inherited
delta); it is context for the ceiling and nothing asserts it. The ceiling itself —
1 958 000 000 bytes, the owner's stated budget — is untouched, and `:stage3` measures
1 946 156 066, so this stage's own code adds 20 515 bytes and keeps ~11.8 MB of headroom.
A1–A26b, A27b and A28–A36 are unchanged.

Re-measuring the baselines by building from a `git worktree` at `stage-2-done` does **not**
work on this host and was discarded: `core.autocrlf=true` checks the fresh tree out with CRLF
(`requirements/base.txt`: 0 CR bytes in the main working tree, 768 in the worktree), which
inflates every `COPY` layer and makes those images 1–3 kB *larger* than either real build.

**Amended 2026-12-03 (`/amend-acceptance 3`, review R1 rows R1-33 and R1-18) — where A27c's
host checks end, and what the provided-PDBQT characterisation observes.**

- *R1-33.* A27c's two host-tier checks compared `stage-2-done` with `HEAD` and read
  `git log stage-3-start..HEAD`, so after the stage was accepted any later work item's commit
  to `common/` or `services/protein_preparer/` (R1's `66baa66` and `1b1a055`) failed the host
  tier although EC12 judges only what **this stage** did. Both now end at the stage's end
  revision: `stage-3-done` when that tag exists (`c1713d2`), `HEAD` while the stage is open.
  The Dockerfiles that name the watched paths are read at the same revision. Nothing else
  changed: still every copied path, still git-object equality, still an empty log. Checked:
  at today's `HEAD` both pass, and with the tag treated as absent (end = `HEAD`) both fail,
  naming `common` and the two R1 commits — so the fallback is as strict as before. The four
  Docker-tier byte checks were **not** given a revision bound and were not loosened: they
  measure the images `DOCKING_IMAGE_TAG` names, so they prove EC12 for images built from
  `stage-3-done` (`:stage3`). An image built from a later tree carries that tree's
  `common/`; if A27's absolute check then fails, its message and the own-layers check show
  whether the growth came in through the base. The module docstring says so.
- *R1-18.* `C::test_a_prepared_pdbqt_is_copied_unchanged_and_described_without_rdkit`
  patched `prepare_molecule` and asserted it was not called; the stage routed the pipeline
  through `_prepare_molecule_reported`, so that mock could no longer fail. The check now
  observes the outcome instead of a method: the output folder holds exactly `ethanol.pdbqt`
  and `preparation_meta.json` — the chemistry path always writes its RDKit
  `<id>_prepared.pdb` intermediate there. Checked in `mcp-ligand-preparer:r1`: the set
  passes (36), and a scratch mutant whose `provided` path runs `_prepare_mol` fails at that
  assertion. All other assertions of the test are unchanged.

**Amended 2026-12-24 (`/amend-acceptance 3`) — what an unreadable SDF record does to the ids
after it.** Forced by Stage 24's approved contract, exit criterion 4 (R11-4): "every SDF
record RDKit cannot read gets one `errors` entry carrying its position in the file, and the
records after it keep their ids". Stage 3's characterisation pinned the defect that criterion
removes, so one check is re-pinned to Stage 24's promise and one is added for the half of the
rule Stage 24 leaves alone. Stage 3 stays **done**; both rows are red until Stage 24 is built,
which is expected — they define what "behaviour unchanged" means for this file from Stage 24 on.

**Amended 2026-12-25 (`/amend-acceptance 3`) — what an unrecognised pose format does.** Forced
by Stage 24's exit criterion 7 (R11-06): "`convert_docked_poses` with `formats: ["pdbqt"]` reports
in its reply that the format was not written. It does not silently write the other three." Stage
3's characterisation pinned exactly that silent replacement, so one check is re-pinned to Stage
24's promise and one is added for the mixed request. The row's standing promise — that an
unrecognised value never produces nothing — survives: it now produces a **named reason** instead
of three files nobody asked for. Stage 3 stays **done**. The conflict reached the build rather
than the approval-time sweep because `tests/characterization/3` runs in the chemistry tier only
(real RDKit inside `mcp-ligand-preparer-test:<tag>`), never on the host.

### Conflicts with frozen checks

| Frozen check | What Stage 24 contradicts | Resolution |
|---|---|---|
| `tests/characterization/3/test_pose_conversion_unchanged.py::test_an_unknown_format_falls_back_to_all_three` | It pinned the silent replacement: `formats=("xyz",)` still yielded `sdf_path`, `pdb_path` and `mol2_path`, so a caller asking for `pdbqt` was handed the three formats it did not ask for. Stage 24's EC7 forbids that and requires the reply to name the format it did not write, with `status` not `ok` | Renamed to `test_an_unrecognised_format_is_reported_and_is_never_replaced_by_the_others` and re-pinned to EC7: exactly one `errors` entry whose strings name `xyz`, `status` not `ok`, the output folder holding **no** file, and the ligand's `converted` entry still present (named, with none of the three `*_path` keys) — so the caller still gets an answer, which is the frozen row's promise. The wording of the entry and which field carries the format are left free, as Stage 24's own checks leave them (EC7 gap G6), and the batch `status` is asserted only as "not `ok`", because this module deliberately does not pin that status |
| `tests/characterization/3/test_ligand_preparer_unchanged.py::test_an_unparseable_record_inside_an_sdf_is_skipped_during_parsing` | It pinned today's silent drop: `errors == []`, and the third record of `tests/fixtures/multi_ligand_with_unparseable.sdf` reported as `multi_ligand_with_unparseable_2` — the id of the record before it. Stage 24's EC4 requires `multi_ligand_with_unparseable_1` and `_3`, one `errors` entry naming the file and record 2, and `status: "partial"` | Renamed to `test_an_unreadable_record_is_reported_and_the_records_after_it_keep_their_ids` and re-pinned to EC4: the two ids, `molecule_index` `[1, 3]` and `molecule_count` `[3, 3]` as file positions, `total_ligands: 2` with `failed: 1`, `status: "partial"`, and exactly one `errors` entry that names the file and the position `2`. The position is looked for in the entry with the input path removed, so a `2` in a directory name cannot stand in for the record number; the wording itself is left free, as Stage 24's own checks leave it (`tests/acceptance/24/stage24_support.py::check_one_unreadable_record`). Observed through `prepare_ligands` rather than `prepare_ligands_from_file`, because `status` lives on the batch interface |

Added by the 2026-12-25 amendment, because EC7's promise has a second half — the request that
can be served in part: `test_a_mixed_request_writes_the_format_it_can_and_reports_the_one_it_cannot`
— `formats=("xyz", "sdf")` writes `ethanol_poses.sdf` and nothing else, the entry carries
`sdf_path` and neither `pdb_path` nor `mol2_path`, the SDF holds the one pose, and the same single
`errors` entry names `xyz` with `status` not `ok`. So the unrecognised value costs the caller only
itself, and the formats it did ask for still arrive.

Added by the 2026-12-24 amendment, because a rule with two halves needs both pinned:
`test_an_sdf_whose_every_record_is_unreadable_is_still_a_named_failure` — a file built from two
copies of that fixture's malformed record prepares nothing, reports `status: "failed"` and
carries `No valid molecules in <path>`, which is EC4's "still fails as today" and is today's
behaviour, so it is a true characterisation pin on both sides of Stage 24.

Nothing else of Stage 3's is touched by either amendment. The 2026-12-25 amendment's own sweep:
`test_only_the_requested_formats_are_written` (a **supported** subset, `formats=("pdb",)`, which
EC7 leaves exactly as it is — one file, no keys for the others),
`test_mol2_is_derived_from_the_sdf_this_call_wrote` (`("sdf", "mol2")`, both supported),
`test_every_requested_format_comes_from_one_meeko_round_trip` and
`test_the_output_directory_is_created_and_nothing_else_is_written` (the default, all three) all
stay true and stay as they are; and in `tests/acceptance/3/`, the only rows that pass `formats`
are A7's two (`formats=("mol2",)`) and A25's handler rows (`None` and `["pdb"]`) — all supported
values, so no acceptance row pins the replaced behaviour.

Checked row by row against EC4's rule (the 2026-12-24 amendment):
`test_one_failing_record_does_not_abort_the_rest_of_the_file` (a record that *reads* and then
fails to prepare: already reported with its position, `errors` already non-empty),
`test_every_record_of_a_multi_molecule_sdf_is_read` and
`test_a_multi_molecule_sdf_expands_into_one_ligand_per_record` (a clean three-record file,
which EC4 leaves reading exactly as before), `test_read_ligand_refuses_a_file_with_no_valid_molecule`
and A18 (`C::test_a_sanitization_failure_stays_a_typed_failure_from_read_ligand`, a
single-record unsanitizable SDF — EC4's "still fails as today" case) all stay true and stay as
they are. No check of Stage 3's was removed or given a wider tolerance by either amendment —
two rows were re-aimed at the promise that replaced the one they pinned, and two were added —
and A1–A36 are otherwise the frozen checks.

Executable checks live in `tests/acceptance/3/` (all marked `acceptance`; the image-budget
ones that inspect an image also carry `docker`, the two that read only the repository are
host tier, and the real dock carries `image`). Five tiers, because the ligand pipeline
lives in one image, the Comparison view in another, and the real binary in neither:

- host tier (the default run): `python3 -m pytest tests/acceptance/3 -p no:cacheprovider`
- chemistry tier — the pipeline itself, needs RDKit, Meeko, dimorphite-dl and Open Babel, so
  the **ligand**-preparer image, after `./docker_build.sh --tag <tag>`:
  `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace mcp-ligand-preparer:<tag> python -m pytest tests/acceptance/3/test_stage3_ligand_chemistry.py tests/acceptance/3/test_stage3_pose_conversion.py tests/characterization/3 -p no:cacheprovider --fail-on-skip`
  (≈30 s. Named file by file because the image carries no `jsonschema`, so the host-tier
  contract module in the same folder cannot import there)
- GUI tier — the Comparison banner:
  `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest -c ui_nice/pytest.ini tests/acceptance/3/test_stage3_comparison_warning.py -p no:cacheprovider --fail-on-skip`
- real-dock tier — that the binary reads the prepared metal ligand:
  `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace -e MOLDINA_PATH=/workspace/Moldina/moldina mcp-ligand-preparer:<tag> python -m pytest tests/acceptance/3/test_stage3_real_dock.py -m image -p no:cacheprovider`
- docker tier — the image budget:
  `DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/3 -m docker -p no:cacheprovider`

CI additions the stage has to make for these to run there — themselves checked, by A28: the
existing `chemistry` leg (already `mcp-ligand-preparer`, already a named file list) gains
this stage's two chemistry modules and `tests/characterization/3`, and the `gui-tier` job's
file list gains `test_stage3_comparison_warning.py`. The docker and real-dock tiers run at
close on the owner's host (plan deviation 2; the `real-docking` CI job covers the binary
separately).

The converters are made to fail from **outside** the service — `sys.modules`, `PATH`, a
stand-in `obabel` binary, Meeko's own `write_string` — so no check depends on where the stage
puts its new code (`chemistry.py`, `status.py` or `__init__.py`).

File names below are relative to `tests/acceptance/3/`; `C` =
`test_stage3_ligand_chemistry.py`, `P` = `test_stage3_pose_conversion.py`,
`V` = `test_stage3_version_reporting.py`, `D` = `test_stage3_docs_and_contract.py`,
`G` = `test_stage3_comparison_warning.py`, `I` = `test_stage3_images.py`,
`R` = `test_stage3_real_dock.py`.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 "Sodium acetate (the verified R0-2 case) fails with a named reason from whichever tool refused it, and no 0-byte PDBQT is written and no failed ligand is counted in `successful`" | `C::test_sodium_acetate_is_a_named_failure_not_a_zero_byte_success` | `prepared_ligands == []`, `successful: 0`, `failed: 1`, `status: "failed"`; the error names the file, carries `tool` in `{"rdkit", "meeko"}` and a reason holding `"2 fragments"` or one of Meeko's measured messages; no 0-byte `*.pdbqt` in the output folder. Today: `{"successful": 1, "failed": 0, "errors": [], "status": "ok"}` with a 0-byte `sodium_acetate.pdbqt` |
| A2 | EC7's narrowness from the other side: "the repair is deliberately narrow -- it does **not** touch alkali counter-ions, so sodium acetate still fails" | `C::test_the_salt_is_not_quietly_repaired` | the one-ligand batch is `failed`; the metal repair must not be widened until this salt passes |
| A3 | EC2 "a `(text, success, error)` triple whose `success` is false **or** whose text is empty is a failure whichever way it presents, reported with `tool: "meeko"` and Meeko's own message" | `C::test_a_write_string_triple_is_a_failure_whichever_way_it_presents[success-false-with-a-message, empty-text-claiming-success]` | with Meeko's real `PDBQTWriterLegacy.write_string` returning `("", False, <the measured sodium-acetate text>)` and `("", True, "")`: nothing prepared, `status: "failed"`, the error carries `tool: "meeko"` and (first case) Meeko's message; no 0-byte file left behind |
| A4 | EC3 "With Meeko absent and Open Babel failing, the tool raises 'no PDBQT converter available'" | `C::test_no_pdbqt_converter_available_is_a_refusal` | Meeko unimportable **and** `PATH` empty: `status: "failed"`, the reason says `no PDBQT converter available`, and no `*.pdbqt` is written at all. Today: `ok` with `conversion_method: "manual"` and a 992-byte hand-written file |
| A5 | EC3 "The hand-written writer is **deleted** as a converter" | `C::test_the_hand_written_writer_is_gone` | no `convert_to_pdbqt_manual` attribute on the preparer, and no entry anywhere reports `conversion_method: "manual"` |
| A6 | EC3 "it never writes a file its own validator rejects" | `C::test_every_reported_success_passes_the_services_own_ligand_validator` | every PDBQT produced for benzene, HEM and ibuprofen is non-empty and, handed back as an already-prepared ligand, is accepted by the service's own `ROOT`/`TORSDOF`/atoms check (`errors == []`) |
| A7 | EC4 "A failed MOL2 conversion leaves no `tmp*.sdf` in the output folder and no leaked descriptor (checked by file listing and a descriptor count in the test)" (R0-77) | `P::test_a_failed_mol2_conversion_leaves_no_temporary_file_or_descriptor`, `P::test_a_requested_format_that_succeeds_still_leaves_no_temporary_file` | `formats=("mol2",)` with a stand-in `obabel` exiting 1: no `*.sdf` and no `tmp*` in the output folder, `/proc/self/fd` count unchanged, the ligand reported in `errors`. The succeeding conversion leaves only `ethanol_poses.mol2` and no descriptor either. Today: `tmp*.sdf` remains and the descriptor count rises by one |
| A8 | EC5 the status rule: "`ok` means every ligand was prepared by Meeko" / "some failed ... `partial`, with every failure named in `errors`" / "every ligand failed ... `failed`" / "an empty `ligand_paths` ... a *result*, `status: "failed"` with the reason in `errors`, not a raised exception" / "A ligand supplied as an already-prepared `.pdbqt` keeps the batch `ok`" / "a ligand that fell through to the Open Babel fallback forces `partial`" | `C::test_a_batch_where_every_ligand_came_through_meeko_is_ok`, `C::test_a_batch_with_one_failure_is_partial_and_names_it`, `C::test_a_batch_where_every_ligand_failed_is_failed`, `C::test_an_empty_batch_is_a_failed_result_with_a_reason`, `C::test_a_provided_pdbqt_keeps_the_batch_ok`, `C::test_an_open_babel_fallback_forces_partial` | benzene + water → `ok`, both `meeko`; benzene + the salt → `partial`, `successful: 1`, `failed: 1`, the salt named; two failing inputs → `failed`; `[]` → `failed` with a non-empty `errors` and no exception; benzene + a provided PDBQT → `ok` with `conversion_method: "provided"` and its note; Meeko absent with a working `obabel` → `partial`, `conversion_method: "openbabel"`, a non-empty fallback reason |
| A9 | EC6 "`ph` changes the ligand's protonation and reports `ph_applied: true` with `ph_method: "dimorphite-dl"` ... at pH 2.0 the carboxyl stays neutral and at pH 7.4 it is `[O-]` -- one fewer hydrogen and net formal charge 0 against -1" | `C::test_ph_changes_the_ligands_protonation_and_the_result_names_the_method[ph-2.0, ph-7.4]`, `C::test_the_two_ph_values_really_differ` | ibuprofen (`CC(C)Cc1ccc(cc1)C(C)C(=O)O`): `ph_applied: true`, `ph_method: "dimorphite-dl"`, `charges: "gasteiger"`; prepared-PDB hydrogens 18 / 17, net formal charge 0 / −1, anionic oxygens 0 / 1, PDBQT `HD` 1 / 0; and the pair really differs (one hydrogen apart, different net charge, different PDBQT) |
| A10 | EC6 "On ATP four phosphate oxygens carry `[O-]` at pH 7.4 against one at pH 2.0; the observable is that count, **not** the net formal charge" | `C::test_atp_carries_four_anionic_phosphate_oxygens_at_physiological_ph[ph-2.0, ph-7.4]` | ATP: 1 anionic oxygen and 16 hydrogens at pH 2.0, 4 and 12 at pH 7.4, `ph_applied: true` both times |
| A11 | EC6 "The heavy atoms keep the input's coordinates: **exactly** with `optimize=False` ... and within the MMFF relaxation with the default `optimize=True` (measured max 0.68 Å ... against max 9.08 Å for a fresh embedding)" | `C::test_the_heavy_atoms_keep_the_inputs_coordinates_exactly_without_optimisation`, `C::test_the_heavy_atoms_are_relaxed_not_regenerated_with_the_default_optimise` | against the input SDF the test itself wrote: max heavy-atom shift ≤ 0.001 Å with `optimize=False`, ≤ 2.0 Å with the default — a bound a re-embedding (9.08 Å) cannot meet |
| A12 | EC6 "A ligand with no titratable site (benzene) is unchanged and still reports `ph_applied: true`" | `C::test_a_ligand_with_nothing_to_titrate_is_unchanged_and_still_reports_ph_applied` | benzene at pH 2.0 and 7.4: same hydrogen count, same atom-type histogram, net formal charge 0, and `ph_applied: true` with the method named both times |
| A13 | EC6 "When the protonation step cannot run, the result reports `ph_applied: false` with `ph_method: null` and a reason, and claims no method it did not use" | `C::test_a_protonation_that_cannot_run_claims_no_method`, `C::test_a_provided_pdbqt_claims_neither_a_ph_method_nor_charges_it_did_not_compute` | `add_hydrogens=False` → `ph_applied: false`, `ph_method: null`, a non-empty reason; a `provided` PDBQT → the same plus `charges` not `"gasteiger"` |
| A14 | EC7 "today's RCSB `HEM_ideal.sdf` prepares, its PDBQT types the iron `Fe`, and the result records `repairs: ["metal_ligated_charge"]`. Measured target ... **at the default pH 7.4**: atom types `{C: 34, N: 4, Fe: 1, OA: 4}` and `TORSDOF 8` ... At pH 2.0 ... `{C: 34, N: 4, Fe: 1, OA: 4, HD: 2}` and `TORSDOF 10`. This criterion pins both, so the metal check is a pH check as well" | `C::test_the_metal_coordinated_ligand_prepares_with_its_iron_typed[default-ph-7.4, ph-2.0]`, `C::test_the_two_ph_values_reach_the_metal_ligand_differently` | batch `ok` both times; the PDBQT's type histogram is exactly the measured one for that pH, `TORSDOF`/`rotatable_bonds` 8 at the default pH and 10 at pH 2.0, `repairs: ["metal_ligated_charge"]`, `conversion_method: "meeko"`, `ph_applied: true` with `ph_method: "dimorphite-dl"`. The pH-7.4 case passes **no** `ph` argument, because EC7's target is the default. The pair really differs: the default run has no `HD` at all and exactly two torsions fewer than the pH-2.0 run — haem's two propionate O–H torsions |
| A14b | EC7 "At pH 2.0, and equally with `add_hydrogens=False`, the same file gives `{C: 34, N: 4, Fe: 1, OA: 4, HD: 2}` and `TORSDOF 10`" — the pH-not-applied state, named so it cannot be mistaken for the pH-7.4 target (the amendment above) | `C::test_the_metal_ligand_without_hydrogens_is_the_ph_not_applied_state` | `ph=7.4, add_hydrogens=False` → that histogram, `TORSDOF 10`, and `ph_applied: false` with `ph_method: null` and a non-empty reason. A pipeline that silently skipped protonation would produce this at pH 7.4 and so fail A14's default case rather than pass it by accident |
| A15 | EC7's named negative assertion: "the bare `UnboundLocalError: cannot access local variable 'charges'` reaching the caller as a ligand error" | `C::test_no_bare_unbound_local_error_reaches_the_caller` | no error text for HEM holds `UnboundLocalError` or `cannot access local variable`. Today that is exactly the error the caller gets |
| A16 | EC7 "Every applied repair is named in `repairs`; nothing is repaired silently" (design) | `C::test_nothing_is_repaired_silently` | benzene reports `repairs: []`, so a non-empty list means a repair really ran |
| A17 | EC7 "The real Moldina binary docks that file without a `PDBQT parsing error`: exit 0, at least one pose, a finite negative affinity" — "the two affinities measured during design are evidence, **not** a threshold" | `R::test_the_real_binary_docks_the_prepared_metal_ligand`, `R::test_the_iron_survives_into_the_docked_poses` | at EC7's recorded box (centre (−10, 12, 68), 20×20×20, exhaustiveness 1): `status: "ok"`, `successful: 1`, `errors: []`, ≥ 1 pose, a finite negative `best_affinity`, and no `PDBQT parsing error` in any `*.log`. The docked pose file holds `MODEL` records and at least one `Fe` atom. The ligand is the ionised haem of A14's default case (`TORSDOF 8`). (Measured by the author on that file, 2026-12-02: `ok`, 7 poses, best −5.302, no parse error) |
| A18 | EC8 "a sanitization failure is a typed failure from `read_ligand` ... it must stay a typed failure and not regress into a default" | `C::test_a_sanitization_failure_stays_a_typed_failure_from_read_ligand` | an overvalent-nitrogen SDF: `read_ligand` raises `ValueError` naming the file, and the batch is `failed` with the input named in `errors` and nothing prepared |
| A19 | EC8 "a failed 3D embedding is checked on `prepare_molecule`, the only interface where a molecule can arrive without a conformer, and must never return a coordinateless molecule" | `C::test_a_failed_embedding_never_returns_a_coordinateless_molecule` | with RDKit's own `EmbedMolecule` returning −1 for every attempt, `prepare_molecule` either raises with a reason or returns a molecule that has a conformer. Today it returns a molecule with none |
| A20 | EC8 "a missing `TORSDOF` gives `rotatable_bonds: null` with a `warnings` entry naming it, never a silent `0` -- while a real `TORSDOF 0` (water, benzene) stays `0`" | `C::test_a_missing_torsdof_is_null_with_a_warning_never_a_silent_zero`, `C::test_a_real_torsdof_zero_stays_zero[water, benzene]` | a stand-in `obabel` exiting 0 with a `TORSDOF`-less PDBQT: the batch is not `ok`, and either the ligand is a named failure or its entry has `rotatable_bonds: None` with a warning naming `TORSDOF`. Water and benzene keep `rotatable_bonds: 0` against a real `TORSDOF 0`. Today the stand-in's output is reported as `ok` with `rotatable_bonds: 0` |
| A21 | EC8 "A pose file that `convert_docked_poses` skips is named in its `errors` (R0-76), and that tool gains the same `partial` status" | `P::test_a_skipped_pose_file_is_named_in_errors`, `P::test_convert_docked_poses_reports_partial_when_only_some_poses_converted`, `P::test_a_fully_converted_batch_is_still_ok_and_keeps_its_entry_shape` | a `None` `output_path` and an absent file are both named in `errors` with a reason and the result is `failed`; one real pose plus one missing → `partial` with the converted one listed; an all-converted run stays `ok` with its `converted` entry shape unchanged (`ui/core/results_view.py:95-151` reads it). Today both skips vanish and `errors == []` |
| A22 | EC9 "Every `prepare_ligands` result records `preparation_version`, the charge method and the pH method" | `C::test_every_result_records_the_version_and_the_methods_that_really_ran`, `C::test_the_result_names_the_versions_of_the_tools_that_ran`, `C::test_the_metadata_file_carries_the_same_batch_result` | batch and every entry carry `preparation_version: 2`; each entry carries `charges: "gasteiger"`, `ph_applied: true`, `ph_method: "dimorphite-dl"`, a `warnings` list and `tool_versions` naming rdkit, meeko and dimorphite-dl at the installed = pinned versions; `preparation_meta.json` in the output folder holds the same status and version |
| A23 | EC9 "the Comparison view warns when rows differ in **ligand** preparation as well as receptor preparation" — the data side | `V::test_compare_jobs_distinguishes_runs_that_differ_only_in_ligand_preparation`, `V::test_compare_jobs_still_distinguishes_a_receptor_only_difference`, `V::test_compare_jobs_of_two_runs_of_this_pipeline_is_uniform`, `V::test_compare_jobs_tolerates_a_job_with_no_prepare_ligands_step`, `V::test_compare_jobs_reads_the_step_result_not_the_runs_timestamp` | two jobs with the **same** receptor side and different ligand sides give different `preparation` entries, naming `dimorphite-dl` and version 2; a receptor-only difference still differs; two runs of this pipeline are equal; a results file with no `prepare_ligands` step still compares and the affinity table is unaffected; the version is read from the step, not the run (the merged-`workflow_results.json` trap) |
| A24 | EC9 "the Comparison view warns ..." — the rendered banner and the GUI | `G::test_the_banner_warns_when_only_the_ligand_preparation_differs`, `G::test_the_banner_still_warns_when_only_the_receptor_preparation_differs`, `G::test_a_comparison_that_is_not_mixed_shows_no_warning[both-this-pipeline, both-pre-stage, no-preparation-steps]`, `G::test_a_hand_built_comparison_without_preparation_data_still_renders`, `G::test_the_banner_escapes_what_it_shows`, `G::test_the_ligand_preparation_warning_is_visible_in_the_gui`, `G::test_no_warning_is_mounted_for_a_uniform_comparison` | a ligand-only difference produces a warning whose text names the **ligand** and HTML that says "preparation" and warns; a receptor-only difference still names the receptor; uniform, both-pre-stage, no-step and hand-built comparisons contain none of "warn/⚠/not comparable/differ(ent)" and still render the table; a `<script>` in a method name is escaped; in the running GUI `compare-version-warning` is mounted, visible and mentions the ligand beside `compare-table`, and absent for a uniform comparison |
| A25 | EC10 "The mutable default `formats: list = None` is gone (`Optional[List[str]] = None` with the tuple built inside)" | `V::test_the_mcp_handler_has_no_mutable_default`, `V::test_the_handler_still_accepts_no_formats_and_a_subset`, `V::test_the_mcp_tools_declare_what_they_return` | `server.py` no longer matches `formats: list = None` and does match `formats: Optional[List[str]] = None`; the registered handler passes no `formats` when none was asked for and `("pdb",)` when one was; both tools are registered with a `returns=` map naming `preparation_version`, `charges`, `ph_applied`, `ph_method` and `repairs` |
| A26 | EC11 "Characterisation tests over the rest of `ligand_preparer` stay green" | `V::test_the_characterisation_set_for_this_stage_exists`; Manual: the chemistry run below | `tests/characterization/3/` holds modules naming `ligand_preparer` and `convert_docked_poses`; the chemistry run is green — 38 tests (36 measured against today's code at `stage-3-start`, plus the one the 2026-12-24 amendment adds and the one the 2026-12-25 amendment adds. The rows those two amendments re-aim and add are red until Stage 24 is built, and green with it: measured 38 passed in `mcp-ligand-preparer-test:s24` against the built Stage 24 code, 2026-12-25) |
| A26b | The spec tests are the owner's contract, "frozen at approval, changed only after the owner types `/amend-acceptance`" | `V::test_only_an_amendment_may_change_the_spec_tests_while_the_stage_builds` | once `stage-3-start` is tagged: every commit in `stage-3-start..HEAD` touching `tests/acceptance/3`, `tests/characterization/3` or this file has a subject matching `test(acceptance)!?:`, and `git status --porcelain` over those paths is empty. The whole range is checked, so a `fix:` cannot hide under a later amendment |
| A27 | EC12 image budget (CF-5): "`mcp-ligand-preparer` is no larger than **1 958 000 000** bytes ... and its `pip freeze` is unchanged against `:stage2`"; the other four "do not grow at all" | `I::test_the_ligand_preparer_stays_under_its_stated_ceiling`, `I::test_the_ligand_preparer_adds_no_dependency`, `I::test_the_four_other_images_do_not_grow_at_all[mcp-docking-ui, mcp-moldina-runner, mcp-protein-preparer, mcp-rcsb-downloader]` (docker) | `docker image inspect --format {{.Size}}` ≤ 1 958 000 000 (baseline 1 946 135 551, so the growth this stage is charged with is code only); `pip freeze` adds no package and changes no version of a package present on both sides against `:stage2` (a removed package is allowed: later stages slim the runtime images, Stage 18 drops the test tooling); each of the four others ≤ its `stage-2-done` size (1 948 145 264 / 1 484 443 112 / 1 503 442 522 / 1 759 000 392 — the amendment above records how these were measured and why they are not the `:stage2` images' sizes). Measured with `DOCKING_IMAGE_TAG=stage3`: all six pass, and the four fail when the baselines are lowered by a single byte |
| A27c | EC12 read as what it says — that **this stage** grows none of the four — so that a baseline measured from the wrong build cannot present itself as a code defect again | `I::test_the_four_other_images_own_layers_do_not_grow[the same four]` (docker), `I::test_the_baselines_of_the_four_images_are_a_like_for_like_measurement`, `I::test_no_commit_of_this_stage_touches_what_those_four_images_copy` (host tier, so a plain `pytest` runs them) | each image's size **minus** the `mcp-docking-base` image of the same tag — its own layers — is no larger than at the baseline tag, so an inherited base change can neither be charged to this stage nor hide growth in it (measured identical across `:stage2` and `:stage3`: 463 721 714 / 19 562 / 19 018 972 / 274 576 842); every repository path those images copy, read from the `COPY`/`ADD` lines of their Dockerfiles and `docker/base.Dockerfile` rather than from a hand-kept list, is the same git object at `stage-2-done` as at the stage's end revision; and `git log stage-3-start..<end>` over those paths is empty. The end revision is `stage-3-done` once tagged and `HEAD` while the stage is open, and the Dockerfiles are read at it (the R1-33 amendment above), so a later work item's commit is not charged to this stage. The first failure names the image, the second the path that moved, the third the commit |
| A27d | G3 for EC12, the same reason as A36: a baseline that lives in the checks but not in the promise is how this amendment's trap stayed invisible until the images were built | `I::test_the_stage_file_records_the_image_baselines_these_checks_use` (host tier) | EC12 quotes the four `stage-2-done` sizes the checks assert (1 948 145 264 / 1 484 443 112 / 1 503 442 522 / 1 759 000 392) and the ceiling, and no longer quotes the four `:stage2` sizes, which are 161 bytes lower and which no check compares against. **Red today**, against the stage file as written — the gap recorded at the end of this page, and the only check of this stage that a correct implementation does not make pass: it needs the five parenthesised numbers in EC12 corrected |
| A27b | EC1/EC2/EC7's "pinned versions" (CF-12) | `V::test_the_pinned_versions_are_the_ones_these_checks_assume` | `requirements/ligand-preparer.txt` (the hashed lock the image installs) and `requirements/*.in` pin rdkit 2026.9.1, meeko 0.8.0, gemmi 0.7.5 and dimorphite-dl 2.1.0 — the stack every measured number above came from |
| A28 | EC13 "The result-field section of `docs/contracts/ligand-preparer.md` is written in this stage (`preparation_version`, `charges`, `ph_applied`, `ph_method`, `repairs`, the `partial` status) with one real example" (CF-6) | `D::test_the_contract_page_documents_the_result_fields_with_a_real_example`, `D::test_the_machine_readable_contract_names_the_new_result_fields`, `D::test_the_producer_examples_cover_ok_partial_and_failure`, `D::test_the_contract_checker_passes_on_this_repository` | the page names all six, names `dimorphite-dl`, `provided` and `openbabel`, never offers `manual`, holds no template placeholder, and carries a parseable JSON example with `"preparation_version": 2`, `dimorphite-dl` and a `pdbqt_path`; `contracts/ligand-preparer/ligand-preparer.v1.schema.json` is a valid Draft 2020-12 schema naming the same fields; the producer examples cover `ok`, `partial` and `failed` and all validate; `python3 tools/check_contracts.py` exits 0 |
| A29 | EC14 "`docs/API.md`, `docs/DOCKING_PARAMETERS.md` and `docs/LIGAND_PREPARATION.md` describe what ligand `ph` now does and name its method, and the claim Stage 2 left in `docs/DOCKING_PARAMETERS.md:154` ... is corrected" | `D::test_api_doc_says_what_ligand_ph_does_and_shows_the_new_result`, `D::test_docking_parameters_names_the_ligand_method_and_corrects_the_stage_two_claim`, `D::test_the_ligand_preparation_doc_describes_the_pipeline_as_it_now_is`, `D::test_no_document_still_sends_the_reader_elsewhere_for_ph` | API.md's `prepare_ligands` section names dimorphite, says what `ph` does, shows `preparation_version`, `ph_applied`, `ph_method`, `charges` and `repairs`, and no longer offers "manual conversion"; DOCKING_PARAMETERS.md names dimorphite in its ligand `ph` block and within 400 characters of every "unlike the ligand's `ph`" sentence; LIGAND_PREPARATION.md names dimorphite, has a metal section, lists `meeko`/`openbabel`/`provided`, and drops "Current implementation uses standard protonation"; the three measured pre-stage sentences are gone from all of them |
| A30 | Q6 "a check that never runs in CI is not a check" — the CI legs this stage must extend | `D::test_the_chemistry_ci_leg_runs_this_stages_chemistry_checks`, `D::test_the_gui_tier_job_runs_this_stages_comparison_warning_check`, `D::test_the_spec_tests_of_this_stage_are_runnable_as_one_set`, `D::test_the_golden_folder_of_this_stage_is_kept_at_lf`, `V::test_the_real_input_of_the_metal_check_is_committed` | the `chemistry` job names both chemistry modules and `tests/characterization/3` with `--fail-on-skip`, and does **not** name the host-tier contract module; the `gui-tier` job names this stage's GUI module with `--fail-on-skip`; every acceptance module carries the `acceptance` marker; `git ls-files --eol` shows no `w/crlf` for the stage's inputs; `tests/golden/3/HEM_ideal.sdf` and `tests/fixtures/sodium_acetate.sdf` are tracked by git (`cache/` is ignored, so CI could not otherwise run A14) |
| A31 | Q1 Scientific integrity: "No tool reports success for output its own validator would reject; a parameter that is not applied says so in the result" | A1, A3–A6, A8, A9–A13, A18–A21 | as above |
| A32 | CF-3 "a silent comparison across preparation versions is a new scientific defect introduced by the fix" | A22–A24, and `V::test_the_glossary_defines_the_stages_two_new_terms` (GLOSSARY defines **Ligand preparation method**, **Ligand protonation** and **Preparation version**, and names dimorphite) | as above |
| A33 | CF-5 image budget, CF-12 pinned versions | A27, A27b, A27c | as above |
| A34 | Q6 "The default `pytest` invocation opens no socket and writes no repo state" | `C::test_the_run_writes_nothing_outside_the_output_directory`; Manual: the host run below | preparing a ligand adds no file beside its input; `python3 -m pytest -p no:cacheprovider` ends with no "test-suite guards" section and `git status --porcelain` unchanged. Every check here writes only under `tmp_path` |
| A35 | The stage's Real-data example: "the salt now fails ... and HEM prepares ... The same batch reports `partial`, not `ok`" | `C::test_the_real_data_example_of_the_stage` | one batch of the salt and `HEM_ideal.sdf` at the default pH: `partial`, `successful: 1`, `failed: 1`, HEM's entry carrying `repairs: ["metal_ligated_charge"]`, an `Fe` type and `TORSDOF 8`, the salt named in `errors`, and no 0-byte PDBQT anywhere |
| A36 | G3, so the owner can read promise and check side by side | `D::test_the_stage_file_records_the_measured_targets_the_checks_use` | the stage file holds every load-bearing number these checks assert (**both** HEM histograms and **both** `TORSDOF` values, 8 and 10, `metal_ligated_charge`, `dimorphite-dl`, `2 fragments`, the image ceiling) and names the contract page |

## Real-data run (performed by the owner)

```
# 0. Build the stage's images (never touching :latest)
./docker_build.sh --tag stage3

# 1. The pipeline, on the real inputs, in the image that owns it
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-ligand-preparer:stage3 python -m pytest \
  tests/acceptance/3/test_stage3_ligand_chemistry.py \
  tests/acceptance/3/test_stage3_pose_conversion.py tests/characterization/3 \
  -p no:cacheprovider --fail-on-skip

# 2. The real-data example by hand: the salt and HEM in one batch
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-ligand-preparer:stage3 python -c "
import json
from services.ligand_preparer import LigandPreparer
r = LigandPreparer().prepare_ligands(
    ['/workspace/tests/fixtures/sodium_acetate.sdf',
     '/workspace/tests/golden/3/HEM_ideal.sdf'], '/tmp/out')
print(json.dumps({k: v for k, v in r.items() if k != 'prepared_ligands'}, indent=1))
print(json.dumps(r['prepared_ligands'], indent=1))
import glob, os
print([(os.path.basename(p), os.path.getsize(p)) for p in sorted(glob.glob('/tmp/out/*'))])
print(open('/tmp/out/HEM_ideal.pdbqt').read()[:400])
"

# 3. Ibuprofen at two pH values, by hand
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-ligand-preparer:stage3 python -c "
from rdkit import Chem
from rdkit.Chem import AllChem
from services.ligand_preparer import LigandPreparer
m = Chem.AddHs(Chem.MolFromSmiles('CC(C)Cc1ccc(cc1)C(C)C(=O)O'))
p = AllChem.ETKDGv3(); p.randomSeed = 0xC0FFEE; AllChem.EmbedMolecule(m, p)
AllChem.MMFFOptimizeMolecule(m); Chem.MolToMolFile(m, '/tmp/ibuprofen.sdf')
for ph in (2.0, 7.4):
    e = LigandPreparer().prepare_ligands(['/tmp/ibuprofen.sdf'], f'/tmp/p{ph}', ph=ph)['prepared_ligands'][0]
    back = Chem.MolFromPDBFile(e['pdb_path'], removeHs=False)
    print(ph, e['ph_applied'], e['ph_method'], 'H:', sum(1 for a in back.GetAtoms() if a.GetSymbol()=='H'),
          'charge:', Chem.GetFormalCharge(back), 'TORSDOF:', e['rotatable_bonds'])
"

# 4. The GUI banner and the host tier
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-docking-ui:stage3 python -m pytest -c ui_nice/pytest.ini \
  tests/acceptance/3/test_stage3_comparison_warning.py -p no:cacheprovider --fail-on-skip
python3 -m pytest -p no:cacheprovider
git status --porcelain

# 5. The image budget
DOCKING_IMAGE_TAG=stage3 python3 -m pytest tests/acceptance/3 -m docker -p no:cacheprovider

# 6. That the real binary reads the prepared metal ligand
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace -e MOLDINA_PATH=/workspace/Moldina/moldina \
  mcp-ligand-preparer:stage3 python -m pytest tests/acceptance/3/test_stage3_real_dock.py \
  -m image -p no:cacheprovider
```

Expected: step 1 green with 0 skipped — with the exceptions the two amendments record, which hold
only against a tree where Stage 24 is not yet built: `tests/characterization/3`'s unreadable-record
row fails there on the ids (`..._2` instead of `..._3`) and on the missing `errors` entry, and its
two pose-format rows fail there because an unrecognised format is silently replaced by all three
(2026-12-25). With Stage 24 built, all 38 pass. Step 2 prints `status: "partial"`, `successful: 1`,
`failed: 1`, an error naming `sodium_acetate` with its tool and reason, **no**
`sodium_acetate.pdbqt` (or a non-empty one), and a HEM entry with
`repairs: ["metal_ligated_charge"]`, `rotatable_bonds: 8` (the default pH 7.4 ionises haem's
two propionates; at `ph=2.0` the same file gives 10), `charges: "gasteiger"`,
`ph_applied: true`, `ph_method: "dimorphite-dl"`, `preparation_version: 2`; the printed PDBQT
head shows `ROOT`, a charge column that changes per atom, and an `Fe` type. Step 3 prints
`2.0 True dimorphite-dl H: 18 charge: 0 TORSDOF: 5` and
`7.4 True dimorphite-dl H: 17 charge: -1 TORSDOF: 4`. Step 4 green, the host run with no
guard section and `git status` unchanged. Step 5 green. Step 6 green: exit 0, at least one
pose and no `PDBQT parsing error` (the author measured 7 poses, best −5.302 kcal/mol, at the
box EC7 records, on the ionised haem the default pH produces).

The image the chemistry, real-dock and GUI steps use must be **built for this stage**
(step 0): `mcp-ligand-preparer:latest` on this host predates Stage 1's `dimorphite-dl==2.1.0`
pin and has no `dimorphite_dl` module, so every protonation check fails there with
`No module named 'dimorphite_dl'`. The amended numbers above were measured in
`mcp-ligand-preparer:stage2`, which does carry the pinned stack.

## Negative and edge cases

- A 0-byte "prepared" PDBQT, `successful: 1` for a ligand that failed, and
  `conversion_method: "meeko"` on a file Meeko refused: today's shape, each of which fails
  A1/A3/A35.
- A `write_string` triple whose `success` is false, and one whose text is empty while
  `success` is true → both failures (A3). A fix that only checks `success` fails the second.
- No Meeko and no Open Babel → a refusal, never the hand-written writer (A4, A5); no entry
  may report `conversion_method: "manual"` again.
- A PDBQT the service itself would reject as a ligand (no `ROOT`/`TORSDOF`) may never be
  reported as a success (A6).
- 2 ligands with 1 failing → `partial`; all failing → `failed`; `ligand_paths=[]` → `failed`
  **with** a reason and no exception; a `provided` PDBQT → still `ok`; an Open Babel
  fallback → `partial` (A8).
- A `TORSDOF`-less converter output → `rotatable_bonds: null` with a warning, while water's
  and benzene's real `TORSDOF 0` stays `0` (A20). A fix that maps every 0 to `null` fails.
- A ligand with no titratable site → unchanged but `ph_applied: true` (A12); a ligand whose
  protonation could not run → `ph_applied: false`, `ph_method: null`, a reason (A13).
- ATP at pH 2.0 has net formal charge **0** (dimorphite protonates adenine N1), so the
  observable is the anionic-oxygen count, not the net charge (A10).
- An alkali counter-ion is **not** a metal-ligated charge: sodium acetate still fails after
  the repair exists (A2).
- The metal ligand at the default pH 7.4 and at pH 2.0 → two different torsion trees
  (`TORSDOF` 8 and 10) and two different histograms (A14); the **pH-not-applied** state
  (`add_hydrogens=False`) is the pH-2.0 one, so a pipeline that skipped protonation fails
  A14's default case (A14b). A fix that applied pH to ibuprofen but not through the metal
  path fails A14.
- A ligand needing no repair → `repairs: []` (A16).
- A pose entry with no `output_path` and one whose file is absent → both named in `errors`
  (A21); a mixed run → `partial`; an all-converted run → still `ok` with its old entry
  shape, because the Results view reads it.
- A failed MOL2 conversion → no `tmp*.sdf`, no leaked descriptor; a successful one → the same
  (A7), so the cleanup cannot live only on the error path.
- An unrecognised `formats` value (`("xyz",)`, and the real caller's `["pdbqt"]`) → one `errors`
  entry naming the format, `status` not `ok`, and **nothing** written — never the three formats
  the caller did not ask for; a mixed request (`("xyz", "sdf")`) → the sdf written, the same one
  report, and no `pdb_path` or `mol2_path` (the 2026-12-25 amendment). A fix that answered an
  unrecognised value with an empty reply and no reason would fail both rows as surely as the
  silent replacement does. A **supported** subset is untouched (`("pdb",)` → one file, no error).
- A comparison of two runs of this pipeline, of two pre-stage runs, of runs with no
  preparation step, and a hand-built comparison dict with no `preparation` key → no banner
  and no exception (A24).
- A `method` string from a job folder containing `<script>` → escaped (A24).
- A pin moved without re-measuring → A27b fails naming the package.
- One byte of growth in any of the four images → A27 fails (checked by lowering the
  baselines by one byte), and its message prints the image's own layers beside the shared
  base's size, so the reader can see at once whether the difference is inherited.
- A difference the stage did **not** cause — a baseline measured from an image built before a
  previous stage's last commit, which is what went wrong here → A27c's two host-tier checks
  fail at the path that moved and the commit that moved it, while the own-layer check stays
  green. A difference the stage **did** cause fails A27 and the own-layer check together.
- A `COPY` added to one of those Dockerfiles → A27c watches it without an amendment, because
  the paths are parsed out of the build files.
- A later work item commits to a path those images copy, after `stage-3-done` → A27c's host
  checks stay green, because they end at `stage-3-done`; before the tag exists they end at
  `HEAD` and fail, exactly as strict as before.
- A `provided` PDBQT whose path runs the RDKit chemistry → the characterisation of the
  provided path fails on the extra `<id>_prepared.pdb` in the output folder, whatever method
  the chemistry is routed through.
- An input committed with CRLF → A30's `git ls-files --eol` check rather than a confusing
  chemistry failure.
- An SDF of three records whose second RDKit cannot read → two ligands keeping their file
  positions (`_1`, `_3`), one named `errors` entry and `partial`, never a silent drop that
  renumbers the third record as the second (the 2026-12-24 amendment). An SDF whose **every**
  record is unreadable → still `failed` with `No valid molecules in <path>`, so the fix cannot
  turn a wholly unreadable file into an empty `partial`. A clean file keeps the ids, indexes
  and `ok` it has today.

## Not covered

- **Whether the affinities are right.** This stage proves the ligand is prepared honestly and
  that the binary reads it; that the numbers are right is Stage 5's redocking. EC7's two
  affinities are evidence, not thresholds, and A17 pins neither (the author measured 7 poses
  and −5.302 at EC7's box on the ionised haem, against the −5.314 EC7 records with `--seed 42`
  and the 7 poses / −5.388 the design measured on the un-ionised file — the pose count and the
  last digits move with the binary's random seed, which is exactly why they are not asserted).
- **Whether dimorphite-dl's pKa rules are the right chemistry.** A9–A13 prove the requested
  pH reaches the molecule and changes it in the measured way; they say nothing about the
  prediction being correct. The stage's own risk row says ligand `ph` is weaker evidence than
  the receptor's PROPKA titration.
- **Whether the ionised haem is the right protonation state for docking.** A14 pins what the
  requested pH does to the real cofactor, and A17 proves the binary reads the result; whether
  a docking run should use the pH-7.4 or the pH-2.0 state of a cofactor is the caller's
  scientific choice, and `ph` is the parameter for it.
- **Whether the metal repair is the right chemistry for every metal.** A14 covers HEM's iron;
  metals outside the eight-element list are out of scope by the stage's Scope, and a ligand
  the list does not cover is only required to fail with a named reason (A1's rule), not to
  prepare.
- **An ensemble of protonation states.** `precision=0.0` is a design decision; these checks
  assert one deterministic state per pH, not that the chosen state is the best one.
- **Determinism beyond this host and image.** The pH and HEM numbers were measured on x86-64
  with the pinned stack. A different CPU could shift the MMFF geometry; the invariants
  (hydrogen counts, formal charges, atom types, `TORSDOF`) are what these checks assert, and
  no byte-exact golden file is used — deliberately, because this pipeline runs an MMFF
  optimisation.
- **The wording of the unwritable-format `errors` entry, and the batch `status` it produces.**
  The amended characterisation requires some string of the entry to name the format and the
  status not to be `ok` — which is how Stage 24's EC7 itself puts it (gap G6). Which field
  carries the format, the sentence, and whether a request that wrote nothing is `failed` while a
  mixed one is `partial` are Stage 24's checks to pin, not this module's: its header records that
  the batch `status` of a mixed run is deliberately left free. What the amended row does pin is
  the observable promise: the ligand still appears in `converted`, named, carrying none of the
  three `*_path` keys, and no file is written. What its entry says about `conversion_method` or
  `num_poses` when nothing was written is not pinned.
- **The wording of the unreadable-record `errors` entry.** The amended characterisation
  requires the entry to name the file and the record's position; which field carries it and
  how the sentence reads are the build's choice, as Stage 24's own checks leave them. Nor does
  it pin what `sdf_title` or the per-record `tool` says for the lost record — EC4 promises
  neither.
- **A sanitization failure *inside* `prepare_molecule`.** `SDMolSupplier` drops unsanitizable
  records, so no file input can reach that branch; A18 checks the reachable interface
  (`read_ligand`), as EC8 now states.
- **A failed embedding through `prepare_ligands`.** Every file input carries a conformer, so
  A19 works at `prepare_molecule` — the only interface where the branch is reachable.
- **Open Babel's real "exit 0, wrote nothing" case.** The real binary writes a file for the
  inputs it accepts, so A20 and the characterisation set use a stand-in `obabel`; what the
  real binary does for a malformed pose is pinned only as "it must not be reported as
  converted".
- **The MCP transport.** A25 reads the `returns=` map and drives the registered handler in
  process; that the running service reports it over JSON-RPC is `tests/test_mcp_contract.py`.
- **The consumer pin.** EC13 asks for the page; `tests/fixtures/contracts/ligand-preparer/`
  would be this repository's first consumer pin, and A28 only requires
  `tools/check_contracts.py` to pass over whatever is committed.
- **Runtime budget.** The chemistry set takes ≈30 s and the real dock ≈1 min at
  exhaustiveness 1; neither is asserted.
- **The docker and real-dock tiers do not run in CI** (plan deviation 2); they run at close on
  the owner's host. A30 checks that the other three tiers do have a CI leg.
- **The image ceiling is a ceiling, not a measurement of what the stage added.** A27 fails
  past 1 958 000 000 bytes; ~11.8 MB of code growth below it passes silently.
- **That the recorded baselines are what a `stage-2-done` build measures.** A27c asserts the
  statement they rest on — that every path those images copy is unchanged since
  `stage-2-done` — but no check rebuilds the images at that revision, and on this host a
  `git worktree` build cannot: `core.autocrlf=true` checks the tree out with CRLF and
  inflates every `COPY` layer. A baseline is a recorded number with its derivation written
  beside it in `stage3_support.py`, not a measurement the suite can repeat.
- **Whether `mcp-docking-base` or `mcp-ligand-preparer` grew.** EC12 names four images for
  "do not grow at all" and gives the ligand preparer a ceiling; the base image is covered
  only indirectly, through the four that are built `FROM` it and through A27c's path checks.

## Gaps in the stage design

None open. Five of the six the author raised at planning are answered in the stage file
(2026-12-02) and these checks point at the answers: EC1's demand for Meeko's message
(contradicted by the design's own one-fragment check), EC6's coordinate claim at the default
`optimize=True`, EC7's affinity as a threshold without a box, EC8's unreachable interfaces,
and EC6's ATP net-charge observable. The sixth — whether an empty batch raises — was resolved
against the author's reading: Stage 2 does not raise (`services/protein_preparer/__init__.py:608-609`),
so A8 requires `status: "failed"` with the reason in `errors`.

A sixth was found during the build and answered by the first amendment above: EC7's histogram
and `TORSDOF` contradicted EC6, because they were measured without the protonation step EC6
adds. The stage file now pins both pH values and A14/A14b follow it.

**One open gap, for the stage file to close.** EC12 still prints the four baselines as
`mcp-protein-preparer` (1 948 145 103), `mcp-rcsb-downloader` (1 484 442 951),
`mcp-moldina-runner` (1 503 442 361) and `mcp-docking-ui` (1 759 000 231), and the ligand
preparer's as "`:stage2` measures 1 946 135 390". Those five numbers are honest measurements
of the `:stage2` images and the checks no longer use them: each is 161 bytes light, for the
reason the 2026-12-03 amendment above sets out. The criterion itself is unchanged and needs no
rewording — only the parenthesised numbers do. Proposed: "`mcp-protein-preparer`
(1 948 145 264), `mcp-rcsb-downloader` (1 484 443 112), `mcp-moldina-runner` (1 503 442 522)
and `mcp-docking-ui` (1 759 000 392), measured at `stage-2-done`, do not grow at all", and for
the ligand preparer "a `stage-2-done` build measures 1 946 135 551, so the allowance is
~11.8 MB of code and nothing else". The ceiling, 1 958 000 000, stays as the owner set it.
Until the stage file is corrected, promise and check differ by 161 bytes per image, which is
the one thing A36 exists to prevent — and A36 did not catch it, because it checks the ceiling
and the chemistry numbers, not the four baselines. **A27d now checks exactly this and is red
until EC12 is corrected**, which is deliberate: the measured baselines belong in the promise
as well as in `stage3_support.py`, and had they been there, this trap would have shown up at
planning rather than at the first build. It is a one-sentence edit to a design file, not a
code change; no other check of this stage depends on it.

One residual inconsistency, in prose only: the stage's **Real-data example** says ibuprofen
"differs in hydrogen count and net formal charge". That is true of ibuprofen, but for ATP the
checked observable is the anionic-oxygen count, not the net charge (EC6 says so, and A10
follows EC6).

One environment finding, not a design gap: `mcp-ligand-preparer:latest` on the owner's host
has no `dimorphite_dl` (it predates Stage 1's pin), so the chemistry tier must run against an
image built for this stage. The amended numbers were measured in `:stage2`, which carries the
pinned stack.
