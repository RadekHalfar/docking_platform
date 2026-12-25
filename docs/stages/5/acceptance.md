# Stage 5 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 5`.

Amended 2026-12-26 (`/amend-acceptance 1 5 21`, owner decision): construction only, no check's
expected result changed. Stage 25's EC8 makes `tools/` a regular package, so
`stage5_support.load_redocking()` now returns `importlib.import_module("tools.redocking")` instead
of building a module spec from `tools/redocking.py`'s file path; its name, signature and every
caller are unchanged, and the tool must still import where RDKit is absent. Stage 25's frozen
check A31 (`test_no_test_loads_a_tool_by_file_path`) fails while any module under `tests/` both
calls `spec_from_file_location`/`SourceFileLoader` and names a `tools/` file, which this helper
did.

Spec-test folder: `tests/acceptance/5/` — 56 host checks, 10 chemistry-tier checks (they skip
where RDKit is absent) and 31 validation-tier checks. No characterisation tests (a new tier
changes no behaviour), no port contract suite (no port is added), and no separate eval set: the
validation tier *is* this stage's eval, its pass mark being EC2's hard gate — the best of three
default-PSO repeats within 2.0 Å in-place RMSD, on each of the three complexes.

Run them:

```sh
python3 -m pytest tests/acceptance/5 -p no:cacheprovider                     # host tier
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-ligand-preparer:<tag> \
  python -m pytest tests/acceptance/5/test_stage5_rmsd_chemistry.py \
  -p no:cacheprovider --fail-on-skip                                         # chemistry tier
DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/5 -m validation \
  -p no:cacheprovider                                                        # two real runs
```

## What the checks assume about the interface

Three readings of the design are fixed here, because the checks cannot be written without them.

1. **The statistics compared are EC2's and EC4's**: the gate against the *best* of the three PSO
   repeats (`statistic: "best_of_repeats"`) and against the single Vina run (`"single"`); the
   affinity tolerance against the *median* of the three PSO repeats' best affinities and against
   the single Vina run's best affinity. (The design's summary sentence says "each algorithm's
   best affinity"; EC4's wording — "±1.0 kcal/mol on the median of the PSO repeats" — is the one
   taken, because a single repeat's affinity is exactly what the owner's decision moved away
   from.)
2. **A failing run still writes its report.** `DOCKING_VALIDATION_REPORT` is the only record of
   what a missed gate measured, so A47 reads it after a deliberately failing run.
3. **`rmsd_gate: null` means recorded, not gated**, and carries a non-empty `note` — so the one
   un-gated number in the baseline can never become un-gated silently.

`tools/redocking.py` must import where RDKit is absent (its chemistry imports inside the
functions that need them), because the pure functions are checked on the host tier — which is
also what the design's own test seam 1 asks for.

