"""Stage 17, EC10: the services' argument handling today, for calls whose every path lies inside
one work folder (what EC1 keeps): where each Tool writes, what it answers, and the path
parameters `tools/list` describes. Green before and after the stage.

Each service is the real server around `tests.service_stubs`' stand-ins
(`harness.stubbed_tool_server(service, root)`), reached through Flask's test client with the
shared secret. `root` is the call's work folder `<tmp>/roots/job_c17`.

    python3 -m pytest tests/characterization/17 -p no:cacheprovider
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from tests import harness

pytestmark = pytest.mark.acceptance

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
BOX = {"center": [0.0, 0.0, 0.0], "box_size": [20.0, 20.0, 20.0]}


@pytest.fixture
def job(tmp_path):
    folder = tmp_path / "roots" / "job_c17"
    (folder / "inputs").mkdir(parents=True)
    shutil.copyfile(FIXTURES / "benzene.sdf", folder / "inputs" / "benzene.sdf")
    shutil.copyfile(FIXTURES / "mini_protein.pdb", folder / "inputs" / "mini_protein.pdb")
    return folder


def _call(service: str, job: Path, tool: str, arguments: dict) -> dict:
    client = harness.stubbed_tool_server(service, job).app.test_client()
    reply = client.post("/mcp", data=json.dumps({"jsonrpc": "2.0", "id": "c17", "method": "tool_call",
                                                 "params": {"name": tool, "arguments": arguments}}),
                        headers={"Content-Type": "application/json", **harness.auth_headers()})
    assert reply.status_code == 200, reply.get_data(as_text=True)
    body = reply.get_json()
    assert "result" in body, body
    return body["result"]


def _listed(service: str, job: Path) -> dict:
    client = harness.stubbed_tool_server(service, job).app.test_client()
    reply = client.post("/mcp", data=json.dumps({"jsonrpc": "2.0", "id": "c17", "method": "tools/list"}),
                        headers={"Content-Type": "application/json", **harness.auth_headers()})
    return {tool["name"]: {p["name"]: (p["type"], p["required"]) for p in tool["parameters"]}
            for tool in reply.get_json()["result"]["tools"]}


def _files(folder: Path) -> list:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def _in(path: str, folder: Path) -> bool:
    return Path(path).resolve().is_relative_to(folder.resolve())


def test_download_structures_writes_the_protein_ligands_and_metadata_into_save_dir(job):
    save = job / "downloads"

    result = _call("rcsb_downloader", job, "download_structures",
                   {"protein_id": "1HSG", "ligand_ids": ["MK1"], "save_dir": str(save)})

    assert result["status"] == "ok"
    assert Path(result["protein_path"]) == save / "1HSG.pdb"
    assert [Path(p) for p in result["ligand_paths"]] == [save / "MK1.sdf"]
    assert _files(save) == ["1HSG.pdb", "1HSG_download_meta.json", "MK1.sdf"]


def test_an_unknown_four_character_ligand_id_is_a_failed_ligand_not_an_error(job):
    result = _call("rcsb_downloader", job, "download_structures",
                   {"protein_id": "1HSG", "ligand_ids": ["MK1", "ZZZZ"], "save_dir": str(job / "downloads")})

    assert result["status"] == "partial"
    assert [f["ligand_id"] for f in result["failed_ligands"]] == ["ZZZZ"]
    assert "not found" in result["failed_ligands"][0]["error"]


def test_a_name_resolves_to_its_component_and_downloads_it_with_name_resolution_on(job):
    save = job / "downloads"

    result = _call("rcsb_downloader", job, "download_structures",
                   {"ligand_ids": ["indinavir"], "enable_name_resolution": True, "save_dir": str(save)})

    assert result["status"] == "ok"
    assert [Path(p) for p in result["ligand_paths"]] == [save / "MK1.sdf"]
    assert [(r["query"], r["component_id"]) for r in result["name_resolutions"]] == [("indinavir", "MK1")]


def test_prepare_ligands_writes_its_outputs_into_output_dir(job):
    out = job / "prepared"

    result = _call("ligand_preparer", job, "prepare_ligands",
                   {"ligand_paths": [str(job / "inputs" / "benzene.sdf")], "output_dir": str(out)})

    assert result["status"] == "ok" and result["successful"] == 1
    entry = result["prepared_ligands"][0]
    assert Path(entry["pdbqt_path"]) == out / "benzene.pdbqt"
    assert Path(entry["pdb_path"]) == out / "benzene_prepared.pdb"
    assert _files(out) == ["benzene.pdbqt", "benzene_prepared.pdb", "preparation_meta.json"]


def test_prepare_proteins_writes_its_outputs_into_output_dir(job):
    out = job / "prepared_receptor"

    result = _call("protein_preparer", job, "prepare_proteins",
                   {"protein_paths": [str(job / "inputs" / "mini_protein.pdb")], "output_dir": str(out)})

    assert result["status"] == "ok" and result["successful"] == 1
    entry = result["prepared_proteins"][0]
    assert Path(entry["pdbqt_path"]).resolve() == (out / "mini_protein.pdbqt").resolve()
    assert Path(entry["pdb_path"]).resolve() == (out / "mini_protein_prepared.pdb").resolve()
    assert _files(out) == ["mini_protein.pdbqt", "mini_protein_prepared.pdb"]


def _prepared(job: Path):
    ligand = _call("ligand_preparer", job, "prepare_ligands",
                   {"ligand_paths": [str(job / "inputs" / "benzene.sdf")], "output_dir": str(job / "prepared")})
    protein = _call("protein_preparer", job, "prepare_proteins",
                    {"protein_paths": [str(job / "inputs" / "mini_protein.pdb")], "output_dir": str(job / "prepared")})
    return protein["prepared_proteins"][0]["pdbqt_path"], ligand["prepared_ligands"][0]["pdbqt_path"]


def test_run_docking_and_convert_docked_poses_write_inside_their_output_dirs(job):
    receptor, ligand = _prepared(job)
    docking = job / "docking_results"

    docked = _call("moldina_runner", job, "run_docking",
                   {"receptor_path": receptor, "ligand_paths": [ligand], "output_dir": str(docking), **BOX})

    assert docked["successful"] == 1, docked
    pose = docked["results"][0]
    assert _in(pose["output_path"], docking)
    assert _files(docking), "the run wrote nothing"

    visual = job / "visualization"
    converted = _call("ligand_preparer", job, "convert_docked_poses",
                      {"pose_results": [pose], "output_dir": str(visual), "formats": ["sdf"]})

    assert [entry["ligand_id"] for entry in converted["converted"]] == [pose["ligand_id"]]
    assert all(_in(entry["sdf_path"], visual) for entry in converted["converted"])


#: The path parameters each Tool lists today: name -> (type, required). `None`: the flag is not
#: pinned (`download_structures.save_dir` and `prepare_ligands.output_dir` are optional today with a
#: relative default, which EC8 removes; whether they become required is the stage's choice).
LISTED = {
    ("rcsb_downloader", "download_structures"): {"save_dir": ("string", None)},
    ("ligand_preparer", "prepare_ligands"): {"ligand_paths": ("array", True), "output_dir": ("string", None)},
    ("ligand_preparer", "convert_docked_poses"): {"pose_results": ("array", True), "output_dir": ("string", True)},
    ("protein_preparer", "prepare_proteins"): {"protein_paths": ("array", True), "output_dir": ("string", True)},
    ("moldina_runner", "run_docking"): {"receptor_path": ("string", True), "ligand_paths": ("array", True),
                                        "output_dir": ("string", True)},
}


@pytest.mark.parametrize("service, tool", list(LISTED))
def test_tools_list_describes_the_path_parameters_as_today(job, service, tool):
    listed = _listed(service, job)[tool]

    for name, (kind, required) in LISTED[(service, tool)].items():
        assert listed[name][0] == kind, (tool, name, listed[name])
        assert required is None or listed[name][1] is required, (tool, name, listed[name])
