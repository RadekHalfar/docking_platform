"""Stage 24 over the wire, in a throwaway stack: EC1 (a live envelope call per Tool: a wrong
argument type is `-32602` before the Tool runs) and EC3 (the empty-request rule as a caller of
the real services reads it).

Opt-in Docker tier (a throwaway stack, never the owner's):

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/24/test_stage24_docker.py -m docker -p no:cacheprovider

Every path these calls send lies under the stack's shared output volume
(`/app/orchestrator_output/<work folder>`), as the services' path confinement needs. EC2's live
half is the owner's real-data run (`docs/stages/24/acceptance.md`): it needs a prepared
receptor in the stack.
"""

from __future__ import annotations

import json
import uuid

import pytest
import requests
from stage24_support import TOOL_PAIRS, request_entries

from tests import harness

pytestmark = [pytest.mark.docker, pytest.mark.acceptance]

CONTAINER_BASE = "/app/orchestrator_output"
RUNNER_BASE = "/workspace/orchestrator_output"
#: The wrong value sent for a declaration: a string for an `array`, a list for an `object`.
WRONG_VALUE = {"array": "MK1", "object": ["protein", "pdb"]}


@pytest.fixture
def folder():
    return f"{CONTAINER_BASE}/stage24_{uuid.uuid4().hex[:8]}"


def _tools_list(stack, service):
    """The service's own declaration of its Tools, over the wire."""
    reply = requests.post(f"{stack.url(service.replace('_', '-'))}/mcp",
                          data=json.dumps({"jsonrpc": "2.0", "id": "s24", "method": "tools/list"}),
                          headers={"Content-Type": "application/json", **harness.stack_headers(stack)},
                          timeout=60)
    assert reply.status_code == 200, reply.text
    return {entry["name"]: entry for entry in reply.json()["result"]["tools"]}


