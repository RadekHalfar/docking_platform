"""Stage 3 characterisation — `services/ligand_preparer` as it behaves today.

Everything the stage must leave alone: reading a ligand per format and the errors that
reading raises, the expansion of a multi-molecule SDF and the ids it mints, the
same-output-file collision guard, the already-prepared `.pdbqt` path with its three
refusals, the batch bookkeeping of a batch where nothing fails, and the shape of a
Meeko-prepared ligand file.

Chemistry tier (RDKit and Meeko):

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-ligand-preparer:<tag> \
      python -m pytest tests/characterization/3 -p no:cacheprovider --fail-on-skip

Deliberately **not** pinned — the defects this stage fixes:

* Meeko's `write_string` triple and the 0-byte "prepared" file it produces (R0-2), and the
  `conversion_method: "meeko"` such a file is labelled with;
* the hand-written `manual` converter and the fallback chain that reaches it (R0-27);
* the batch `status` of any batch where a ligand failed or fell back, and of an empty
  `ligand_paths` — the status rule is the acceptance set's subject, not this one's;
* anything that depends on `ph`, on the hydrogen count of a titratable ligand, or on the
  per-atom coordinates: this stage protonates ligands, so those values move on purpose;
* `rotatable_bonds` for a PDBQT with **no** `TORSDOF` line (today a silent `0`), the
  swallowed sanitize / embed / Gasteiger failures, and the `repairs`, `ph_applied`,
  `ph_method`, `charges` and `preparation_version` fields, which do not exist yet;
* the temporary file and descriptor of a failed MOL2 conversion (R0-77) and the silent skip
  of a missing pose file (R0-76), both pinned by the acceptance set as new behaviour.

Measured against the code at `stage-3-start` in `mcp-ligand-preparer:stage2`, 2026-12-02.

Amended 2026-12-24 (`/amend-acceptance 3`), for Stage 24's EC4 (R11-4): what an SDF record
RDKit cannot read does to the ids of the records after it is **no longer** pinned as today's
silent drop. The frozen
`test_an_unparseable_record_inside_an_sdf_is_skipped_during_parsing` pinned the defect itself
(`errors == []`, and the third record reported under the second's id); it is replaced by
`test_an_unreadable_record_is_reported_and_the_records_after_it_keep_their_ids`, which pins
the behaviour Stage 24 promises, and by
`test_an_sdf_whose_every_record_is_unreadable_is_still_a_named_failure`, which pins the half
of the rule Stage 24 leaves alone. Both are **red until Stage 24 is built**, by design: Stage 3
stays done, and the amendment records what "behaviour unchanged" now means for this file.
Everything else in this module is unchanged — a record that reads but fails to *prepare* is
still reported with its position in the file, as it is today
(`test_one_failing_record_does_not_abort_the_rest_of_the_file`).
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

pytest.importorskip("rdkit")

from rdkit import Chem  # noqa: E402

from services.ligand_preparer import LigandPreparer  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"

#: Shaped like a Meeko-written ligand: REMARK SMILES, a torsion tree, TORSDOF.
LIGAND_PDBQT = """REMARK SMILES CCO
REMARK SMILES IDX 1 1 2 2 3 3
ROOT
ATOM      1  C   UNL     1       0.000   0.000   0.000  1.00  0.00    +0.000 C
ATOM      2  C   UNL     1       1.500   0.000   0.000  1.00  0.00    +0.000 C
ENDROOT
BRANCH   2   3
ATOM      3  O   UNL     1       2.000   1.400   0.000  1.00  0.00    -0.300 OA
ENDBRANCH   2   3
TORSDOF 1
"""

RECEPTOR_PDBQT = (
    "ATOM      1  N   ASP A   1      37.433  20.702  -4.362  1.00  0.00    +0.000 NA\n"
    "ATOM      2  CA  ASP A   1      37.801  19.271  -4.257  1.00  0.00    +0.000 C\n"
)


@pytest.fixture
def preparer(tmp_path):
    return LigandPreparer(cache_dir=str(tmp_path / "cache"))


def write(path: Path, text: str) -> str:
    path.write_text(text, encoding="utf-8")
    return str(path)


# ---------------------------------------------------------------------------
# Reading a ligand
# ---------------------------------------------------------------------------

def test_read_ligand_returns_the_first_record_of_an_sdf(preparer):
    """`read_ligand` is documented to return one representative molecule: for a
    multi-molecule SDF that is the **first** record, not an error and not all of them."""
    mol = preparer.read_ligand(str(FIXTURES / "multi_ligand.sdf"))

    assert mol is not None
    assert mol.GetProp("_Name") == "benzene"
    assert mol.GetNumAtoms() == 6  # the fixture's benzene record carries no explicit H


def test_read_ligand_reads_a_mol_file(preparer, tmp_path):
    """`.mol` goes through `MolFromMolFile`, which always holds one molecule."""
    source = next(m for m in Chem.SDMolSupplier(str(FIXTURES / "benzene.sdf"), removeHs=False))
    mol_file = tmp_path / "benzene.mol"
    Chem.MolToMolFile(source, str(mol_file))

    mol = preparer.read_ligand(str(mol_file))

    assert mol.GetNumAtoms() == source.GetNumAtoms()


def test_read_ligand_refuses_an_unsupported_extension(preparer, tmp_path):
    with pytest.raises(ValueError, match="Unsupported file format"):
        preparer.read_ligand(write(tmp_path / "ligand.xyz", "whatever\n"))


def test_read_ligand_refuses_a_file_with_no_valid_molecule(preparer, tmp_path):
    """The message names the file, because a batch reports it verbatim to the caller."""
    path = write(tmp_path / "bad.sdf", "not a valid sdf\n")

    with pytest.raises(ValueError, match=r"No valid molecules in .*bad\.sdf"):
        preparer.read_ligand(path)


def test_every_record_of_a_multi_molecule_sdf_is_read(preparer):
    records = preparer._read_sdf_records(str(FIXTURES / "multi_ligand.sdf"))

    assert len(records) == 3
    assert [mol is not None for mol in records] == [True, True, True]


# ---------------------------------------------------------------------------
# prepare_molecule: hydrogens and a conformer
# ---------------------------------------------------------------------------

def test_prepare_molecule_adds_hydrogens_and_a_conformer(preparer):
    """A molecule with no coordinates comes back with explicit hydrogens and one
    conformer (methane: 1 C + 4 H), which is what the PDB intermediate needs."""
    prepared = preparer.prepare_molecule(Chem.MolFromSmiles("C"), ph=7.4)

    assert prepared.GetNumAtoms() == 5
    assert prepared.GetNumConformers() == 1


def test_prepare_molecule_keeps_an_existing_conformer(preparer):
    """A ligand handed in with coordinates keeps exactly one conformer — the input's."""
    mol = next(m for m in Chem.SDMolSupplier(str(FIXTURES / "benzene.sdf"), removeHs=False))

    prepared = preparer.prepare_molecule(mol, generate_3d=False)

    assert prepared.GetNumConformers() == 1


