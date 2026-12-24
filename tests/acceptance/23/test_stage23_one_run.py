"""Stage 23, EC2: one run of a Job at a time (R9-7, `.scratch/r6-findings/issues/01`).

A second run of a Job while one is going, from another thread, another GUI tab or another process,
is refused in the CLI and in the GUI with a message that says the Job is already running; nothing is
added to the run record and the second Session's Tool services are not called. A run whose process
is gone does not hold the Job.

The GUI's attempts go through `ui.core.run_control` (Run Docking, Confirm redock) on the real
`OrchestratorBridge`, as the page's handlers call them; the CLI's are its typed `rerun`.

    python3 -m pytest tests/acceptance/23/test_stage23_one_run.py -p no:cacheprovider
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from stage23_support import (
    ALL_STEPS,
    ALREADY_RUNNING,
    DOCK,
    DRIVERS,
    JOB_ID,
    NEW_CENTER,
    PARAMS,
    FakeTools,
    WorkflowStateManager,
    attempt_run,
    in_another_thread,
    make_orchestrator,
    opened,
    runs,
    say,
    wait_for,
)

pytestmark = pytest.mark.acceptance

PAIRS = [("cli", "cli"), ("cli", "gui"), ("gui", "gui"), ("gui", "cli")]


def _refused(front, text: str) -> None:
    assert ALREADY_RUNNING in text.lower(), f"{front.name}: {text}"


# ---------------------------------------------------------------------------
# Another thread, another GUI tab
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("first_name, second_name", PAIRS, ids=[f"{a} runs, {b} asks" for a, b in PAIRS])
def test_a_second_run_while_one_is_going_is_refused(tmp_path, monkeypatch, first_name, second_name):
    """EC2: "While a run of a Job is going (another thread, another GUI tab ...), a second run on
    that Job is refused in the CLI and in the GUI with a message that says the Job is running.
    Nothing is appended to its run record, and no Tool is called." The first run then completes."""
    first = DRIVERS[first_name](tmp_path / "out", monkeypatch)
    first.start()
    second = opened(second_name, first.job_dir, monkeypatch)
    first.change(center=NEW_CENTER)
    seen = []

    def mid_dock():
        recorded = len(runs(first.job_dir))
        said = in_another_thread(lambda: attempt_run(second))
        seen.append((said, recorded, len(runs(first.job_dir))))

    first.tools.hooks["run_docking"] = mid_dock
    assert first.rerun() == DOCK
    first.tools.hooks.clear()

    [(said, recorded_before, recorded_after)] = seen
    _refused(second, said)
    assert recorded_after == recorded_before
    assert second.tools.calls == []
    assert [r["status"] for r in runs(first.job_dir)] == ["completed", "completed"]


def test_the_orchestrator_refuses_a_second_live_run_of_a_job(tmp_path):
    """Public interface: "`JobAlreadyRunning(Exception)`, raised by
    `WorkflowOrchestrator.execute_workflow` when another live run holds the Job" (the exception's
    name and the words "already running" are the interface; its module may be renamed)."""
    tools, other_tools = FakeTools(), FakeTools()
    sm = WorkflowStateManager(tmp_path / JOB_ID)
    sm.save_parameters_checkpoint(dict(PARAMS), source="initial_parse")
    workflow = {"services": ALL_STEPS, "parameters": sm.load_latest_parameters()}
    raised = []

    def mid_dock():
        def second():
            try:
                make_orchestrator(tmp_path, other_tools).execute_workflow(
                    dict(workflow), job_id=JOB_ID, state_manager=WorkflowStateManager(tmp_path / JOB_ID))
            except Exception as exc:  # what the second caller is given
                return exc
            return None
        raised.append((in_another_thread(second), len(runs(tmp_path / JOB_ID))))

    tools.hooks["run_docking"] = mid_dock
    result = make_orchestrator(tmp_path, tools).execute_workflow(dict(workflow), job_id=JOB_ID, state_manager=sm)

    [(exc, recorded)] = raised
    assert type(exc).__name__ == "JobAlreadyRunning" and isinstance(exc, Exception), repr(exc)
    assert ALREADY_RUNNING in str(exc).lower(), str(exc)
    assert other_tools.calls == [] and recorded == 1
    assert result["status"] == "completed" and [r["status"] for r in runs(tmp_path / JOB_ID)] == ["completed"]


def test_a_run_interrupted_by_ctrl_c_leaves_the_job_runnable_at_once(tmp_path, monkeypatch):
    """EC2: an interrupted run does not hold the Job: the same Session runs it again straight away."""
    for name in DRIVERS:
        front = DRIVERS[name](tmp_path / name, monkeypatch)
        front.start()
        front.change(center=NEW_CENTER)
        with pytest.raises(KeyboardInterrupt):
            front.rerun("interrupted")
        calls = len(front.tools.calls)

        said = say(front, "rerun", "y")

        assert ALREADY_RUNNING not in said.lower(), (name, said)
        assert len(front.tools.calls) > calls, name
        assert runs(front.job_dir)[-1]["status"] == "completed", name


# ---------------------------------------------------------------------------
# Another process
# ---------------------------------------------------------------------------

@pytest.fixture
def held_run(tmp_path):
    """A Job whose first run is going in another process, held at its dock; the process is killed
    when the test asks (`held_run.kill()`) or at teardown."""
    output_base, started = tmp_path / "out", tmp_path / "started"
    environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).with_name("hold_a_run.py")), str(output_base), str(started)],
        cwd=tmp_path, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    class Held:
        job_dir = output_base / JOB_ID

        @staticmethod
        def kill():
            process.kill()
            process.wait(30)

    try:
        wait_for(lambda: started.exists() or process.poll() is not None, 120.0, "the other process's run to reach the dock")
        assert started.exists(), process.stderr.read().decode("utf-8", "replace")
        yield Held
    finally:
        if process.poll() is None:
            Held.kill()
        process.stderr.close()


@pytest.mark.parametrize("name", list(DRIVERS))
def test_a_run_going_in_another_process_is_refused_then_the_killed_job_runs_again(held_run, monkeypatch, name):
    """EC2: "another process": the second run is refused, nothing is appended, no Tool is called.
    "After a run is interrupted (its process gone), the Job runs again without a manual step.\""""
    asking = opened(name, held_run.job_dir, monkeypatch)
    recorded = runs(held_run.job_dir)

    said = attempt_run(asking)

    _refused(asking, said)
    assert runs(held_run.job_dir) == recorded and asking.tools.calls == []

    held_run.kill()
    again = opened(name, held_run.job_dir, monkeypatch)
    said = attempt_run(again)

    assert ALREADY_RUNNING not in said.lower(), said
    assert again.tools.calls != []
    last = runs(held_run.job_dir)[-1]
    assert last["status"] == "completed" and set(last["services"]) >= {"dock", "visualize"}
