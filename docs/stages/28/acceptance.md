# Stage 28 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner approves
the stage. Changes only through `/amend-acceptance 28`, or as a rewire by the builder (playbook
rule P-1.10, commit footer `Rewire: 28`).

Executable checks live in `tests/acceptance/28/` (all marked `acceptance`). Three tiers, because
the chemistry lives in one image and the two real receptors come over the network:

- host tier (the default run), hermetic, no chemistry (text, JSON and one `tools/list` request):
  `python3 -m pytest tests/acceptance/28/test_stage28_insertion_codes.py tests/acceptance/28/test_stage28_contract.py -p no:cacheprovider`
- receptor tier — the receptor itself, needs pdb2pqr and PROPKA, so the **protein**-preparer test
  image, after `./docker_build.sh --tag <tag> --test`:
  `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace mcp-protein-preparer-test:<tag> python -m pytest tests/acceptance/28/test_stage28_receptor_chemistry.py -p no:cacheprovider --fail-on-skip`
  (≈15 s: two real 6LU7 runs plus one pdb2pqr run)
- receptor **and** live tier — 3PTB and 3ERT as RCSB serves them (EC7), the same image with
  `-m integration` added and `tests/acceptance/28/test_stage28_real_receptors.py` as its file.

**The stage must add `tests/acceptance/28/test_stage28_receptor_chemistry.py` to the receptor
tier in all four places in one change** — `tools/tiers.py`, the CI `receptor-chemistry` job,
CLAUDE.md's "Receptor tier" bullet and `docs/DOCKER_DEPLOYMENT.md` — or Stage 25's frozen manifest
checks fail. `D::test_the_receptor_tier_manifest_names_this_stages_chemistry_check` is the
executable half of that obligation (a check that never runs in CI is not a check, Q6); the other
three places are held to the manifest by Stage 25. `test_stage28_real_receptors.py` is
deliberately **not** in the manifest: it is `integration`-marked, and the manifest's command runs
without `-m`, so it would be collected and deselected there.