## Criterion-to-check table

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | The design's public interface | `tests/acceptance/5/test_stage5_redocking_tools.py::test_the_harness_publishes_the_interface_the_design_names` | `tools/redocking.py` imports on the host tier and publishes the nine functions (`rmsd_finding` included) and `RedockingSetupError` |
| A2 | EC3 "the receptor's `dropped_residues` names the native ligand" — the ligand that gets docked is *this* complex's deposited instance | `…test_stage5_redocking_tools.py::test_the_crystal_ligand_block_holds_only_that_components_heavy_atoms` | from a fixture holding MK1 in two chains and two residue numbers, protein atoms, water, another component, `HD21`, a bare `H`, a deuterium `D1` and a mercury `HG`: exactly the three heavy atoms of MK1/B/902, lifted verbatim, terminated by `END`. Mercury stays — the drop is by the element column, not by the atom name |
| A3 | EC3, negative | `…::test_a_component_that_is_not_there_is_a_lookup_error` (4 cases) | an unknown component, the right component in the wrong chain or at the wrong residue, and a component that is elsewhere in the file → `LookupError`, never an empty block |
| A4 | The design's `docking_box`: "max(minimum, extent + padding), rounded to 0.1" | `…::test_the_box_is_the_extent_plus_ten_angstrom_never_under_twenty` (4 cases) | extent `[14.9, 10.2, 7.3]` → `[24.9, 20.2, 20.0]` (1HSG's committed box); `[0,0,0]` → `20³`; `[14.86, 10.149, 3.0]` → `[24.9, 20.1, 20.0]`; `[30.0, 9.999, 10.04]` → `[40.0, 20.0, 20.0]` |
| A5 | The same, with the arguments overridden | `…::test_the_padding_and_minimum_are_the_documented_defaults` | `padding=2.0, minimum=4.0` gives `7.0` from `5.0` and the `4.0` floor from `1.0`; the defaults are 10.0 and 20.0 |
| A6 | EC4 "recorded in the baseline so the box is never re-derived differently" | `…::test_every_committed_box_follows_that_rule` | every committed box is ≥ 20.0 Å per axis, on the 0.1 Å grid, and (above the floor) is what `docking_box` returns for its own extent |
| A7 | EC4 the affinity tolerance — the inside case | `…::test_an_affinity_inside_its_tolerance_is_no_finding` (5 cases) | `affinity_finding` returns `None` on the baseline and exactly at ±1.0 (PSO) or ±0.5 (Vina) on either side |
| A8 | EC4 "an affinity outside tolerance fails with its measured number, to be explained or re-baselined deliberately, never waved through" | `…::test_an_affinity_outside_its_tolerance_is_a_finding_naming_its_measured_number` (4 cases) | a finding line naming the measured number (including the stale-image case, +30.4 kcal/mol) and either the baseline or the tolerance |
| A9 | EC2/EC7 the RMSD gate as a function — the inside case | `…::test_an_rmsd_inside_its_gate_is_no_finding` (3 cases) | `rmsd_finding` returns `None` below the gate, and for a pose exactly on it; 1STP's measured 1.996 Å repeat passes |
| A10 | EC7 "A complex that misses its gate fails the test with its measured numbers" | `…::test_an_rmsd_over_its_gate_is_a_finding_naming_both_numbers` (4 cases) | the design's own misses — PSO 5.949 Å (1HSG), 7.830 Å (1STP), Vina 6.207 Å (6W63) and a hair over at 2.001 Å — each give a finding naming the measured number and the gate |
| A11 | EC4 the committed baseline, through its published reader | `…::test_load_baseline_reads_the_committed_file_from_a_path_or_a_string` | a `Path` and a `str` read the same; three complexes; `budget_seconds` 600; `tier_repeats` `{moldina: 3, vina: 1}`; `preparation_version` equal to the two `PREPARATION_VERSION` constants in the services' source; per-complex gates `{1HSG: 2.0/2.0, 6W63: 2.0/null, 1STP: 2.0/2.0}`; tolerances ±1.0 (PSO) and ±0.5 (Vina) |
| A12 | EC4, negative: an incomplete baseline | `…::test_an_incomplete_baseline_is_refused_rather_than_defaulted` (4 cases) | dropping `complexes`, `tier_repeats`, `budget_seconds` or `preparation_version` raises, and the error names the missing key — a default would silently replace the gate |
| A13 | EC4, negative: a corrupt baseline | `…::test_a_baseline_that_is_not_json_is_refused` | raises |
| A14 | Scope: the baseline carries "the `preparation_version` and image tag that produced them" | `…::test_the_baseline_names_the_images_and_versions_that_produced_it` | a non-empty `image_tag` and `measured` date, and both preparation versions |
| A15 | EC4 with the plan's 2026-12-03 decision on the validation set | `tests/acceptance/5/test_stage5_baseline_and_harness.py::test_the_baseline_records_the_validation_set_the_owner_decided` | exactly 1HSG/MK1 (45 heavy atoms, 14 rotatable bonds), 6W63/X77 (34, 8), 1STP/BTN (16, 5), each with the chain, residue number, centre and box its crystal ligand and box are derived from |
| A16 | EC4, the box the design published | `…::test_the_box_the_design_published_for_1hsg_is_the_one_committed` | 1HSG centre `[13.073, 22.467, 5.557]`, box `[24.9, 20.2, 20.0]` |
| A17 | EC4 "the design's five repeats per complex per setting", and EC2's settings | `…::test_the_baseline_records_the_design_repeats_and_the_settings_they_used` (2 cases) | five `rmsd`, `affinity` and `seconds` entries per complex per algorithm; `settings` carrying `population: 500` (PSO) or `exhaustiveness: 8` (Vina) with `num_modes: 9, cpu: 4`; `statistic` `best_of_repeats` / `single` |
| A18 | EC4 "±1.0 kcal/mol on the median of the PSO repeats … and ±0.5 on the single Vina number" | `…::test_every_recorded_tolerance_is_the_one_the_owner_set` (2 cases) | each recorded `affinity_tolerance` is the owner's number, and each `affinity_baseline` *is* the median of the five repeats it summarises (re-derived here, so neither can drift without its numbers) |
| A19 | EC2 "The median of the three repeats is recorded beside the gate as the drift signal" | `…::test_the_recorded_pso_median_is_the_median_of_its_repeats` | each complex's committed `rmsd_median` equals the median of its own PSO repeats |
| A20 | EC2 the gates, applied to the design's own numbers | `…::test_every_gate_is_the_one_the_owner_set_and_the_design_numbers_pass_it` (2 cases) | the gate per complex per algorithm is the owner's (2.0 Å PSO everywhere; Vina 2.0 Å on 1HSG and 1STP, `null` on 6W63); under `best_of_repeats` the *best* design repeat is inside the gate (so 1HSG's 5.949 Å and 1STP's 7.830 Å repeats are expected to be recorded); under `single` *every* design repeat is; a `null` gate carries a non-empty `note` |
| A21 | EC2 and EC5, the numbers themselves | `…::test_the_tier_repeats_and_the_budget_are_the_numbers_the_stage_promised` | `tier_repeats` is `{moldina: 3, vina: 1}` and `budget_seconds` is 600 |
| A22 | Q7 a runtime number needs its machine | `…::test_the_baseline_records_the_host_its_numbers_came_from` | the baseline's `host` block records the cpu and memory limits |
| A23 | EC5 "the budget is recorded in `docs/benchmarks/redocking.md` (Q7)", the scope's "note on how to re-run it", and the design's single-run invocation | `…::test_the_benchmark_note_says_how_to_re_run_the_tier_and_what_it_may_cost` | the note gives `-m validation` *and* the `tests/validation` single-run form, names `DOCKING_IMAGE_TAG` (the stale-tag risk), names all three complexes and records the budget (600 s / 10 minutes) |
| A24 | EC2 "That behaviour is documented in `docs/benchmarks/redocking.md` as a measured property of Vina's ranking on this ligand, not as a defect", and why three PSO repeats exist | `…::test_the_benchmark_note_explains_the_two_measured_properties_the_gates_rest_on` | the note explains the repeats and the stochastic search, and records 6W63's Vina ranking with the 6.1–6.2 Å distance |
| A25 | EC7 "the stage stops for the owner with the named options … The threshold is never relaxed to make the stage close" | `…::test_the_benchmark_note_names_the_options_on_a_miss` | the note discusses a miss and names swapping the complex, raising exhaustiveness or the population, and the threshold rule |
| A26 | The design's Files table: `CLAUDE.md` | `…::test_claude_md_documents_the_validation_tier_and_the_chemistry_seam` | `CLAUDE.md` carries `-m validation`, points at `docs/benchmarks/redocking.md`, and lists `tests/acceptance/5/test_stage5_rmsd_chemistry.py` in the chemistry-tier command, so the CI `chemistry` job runs the RMSD checks |
| A27 | The design's Files table: `GLOSSARY.md` | `…::test_the_glossary_defines_redocking_validation` | a **Redocking validation** entry beside the existing **Redock**, so the two senses are both defined |
| A28 | The design's level check: `docs/architecture.md` | `…::test_the_architecture_doc_names_the_new_tier_and_its_container` | the tooling section names `chem-runner` and the redocking tier |
| A29 | EC6, the machinery: the one-off chemistry container | `…::test_chem_runner_is_a_dev_profile_service_on_the_chemistry_image` | `chem-runner` in `docker-compose.yml`: `profiles: ["dev"]` (so no plain `up` starts it), image `mcp-ligand-preparer:${DOCKING_IMAGE_TAG:-latest}`, `working_dir: /workspace`, `PYTHONPATH=/workspace`, on `mcp-network`, repository mounted read-only |
| A30 | EC6 "the mtimes under the repository's `orchestrator_output/` and `cache/` … are unchanged" — by construction | `…::test_the_throwaway_override_keeps_chem_runner_off_the_repositorys_folders` | in `docker/compose.harness.yml`, `chem-runner` has `container_name: !reset null` and `volumes: !override` listing only the project's own `harness-*` volumes (where the inner run leaves `/app/cache/validation/<project>/report.json`) plus the read-only repository root — no `./cache` or `./orchestrator_output` bind mount survives |
| A31 | Q6 "The default `pytest` invocation opens no socket and writes no repo state" | `…::test_a_plain_pytest_run_selects_none_of_the_validation_tier` | an inner collection with no `-m` selects nothing under `tests/validation` and not this stage's launcher |
| A32 | EC1 the command that runs the redocking | `…::test_the_validation_marker_selects_the_tier` | `-m validation` selects the tier and the launcher |
| A33 | EC3 and the design's step 2: "The ideal SDF is the bond-order template only; its coordinates are never docked" | `tests/acceptance/5/test_stage5_rmsd_chemistry.py::test_the_crystal_ligand_is_the_deposited_instance_with_the_templates_bond_orders` | a benzene instance handed over with its hydrogens and a template standing 50 Å away gives six carbons at the *instance's* coordinates, with the template's bond orders (a PDB block carries none) |
| A34 | The design's `crystal_ligand`: "Raises RedockingSetupError when the template and the instance do not match" | `…::test_a_template_that_is_not_that_component_is_a_typed_setup_error` | `RedockingSetupError`, not RDKit's bare `ValueError("No matching found")` |
| A35 | The design's `centre_and_extent` and step 3 | `…::test_the_centre_and_extent_are_the_conformers_own_numbers` | acetic acid's four heavy atoms give centre `[1.425, 0.0, 0.0]` and extent `[2.1, 2.2, 0.0]`, and `docking_box` turns that into `20³` |
| A36 | The design's `heavy_skeleton`: "A charge- and hydrogen-blind copy" | `…::test_the_heavy_skeleton_is_a_charge_and_hydrogen_blind_copy` | eight atoms become four, no hydrogen, no formal charge, the heavy-atom coordinates unchanged, and the molecule handed in keeps its hydrogens and its −1 charge |
| A37 | Seam 2's "an RMSD that is not symmetry-corrected" | `…::test_a_symmetry_equivalent_pose_measures_zero` | a benzene ring turned 60° onto itself measures 0.000 where an atom-order RMSD would report 1.390 |
| A38 | EC2 "within 2.0 Å **in-place** RMSD of the crystal pose", and step 8's reason for `CalcRMS` | `…::test_the_rmsd_is_measured_in_place_so_a_displaced_pose_cannot_pass` (2 cases) | the same conformation 1.5 Å away measures 1.500, and 2.5 Å away measures 2.500, misses the 2.0 Å gate and produces a `rmsd_finding`; the value is rounded to 0.001. (`GetBestRMS` returns 0.000 for both — measured, RDKit 2026.09.1) |
| A39 | Seam 2 "a protonation difference breaking the atom match" | `…::test_a_protonation_difference_does_not_break_the_atom_match` | a deprotonated pose against the neutral crystal record, same heavy-atom coordinates → 0.000 |
| A40 | Seam 2, the hydrogens | `…::test_the_hydrogens_do_not_enter_the_rmsd` | two molecules with the same heavy atoms and four hydrogens 5 Å out of place → 0.000, where an all-atom RMSD would report 3.536 |
| A41 | EC1 "`python3 -m pytest -m validation` on Stage 1's throwaway-stack harness re-docks all three complexes" | `tests/acceptance/5/test_stage5_validation_run.py::test_the_validation_tier_passes_against_a_throwaway_stack` | the published command exits 0; its output is the finding when it does not |
| A42 | EC1 "reports, per complex, every repeat's best-pose RMSD, the mode affinities and the elapsed seconds, for both search algorithms" | `…::test_the_run_reports_every_repeats_rmsd_affinities_and_seconds` (6 cases) | per complex per algorithm: one RMSD, one mode list and one elapsed time per repeat — three for PSO, one for Vina — each mode list ranked best first with a negative best affinity |
| A43 | The design's stale-tag risk | `…::test_the_report_names_the_images_the_numbers_came_from` | the report records the image tag it ran against |
| A44 | EC2, the hard gate: "at least one of three repeats … within 2.0 Å in-place RMSD of the crystal pose" | `…::test_the_best_of_the_three_pso_repeats_is_within_two_angstrom` (3 cases) | `rmsd_finding(best of the three repeats, the baseline's gate)` is `None`; a miss fails naming all three repeats and EC7's options. The gate read from the baseline must be the hard 2.0 Å |
| A45 | EC2 "The median of the three repeats is recorded beside the gate as the drift signal" | `…::test_the_three_pso_repeats_support_a_median_and_none_is_absurd` (3 cases) | three repeats are reported, and their median is inside the complex's own docking box; the committed median is named in the message. Deliberately weak — the median is a signal, not a gate |
| A46 | EC2, the Vina cross-check "gated per complex as the baseline says" | `…::test_the_vina_run_is_gated_exactly_as_the_baseline_says` (3 cases) | one Vina run per complex; 1HSG and 1STP judged against 2.0 Å by `rmsd_finding`; 6W63's gate is `null`, so its number is recorded and its baseline `note` must say why |
| A47 | EC3 "Every run is evidence about the trustworthy preparation path, asserted per complex" | `…::test_the_run_is_evidence_about_the_trustworthy_preparation_path` (3 cases) | per complex: receptor `meeko_polymer` / `amber` / `propka`, ligand `meeko` with `ph_applied: true`, poses `meeko`, both `preparation_version` values equal to the services' constants, and the native ligand's component id among the receptor's `dropped_residues` |
| A48 | EC4 the measured statistic against the committed tolerance | `…::test_the_affinity_statistic_is_inside_its_committed_tolerance` (6 cases) | `affinity_finding(median of the three PSO repeats' best affinities ∥ the single Vina best affinity, baseline, tolerance)` is `None`; otherwise its finding line, with every repeat's number, is the failure |
| A49 | EC5 "One full run finishes inside 10 minutes wall clock on the owner's host" (Q7) | `…::test_one_full_run_finishes_inside_the_wall_clock_budget` | the report's `elapsed_seconds` ≤ 600; the launcher's own wall clock (stack included) is named in the message |
| A50 | EC6 "the tier asserts the `dockingtest-` project name it created" | `…::test_the_run_used_a_throwaway_project_and_left_none_behind` | the report names a `dockingtest-` project; every compose project that appeared while the tier ran is a throwaway one; none is still up afterwards |
| A51 | EC6 "the `mcp-*` containers' ids and start times … are unchanged across the run" | `…::test_the_owners_containers_are_the_same_containers_as_before` | the same container names, ids and `StartedAt` before and after |
| A52 | EC6 "and the mtimes under the repository's `orchestrator_output/` and `cache/` are unchanged" | `…::test_nothing_under_the_repositorys_output_and_cache_folders_changed` | every entry under both folders keeps its mtime; a changed path is named |
| A53 | EC7 "A complex that misses its gate fails the test with its measured numbers (all three repeats) and the stage stops for the owner" | `…::test_a_complex_that_misses_its_gate_fails_with_its_measured_numbers` | a second tier run against a baseline whose every gate is 0.01 Å (`DOCKING_VALIDATION_BASELINE`) exits non-zero, names the gate it missed and one of the RMSDs it measured, and still writes its report |
| A54 | Q1 scientific integrity, end to end | A44 + A46 + A47 + A48 together | three real complexes, docked through the real services, each pose measured in place against its crystal structure, with the preparation path asserted and the affinities inside their recorded tolerances |

