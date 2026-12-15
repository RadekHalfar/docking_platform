"""Stage 14's contract examples run against the producers (EC2, host tier): every Tool's reply,
built by its real handler behind the real envelope, validates against its contract; the
request examples are requests the Tool accepts.

Each service is the real server class with its real handlers, built by
`harness.stubbed_tool_server(service, root)`, which replaces only what the host cannot run or
reach: RCSB's HTTP API, the chemistry stack and the Moldina binary. The replies are chained the
way a Workflow chains them (download -> prepare -> dock -> convert), through Flask's test
client; no socket.

    python3 -m pytest tests/contract/14 -p no:cacheprovider
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "acceptance" / "14"))
from stage14_support import (  # noqa: E402
    ALL_TOOLS,
    CONTRACT_OF_TOOL,
    SERVICE_OF_TOOL,
    assert_conforms,
    examples_of,
    load,
    post,
    tool_call,
)

from tests import harness  # noqa: E402

pytestmark = pytest.mark.acceptance

#: The shared output volume as the four services mount it.
VOLUME = "/app/orchestrator_output"
CENTER = [1.0, 2.0, 3.0]
BOX = [20.0, 20.0, 20.0]


class Services:
    """The four stubbed servers, each answering `call(tool, arguments)` with the reply's result."""

    def __init__(self, root: Path):
        self.clients = {service: harness.stubbed_tool_server(service, root / f"cache_{service}").app.test_client()
                        for service in sorted(set(SERVICE_OF_TOOL.values()))}

    def reply(self, tool: str, arguments: dict):
        return post(self.clients[SERVICE_OF_TOOL[tool]], tool_call(tool, arguments))

    def call(self, tool: str, arguments: dict) -> dict:
        status, body = self.reply(tool, arguments)
        assert status == 200 and isinstance(body, dict) and "result" in body, (tool, status, body)
        return body["result"]


@pytest.fixture()
def chain(tmp_path):
    """The five Workflow Tools' replies to one chained run on 1HSG and MK1, plus a search."""
    services = Services(tmp_path)
    job = tmp_path / "job_s14_producers"
    replies = {"search_ligands": services.call("search_ligands", {"name": "indinavir", "max_results": 3})}
    download = services.call("download_structures", {"protein_id": "1HSG", "ligand_ids": ["MK1"],
                                                     "save_dir": str(job / "downloads")})
    replies["download_structures"] = download
    replies["prepare_ligands"] = services.call("prepare_ligands", {"ligand_paths": download["ligand_paths"],
                                                                   "output_dir": str(job / "prepared")})
    replies["prepare_proteins"] = services.call("prepare_proteins", {"protein_paths": [download["protein_path"]],
                                                                     "output_dir": str(job / "prepared")})
    replies["run_docking"] = services.call("run_docking", {
        "receptor_path": replies["prepare_proteins"]["prepared_proteins"][0]["pdbqt_path"],
        "ligand_paths": [entry["pdbqt_path"] for entry in replies["prepare_ligands"]["prepared_ligands"]],
        "output_dir": str(job / "docking_results"), "center": CENTER, "box_size": BOX,
    })
    replies["convert_docked_poses"] = services.call("convert_docked_poses", {
        "pose_results": replies["run_docking"]["results"], "output_dir": str(job / "visualization"),
        "formats": ["sdf"],
    })
    return services, replies


@pytest.mark.parametrize("tool", ALL_TOOLS)
def test_each_tools_successful_reply_validates_against_its_contract(chain, tool):
    """EC2: "every Tool's reply built by its real handler with its chemistry or network stubbed
    validates against its contract" — the successful shape."""
    _services, replies = chain

    assert_conforms(tool, replies[tool])
    if tool != "search_ligands":
        assert replies[tool]["status"] == "ok", (tool, replies[tool])


def test_the_chain_carries_real_values(chain):
    """The stand-ins replace the outside world, not the handlers: the search finds MK1, the
    download names both files, each later Tool names the files the earlier one wrote."""
    _services, replies = chain

    assert any(c.get("component_id") == "MK1" for c in replies["search_ligands"]["candidates"])
    assert Path(replies["download_structures"]["protein_path"]).is_file()
    assert [Path(p).stem.upper() for p in replies["download_structures"]["ligand_paths"]] == ["MK1"]
    assert Path(replies["prepare_ligands"]["prepared_ligands"][0]["pdbqt_path"]).is_file()
    assert Path(replies["prepare_proteins"]["prepared_proteins"][0]["pdbqt_path"]).is_file()
    dock = replies["run_docking"]["results"]
    assert len(dock) == 1 and isinstance(dock[0]["best_affinity"], (int, float))
    assert [c["ligand_id"] for c in replies["convert_docked_poses"]["converted"]] == [dock[0]["ligand_id"]]


def test_failure_shaped_replies_validate_too(tmp_path):
    """EC2 for the shapes a consumer must also handle: a download that lost a ligand
    (`partial`, the id in `failed_ligands`) and a preparation asked for nothing (`failed`, an
    `errors` entry whose `tool` is `request`)."""
    services = Services(tmp_path)

    partial = services.call("download_structures", {"protein_id": "1HSG", "ligand_ids": ["MK1", "00Z"],
                                                    "save_dir": str(tmp_path / "downloads")})
    assert_conforms("download_structures", partial)
    assert partial["status"] == "partial" and "00Z" in str(partial["failed_ligands"])

    failed = services.call("prepare_ligands", {"ligand_paths": [], "output_dir": str(tmp_path / "prepared")})
    assert_conforms("prepare_ligands", failed)
    assert failed["status"] == "failed" and any(e.get("tool") == "request" for e in failed["errors"])

    nothing = services.call("search_ligands", {"name": "no molecule is called this", "max_results": 3})
    assert_conforms("search_ligands", nothing)
    assert nothing["candidates"] == []


@pytest.mark.parametrize("tool", ALL_TOOLS)
def test_each_request_example_is_accepted_by_its_tool(tmp_path, tool):
    """EC1 ("executable examples each producer … is checked against"): a request example is
    arguments the Tool's envelope accepts — no -32600, -32601 or -32602. (Its paths name files
    of the example's own Job, so the Tool itself may answer that they are missing.)"""
    services = Services(tmp_path)
    found = examples_of(CONTRACT_OF_TOOL[tool], f"{tool}_request")
    assert found, f"no request example for {tool}"

    for path in found:
        text = json.dumps(load(path))
        # The services read and write the shared volume only, so an example's paths are there;
        # moved under tmp_path here, so a host run writes nothing outside it.
        for absolute in re.findall(r'"(/[^"]*)"', text):
            assert absolute.startswith(VOLUME + "/"), (path.name, absolute)
        status, body = services.reply(tool, json.loads(text.replace(VOLUME, (tmp_path / "volume").as_posix())))
        assert body is not None and status in (200,), (path.name, status, body)
        code = (body.get("error") or {}).get("code")
        assert code not in (-32600, -32601, -32602), (path.name, body)
