"""Tests for the OrchestratorBridge background-thread wrapper."""
import sys
import threading
import time

import pytest
from unittest.mock import MagicMock, patch

from tests.tool_doubles import mock_tools
from ui.orchestrator_bridge import OrchestratorBridge


def _orchestrator_whose_run(MockOrchestrator, fake_execute):
    """Make the patched WorkflowOrchestrator run ``fake_execute(on_message,
    workflow, job_id, **kwargs)``, with the ``on_message`` sink the bridge
    gave that instance."""
    def build(*args, on_message, **kwargs):
        instance = MagicMock()
        instance.execute_workflow.side_effect = (
            lambda *a, **kw: fake_execute(on_message, *a, **kw)
        )
        return instance

    MockOrchestrator.side_effect = build


class TestLogMessage:
    def test_each_line_is_queued_separately(self):
        bridge = OrchestratorBridge(mock_tools())
        bridge._log_message("hello\nworld")
        assert bridge.get_log_lines() == ["hello", "world"]

    def test_blank_lines_are_kept_as_print_gave_them(self):
        # _step_print("\nSTEP 1: ...") printed a blank line before the step.
        bridge = OrchestratorBridge(mock_tools())
        bridge._log_message("\nSTEP 1\n")
        assert bridge.get_log_lines() == ["", "STEP 1", ""]


