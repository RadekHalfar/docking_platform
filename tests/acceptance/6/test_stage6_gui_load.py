"""Exit criterion "Front ends", NiceGUI half: "the Sessions tab shows 'Could not load <job id>:
…' through its existing handler", and the GUI stays on the previous Session.

GUI tier only (NiceGUI exists only in the UI image); skipped on the host:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-docking-ui:latest python -m pytest -c ui_nice/pytest.ini \
      tests/acceptance/6/test_stage6_gui_load.py -p no:cacheprovider --fail-on-skip
"""

import pytest

pytest.importorskip("nicegui")

from nicegui.testing import User  # noqa: E402

from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager  # noqa: E402
from tests.nicegui_harness import (  # noqa: E402
    REV1_PARAMS,
    click,
    completed_job_on_disk,
    element,
    eventually,
    open_sessions,
    sessions_listed,
    validated,
)

pytestmark = pytest.mark.acceptance

JOB_A = "job_20261204_000001_aaaaaa"
JOB_B = "job_20261204_000002_bbbbbb"


async def test_loading_a_session_with_a_truncated_manifest_reports_it_and_stays(user: User, page, output_base):
    """EC "Front ends" and the real-data example: truncate `workflow_manifest.json`, then Load
    the Session in the GUI — "it reports 'Could not load <job id>: … workflow_manifest.json …'
    and stays on the previous Session"; `checkpoints/` is unchanged."""
    job_a = completed_job_on_disk(output_base, JOB_A)
    WorkflowStateManager(job_a).save_parameters_checkpoint(validated(REV1_PARAMS), source="initial_parse")
    job_b = completed_job_on_disk(output_base, JOB_B)
    sm_b = WorkflowStateManager(job_b)
    for source in ("initial_parse", "interactive_update", "interactive_update"):
        sm_b.save_parameters_checkpoint(validated(REV1_PARAMS), source=source)
    manifest = job_b / "workflow_manifest.json"
    manifest.write_bytes(manifest.read_bytes()[:40])
    checkpoints_before = {p.name: p.read_bytes() for p in (job_b / "checkpoints").iterdir()}

    await user.open("/")
    open_sessions(user, page)
    await sessions_listed(page)
    click(user, f"load-{JOB_A}")
    state = page.state
    assert state.viewed_job_id == JOB_A and state.job_id == JOB_A
    form_before = dict(state.form)

    open_sessions(user, page)
    await sessions_listed(page)
    click(user, f"load-{JOB_B}")
    await eventually(lambda: element(user, "sessions-error").visible)

    text = element(user, "sessions-error").text
    assert text.startswith(f"Could not load {JOB_B}: "), text
    assert "workflow_manifest.json" in text, text
    assert state.viewed_job_id == JOB_A and state.job_id == JOB_A
    assert state.interactive_session.job_id == JOB_A
    assert dict(state.form) == form_before
    assert {p.name: p.read_bytes() for p in (job_b / "checkpoints").iterdir()} == checkpoints_before
