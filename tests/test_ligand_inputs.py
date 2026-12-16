"""Ligand inputs: the renames a Workflow records for its ligand allocations.

    python3 -m pytest tests/test_ligand_inputs.py -p no:cacheprovider
"""

from __future__ import annotations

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