class TestOrchestratorBridge:
    def test_not_running_before_start(self):
        bridge = OrchestratorBridge(mock_tools())
        assert bridge.is_running() is False

    def test_result_and_error_none_before_start(self):
        bridge = OrchestratorBridge(mock_tools())
        assert bridge.get_result() is None
        assert bridge.get_error() is None

    def test_get_log_lines_empty_before_start(self):
        bridge = OrchestratorBridge(mock_tools())
        assert bridge.get_log_lines() == []

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_is_running_after_start(self, MockOrchestrator):
        started = threading.Event()
        released = threading.Event()

        def fake_execute(*args, **kwargs):
            started.set()
            released.wait(timeout=3)
            return {"status": "completed"}

        mock_instance = MagicMock()
        mock_instance.execute_workflow.side_effect = fake_execute
        MockOrchestrator.return_value = mock_instance

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({}, "job_test", "/tmp")
        started.wait(timeout=3)

        assert bridge.is_running() is True
        released.set()

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_captures_step_messages(self, MockOrchestrator):
        def fake_execute(on_message, *args, **kwargs):
            on_message("step 1 done")
            on_message("step 2 done")
            return {"status": "completed"}

        _orchestrator_whose_run(MockOrchestrator, fake_execute)

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({}, "job_test", "/tmp")
        bridge._thread.join(timeout=5)

        lines = bridge.get_log_lines()
        assert "step 1 done" in lines
        assert "step 2 done" in lines

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_result_available_after_completion(self, MockOrchestrator):
        mock_instance = MagicMock()
        mock_instance.execute_workflow.return_value = {"status": "completed", "job_id": "j1"}
        MockOrchestrator.return_value = mock_instance

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({}, "j1", "/tmp")
        bridge._thread.join(timeout=5)

        assert bridge.get_result() == {"status": "completed", "job_id": "j1"}
        assert bridge.get_error() is None
        assert bridge.is_running() is False

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_stores_error_on_exception(self, MockOrchestrator):
        mock_instance = MagicMock()
        mock_instance.execute_workflow.side_effect = RuntimeError("docking failed")
        MockOrchestrator.return_value = mock_instance

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({}, "j1", "/tmp")
        bridge._thread.join(timeout=5)

        assert bridge.get_error() == "docking failed"
        assert bridge.get_result() is None

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_services_override_replaces_workflow_services(self, MockOrchestrator):
        """The box-picker's partial run passes services= explicitly, which
        must override workflow["services"] rather than being ignored."""
        captured = {}

        def fake_execute(workflow, job_id=None, **kwargs):
            captured["workflow"] = workflow
            return {"status": "completed"}

        mock_instance = MagicMock()
        mock_instance.execute_workflow.side_effect = fake_execute
        MockOrchestrator.return_value = mock_instance

        bridge = OrchestratorBridge(mock_tools())
        workflow = {"services": ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"], "parameters": {}}
        bridge.start_workflow(workflow, "job_test", "/tmp", services=["get_input_files", "prepare_protein"])
        bridge._thread.join(timeout=5)

        assert captured["workflow"]["services"] == ["get_input_files", "prepare_protein"]
        # Original dict passed by the caller must not be mutated in place.
        assert workflow["services"] == ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"]

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_no_services_override_keeps_workflow_services(self, MockOrchestrator):
        captured = {}

        def fake_execute(workflow, job_id=None, **kwargs):
            captured["workflow"] = workflow
            return {"status": "completed"}

        mock_instance = MagicMock()
        mock_instance.execute_workflow.side_effect = fake_execute
        MockOrchestrator.return_value = mock_instance

        bridge = OrchestratorBridge(mock_tools())
        workflow = {"services": ["get_input_files"], "parameters": {}}
        bridge.start_workflow(workflow, "job_test", "/tmp")
        bridge._thread.join(timeout=5)

        assert captured["workflow"]["services"] == ["get_input_files"]

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_job_name_passed_through_to_execute_workflow(self, MockOrchestrator):
        captured = {}

        def fake_execute(workflow, job_id=None, job_name=None, **kwargs):
            captured["job_name"] = job_name
            return {"status": "completed"}

        mock_instance = MagicMock()
        mock_instance.execute_workflow.side_effect = fake_execute
        MockOrchestrator.return_value = mock_instance

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({}, "job_test", "/tmp", job_name="Overnight batch")
        bridge._thread.join(timeout=5)

        assert captured["job_name"] == "Overnight batch"

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_job_name_defaults_to_empty_string(self, MockOrchestrator):
        captured = {}

        def fake_execute(workflow, job_id=None, job_name=None, **kwargs):
            captured["job_name"] = job_name
            return {"status": "completed"}

        mock_instance = MagicMock()
        mock_instance.execute_workflow.side_effect = fake_execute
        MockOrchestrator.return_value = mock_instance

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({}, "job_test", "/tmp")
        bridge._thread.join(timeout=5)

        assert captured["job_name"] == ""

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_state_manager_passed_through_to_execute_workflow(self, MockOrchestrator):
        captured = {}
        sentinel_state_manager = object()

        def fake_execute(workflow, job_id=None, job_name=None, state_manager=None, **kwargs):
            captured["state_manager"] = state_manager
            return {"status": "completed"}

        mock_instance = MagicMock()
        mock_instance.execute_workflow.side_effect = fake_execute
        MockOrchestrator.return_value = mock_instance

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow(
            {}, "job_test", "/tmp", state_manager=sentinel_state_manager
        )
        bridge._thread.join(timeout=5)

        assert captured["state_manager"] is sentinel_state_manager

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_state_manager_defaults_to_none(self, MockOrchestrator):
        captured = {}

        def fake_execute(workflow, job_id=None, job_name=None, state_manager=None, **kwargs):
            captured["state_manager"] = state_manager
            return {"status": "completed"}

        mock_instance = MagicMock()
        mock_instance.execute_workflow.side_effect = fake_execute
        MockOrchestrator.return_value = mock_instance

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({}, "job_test", "/tmp")
        bridge._thread.join(timeout=5)

        assert captured["state_manager"] is None

    def test_stop_requested_false_before_any_run(self):
        bridge = OrchestratorBridge(mock_tools())
        assert bridge.stop_requested() is False

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_request_stop_sets_stop_requested(self, MockOrchestrator):
        started = threading.Event()
        released = threading.Event()

        def fake_execute(*args, **kwargs):
            started.set()
            released.wait(timeout=3)
            return {"status": "cancelled"}

        mock_instance = MagicMock()
        mock_instance.execute_workflow.side_effect = fake_execute
        MockOrchestrator.return_value = mock_instance

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({}, "job_test", "/tmp")
        started.wait(timeout=3)

        assert bridge.stop_requested() is False
        bridge.request_stop()
        assert bridge.stop_requested() is True

        released.set()
        bridge._thread.join(timeout=5)

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_cancel_event_passed_through_to_execute_workflow(self, MockOrchestrator):
        captured = {}

        def fake_execute(workflow, job_id=None, job_name=None, state_manager=None, cancel_event=None, **kwargs):
            captured["cancel_event"] = cancel_event
            return {"status": "completed"}

        mock_instance = MagicMock()
        mock_instance.execute_workflow.side_effect = fake_execute
        MockOrchestrator.return_value = mock_instance

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({}, "job_test", "/tmp")
        bridge._thread.join(timeout=5)

        assert isinstance(captured["cancel_event"], threading.Event)
        assert captured["cancel_event"] is bridge._cancel_event

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_second_start_gets_a_fresh_cancel_event(self, MockOrchestrator):
        mock_instance = MagicMock()
        mock_instance.execute_workflow.return_value = {"status": "completed"}
        MockOrchestrator.return_value = mock_instance

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({}, "j1", "/tmp")
        bridge._thread.join(timeout=5)
        bridge.request_stop()
        assert bridge.stop_requested() is True

        # A second run must not inherit the first run's already-set event --
        # otherwise every subsequent run would appear pre-cancelled.
        bridge.start_workflow({}, "j2", "/tmp")
        bridge._thread.join(timeout=5)
        assert bridge.stop_requested() is False

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_request_stop_writes_docking_stop_flag(self, MockOrchestrator, tmp_path):
        # The flag is what makes moldina-runner halt mid-dock.
        MockOrchestrator.return_value.execute_workflow.return_value = {"status": "completed"}
        docking_dir = tmp_path / "job_x" / "docking_results"
        docking_dir.mkdir(parents=True)

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({}, "job_x", str(tmp_path))
        bridge._thread.join(timeout=5)
        bridge.request_stop()

        assert (docking_dir / "STOP_REQUESTED").exists()

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_request_stop_before_docking_dir_exists_writes_nothing(self, MockOrchestrator, tmp_path):
        # Creating docking_results/ here (as the ui's user) could leave a
        # dir moldina-runner can't write into -- the cancel event alone
        # covers a stop before the dock step.
        MockOrchestrator.return_value.execute_workflow.return_value = {"status": "completed"}

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({}, "job_y", str(tmp_path))
        bridge._thread.join(timeout=5)
        bridge.request_stop()

        assert bridge.stop_requested() is True
        assert not (tmp_path / "job_y" / "docking_results").exists()

    def test_request_stop_with_no_run_started_is_safe(self):
        bridge = OrchestratorBridge(mock_tools())
        bridge.request_stop()
        assert bridge.stop_requested() is True

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_second_start_resets_previous_result(self, MockOrchestrator):
        started = threading.Event()
        released = threading.Event()

        call_count = 0

        def fake_execute(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                started.set()
                released.wait(timeout=3)
            return {"status": "completed"}

        mock_instance = MagicMock()
        mock_instance.execute_workflow.side_effect = fake_execute
        MockOrchestrator.return_value = mock_instance

        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({}, "j1", "/tmp")
        bridge._thread.join(timeout=5)
        assert bridge.get_result() is not None

        # Start second run — blocks inside fake_execute until we check
        bridge.start_workflow({}, "j2", "/tmp")
        started.wait(timeout=3)
        # While second run is in progress, result should still be None (was cleared on start)
        assert bridge.get_result() is None
        released.set()


class TestConcurrentRuns:
    """Each bridge captures only its own run's output.
    redirect_stdout() would swap the process-wide sys.stdout, so two
    concurrent runs would capture each other's lines. The orchestrator
    writes to the bridge's own sink and sys.stdout is never touched."""

    @staticmethod
    def _interleaved_runs(MockOrchestrator):
        """Two runs emitting in strict alternation: a1, b1, a2, b2."""
        turns = {"job_a": threading.Event(), "job_b": threading.Event()}
        other = {"job_a": "job_b", "job_b": "job_a"}

        def fake_execute(on_message, workflow, job_id, **kwargs):
            for i in (1, 2):
                assert turns[job_id].wait(timeout=5)
                turns[job_id].clear()
                on_message(f"{job_id} line {i}")
                turns[other[job_id]].set()
            return {"status": "completed"}

        _orchestrator_whose_run(MockOrchestrator, fake_execute)

        a, b = OrchestratorBridge(mock_tools()), OrchestratorBridge(mock_tools())
        a.start_workflow({}, "job_a", "/tmp")
        b.start_workflow({}, "job_b", "/tmp")
        turns["job_a"].set()
        a._thread.join(timeout=5)
        b._thread.join(timeout=5)
        return a, b

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_concurrent_runs_capture_only_their_own_lines(self, MockOrchestrator):
        a, b = self._interleaved_runs(MockOrchestrator)

        assert a.get_log_lines() == ["job_a line 1", "job_a line 2"]
        assert b.get_log_lines() == ["job_b line 1", "job_b line 2"]

    @patch("services.llm_orchestrator.orchestrator.WorkflowOrchestrator")
    def test_runs_leave_sys_stdout_alone(self, MockOrchestrator, capsys):
        stdout_before = sys.stdout
        self._interleaved_runs(MockOrchestrator)

        assert sys.stdout is stdout_before
        print("after both runs")
        assert "after both runs" in capsys.readouterr().out

    def test_real_orchestrator_sends_step_messages_to_the_sink(self, tmp_path):
        from services.llm_orchestrator.orchestrator import VERBOSITY_LOW, WorkflowOrchestrator

        messages = []
        orchestrator = WorkflowOrchestrator(
            output_base=str(tmp_path), tools=mock_tools(), verbosity=VERBOSITY_LOW, on_message=messages.append
        )
        orchestrator._step_print("STEP 1")

        assert messages == ["STEP 1"]

    def test_real_orchestrator_prints_by_default(self, tmp_path, capsys):
        # The CLI relies on the default.
        from services.llm_orchestrator.orchestrator import VERBOSITY_LOW, WorkflowOrchestrator

        WorkflowOrchestrator(output_base=str(tmp_path), tools=mock_tools(), verbosity=VERBOSITY_LOW)._step_print("STEP 1")

        assert capsys.readouterr().out == "STEP 1\n"


class TestFailure:
    """The thread boundary: what a raising run leaves behind."""

    @staticmethod
    def _run(monkeypatch, exc, tmp_path):
        built = []

        class Raising:
            def __init__(self, **kwargs):
                built.append(kwargs)

            def execute_workflow(self, *args, **kwargs):
                raise exc

        monkeypatch.setattr("services.llm_orchestrator.orchestrator.WorkflowOrchestrator", Raising)
        escaped = []
        monkeypatch.setattr(threading, "excepthook", lambda args: escaped.append(args.exc_value))
        bridge = OrchestratorBridge(mock_tools())
        bridge.start_workflow({"services": [], "parameters": {}}, "job_x", str(tmp_path))
        bridge._thread.join(5)
        return bridge, built, escaped

    def test_an_exception_is_recorded_logged_and_kept_in_the_thread(self, monkeypatch, tmp_path, caplog):
        bridge, built, escaped = self._run(monkeypatch, ValueError("bad"), tmp_path)

        assert bridge.get_error() == "bad"
        assert escaped == []
        [record] = [r for r in caplog.records if r.name == "ui.orchestrator_bridge"]
        assert record.getMessage() == "workflow job_x failed"

    def test_the_orchestrator_gets_the_output_base_and_low_verbosity(self, monkeypatch, tmp_path):
        from services.llm_orchestrator.orchestrator import VERBOSITY_LOW

        bridge, built, _escaped = self._run(monkeypatch, ValueError("bad"), tmp_path)

        assert built[0]["output_base"] == str(tmp_path)
        assert built[0]["verbosity"] == VERBOSITY_LOW