def test_prepare_molecule_does_not_mutate_its_input(preparer):
    """It works on a copy: the caller's molecule is untouched (the multi-SDF loop relies on
    it, since it hands the same supplier molecules around)."""
    mol = Chem.MolFromSmiles("CCO")
    before = mol.GetNumAtoms()

    preparer.prepare_molecule(mol)

    assert mol.GetNumAtoms() == before
    assert mol.GetNumConformers() == 0


def test_save_as_pdb_writes_atom_records(preparer, tmp_path):
    mol = preparer.prepare_molecule(Chem.MolFromSmiles("CCO"))
    path = tmp_path / "ethanol.pdb"

    returned = preparer.save_as_pdb(mol, str(path))

    assert returned == str(path)
    assert path.read_text(encoding="utf-8").startswith(("ATOM", "HETATM"))


# ---------------------------------------------------------------------------
# One file, one or more ligands
# ---------------------------------------------------------------------------

def test_a_single_molecule_sdf_keeps_the_files_stem_as_its_id(preparer, tmp_path):
    """No `_1` suffix for a one-record SDF: the id and the filenames are the input's stem,
    which is what every consumer of `prepared_ligands` matches on."""
    results, errors = preparer.prepare_ligands_from_file(
        str(FIXTURES / "benzene.sdf"), str(tmp_path / "prepared")
    )

    assert errors == []
    assert [result["id"] for result in results] == ["benzene"]
    assert Path(results[0]["pdbqt_path"]).name == "benzene.pdbqt"
    assert Path(results[0]["pdb_path"]).name == "benzene_prepared.pdb"
    assert os.path.exists(results[0]["pdbqt_path"])


