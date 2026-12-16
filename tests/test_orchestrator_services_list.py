"""execute_workflow refuses a services list that would leave an earlier result stale, before
anything in the Job changes (the host tier's view of the step table's rule).

    python3 -m pytest tests/test_orchestrator_services_list.py -p no:cacheprovider
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from services.llm_orchestrator.step_table import ServicesListError

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests" / "characterization" / "15"))
from char15_support import BOX, JOB, STEPS, World, run  # noqa: E402

from tests import harness  # noqa: E402


def _files(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def test_a_stale_list_over_a_job_with_results_is_refused_before_anything_changes(tmp_path):
    run(tmp_path, World())
    before = _files(tmp_path / JOB)
    world = World()
    orchestrator = harness.orchestrator(tmp_path, harness.fake_tools(world.handlers()))

    with pytest.raises(ServicesListError) as raised:
        orchestrator.execute_workflow({"services": ["dock"], "parameters": dict(BOX)}, job_id=JOB)

    assert raised.value.stale == ("visualize",)
    assert world.events == []
    assert _files(tmp_path / JOB) == before


def test_a_planned_redock_over_the_same_job_runs(tmp_path):
    run(tmp_path, World())

    outcome = run(tmp_path, World(), services=["dock", "visualize"])

    assert outcome.returned["status"] == "completed"
    assert outcome.returned["services_executed"] == STEPS
