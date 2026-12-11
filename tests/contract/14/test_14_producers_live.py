"""Stage 14's contract examples against the real producers (EC2, docker tier): in a throwaway
stack, the real reply of each of the six Tools, called in Workflow order on 1HSG and MK1 through
the real adapter (`harness.stack_tool_services`), validates against its contract.

Opt-in: a throwaway stack (never the owner's), and the downloads reach RCSB, so these checks
carry both the `docker` and the `integration` marker:

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/contract/14 -m "docker or integration" -p no:cacheprovider

The dock is kept small (Vina search, exhaustiveness 1, three modes) so it takes seconds; whether
the pose is right is Stage 5's question, not this one's.
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "acceptance" / "14"))
from stage14_support import ALL_TOOLS, SERVICE_OF_TOOL, assert_conforms  # noqa: E402

from tests import harness  # noqa: E402

pytestmark = [pytest.mark.docker, pytest.mark.integration, pytest.mark.acceptance]

#: MK1's site in 1HSG (approximate centre of the bound ligand; the box is generous).
CENTER = [13.0, 22.5, 5.6]
BOX = [22.0, 22.0, 22.0]


@pytest.fixture(scope="module")
def live_replies(throwaway_stack):
    tools = harness.stack_tool_services(throwaway_stack)
    base = f"/app/orchestrator_output/s14_{uuid.uuid4().hex[:8]}"

    def call(tool, arguments, timeout=600):
        return tools.call(SERVICE_OF_TOOL[tool], tool, arguments, timeout=timeout)

    replies = {"search_ligands": call("search_ligands", {"name": "indinavir", "max_results": 3})}
    download = call("download_structures", {"protein_id": "1HSG", "ligand_ids": ["MK1"], "save_dir": f"{base}/downloads"})
    replies["download_structures"] = download
    replies["prepare_ligands"] = call("prepare_ligands", {"ligand_paths": download["ligand_paths"],
                                                          "output_dir": f"{base}/prepared"})
    replies["prepare_proteins"] = call("prepare_proteins", {"protein_paths": [download["protein_path"]],
                                                            "output_dir": f"{base}/prepared"})
    replies["run_docking"] = call("run_docking", {
        "receptor_path": replies["prepare_proteins"]["prepared_proteins"][0]["pdbqt_path"],
        "ligand_paths": [e["pdbqt_path"] for e in replies["prepare_ligands"]["prepared_ligands"]],
        "output_dir": f"{base}/docking_results", "center": CENTER, "box_size": BOX,
        "docking_algorithm": "vina", "exhaustiveness": 1, "num_modes": 3,
    }, timeout=1200)
    replies["convert_docked_poses"] = call("convert_docked_poses", {
        "pose_results": replies["run_docking"]["results"], "output_dir": f"{base}/visualization",
    })
    replies["partial_download"] = call("download_structures", {"protein_id": "1HSG", "ligand_ids": ["MK1", "ZZZ"],
                                                               "save_dir": f"{base}/downloads_partial"})
    return replies


@pytest.mark.parametrize("tool", ALL_TOOLS)
def test_each_tools_real_reply_validates_against_its_contract(live_replies, tool):
    """EC2: "in a throwaway stack (`-m docker`), the real reply of each of the six Tools in a
    real Workflow validates"."""
    assert_conforms(tool, live_replies[tool])
    if tool != "search_ligands":
        assert live_replies[tool]["status"] == "ok", (tool, live_replies[tool])


def test_a_real_partial_download_validates(live_replies):
    """EC2 for a failure shape: an unknown ligand id is named in `failed_ligands`."""
    assert_conforms("download_structures", live_replies["partial_download"])
    assert live_replies["partial_download"]["status"] == "partial"
