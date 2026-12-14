"""The real-data Workflow, run inside a throwaway stack's `script-runner` by
`harness.real_workflow`: 1HSG with MK1 through the five Steps, its Tool calls going to the
stack's services, then its Job folder copied to `/out` (a host folder mounted for this run).

    python -I tests/real_workflow_job.py <job_id>
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, "/workspace")

from common.config import load_tool_service_settings  # noqa: E402
from common.mcp_client import HttpToolServices  # noqa: E402
from services.llm_orchestrator.orchestrator import WorkflowOrchestrator  # noqa: E402
from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager  # noqa: E402

OUTPUT_BASE = Path("/workspace/orchestrator_output")
STEPS = ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"]
PARAMETERS = {"protein_id": "1HSG", "ligand_ids": ["MK1"],
              "center": [13.0, 22.5, 5.6], "box_size": [22.0, 22.0, 22.0]}


def main(job_id: str) -> int:
    settings = load_tool_service_settings()
    orchestrator = WorkflowOrchestrator(output_base=str(OUTPUT_BASE),
                                        tools=HttpToolServices(settings.urls, settings.secret))
    job = OUTPUT_BASE / job_id
    state_manager = WorkflowStateManager(job)
    state_manager.save_parameters_checkpoint(dict(PARAMETERS), source="initial_parse")
    result = orchestrator.execute_workflow({"services": STEPS, "parameters": dict(PARAMETERS)},
                                           job_id=job_id, state_manager=state_manager)
    print("workflow", result.get("status"), result.get("errors"), flush=True)
    shutil.copytree(job, Path("/out") / job_id)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
