"""Live check: Stop halts a running multi-ligand dock within seconds.

Runs in a throwaway stack (tools/stack_harness.py), never against another
stack; needs network access to RCSB:

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/test_docking_stop_integration.py -m docker

The `docker`-tier launcher at the end starts the stack and runs the
`integration` test inside its script-runner container, which shares the
stack's orchestrator_output volume with the services. Outside that container
(DOCKING_HARNESS_INSIDE unset) the test skips.

Drives the same path the GUI's Stop button does: an OrchestratorBridge
runs the real workflow; once the current run's progress file (found through
current_docking_run.json) shows a ligand in progress, bridge.request_stop()
writes that run's stop flag and the run must end as
"cancelled" quickly, with the dock step reporting ``stopped`` -- instead of
docking every remaining ligand first. The job directory is removed
afterwards, pass or fail.
"""
import json
import os
import shutil
import time
import uuid

import pytest
import requests

from common.config import load_tool_service_settings
from common.docking_stop import current_run_file
from common.mcp_client import HttpToolServices
from services.llm_orchestrator.orchestrator import WorkflowOrchestrator
from ui.orchestrator_bridge import OrchestratorBridge

INSIDE_HARNESS = os.getenv("DOCKING_HARNESS_INSIDE") == "1"
MOLDINA_URL = os.getenv("MCP_MOLDINA_RUNNER_URL", "http://moldina-runner:8004")

# Several cofactor-sized ligands at high exhaustiveness, docked one at a
# time, so docking is still running when Stop is pressed.
LIGANDS = ["ATP", "ADP", "GTP", "NAD", "FAD", "SAM", "COA", "HEM"]
CENTER = [-25.544, 12.854, 58.25]  # 6LU7 geometric center

# Generous: downloads + preparation happen before docking starts.
WAIT_FOR_DOCKING_S = 600
# The point of the feature: Stop must take effect in seconds, not minutes.
MAX_STOP_LATENCY_S = 20


@pytest.fixture
def live_stack():
    try:
        requests.get(f"{MOLDINA_URL}/health", timeout=5).raise_for_status()
    except requests.RequestException:
        pytest.skip(f"moldina-runner not reachable at {MOLDINA_URL}")


def _read_progress(path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


@pytest.mark.integration
@pytest.mark.skipif(not INSIDE_HARNESS, reason="runs inside a throwaway stack: use -m docker")
def test_stop_during_docking_halts_within_seconds(live_stack):
    settings = load_tool_service_settings()
    tools = HttpToolServices(settings.urls, settings.secret)
    output_base = WorkflowOrchestrator(tools=tools).output_base
    job_id = f"job_stoptest_{uuid.uuid4().hex[:8]}"
    job_dir = output_base / job_id
    docking_dir = job_dir / "docking_results"
    workflow = {
        "services": ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"],
        "parameters": {
            "protein_id": "6lu7",
            "ligand_ids": LIGANDS,
            "center": CENTER,
            "box_size": [20.0, 20.0, 20.0],
            "exhaustiveness": 32,
            "formats": {"protein": "pdb", "ligand": "sdf"},
        },
    }
    bridge = OrchestratorBridge(tools)
    try:
        bridge.start_workflow(workflow, job_id, str(output_base))

        deadline = time.monotonic() + WAIT_FOR_DOCKING_S
        while time.monotonic() < deadline and bridge.is_running():
            progress = _read_progress(current_run_file(docking_dir, "progress"))
            if progress and progress.get("in_progress"):
                break
            time.sleep(1)
        else:
            pytest.fail(f"docking never started within {WAIT_FOR_DOCKING_S}s: {bridge.get_error() or bridge.get_result()}")

        print(f"\nDocking in progress: {progress}")
        stop_at = time.monotonic()
        bridge.request_stop()
        bridge._thread.join(timeout=120)
        latency = time.monotonic() - stop_at
        print(f"Stopped after {latency:.1f}s")

        assert not bridge.is_running()
        assert bridge.get_error() is None
        result = bridge.get_result()
        dock = result["results"]["dock"]
        print(f"Dock result: status={dock['status']} successful={dock['successful']} "
              f"failed={dock['failed']} skipped={dock['skipped']} total={dock['total']}")
        assert result["status"] == "cancelled"
        assert dock["stopped"] is True
        assert dock["skipped"] >= 1
        assert "visualize" not in result["results"]
        progress_file = current_run_file(docking_dir, "progress")
        assert progress_file.name == f"docking_progress_{dock['run_id']}.json"
        assert _read_progress(progress_file)["status"] == "stopped"
        assert latency < MAX_STOP_LATENCY_S
    finally:
        if bridge.is_running():
            bridge.request_stop()
            bridge._thread.join(timeout=120)
        shutil.rmtree(job_dir, ignore_errors=True)


@pytest.mark.docker
def test_stop_passes_inside_a_throwaway_stack(throwaway_stack):
    result = throwaway_stack.run(
        "script-runner", "python", "-m", "pytest", "tests/test_docking_stop_integration.py",
        "-m", "integration", "-p", "no:cacheprovider", "-q", "--fail-on-skip",
        env={"DOCKING_HARNESS_INSIDE": "1"},
    )
    assert result.returncode == 0, result.stdout[-6000:] + result.stderr[-2000:]