def test_a_multi_molecule_sdf_expands_into_one_ligand_per_record(preparer, tmp_path):
    """Ids are `{stem}_{index}`, each with its own output files, and each entry records
    where it came from."""
    source = str(FIXTURES / "multi_ligand.sdf")

    results, errors = preparer.prepare_ligands_from_file(source, str(tmp_path / "prepared"))

    assert errors == []
    assert [result["id"] for result in results] == [
        "multi_ligand_1", "multi_ligand_2", "multi_ligand_3"
    ]
    assert len({result["pdbqt_path"] for result in results}) == 3
    for index, result in enumerate(results, start=1):
        assert result["molecule_index"] == index
        assert result["molecule_count"] == 3
        assert result["source_file"] == source
        assert os.path.exists(result["pdbqt_path"])
    # The second record's title line is blank, so the title falls back to None.
    assert [result["sdf_title"] for result in results] == ["benzene", None, "methane"]


def test_an_unreadable_record_is_reported_and_the_records_after_it_keep_their_ids(
    preparer, tmp_path
):
    """One record RDKit cannot read is a named loss, and it does not renumber the rest.

    Re-pinned under `/amend-acceptance 3` for Stage 24's EC4 (R11-4), which is what forced
    this amendment: the frozen version pinned the defect — the malformed record dropped
    silently with `errors == []`, and the third record reported as
    `multi_ligand_with_unparseable_2`, an id that belongs to the record before it. The
    behaviour from Stage 24 on, for this three-record file whose second record is unreadable:
    two prepared ligands with ids `<stem>_1` and `<stem>_3`, one `errors` entry naming the
    file and record 2, `status: "partial"`, and `molecule_index` / `molecule_count` read as
    file positions and the file's record count.

    Observed through `prepare_ligands`, the batch interface, because that is where `status`
    lives; the frozen version called `prepare_ligands_from_file`, which reports no status.
    """
    source = FIXTURES / "multi_ligand_with_unparseable.sdf"
    stem = source.stem

    result = preparer.prepare_ligands([str(source)], output_dir=str(tmp_path / "prepared"))

    prepared = result["prepared_ligands"]
    assert [entry["id"] for entry in prepared] == [f"{stem}_1", f"{stem}_3"], prepared
    assert [entry["molecule_index"] for entry in prepared] == [1, 3], prepared
    assert [entry["molecule_count"] for entry in prepared] == [3, 3], prepared
    assert result["status"] == "partial", result["status"]
    assert result["total_ligands"] == 2 and result["failed"] == 1, result

    # Exactly one entry, naming the file and the position of the record that was lost. The
    # wording is the build's to choose (Stage 24's own checks leave it free), so the position
    # is looked for in the entry with the input path taken out of it — a `2` in a directory
    # name cannot stand in for the record number.
    [entry] = result["errors"]
    text = " ".join(str(value) for value in entry.values())
    assert source.name in text, entry
    position = text.replace(str(source), " ").replace(str(source.parent), " ")
    assert re.search(r"(?<![0-9])2(?![0-9])", position), entry


