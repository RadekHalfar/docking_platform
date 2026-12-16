"""The script behind `harness.real_workflow_runs`, run on the host against the scripted Tools.

    python3 -m pytest tests/test_real_workflow_runs_job.py -p no:cacheprovider
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from tests import harness

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests" / "characterization" / "15"))
from char15_support import BOX, STEPS, World  # noqa: E402


def _script():
    spec = importlib.util.spec_from_file_location("real_workflow_runs_job", REPO / "tests" / "real_workflow_runs_job.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_each_run_saves_its_parameters_as_the_next_revision_and_runs_on_the_one_job(tmp_path):
    first = {"protein_id": "1HSG", "ligand_ids": ["MK1"], **BOX}
    moved = {**first, "center": [1.0, 2.0, 3.0]}
    tools = harness.fake_tools(World().handlers())
    orchestrator = harness.orchestrator(tmp_path / "out", tools)

    returned = _script().run_all(orchestrator, "job_x", [
        {"services": STEPS, "parameters": first},
        {"services": ["dock", "visualize"], "parameters": moved},
    ])

    assert [r["status"] for r in returned] == ["completed", "completed"]
    assert returned[1]["services_executed"] == STEPS
    docks = [call.arguments for call in tools.calls if call.tool == "run_docking"]
    assert [d["center"] for d in docks] == [BOX["center"], [1.0, 2.0, 3.0]]
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager

    revisions = WorkflowStateManager(tmp_path / "out" / "job_x").list_revisions()
    sources = [r["details"].get("source") for r in revisions if r["event_type"] == "parameters_update"]
    assert sources == ["initial_parse", "rerun"], revisions