## Real-data run (performed by the owner)

This stage *is* the real-data example: three real complexes docked end to end, each pose
measured against its crystal structure. Build the images for the stage first — the design
measured that the owner's `latest` images predate Stage 2 and produce `manual_rigid` receptors
with +30 to +63 kcal/mol PSO affinities.

```sh
./docker_build.sh --tag stage5

# 1) the measurement itself, in the chemistry image (A33-A40)
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-ligand-preparer:stage5 \
  python -m pytest tests/acceptance/5/test_stage5_rmsd_chemistry.py \
  -p no:cacheprovider --fail-on-skip

# 2) the real redocking (A41-A54): one passing run plus one deliberately failing run,
#    so about twice the design's measured ~6 minutes
DOCKING_IMAGE_TAG=stage5 python3 -m pytest tests/acceptance/5 -m validation \
  -p no:cacheprovider
```

Expected: (1) ten passed. (2) thirty-one passed, and the live stack on this machine still shows
the same `mcp-*` containers, with the same start times, afterwards. The second, failing run
(A53) is expected to print the tier's own gate findings — that is what it is for; only the
acceptance check's own verdict counts.

`python3 -m pytest -m validation` (EC1's own wording) runs the tier three times — the builder's
`tests/validation`, this stage's launcher and its miss run. Command (2) above runs it twice;
`python3 -m pytest tests/validation -m validation` runs the builder's half alone, which is the
single-run invocation `docs/benchmarks/redocking.md` records.

## Negative and edge cases

- An atom named `HG` whose element column says mercury → kept; `HD21`, a bare `H` and a
  deuterium `D1` → dropped (A2): the drop is by the element column, which is also what keeps
  6W63's X77 (32 explicit hydrogens in the PDB entry) from being docked with them.
- The same component in another chain or at another residue number, and another component at the
  same chain and residue number → not extracted (A2).
- A component that is not in the file → `LookupError`, not an empty block (A3).
- An extent of zero on every axis → the 20 Å floor still applies per axis (A4).
- A template that is not that component → `RedockingSetupError` with the complex named (A34).
- A pose turned 60° onto itself → 0.000; the same pose 1.5 Å away → 1.500 (A37, A38): symmetry
  is corrected, position is not.
- A deprotonated pose against a neutral crystal record, and hydrogens 5 Å out of place → the
  heavy-atom number is unchanged (A39, A40).
- One PSO repeat that misses while another finds the pose → the gate passes (A44, A20): that is
  what a best-of-three gate means, and the design's own 5.949 Å and 7.830 Å repeats are in the
  committed baseline.
- *Every* PSO repeat missing → the gate fails with all three numbers (A44, A53).
- A Vina number over its gate on 1HSG or 1STP → fails; the same distance on 6W63 → recorded,
  because its gate is `null` and its note says why (A46).
- An RMSD exactly on its gate → no finding; a hair over → a finding (A9, A10).
- An affinity exactly at its tolerance → no finding; a hair outside → a finding (A7, A8).
- A baseline missing a key, or not JSON → refused, not defaulted (A12, A13).
- A plain `pytest` run → selects none of the redocking tier (A31).

These were each exercised while the checks were written, against a reference implementation and
a hand-built report: the 46 host checks that do not need this stage's docs and compose changes
pass on a plausible implementation and a baseline in the design's format, all 10 chemistry
checks pass in `mcp-ligand-preparer:stage4`, all 31 validation checks pass on a well-formed
report, and twelve deliberately
broken reports (a missed gate, a Vina number over its gate, a median outside the box, a
`manual_rigid` receptor, a native ligand not dropped, an affinity drift, a missing repeat,
unranked modes, an over-budget run, a non-throwaway project, a restarted `mcp-*` container, a
touched `cache/`) each fail the check that owns them.

## Not covered

- **Flake.** The gate is a best-of-three over a seedless search, so it carries the design's own
  residual flake (~0.8% per complex, ~2% per run). Nothing here can tell that flake from a
  regression; a red run is re-run before it is believed, and the recorded median and the
  affinity tolerance are what carry drift.
- **The drift signal as a gate.** A45 only fails when the median leaves the docking box. EC2
  records the median deliberately without gating it, so a slow degradation inside the box is
  reported by the number, not caught by a check.
- **`DOCKING_VALIDATION_REPEATS`.** The tier's repeat counts come from the baseline's
  `tier_repeats`; nothing here exercises the environment override, and the design's own default
  for it (`1`) reads oddly beside `tier_repeats`.
- **The orchestrator, the job folder, the CLI and both GUIs.** The tier calls the tool services
  directly, so nothing here shows that the front ends dock the same way (design, seam 3).
- **The two receptor-fallback findings** the design measured (3PTB's insertion codes, 3ERT's
  pdb2pqr exit 1) are filed in `.scratch/stage5-findings/issues/` and out of scope; no check
  here fails for them.
- **Charges in the score.** The engine's Vina scoring function has no electrostatic term (plan,
  2026-12-02), so A47's `charges: "amber"` is evidence that real charges were computed, not that
  they moved an affinity.