def test_an_sdf_whose_every_record_is_unreadable_is_still_a_named_failure(preparer, tmp_path):
    """The unchanged half of the same rule (Stage 24's EC4: "An SDF whose every record is
    unreadable still fails as today"): no prepared ligand, `status: "failed"`, and
    `No valid molecules in <path>` naming the file — not an empty `partial` of two losses.

    The malformed record is taken from the fixture above, so this pins the same reader.
    """
    record = (
        (FIXTURES / "multi_ligand_with_unparseable.sdf")
        .read_text(encoding="utf-8")
        .split("$$$$\n")[1]
        .lstrip("\n")
    )
    path = write(tmp_path / "all_bad.sdf", f"{record}$$$$\n{record}$$$$\n")

    result = preparer.prepare_ligands([path], output_dir=str(tmp_path / "prepared"))

    assert result["prepared_ligands"] == []
    assert result["status"] == "failed", result["status"]
    assert any(
        f"No valid molecules in {path}" in str(entry.get("error") or "")
        for entry in result["errors"]
    ), result["errors"]


def test_one_failing_record_does_not_abort_the_rest_of_the_file(preparer, tmp_path):
    """A molecule that fails preparation is reported with its position in the file, and the
    others still prepare."""
    from unittest.mock import patch

    with patch.object(preparer, "_prepare_mol") as prepare_mol:
        prepare_mol.side_effect = [
            {"id": "multi_ligand_1"},
            RuntimeError("simulated preparation failure"),
            {"id": "multi_ligand_3"},
        ]
        results, errors = preparer.prepare_ligands_from_file(
            str(FIXTURES / "multi_ligand.sdf"), str(tmp_path / "prepared")
        )

    assert [result["id"] for result in results] == ["multi_ligand_1", "multi_ligand_3"]
    assert len(errors) == 1
    assert "molecule 2/3" in errors[0]["ligand"]
    assert "simulated preparation failure" in errors[0]["error"]


# ---------------------------------------------------------------------------
# The collision guard
# ---------------------------------------------------------------------------

def test_two_inputs_with_one_stem_do_not_overwrite_each_other(preparer, tmp_path):
    """`lig.sdf` and `lig.pdbqt` would both produce `prepared/lig.pdbqt`: the second is
    refused by name, the first keeps the file, and the message says which input owns it."""
    sdf = tmp_path / "lig.sdf"
    sdf.write_bytes((FIXTURES / "benzene.sdf").read_bytes())
    pdbqt = write(tmp_path / "lig.pdbqt", LIGAND_PDBQT)
    output = tmp_path / "prepared"

    result = preparer.prepare_ligands([str(sdf), pdbqt], output_dir=str(output))

    assert [entry["input_path"] for entry in result["prepared_ligands"]] == [str(sdf)]
    assert result["failed"] == 1
    assert "would overwrite the prepared ligand" in result["errors"][0]["error"]
    assert (output / "lig.pdbqt").read_text(encoding="utf-8") != LIGAND_PDBQT


def test_the_same_input_twice_is_not_a_collision(preparer, tmp_path):
    """The guard compares the *input* that claimed the output, so one path listed twice is
    allowed to rewrite its own file."""
    sdf = str(FIXTURES / "benzene.sdf")

    result = preparer.prepare_ligands([sdf, sdf], output_dir=str(tmp_path / "prepared"))

    assert result["errors"] == []
    assert len(result["prepared_ligands"]) == 2


# ---------------------------------------------------------------------------
# An already-prepared .pdbqt
# ---------------------------------------------------------------------------