def _valid(tool, folder):
    if tool == "search_ligands":
        return {"name": "indinavir", "max_results": 3}
    if tool == "download_structures":
        return {"protein_id": "1HSG", "ligand_ids": ["MK1"], "enable_name_resolution": False,
                "formats": {"protein": "pdb", "ligand": "sdf"}, "save_dir": f"{folder}/downloads"}
    if tool == "prepare_ligands":
        return {"ligand_paths": [f"{folder}/inputs/benzene.sdf"], "output_dir": f"{folder}/prepared"}
    if tool == "convert_docked_poses":
        return {"pose_results": [{"ligand_id": "LIG", "output_path": f"{folder}/docking/LIG_out.pdbqt",
                                  "modes": [{"mode": 1, "affinity": -9.1}]}],
                "output_dir": f"{folder}/visualization", "formats": ["sdf"]}
    if tool == "prepare_proteins":
        return {"protein_paths": [f"{folder}/inputs/mini_protein.pdb"],
                "output_dir": f"{folder}/prepared_receptor", "keep_residues": ["HEM"]}
    if tool == "run_docking":
        return {"receptor_path": f"{folder}/prepared/receptor.pdbqt",
                "ligand_paths": [f"{folder}/prepared/LIG.pdbqt"], "output_dir": f"{folder}/docking_results",
                "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}
    raise AssertionError(tool)


@pytest.mark.parametrize("service, tool", TOOL_PAIRS, ids=[t for _s, t in TOOL_PAIRS])
def test_live_every_array_and_object_argument_is_refused_with_32602(throwaway_stack, folder, service, tool):
    """EC1 over the wire: the deployed service, not a test client, answers `-32602` naming the
    argument and its declared type; the Tool does not run, so nothing is downloaded or docked.
    A Tool that declares no `array` or `object` parameter has nothing to refuse and holds the
    promise with an empty map (`search_ligands`: `name: "string"`, `max_results: "number"`);
    `test_live_the_six_tools_together_declare_an_array_and_an_object_parameter` keeps the row
    from passing with the check never reached."""
    declaration = _tools_list(throwaway_stack, service)[tool]
    checked = {p["name"]: p["type"] for p in declaration["parameters"] if p["type"] in WRONG_VALUE}

    refused, problems = [], []
    for argument, kind in checked.items():
        arguments = {**_valid(tool, folder), argument: WRONG_VALUE[kind]}
        reply = harness.stack_call(throwaway_stack, service, tool, arguments)
        error = reply.get("error") or {}
        if error.get("code") != -32602 or argument not in error.get("message", "") \
                or kind not in error.get("message", ""):
            problems.append((argument, kind, reply))
        else:
            refused.append(argument)

    assert problems == []
    assert sorted(refused) == sorted(checked), (refused, checked)
    assert [p["name"] for p in declaration["parameters"]], f"{tool} declares no parameters at all"


def test_live_the_six_tools_together_declare_an_array_and_an_object_parameter(throwaway_stack):
    """The row above runs per Tool, and a Tool with no `array` or `object` parameter refuses
    nothing. Over the six Tools the deployed services must declare at least one `array` and at
    least one `object` parameter, so the live type check is exercised on both shapes."""
    declared = {}
    for service, tool in TOOL_PAIRS:
        for parameter in _tools_list(throwaway_stack, service)[tool]["parameters"]:
            if parameter["type"] in WRONG_VALUE:
                declared.setdefault(parameter["type"], []).append(f"{tool}.{parameter['name']}")

    assert sorted(declared) == sorted(WRONG_VALUE), declared


def test_live_a_bare_ligand_id_string_is_refused_instead_of_fetched(throwaway_stack, folder):
    """The stage's real-data example: "A `download_structures` call with `ligand_ids: "MK1"` is
    answered `-32602`, where today it fetches M, K and 1.\""""
    reply = harness.stack_call(throwaway_stack, "rcsb_downloader", "download_structures",
                               {"ligand_ids": "MK1", "save_dir": f"{folder}/downloads"})

    assert reply["error"]["code"] == -32602, reply
    assert "ligand_ids" in reply["error"]["message"] and "array" in reply["error"]["message"]


@pytest.mark.parametrize("service, tool, argument", [
    ("ligand_preparer", "prepare_ligands", "ligand_paths"),
    ("protein_preparer", "prepare_proteins", "protein_paths"),
    ("ligand_preparer", "convert_docked_poses", "pose_results"),
], ids=["prepare_ligands", "prepare_proteins", "convert_docked_poses"])
def test_live_an_empty_request_is_failed_with_one_named_entry(throwaway_stack, folder, service, tool,
                                                              argument):
    """EC3 over the wire: the deployed services answer an empty request by the one rule."""
    reply = harness.stack_call(throwaway_stack, service, tool,
                               {argument: [], "output_dir": f"{folder}/{tool}"})

    assert "error" not in reply, reply
    result = reply["result"]
    assert result["status"] == "failed", result
    [entry] = request_entries(result)
    assert (entry.get("error") or "").strip(), entry


def test_live_a_dock_with_no_ligands_is_refused(throwaway_stack, folder):
    """EC3 over the wire: `run_docking` with `ligand_paths: []` is `-32000` naming the empty
    argument, and the deployed runner starts nothing."""
    reply = harness.stack_call(throwaway_stack, "moldina_runner", "run_docking",
                               {**_valid("run_docking", folder), "ligand_paths": []})

    assert reply["error"]["code"] == -32000, reply
    assert "ligand" in reply["error"]["message"].lower(), reply


def test_live_a_download_with_nothing_to_download_writes_no_metadata(throwaway_stack, folder):
    """EC3 over the wire, the downloader's own half: `failed`, one named entry, and no
    `ligands_download_meta.json` on the shared volume."""
    save_dir = f"{folder}/downloads"

    reply = harness.stack_call(throwaway_stack, "rcsb_downloader", "download_structures",
                               {"ligand_ids": [], "save_dir": save_dir})

    assert "error" not in reply, reply
    assert reply["result"]["status"] == "failed", reply
    assert len(request_entries(reply["result"])) == 1, reply
    meta = f"{save_dir.replace(CONTAINER_BASE, RUNNER_BASE)}/ligands_download_meta.json"
    probe = throwaway_stack.run("script-runner", "python", "-c",
                                f"import os,sys; sys.exit(3 if os.path.exists({meta!r}) else 0)")
    assert probe.returncode == 0, probe.stdout + probe.stderr
