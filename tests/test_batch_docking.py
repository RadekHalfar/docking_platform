"""Tests for batch docking from a local folder: ligand_folder parameter.

Covers three layers:
- common/file_utils.scan_ligand_folder(): filesystem discovery of ligand files.
- WorkflowParser: get_parameter_issue() treats ligand_folder as an alternative to
  ligand_ids/ligand_files, validating it's an existing directory.
- WorkflowOrchestrator: execute_workflow() scans the folder and supersedes any
  ligand_files/ligand_ids also present in parameters.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest

from common.file_utils import LigandFolderError, scan_ligand_folder
from services.llm_orchestrator import WorkflowOrchestrator
from services.llm_orchestrator.workflow_parser import WorkflowParser
from tests.tool_doubles import mock_tools


# ---------------------------------------------------------------------------
# scan_ligand_folder() tests
# ---------------------------------------------------------------------------
def test_scan_ligand_folder_finds_sdf_files(tmp_path):
    (tmp_path / "ATP.sdf").write_text("$$$$\n")
    (tmp_path / "HEM.sdf").write_text("$$$$\n")
    (tmp_path / "ADP.mol2").write_text("@<TRIPOS>MOLECULE\n")

    found = scan_ligand_folder(str(tmp_path), roots=[tmp_path], max_files=1000)

    assert len(found) == 3
    assert all(Path(p).is_file() for p in found)


def test_scan_ligand_folder_ignores_non_ligand_files(tmp_path):
    (tmp_path / "ATP.sdf").write_text("$$$$\n")
    (tmp_path / "notes.txt").write_text("not a ligand")
    (tmp_path / "run.log").write_text("log output")

    found = scan_ligand_folder(str(tmp_path), roots=[tmp_path], max_files=1000)

    assert len(found) == 1
    assert Path(found[0]).name == "ATP.sdf"


def test_scan_ligand_folder_recursive_finds_nested(tmp_path):
    (tmp_path / "ATP.sdf").write_text("$$$$\n")
    nested = tmp_path / "subdir"
    nested.mkdir()
    (nested / "HEM.sdf").write_text("$$$$\n")

    found = scan_ligand_folder(str(tmp_path), roots=[tmp_path], max_files=1000)

    assert len(found) == 2
    names = {Path(p).name for p in found}
    assert names == {"ATP.sdf", "HEM.sdf"}


def test_scan_ligand_folder_empty_raises(tmp_path):
    found = scan_ligand_folder(str(tmp_path), roots=[tmp_path], max_files=1000)
    assert found == []


def test_scan_ligand_folder_nonexistent_raises(tmp_path):
    missing = tmp_path / "does_not_exist"
    with pytest.raises(ValueError):
        scan_ligand_folder(str(missing), roots=[tmp_path], max_files=1000)


# ---------------------------------------------------------------------------
# WorkflowParser tests
# ---------------------------------------------------------------------------

def test_ligand_folder_validates_when_set(tmp_path):
    (tmp_path / "ATP.sdf").write_text("$$$$\n")

    parser = WorkflowParser()
    parser.parsed_workflow = {
        "services": ["get_input_files"],
        "parameters": {"ligand_folder": str(tmp_path)},
    }

    assert parser.get_parameter_issue("ligand_ids") is None


def test_nonexistent_ligand_folder_marks_invalid(tmp_path):
    missing = tmp_path / "does_not_exist"

    parser = WorkflowParser()
    parser.parsed_workflow = {
        "services": ["get_input_files"],
        "parameters": {"ligand_folder": str(missing)},
    }

    assert parser.get_parameter_issue("ligand_ids") == "invalid"


def test_validate_workflow_no_missing_when_ligand_folder_provided(tmp_path):
    (tmp_path / "ATP.sdf").write_text("$$$$\n")

    parser = WorkflowParser()
    result = parser.validate_workflow({
        "services": ["get_input_files", "prepare_ligands", "prepare_protein", "dock"],
        "parameters": {
            "protein_id": "6lu7",
            "ligand_folder": str(tmp_path),
            "center": [10.0, 20.0, 30.0],
            "box_size": [25.0, 30.0, 35.0],
        },
    })

    assert result["missing_required"] == []


# ---------------------------------------------------------------------------
# WorkflowOrchestrator tests
# ---------------------------------------------------------------------------

def test_execute_workflow_with_ligand_folder_uses_scan(tmp_path):
    """When ligand_folder is set, execute_workflow scans it and copies every file found."""
    ligand_dir = tmp_path / "ligands"
    ligand_dir.mkdir()
    (ligand_dir / "ATP.sdf").write_text("$$$$\n")
    (ligand_dir / "HEM.sdf").write_text("$$$$\n")

    tools = mock_tools()
    orchestrator = WorkflowOrchestrator(output_base=str(tmp_path / "out"), tools=tools,
                                        ligand_folder_roots=[tmp_path])
    calls = []

    def fake_call(service, tool_name, arguments, timeout=300):
        calls.append((tool_name, arguments))
        if tool_name == "download_structures":
            return {"protein_path": "/app/downloads/6lu7.pdb", "ligand_paths": []}
        raise KeyError(tool_name)

    tools.call = Mock(side_effect=fake_call)

    workflow = {
        "services": ["get_input_files"],
        "parameters": {
            "protein_id": "6lu7",
            "ligand_folder": str(ligand_dir),
            "formats": {"protein": "pdb", "ligand": "sdf"},
        },
    }
    results = orchestrator.execute_workflow(workflow, job_id="batch_test")

    download_calls = [c for c in calls if c[0] == "download_structures"]
    assert len(download_calls) == 1
    assert download_calls[0][1]["ligand_ids"] == []

    ligand_files = results["results"]["get_input_files"]["ligand_paths"]
    assert len(ligand_files) == 2
    names = {Path(p).name for p in ligand_files}
    assert names == {"ATP.sdf", "HEM.sdf"}


def test_ligand_folder_beside_ligand_files_and_ids_is_refused(tmp_path):
    """ligand_folder is neither combined with ligand_files/ligand_ids nor preferred to them."""
    ligand_dir = tmp_path / "ligands"
    ligand_dir.mkdir()
    (ligand_dir / "ATP.sdf").write_text("$$$$\n")

    other_ligand = tmp_path / "src" / "HEM.sdf"
    other_ligand.parent.mkdir()
    other_ligand.write_text("$$$$\n")

    tools = mock_tools()
    orchestrator = WorkflowOrchestrator(output_base=str(tmp_path / "out"), tools=tools,
                                        ligand_folder_roots=[tmp_path])

    tools.call = Mock()

    workflow = {
        "services": ["get_input_files"],
        "parameters": {
            "protein_id": "6lu7",
            "ligand_folder": str(ligand_dir),
            "ligand_files": [str(other_ligand)],
            "ligand_ids": ["NAD"],
            "formats": {"protein": "pdb", "ligand": "sdf"},
        },
    }
    results = orchestrator.execute_workflow(workflow, job_id="supersede_test")

    assert results["status"] == "failed"
    assert len(results["errors"]) == 1 and results["errors"][0].startswith("Ligands: both a ligand folder")
    tools.call.assert_not_called()


def test_empty_ligand_folder_raises_runtime_error(tmp_path):
    ligand_dir = tmp_path / "ligands"
    ligand_dir.mkdir()

    tools = mock_tools()
    orchestrator = WorkflowOrchestrator(output_base=str(tmp_path / "out"), tools=tools,
                                        ligand_folder_roots=[tmp_path])
    tools.call = Mock(return_value={"protein_path": "/app/downloads/6lu7.pdb", "ligand_paths": []})

    workflow = {
        "services": ["get_input_files"],
        "parameters": {
            "protein_id": "6lu7",
            "ligand_folder": str(ligand_dir),
            "formats": {"protein": "pdb", "ligand": "sdf"},
        },
    }
    results = orchestrator.execute_workflow(workflow, job_id="empty_folder_test")

    assert results["status"] == "failed"
    assert any("No ligand files found" in e for e in results["errors"])


def test_ligand_folder_same_basename_in_different_subdirs_keeps_both(tmp_path):
    """A recursive scan can find two files sharing a basename in different
    subdirectories: both are copied, the second under ``ATP__2``, so neither
    overwrites the other and both can be docked."""
    ligand_dir = tmp_path / "ligands"
    sub_a = ligand_dir / "batch_a"
    sub_b = ligand_dir / "batch_b"
    sub_a.mkdir(parents=True)
    sub_b.mkdir(parents=True)
    (sub_a / "ATP.sdf").write_text("FROM_A\n")
    (sub_b / "ATP.sdf").write_text("FROM_B\n")

    output_base = tmp_path / "out"
    tools = mock_tools()
    orchestrator = WorkflowOrchestrator(output_base=str(output_base), tools=tools,
                                        ligand_folder_roots=[tmp_path])
    tools.call = Mock(return_value={"protein_path": "/app/downloads/6lu7.pdb", "ligand_paths": []})

    workflow = {
        "services": ["get_input_files"],
        "parameters": {
            "protein_id": "6lu7",
            "ligand_folder": str(ligand_dir),
            "formats": {"protein": "pdb", "ligand": "sdf"},
        },
    }
    results = orchestrator.execute_workflow(workflow, job_id="folder_collision_test")

    assert results["status"] == "completed", results["errors"]
    local = output_base / "folder_collision_test" / "local" / "ligands"
    assert (local / "ATP.sdf").read_text() == "FROM_A\n"
    assert (local / "ATP__2.sdf").read_text() == "FROM_B\n"
    step = results["results"]["get_input_files"]
    assert [Path(p).name for p in step["ligand_paths"]] == ["ATP.sdf", "ATP__2.sdf"]
    assert [(r["ligand_id"], r["renamed_from"]) for r in step["input_renames"]] == [("ATP__2", "ATP")]
    assert not (output_base / "folder_collision_test" / "downloads" / "ATP.sdf").exists()


def test_a_folder_outside_the_roots_is_refused_naming_the_roots_and_the_setting(tmp_path):
    (tmp_path / "ligs").mkdir()
    (tmp_path / "root").mkdir()

    with pytest.raises(LigandFolderError) as caught:
        scan_ligand_folder(str(tmp_path / "ligs"), roots=[tmp_path / "root"], max_files=10)
    message = str(caught.value)
    assert str((tmp_path / "root").resolve()) in message and ", " not in message.split("(")[1].split(")")[0]
    assert message.endswith("add its parent to DOCKING_LIGAND_FOLDER_ROOTS")

    with pytest.raises(LigandFolderError, match=r"roots \(none\)"):
        scan_ligand_folder(str(tmp_path / "ligs"), roots=[], max_files=10)

    roots = [tmp_path / "root", tmp_path / "other"]
    with pytest.raises(LigandFolderError) as caught:
        scan_ligand_folder(str(tmp_path / "ligs"), roots=roots, max_files=10)
    listed = ", ".join(str(root.resolve()) for root in roots)
    assert f"roots ({listed}); " in str(caught.value)


def test_a_file_linking_out_of_the_roots_is_refused_naming_it(tmp_path):
    (tmp_path / "outside.sdf").write_text("x")
    folder = tmp_path / "root" / "ligs"
    folder.mkdir(parents=True)
    try:
        (folder / "link.sdf").symlink_to(tmp_path / "outside.sdf")
    except OSError as error:
        pytest.skip(f"cannot create a symbolic link here: {error}")

    with pytest.raises(LigandFolderError, match="holds .*link.sdf, which links outside the allowed roots$"):
        scan_ligand_folder(str(folder), roots=[tmp_path / "root"], max_files=10)


def test_a_file_in_place_of_the_folder_is_named(tmp_path):
    (tmp_path / "a.sdf").write_text("x")

    with pytest.raises(ValueError, match="Not a directory: .*a.sdf"):
        scan_ligand_folder(str(tmp_path / "a.sdf"), roots=[tmp_path], max_files=10)


def test_a_flat_scan_leaves_subfolders_out(tmp_path):
    (tmp_path / "top.sdf").write_text("x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "deep.sdf").write_text("x")

    found = scan_ligand_folder(str(tmp_path), recursive=False, roots=[tmp_path], max_files=10)

    assert [Path(p).name for p in found] == ["top.sdf"]


def test_the_cap_is_inclusive_and_the_refusal_names_both_numbers(tmp_path):
    for i in range(5):
        (tmp_path / f"l{i}.sdf").write_text("x")

    assert len(scan_ligand_folder(str(tmp_path), roots=[tmp_path], max_files=5)) == 5
    # The scan stops at the first file past the cap, so the refusal cannot name the full count.
    with pytest.raises(LigandFolderError, match="holds at least 3 ligand files, more than the cap of 2$"):
        scan_ligand_folder(str(tmp_path), roots=[tmp_path], max_files=2)