def test_a_prepared_pdbqt_is_copied_unchanged_and_described_without_rdkit(
    preparer, tmp_path
):
    """The file is used as-is: byte-identical in the output folder, `pdb_path` None,
    `conversion_method` "provided", `rotatable_bonds` read from its own `TORSDOF`, and the
    RDKit preparation never runs.

    "Never runs" is pinned by what lands in the output folder rather than by a mock: the
    chemistry path writes its RDKit `<id>_prepared.pdb` intermediate beside the PDBQT, so
    a folder holding exactly the copied PDBQT and the batch's `preparation_meta.json` says
    the chemistry did not run, whichever method it is routed through. (Amended under
    `/amend-acceptance 3`, R1-18: the earlier mock of `prepare_molecule` could no longer
    fail once the pipeline stopped calling that wrapper.)"""
    (tmp_path / "in").mkdir()
    source = write(tmp_path / "in" / "ethanol.pdbqt", LIGAND_PDBQT)
    output = tmp_path / "prepared"

    result = preparer.prepare_ligands([source], output_dir=str(output))

    assert sorted(path.name for path in output.iterdir()) == [
        "ethanol.pdbqt", "preparation_meta.json"
    ]
    entry = result["prepared_ligands"][0]
    assert entry["id"] == "ethanol"
    assert entry["conversion_method"] == "provided"
    assert entry["pdb_path"] is None
    assert entry["rotatable_bonds"] == 1
    assert entry["pdbqt_path"] == str(output / "ethanol.pdbqt")
    assert (output / "ethanol.pdbqt").read_text(encoding="utf-8") == LIGAND_PDBQT


def test_a_prepared_pdbqt_already_in_the_output_folder_is_not_copied_onto_itself(
    preparer, tmp_path
):
    source = write(tmp_path / "ethanol.pdbqt", LIGAND_PDBQT)

    result = preparer.prepare_ligands([source], output_dir=str(tmp_path))

    assert result["errors"] == []
    assert result["prepared_ligands"][0]["pdbqt_path"] == source
    assert (tmp_path / "ethanol.pdbqt").read_text(encoding="utf-8") == LIGAND_PDBQT


def test_a_multi_model_pdbqt_is_refused_as_docking_output(preparer, tmp_path):
    source = write(
        tmp_path / "poses.pdbqt",
        f"MODEL 1\n{LIGAND_PDBQT}ENDMDL\nMODEL 2\n{LIGAND_PDBQT}ENDMDL\n",
    )

    result = preparer.prepare_ligands([source], output_dir=str(tmp_path / "prepared"))

    assert result["prepared_ligands"] == []
    assert "contains 2 poses" in result["errors"][0]["error"]


def test_a_receptor_pdbqt_is_refused_as_a_ligand(preparer, tmp_path):
    """No `ROOT`/`TORSDOF` means no torsion tree, so the file is not a ligand — the same
    check that rejects the deleted hand-written writer's output."""
    source = write(tmp_path / "receptor.pdbqt", RECEPTOR_PDBQT)

    result = preparer.prepare_ligands([source], output_dir=str(tmp_path / "prepared"))

    assert result["prepared_ligands"] == []
    assert "not a ligand PDBQT" in result["errors"][0]["error"]


def test_a_pdbqt_with_a_torsion_tree_but_no_atoms_is_refused(preparer, tmp_path):
    source = write(tmp_path / "empty.pdbqt", "ROOT\nENDROOT\nTORSDOF 0\n")

    result = preparer.prepare_ligands([source], output_dir=str(tmp_path / "prepared"))

    assert result["prepared_ligands"] == []
    assert "has no atoms" in result["errors"][0]["error"]


def test_a_prepared_pdbqt_and_an_sdf_prepare_together(preparer, tmp_path):
    sdf = tmp_path / "benzene.sdf"
    sdf.write_bytes((FIXTURES / "benzene.sdf").read_bytes())
    pdbqt = write(tmp_path / "ethanol.pdbqt", LIGAND_PDBQT)

    result = preparer.prepare_ligands([str(sdf), pdbqt], output_dir=str(tmp_path / "prepared"))

    assert result["errors"] == []
    assert [entry["id"] for entry in result["prepared_ligands"]] == ["benzene", "ethanol"]
    assert result["prepared_ligands"][1]["conversion_method"] == "provided"


# ---------------------------------------------------------------------------
# TORSDOF reading (only the case the stage keeps)
# ---------------------------------------------------------------------------

def test_the_torsdof_line_of_a_pdbqt_is_read(preparer, tmp_path):
    path = write(tmp_path / "ligand.pdbqt", "ATOM      1  C   LIG A   1\nTORSDOF 5\n")

    assert preparer._count_rotatable_bonds_from_pdbqt(path) == 5