File names below are relative to `tests/acceptance/28/`; `I` =
`test_stage28_insertion_codes.py` (host), `D` = `test_stage28_contract.py` (host),
`C` = `test_stage28_receptor_chemistry.py` (receptor tier), `L` =
`test_stage28_real_receptors.py` (receptor + live tier). Shared helpers and the measured numbers
are in `stage28_support.py`, which also holds `plant_insertion_code`, the probe's own recipe for
deriving the insertion-coded fixture from the committed
`docs/stages/22/rcsb-fixtures/6LU7.pdb` — the stage commits no new structure.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1 "A receptor whose PQR carries an insertion-coded residue reaches the trustworthy path: `conversion_method == "meeko_polymer"`, `charges == "amber"`, `ph_applied is True`, `ph_method == "propka"`, and no `fallback_reason`" | `C::test_a_receptor_with_an_insertion_coded_residue_reaches_the_trustworthy_path` | On the planted 6LU7: those four values exactly, no `fallback_reason`, and the batch `status: "ok"`. Today (measured 2026-12-27 in `mcp-protein-preparer-test:r13`) this entry reads `manual_rigid` with `fallback_reason: "Meeko could not build a receptor Polymer: invalid literal for int() with base 10: '100A'"` and the batch reads `partial` |
| A2 | EC1 "measured on the planted-code 6LU7, whose 2918 atoms match the clean run's" | `C::test_the_insertion_coded_receptor_has_the_atoms_and_types_of_the_clean_one` | `final_atoms == 2918` for both runs, 2918 atom lines in the planted receptor PDBQT, and the two runs' AutoDock type histograms are equal — one renumbered residue changes no chemistry (both measured: `{C: 1300, HD: 529, OA: 449, N: 398, A: 213, SA: 22, NA: 7}`, the same histogram Stage 2 pins for the golden receptor) |
| A3 | EC1's precondition — the stage's measurement "pdb2pqr writes insertion-coded residues into the PQR residue-number field unchanged … Meeko 0.8 parses that field with `int()`" | `C::test_pdb2pqr_writes_the_insertion_code_into_the_pqr_residue_field` | `run_pdb2pqr` on the planted file writes a PQR whose only non-integer residue field is `100A`, on at least the 9 deposited atoms (22 rows measured, hydrogens added) and in chain A alone. Without this, A1 could pass on an input that never carried the defect |
| A4 | EC2 "The renumbering is inert without insertion codes: `renumber_insertion_codes(text) == (text, {})` for a PQR whose residue fields are all integers" | `I::test_a_pqr_whose_residue_fields_are_all_integers_comes_back_unchanged_with_an_empty_map`, `I::test_the_committed_6lu7_text_is_returned_unchanged_and_renumbers_nothing` | The step returns the text byte for byte and an empty map, for a two-chain synthetic PQR and for the 2500 real atom rows of the committed 6LU7 |
| A5 | EC2 "and the golden 6LU7 receptor stays byte-identical" (the guard for Stage 2's byte-exact golden file and its His172 pH check) | `C::test_a_receptor_without_insertion_codes_is_renumbered_nowhere` | For the clean 6LU7 run: `renumbered_residues == {}` and **no** (chain, residue number) of the prepared receptor PDB is one the deposited file does not have (measured today: 0 invented pairs). Stated as the invariant rather than as a second byte comparison, so Stage 2's frozen A4 stays the one place that pins the golden bytes |
| A6 | EC3 "Every renumbered residue is named in `renumbered_residues` by its deposited identity" | `I::test_every_insertion_coded_residue_is_named_by_its_deposited_identity`, `I::test_the_renumbered_text_carries_no_field_int_cannot_read` | For a PQR carrying `A/100A`, `A/100B` and `B/100A` beside integer-fielded residues: the map's keys are exactly those three `"<chain>/<field>"` identities, every value an `int`, no integer-fielded residue named; the returned text has no residue field `int()` cannot read and the same number of atom rows |
| A7 | EC3 "and the number it was given is free (no two residues share one)" | `I::test_no_two_residues_end_up_sharing_a_number`, `I::test_a_residue_whose_field_is_already_an_integer_keeps_its_number`, `I::test_nothing_but_the_residue_field_changes` | After the step each (chain, number) belongs to exactly one deposited residue (no residue merged into another), the map's value for each renumbered identity is that residue's new number, an already-integer field keeps the number the deposit gave it, and every byte outside columns 23-27 of every row is untouched. Free-number *policy* is left open: only collision-freedom is asserted |
| A8 | EC3 at the level of the produced receptor, with the design's risk "a renumbered residue's number reaches the written PDBQT and PDB" | `C::test_the_renumbered_residue_is_named_by_its_deposited_identity_and_reached_the_receptor` | For the planted run: `renumbered_residues` has exactly one entry, keyed `A/100A`; the prepared PDB carries that residue under the number it was given, with lysine's heavy atoms (`N, CA, C, O, CB, CG, CD, CE, NZ` — measured at `A/307`); and neither `A/100A` nor `A/100` is in the prepared receptor, which is why the map back exists |
| A9 | EC4 "`dropped_residue_ids` reports (chain, number, name) per dropped residue, so a residue dropped from one chain while a same-named one survives in another is visible" | `I::test_a_residue_dropped_from_one_chain_only_is_reported_with_its_chain_and_number` | HEM dropped from chain B while chain A keeps its own: the new field reports exactly `{(B, 400, HEM)}` as `{"chain", "number", "name"}` objects, while `dropped_residue_names` still reports `[]` — `.scratch/stage5-findings/issues/03` side by side with its fix |
| A10 | EC4 "a receptor with nothing dropped reports an empty list" | `I::test_a_receptor_with_nothing_dropped_reports_an_empty_list` | `dropped_residue_ids == []` when the PQR holds every residue the input did |
| A11 | EC4 with EC5 — the two fields tell one loss | `I::test_both_dropped_fields_name_the_same_residues_when_no_name_is_split_across_chains` | For an input with nothing split across chains (a ZN dropped, a water dropped): the new field reports `{(A, 500, ZN)}` and its names are exactly `dropped_residues`; neither field reports the water, because dropping it is what `remove_waters` asked for |
| A12 | EC4 on real data | `C::test_dropped_residue_ids_names_each_dropped_residue_by_chain_and_number` | For 6LU7 the new field reports the three components of the N3 inhibitor with the chain and number the deposited file gives them — `(C, 1, 02J)`, `(C, 5, PJE)`, `(C, 6, 010)`, read out of the committed structure at test time — and its names are exactly `dropped_residues` |
| A13 | EC5 "`dropped_residues` is unchanged: the same names, in the same order, for the 6LU7 case that pins `["010", "02J", "PJE"]`" | `C::test_dropped_residues_is_unchanged[clean_run]`, `[planted_run]` | Both the clean and the renumbered 6LU7 run report `["010", "02J", "PJE"]` in that order (measured today on the clean run; the planted run reports `[]` today, because it takes the fallback) |
| A14 | EC5, hermetically — the field's meaning, not only its value | `I::test_dropped_residues_keeps_its_name_only_meaning` | `dropped_residue_names` still returns a sorted list of residue *name* strings (`["HEM", "ZN"]`), so its readers (`_dropped_atom_count`, `tools/redocking_run._receptor_facts`, the Stage 5 checks) keep working. Passes today: it is the "unchanged" half of the promise |
| A15 | EC6 "The contract declares both fields optional" | `D::test_the_schema_declares_the_new_field_as_an_optional_property[dropped_residue_ids]`, `[renumbered_residues]`, `D::test_the_result_fields_earlier_stages_made_required_stay_required` | Both names are in `$defs.preparedProtein.properties` and in neither `required` list; the ten fields required before the stage are still required, so "optional" loosens nothing. Optional is load-bearing: `tests/service_stubs.py::stub_protein_preparer` replaces the whole polymer path and feeds the frozen contract-tier producer check |
| A16 | EC6 with public interface 3 — what each field holds | `D::test_the_schema_says_what_dropped_residue_ids_holds`, `D::test_the_schema_says_what_renumbered_residues_holds` | `dropped_residue_ids` is an array whose items declare `chain`, `number` and `name`; `renumbered_residues` is an object; both carry a non-empty description |
| A17 | EC6 "every example validates, `tools/check_contracts.py` passes" and "The committed examples gain the fields" | `D::test_every_committed_example_validates_against_the_schema`, `D::test_a_producer_example_shows_both_new_fields_with_real_values`, `D::test_the_contract_checker_passes_on_this_repository` | Every committed `prepare_proteins.*.json` validates against `$defs.prepare_proteins`; at least one example entry carries both fields, its `dropped_residue_ids` names the same residues as its own `dropped_residues` and its `renumbered_residues` is a map; `python3 tools/check_contracts.py` exits 0 |
| A18 | EC6 "the contract page names them with a real example", and `server.py`'s nested `returns` map | `D::test_the_contract_page_publishes_a_new_version_with_a_changelog_row_naming_both_fields`, `D::test_the_contract_page_documents_the_new_field_in_the_per_receptor_table[*]`, `D::test_the_contract_pages_real_example_shows_both_new_fields`, `D::test_the_tool_declares_the_new_per_receptor_fields[*]` | `docs/contracts/protein-preparer.md` publishes at least 1.4.0 with a changelog row for that version naming both fields; the per-receptor entry table has exactly one row per field, each saying what it holds; one JSON example on the page shows both; `prepare_proteins`' `returns` map, as the real protein-preparer server's `tools/list` declares it, names both inside its one `prepared_proteins` entry |
| A19 | EC7 "3PTB prepares on the trustworthy path and 3ERT's fallback reason carries pdb2pqr's own message — both measured once on real data" | `L::test_3ptb_prepares_on_the_trustworthy_path`, `L::test_3erts_reason_carries_pdb2pqrs_own_message_or_it_prepares` (receptor + live tier) | 3PTB, downloaded from RCSB, really carries `184A`, `188A` and `221A`, and prepares with `meeko_polymer` / `amber` / `propka`, no `fallback_reason`, all three identities in `renumbered_residues`, and no non-integer residue field in the prepared PDB. 3ERT either prepares on the trustworthy path, or falls back with a reason that names pdb2pqr and is more than the bare `pdb2pqr exited 1: RuntimeError` the issue recorded |
| A20 | EC7 "… and recorded in this stage file" | `D::test_the_stage_file_records_what_3ptb_prepared_as`, `D::test_the_stage_file_records_3erts_fallback_reason_in_full` | `docs/stages/28/stage.md` has a line naming 3PTB together with `meeko_polymer`, and a line naming 3ERT together with pdb2pqr's own message (`pdb2pqr exited …`) or with `meeko_polymer` if it prepares after all. The measurement is the owner's real-data run; this pins that its answer is written down |
| A21 | Q6 "a check that never runs in CI is not a check", and the stage's four-place note | `D::test_the_receptor_tier_manifest_names_this_stages_chemistry_check` | `tools.tiers.TIERS["receptor"].files` names `tests/acceptance/28/test_stage28_receptor_chemistry.py`; Stage 25's frozen checks then force the CI job, CLAUDE.md and `docs/DOCKER_DEPLOYMENT.md` to agree |
| A22 | The fixture's honesty: "the stage needs no new committed structure: a hermetic fixture is derived from a committed one at test time" | `I::test_the_planted_fixture_is_the_committed_file_with_one_column_changed` | `plant_insertion_code` changes exactly the 9 atom lines of chain A residue 100, each only in column 27 (which was blank), leaves every other byte alone, and produces a file whose only non-integer residue field is `100A` with no `A/100` left. Passes today |
| A23 | Q1 Scientific integrity: "the receptor PDBQT carries real AutoDock atom types and partial charges"; "a parameter that is not applied says so in the result" | A1, A2, A8, A19 | as above — a whole protein family (the chymotrypsin-numbered serine proteases) stops being silently confined to the charge-free fallback |
| A24 | Q6 Suite trustworthiness: "The default `pytest` invocation opens no socket and writes no repo state" | Manual: the host run in the real-data section | The host-tier modules open no socket, start no subprocess but `tools/check_contracts.py`, and write nothing: every receptor run is in the image tiers, under `tmp_path`. `git status --porcelain` unchanged and no "test-suite guards" section |

## Real-data run (performed by the owner)

```
# 0. Build the stage's images, including the -test images (never touching :latest)
./docker_build.sh --tag stage28 --test

# 1. The host tier (hermetic: the renumbering, the per-chain field, the contract)
PLAYBOOK_RUN_ALL_SPECS=1 python3 -m pytest tests/acceptance/28 -p no:cacheprovider
git status --porcelain

# 2. The receptor tier: the insertion-coded 6LU7 really prepared
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-protein-preparer-test:stage28 python -m pytest \
  tests/acceptance/28/test_stage28_receptor_chemistry.py -p no:cacheprovider --fail-on-skip

# 3. EC7, on the two receptors the defects were found on (downloads from RCSB)
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-protein-preparer-test:stage28 python -m pytest \
  tests/acceptance/28/test_stage28_real_receptors.py -m integration -p no:cacheprovider

# 4. The stage's real-data example by hand: 3PTB's result, to be recorded in the stage file
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-protein-preparer-test:stage28 python -c "
import json
from services.rcsb_downloader import RCSBDownloader
from services.protein_preparer import ProteinPreparer
p = RCSBDownloader().download_protein('3PTB', '/tmp/dl', 'pdb')['file_path']
r = ProteinPreparer().prepare_proteins([p], '/tmp/out')
print(json.dumps(r['prepared_proteins'][0], indent=1))
print(json.dumps(ProteinPreparer().prepare_proteins(
    [RCSBDownloader().download_protein('3ERT', '/tmp/dl', 'pdb')['file_path']],
    '/tmp/out3'), indent=1)[:2000])
"

# 5. Stage 2 and Stage 5 stay green: the golden receptor, the His172 pH pair, the redocking gate
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-protein-preparer-test:stage28 python -m pytest \
  tests/acceptance/2/test_stage2_receptor_chemistry.py tests/characterization/2 \
  tests/test_protein_preparer.py -p no:cacheprovider --fail-on-skip
DOCKING_IMAGE_TAG=stage28 python3 -m pytest tests/validation -m validation
```

Expected: steps 1-3 green with no skips in the image runs. Step 4 prints 3PTB with
`conversion_method: "meeko_polymer"`, `charges: "amber"`, `ph_method: "propka"`, a
`renumbered_residues` naming `A/184A`, `A/188A` and `A/221A`, and a `dropped_residue_ids` carrying
chain-and-number triples; those values and 3ERT's `fallback_reason` in full go into
`docs/stages/28/stage.md`, which A20 then reads. Step 5 green — in particular the byte-exact
golden 6LU7 receptor and the pH 5.0/8.0 His172 pair, which the renumbering must not touch, and the
redocking gate at 1HSG, 6W63 and 1STP.

## Negative and edge cases

- A PQR with no insertion code at all → the text back byte for byte and an empty map (A4); the
  prepared receptor invents no residue number (A5). This is the whole risk of the stage.
- A residue whose field is already an integer, in a file that also holds coded ones → keeps its
  deposited number; only the coded ones move (A6, A7).
- `100A` in two different chains, and `A/100` beside `A/100A` → both coded residues are renumbered,
  neither collides with the integer-fielded residue of the same number (A6, A7).
- A renumbered residue taking a number another residue already has → A7 fails, naming the merged
  residues.
- A residue dropped from one chain while a same-named one survives in another → reported by
  `dropped_residue_ids`, invisible to `dropped_residues` (A9); the second half is the old field's
  *unchanged* meaning, not a defect to fix here.
- Nothing dropped → an empty list, not a missing key (A10).
- A water dropped by `remove_waters` → named by neither field (A11).
- The two new properties declared `required` → the frozen contract-tier producer check would fail
  on `stub_protein_preparer`; A15 fails first, in this stage's own folder.
- An example gaining `dropped_residue_ids` whose names disagree with its own `dropped_residues`
  → A17 fails.
- 3ERT reporting a bare exception class again (`pdb2pqr exited 1: RuntimeError`) → A19 fails.
- The receptor-tier file left out of `tools/tiers.py` → A21 fails; added there alone → Stage 25's
  frozen checks fail for CI, CLAUDE.md and `docs/DOCKER_DEPLOYMENT.md`.
- The planted fixture changing anything but column 27 of one residue → A22 fails, so A1-A3, A8 and
  A13 cannot pass on an input that is not the committed structure plus one insertion code.

## Harness needed

No new `tests/harness/` function. A18 builds the protein-preparer server with the existing
`stubbed_tool_server` and `auth_headers`. The receptor path has no builder there, and
`tests/acceptance/2/stage2_support.py` cannot be imported across spec folders, so this stage's
folder carries its own `stage28_support.py` (`prepare`, `only_entry`, `receptor_text`,
`prepared_pdb_text`, `plant_insertion_code`, the PQR readers and builders).

The **public interface** these checks call that does not exist yet (the builder adds it; every
check above fails with `ImportError` until then):

- `services.protein_preparer.receptor.renumber_insertion_codes(pqr_text) -> (str, dict[str, int])`
  — the stage file's public interface 1.
- `services.protein_preparer.receptor.dropped_residue_ids(source_text, pqr_text) -> list[dict]` —
  **not named in the stage file's public interface section** (see "Gaps in the stage design"): the
  text-level producer of the `{"chain", "number", "name"}` triples, the counterpart of today's
  `dropped_residue_names(source_text, pqr_text)`. EC4 is a hermetic criterion, so it needs a
  public step that takes the two texts; the entry field alone is only reachable through a real
  pdb2pqr run.
- the two additive per-receptor result fields `dropped_residue_ids` and `renumbered_residues`
  (public interface 3), read off a `prepare_proteins` entry.

## Conflicts with frozen checks

None. Both result fields are additive and optional and the renumbering is inert on every committed
fixture, so the frozen checks these promises touch stay green. Checked in the frozen sets the
owner named:

- **No frozen row asserts set-equality on a `prepared_proteins` entry's keys.**
  `tests/acceptance/14/test_stage14_tools_list.py::test_each_tool_declares_returns_equal_to_its_contracts_result_properties`
  compares `set(returns)` with the schema's **top-level** result properties, and
  `stage14_support.assert_conforms` asserts `set(result) <= result_properties(tool)`, also
  top-level. The per-entry fields live inside the `prepared_proteins` value, which neither reads;
  `tests/acceptance/14/test_stage14_contracts.py::test_the_required_result_fields_of_earlier_stages_are_required`
  uses `<=` on the entry's `required` list, which A15 keeps true. No `$defs` sets
  `additionalProperties: false`.
- **`tests/characterization/2/test_pdb_geometry_unchanged.py` does not pin `PdbAtomRecord`'s field
  set.** It reads named attributes (`record_type`, `atom_name`, `res_name`, `chain`, `res_num`,
  `x`, `y`, `z`, `element`) one by one and never compares the record, a tuple of all its fields or
  `dataclasses.fields(...)`; nothing in the repository constructs a `PdbAtomRecord` positionally
  outside `parse_pdb_atom_line` itself. So giving it an insertion-code field (the R1-29 fold-in
  option) needs **no** `/amend-acceptance 2` — provided the new field has a default or every
  construction site is updated, and provided `res_num` keeps meaning the number without the code,
  which those rows do pin (`res_num == "1"`, `("HOH", "B", "101")`).
- `tests/acceptance/5/test_stage5_validation_run.py` reads `dropped_residues` as names
  (`str(name).upper()`), which A13 and A14 keep unchanged.
- Stage 2's byte-exact golden receptor (A4) and His172 pH pair (A6) are guarded by A4, A5 here
  rather than re-asserted.

One **obligation**, not a conflict: the new receptor-tier file makes Stage 25's frozen manifest
checks fail until `tools/tiers.py`, the CI `receptor-chemistry` job, CLAUDE.md's "Receptor tier"
bullet and `docs/DOCKER_DEPLOYMENT.md` all name it. Those four files are not the acceptance
author's to edit; the builder updates them in one change (A21).

## Gaps in the stage design

1. **The public interface section names only `renumber_insertion_codes`, but EC4 is a hermetic
   criterion.** `dropped_residue_ids` is described as a *result field*; the text-level step behind
   it is left to the "Open defects" table ("one triple-producing function behind the two
   text-based rules"). Without a public step taking `(source_text, pqr_text)`, EC4's per-chain case
   could only be checked through a real pdb2pqr run, which is the one thing the design keeps out of
   the host tier. Proposed wording for the public interface:
   `dropped_residue_ids(source_text: str, pqr_text: str) -> List[Dict[str, str]]` in
   `services/protein_preparer/receptor.py`, "the residues of *source_text* absent from *pqr_text*,
   as `{"chain", "number", "name"}` triples; waters excluded, as `dropped_residue_names` excludes
   them". These checks are written against that signature.
2. **EC3's "free" is not defined as per chain or global.** A7 asserts only collision-freedom (no
   two deposited residues share one (chain, number) afterwards), which both readings satisfy, so
   the builder is free either way; the stage file could say so.
3. **EC7 is a measurement, not a behaviour.** Its executable half (A19) needs the network and the
   chemistry image at once, so it lives in a live-tier module that CI never runs; A20 only checks
   that the answer is written into the stage file. Named under "Not covered" too.

## Not covered

- **Which number a renumbered residue gets.** The probe measured `A/100A → 307`, but A6-A8 pin
  only that the number is an integer, is free, and is the one `renumbered_residues` reports. A
  different policy (append after the highest number in the chain, renumber the whole chain) passes.
- **That the renumbered receptor docks well.** Stage 5's recorded numbers do not cover a
  trustworthy-path trypsin; the redocking gate stays at 1HSG, 6W63 and 1STP (owner, 2026-12-27).
  If 3PTB then redocks badly, that is a stop-and-decide, not a relaxed gate (G2).
- **Whether 3ERT is preparable at all.** A19 accepts either answer, because the stage's own scope
  is to make pdb2pqr's message visible and re-measure once.
- **The deposited insertion code as data.** Nothing here asks the receptor to *carry* the code
  (a Meeko-acceptable field was the rejected option); `renumbered_residues` is the only map back,
  and no consumer resolves a residue number (the box picker and the runner's box check read
  coordinates only).
- **`keep_residues` speaking the new identity.** The triples are a report, not a request;
  `keep_residues` still names residues by name and still cannot be honoured on this path (Stage 2's
  A21).
- **The deployed service's answer.** A18 asks the real server class for `tools/list` through Flask's
  test client, with stand-in chemistry and no socket. Asking a running container is Stage 14's
  Docker-tier check, which compares the top-level `returns` fields only, not those inside a
  `prepared_proteins` entry.
- **Determinism beyond this host and image.** The atom counts and type histograms were measured on
  x86-64 in `mcp-protein-preparer-test:r13` with the pinned stack; A2 compares the two runs with
  each other, so a different build could shift both without failing.
- **The CI legs for the two new host-tier modules.** They are plain host-tier files, picked up by
  the existing host job; only the receptor-tier file needs the manifest change (A21).
- **Runtime.** The ≈4.5 s per receptor is recorded, not asserted.
