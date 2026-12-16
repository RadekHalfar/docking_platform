"""Several Workflow runs on one Job, inside a throwaway stack's `script-runner`, driven by
`harness.real_workflow_runs`: each entry of `/out/real_workflow_runs_input.json`
(`{"services", "parameters"}`) has its Parameters saved as the Job's next Revision and is run
against the stack's services. The list of returned results goes to
`/out/real_workflow_runs.json`, and the Job folder is copied to `/out/<job_id>` (`/out` is a host
folder mounted for this run).

    python -I tests/real_workflow_runs_job.py <job_id>
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence

sys.path.insert(0, "/workspace")

from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager  # noqa: E402

OUTPUT_BASE = Path("/workspace/orchestrator_output")
OUT = Path("/out")


def run_all(orchestrator: Any, job_id: str, runs: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Run each entry of *runs* in turn on the Job *job_id* of *orchestrator*, saving its
    Parameters as the Job's next Revision first (`initial_parse`, then `rerun`); return each
    call's results."""
    state_manager = WorkflowStateManager(orchestrator.output_base / job_id)
    returned = []
    for number, entry in enumerate(runs):
        parameters = dict(entry["parameters"])
        state_manager.save_parameters_checkpoint(parameters, source="initial_parse" if number == 0 else "rerun")
        result = orchestrator.execute_workflow({"services": list(entry["services"]), "parameters": parameters},
                                               job_id=job_id, state_manager=state_manager)
        print("workflow", number + 1, result.get("status"), result.get("errors"), flush=True)
        returned.append(result)
    return returned


def main(job_id: str) -> int:
    from common.config import load_tool_service_settings
    from common.mcp_client import HttpToolServices
    from services.llm_orchestrator.orchestrator import WorkflowOrchestrator

    settings = load_tool_service_settings()
    orchestrator = WorkflowOrchestrator(output_base=str(OUTPUT_BASE),
                                        tools=HttpToolServices(settings.urls, settings.secret))
    runs = json.loads((OUT / "real_workflow_runs_input.json").read_text(encoding="utf-8"))
    returned = run_all(orchestrator, job_id, runs)
    (OUT / "real_workflow_runs.json").write_text(json.dumps(returned, indent=2), encoding="utf-8")
    shutil.copytree(OUTPUT_BASE / job_id, OUT / job_id)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