# ---------------------------------------------------------------------------
# Batch bookkeeping of a batch where nothing fails
# ---------------------------------------------------------------------------

def test_a_batch_counts_input_files_and_prepared_molecules_separately(preparer, tmp_path):
    """`total` counts the paths the caller gave, `total_ligands` the molecules they expanded
    into, and no two prepared ligands share an output file."""
    output = tmp_path / "prepared"

    result = preparer.prepare_ligands(
        [str(FIXTURES / "multi_ligand.sdf"), str(FIXTURES / "benzene.sdf")],
        output_dir=str(output),
    )

    assert result["status"] == "ok"
    assert result["total"] == 2
    assert result["total_ligands"] == 4
    assert result["successful"] == 4
    assert result["failed"] == 0
    assert result["errors"] == []
    paths = [entry["pdbqt_path"] for entry in result["prepared_ligands"]]
    assert len(set(paths)) == 4


def test_a_batch_writes_its_result_to_preparation_meta_json(preparer, tmp_path):
    """The job folder keeps the batch result beside the prepared files; a later reader (the
    Results and Comparison views) sees the same object the caller got."""
    output = tmp_path / "prepared"

    result = preparer.prepare_ligands([str(FIXTURES / "benzene.sdf")], output_dir=str(output))

    saved = json.loads((output / "preparation_meta.json").read_text(encoding="utf-8"))
    assert saved["status"] == result["status"]
    assert saved["total_ligands"] == result["total_ligands"]
    assert [entry["id"] for entry in saved["prepared_ligands"]] == ["benzene"]


def test_a_prepared_ligand_entry_keeps_its_long_standing_fields(preparer, tmp_path):
    """The fields every consumer already reads: `orchestrator.py:513-517` takes
    `pdbqt_path`, and the entry also carries its id, input path, checksum and the
    parameters it was prepared with."""
    entry = preparer.prepare_ligands(
        [str(FIXTURES / "benzene.sdf")], output_dir=str(tmp_path / "prepared")
    )["prepared_ligands"][0]

    assert set(entry) >= {
        "id", "input_path", "pdb_path", "pdbqt_path", "checksum", "rotatable_bonds",
        "conversion_method", "preparation_params",
    }
    assert entry["input_path"] == str(FIXTURES / "benzene.sdf")
    assert len(entry["checksum"]) == 32
    assert entry["preparation_params"] == {
        "ph": 7.4, "add_hydrogens": True, "generate_3d": True, "optimize": True
    }


def test_a_meeko_prepared_ligand_file_is_a_ligand_pdbqt(preparer, tmp_path):
    """What makes the output dockable: the Meeko SMILES remark the pose round trip needs, a
    torsion tree, a `TORSDOF` line and a charge column that is not blank."""
    pytest.importorskip("meeko")

    entry = preparer.prepare_ligands(
        [str(FIXTURES / "benzene.sdf")], output_dir=str(tmp_path / "prepared")
    )["prepared_ligands"][0]
    text = Path(entry["pdbqt_path"]).read_text(encoding="utf-8")

    assert "REMARK SMILES" in text
    assert "ROOT" in text and "ENDROOT" in text
    assert "TORSDOF" in text
    atoms = [line for line in text.splitlines() if line.startswith(("ATOM", "HETATM"))]
    assert atoms
    assert all(line[70:76].strip() for line in atoms)


def test_the_output_directory_is_created_if_it_does_not_exist(preparer, tmp_path):
    output = tmp_path / "deep" / "prepared"

    preparer.prepare_ligands([str(FIXTURES / "benzene.sdf")], output_dir=str(output))

    assert output.is_dir()


def test_rdkit_is_required_to_construct_the_preparer():
    """The service refuses to start without RDKit rather than failing per ligand later."""
    from unittest.mock import patch

    import services.ligand_preparer as module

    with patch.object(module, "RDKIT_AVAILABLE", False):
        with pytest.raises(RuntimeError, match="RDKit is required"):
            module.LigandPreparer()