- **Vina's best-of-nine-modes number** (1.1–1.7 Å on 6W63, which the design quotes as the reason
  the ranking, not the docking, is at fault) is not in the report's shape, so no check compares
  it. If the owner wants that number watched, the report needs a field for it.
- **A bond-order difference** between the pose and the crystal record (a carboxylate flip, for
  instance) is not pinned either way: the design makes the skeleton charge- and hydrogen-blind,
  not bond-order-blind.
- **Insertion codes and altlocs** in the extracted component: no validation complex has them
  (3PTB, which does, was dropped from the set), so `crystal_ligand_block` is not checked for
  them.
- **A missing element column** (columns 77-78 absent, as in some hand-edited PDB files): the
  design does not say what should happen, so nothing checks it.
- **Anything the owner's stack does to itself while the tier runs** (design, seam 4). A52
  compares mtimes, so a job the owner starts during the run makes it red; it names the changed
  paths, and the run is repeated with the stack idle.
- **Mutation testing** of `tools/redocking.py` is the close checklist's, not an acceptance check.
- **CI.** The validation tier never runs there (too slow, needs the binary and RCSB), so none of
  A41–A54 can redden a CI run; the plan's process note records that deviation. The chemistry
  checks (A33–A40) do run there, through `CLAUDE.md`'s chemistry-tier list (A26).
