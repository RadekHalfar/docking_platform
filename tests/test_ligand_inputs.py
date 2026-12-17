"""Ligand inputs: the renames a Workflow records for its ligand allocations.

    python3 -m pytest tests/test_ligand_inputs.py -p no:cacheprovider
"""

from __future__ import annotations

from pathlib import Path

from services.llm_orchestrator.ligand_inputs import allocate_ligand_inputs, input_renames


def test_only_a_renamed_ligand_is_recorded_once_with_its_source_id_and_old_name(tmp_path):
    local = tmp_path / "in" / "MK1.sdf"
    allocations = allocate_ligand_inputs(["/job/downloads/MK1.sdf"], [str(local), str(local)], tmp_path / "out")

    assert input_renames(allocations) == [
        {"source": str(local), "ligand_id": "MK1__2", "renamed_from": "MK1"},
    ]


def test_inputs_without_a_clash_record_no_rename(tmp_path):
    allocations = allocate_ligand_inputs(["/job/downloads/MK1.sdf"], [str(tmp_path / "ATP.sdf")], tmp_path)

    assert input_renames(allocations) == []


def test_an_id_no_file_can_be_named_after_counts_without_raising():
    from services.llm_orchestrator.ligand_inputs import downloaded_per_copy

    assert downloaded_per_copy(["/d/ATP.sdf"], ["ATP", "", "ATP"]) == ["/d/ATP.sdf", "/d/ATP.sdf"]


def test_a_downloaded_ligand_stays_where_it_is_and_its_copies_share_one_allocation(tmp_path):
    allocations = allocate_ligand_inputs(["/job/downloads/ATP.sdf", "/job/downloads/ATP.sdf"], [], tmp_path)

    assert allocations[0] is allocations[1]
    assert allocations[0].destination == Path("/job/downloads/ATP.sdf")
    assert allocations[0].ligand_id == "ATP"


def test_a_local_file_named_two_ways_is_one_allocation_copied_into_the_destination(tmp_path):
    (tmp_path / "in").mkdir()
    local = tmp_path / "in" / "HEM.sdf"
    allocations = allocate_ligand_inputs([], [str(local), str(tmp_path / "in" / ".." / "in" / "HEM.sdf")], tmp_path / "out")

    assert allocations[0] is allocations[1]
    assert allocations[0].destination == tmp_path / "out" / "HEM.sdf"


def test_a_downloaded_path_spelt_differently_is_a_second_ligand(tmp_path):
    # Downloaded paths are the service's own strings (container paths), compared as they are.
    allocations = allocate_ligand_inputs(["/job/d/ATP.sdf", "/job/d/./ATP.sdf"], [], tmp_path)

    assert [a.ligand_id for a in allocations] == ["ATP", "ATP__2"]


def test_each_downloaded_file_comes_once_per_copy_of_its_id_case_ignored():
    from services.llm_orchestrator.ligand_inputs import downloaded_per_copy

    paths = ["/d/ATP.sdf", "/d/HEM.sdf", "/d/URE.sdf"]

    assert downloaded_per_copy(paths, ["ATP", "atp", "HEM"]) == ["/d/ATP.sdf", "/d/ATP.sdf", "/d/HEM.sdf", "/d/URE.sdf"]


def test_each_ligand_id_comes_once_as_first_written_with_its_whitespace_collapsed():
    from services.llm_orchestrator.ligand_inputs import distinct_ligand_ids

    assert distinct_ligand_ids([" ATP ", "atp", "Mg  ion", "MG ION"]) == ["ATP", "Mg ion"]
