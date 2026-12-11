"""Stage 7, run ending (R0-5): EC6 and EC7.

Hermetic. The real `OrchestratorBridge`, built by `harness.bridge` on a Tool fake, runs its real
thread with `WorkflowOrchestrator` patched to raise (the design's second test seam);
`process_docking_bridge` and `process_box_picker_bridge` get finished in-process bridges.

    python3 -m pytest tests/acceptance/7/test_stage7_run_ending.py -p no:cacheprovider
"""

from __future__ import annotations

import logging
import threading
import time

import pytest
from stage7_support import Bridge, new_state

from tests import harness
from ui.core import box_picker, run_control

pytestmark = pytest.mark.acceptance

ORCHESTRATOR = "services.llm_orchestrator.orchestrator.WorkflowOrchestrator"


class Halt(BaseException):
    """A `BaseException` that is not an `Exception`."""


def _orchestrator_raising(exc: BaseException):
    class Raising:
        def __init__(self, *args, **kwargs):
            pass

        def execute_workflow(self, *args, **kwargs):
            raise exc

    return Raising


def _run_to_end(bridge, tmp_path) -> None:
    bridge.start_workflow({"services": ["dock"], "parameters": {}}, "job_20261205_000001_ended", str(tmp_path))
    deadline = time.monotonic() + 5
    while bridge.is_running():
        assert time.monotonic() < deadline, "the bridge thread did not end"
        time.sleep(0.01)


def _traceback_logged(caplog, exc: BaseException) -> bool:
    return any(
        r.name == "ui.orchestrator_bridge" and r.exc_info is not None and r.exc_info[1] is exc
        for r in caplog.records
    )


def test_an_exception_with_an_empty_message_ends_as_a_failure(monkeypatch, tmp_path, caplog):
    """EC6: "A run raising an exception with an empty message ends as failed:
    `OrchestratorBridge.get_error()` is non-empty, the traceback is logged (logger
    `ui.orchestrator_bridge`), and `process_docking_bridge` sets `job_done` and posts a
    "Workflow failed: …" reply"."""
    exc = RuntimeError("")
    monkeypatch.setattr(ORCHESTRATOR, _orchestrator_raising(exc))
    caplog.set_level(logging.DEBUG, logger="ui.orchestrator_bridge")
    bridge = harness.bridge(harness.fake_tools())

    _run_to_end(bridge, tmp_path)

    assert bridge.get_error() == "RuntimeError"  # str(exc) or the exception's type name
    assert _traceback_logged(caplog, exc)

    state = new_state()
    state.bridge = bridge
    assert run_control.process_docking_bridge(state) is True
    assert state.job_done is True
    assert state.messages[-1]["content"].startswith("Workflow failed: ")


def test_a_base_exception_ends_as_a_failure(monkeypatch, tmp_path, caplog):
    """EC6: "The same holds for a `BaseException` that is not an `Exception`"."""
    exc = Halt()
    monkeypatch.setattr(ORCHESTRATOR, _orchestrator_raising(exc))
    # The bridge may re-raise it in its thread once recorded; keep that out of the test's output.
    escaped = []
    monkeypatch.setattr(threading, "excepthook", lambda args: escaped.append(args.exc_value))
    caplog.set_level(logging.DEBUG, logger="ui.orchestrator_bridge")
    bridge = harness.bridge(harness.fake_tools())

    _run_to_end(bridge, tmp_path)

    assert bridge.get_error() == "Halt"
    assert _traceback_logged(caplog, exc)
    assert all(e is exc for e in escaped)

    state = new_state()
    state.bridge = bridge
    assert run_control.process_docking_bridge(state) is True
    assert state.job_done is True
    assert state.messages[-1]["content"].startswith("Workflow failed: ")


def test_an_exception_with_a_message_keeps_it(monkeypatch, tmp_path):
    """EC6 (edge): a non-empty message is the error as it is."""
    monkeypatch.setattr(ORCHESTRATOR, _orchestrator_raising(RuntimeError("service down")))
    bridge = harness.bridge(harness.fake_tools())

    _run_to_end(bridge, tmp_path)

    assert bridge.get_error() == "service down"


@pytest.mark.parametrize(
    "result",
    [None, {"status": "running", "results": {}}, {"status": "", "results": {}}, {"results": {}}],
    ids=["no-result", "status-running", "status-empty", "no-status"],
)
def test_a_finished_run_without_a_known_outcome_ends_as_failed(result):
    """EC6: "A finished bridge with no result and no error, or a result whose status is not
    `completed`, `cancelled` or `failed`, also ends as failed with a reply. No run stays "running"
    without an outcome"."""
    state = new_state()
    state.bridge = Bridge(result=result, error=None)

    assert run_control.process_docking_bridge(state) is True

    assert state.job_done is True
    assert state.messages[-1]["role"] == "assistant"
    assert state.messages[-1]["content"].startswith("Workflow failed")
    # Handled once: the next poll posts nothing more.
    count = len(state.messages)
    run_control.process_docking_bridge(state)
    assert len(state.messages) == count


@pytest.mark.parametrize(
    ("result", "error"),
    [({"status": "cancelled", "results": {}}, None), (None, None), ({"status": "odd"}, None)],
    ids=["cancelled", "no-result", "unknown-status"],
)
def test_the_box_picker_prep_ends_visibly(result, error):
    """EC7: "any ending other than `completed` (including `cancelled`, or no result and no error)
    sets the panel error, and a geometry command waiting for it gets a chat reply"."""
    state = new_state()
    state.box_picker_bridge = Bridge(result=result, error=error)
    state.pending_geometry_targets = ("center",)
    count = len(state.messages)

    assert box_picker.process_box_picker_bridge(state, state_output_base(), apply_geometry=_no_geometry) is True

    assert state.box_picker_error
    assert len(state.messages) == count + 1
    assert state.messages[-1]["role"] == "assistant"
    assert state.box_picker_bridge is None
    assert state.pending_geometry_targets is None


def test_the_box_picker_prep_sets_the_panel_error_without_a_waiting_command():
    """EC7: the panel error is set whether or not a geometry command waits."""
    state = new_state()
    state.box_picker_bridge = Bridge(result={"status": "cancelled", "results": {}})

    box_picker.process_box_picker_bridge(state, state_output_base(), apply_geometry=_no_geometry)

    assert state.box_picker_error


def state_output_base():
    from pathlib import Path

    return Path("/nonexistent-output-base")


def _no_geometry(state, receptor_path, target):
    raise AssertionError("no geometry may be applied for a prep that did not complete")
