"""Stage 4 acceptance — a call that times out or fails stops the run it started
(exit criterion 4; Q2).

Host tier: the `moldina-runner` server and a probe server are built by the harness
(`harness.tool_server`, `harness.probe_server`) and driven through Flask's test client with the
shared secret (no socket); the orchestrator is built by `harness.orchestrator` on a Tool fake
(`harness.fake_tools`), so its dock step's call reaches the fake instead of a service.

    python3 -m pytest tests/acceptance/4 -p no:cacheprovider
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest
import requests
from stage4_support import (
    BLOCK,
    POINTER_NAME,
    RUN_ID_PATTERN,
    FakeMoldina,
    fake_moldina,
    files_in,
    make_ligands,
    make_runner,
    progress_path,
    read_progress,
    wait_for,
)

from tests import harness

pytestmark = pytest.mark.acceptance


def _tool_call(client, name: str, arguments: dict) -> dict:
    response = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": "t1", "method": "tool_call",
              "params": {"name": name, "arguments": arguments}},
        headers=harness.auth_headers(),
    )
    return response.get_json()


# ---------------------------------------------------------------------------
# EC4 — the server's tool timeout stops the run it started
# ---------------------------------------------------------------------------

def test_a_run_docking_call_that_hits_the_tool_timeout_stops_its_own_run(tmp_path):
    """EC4: "A `run_docking` call that hits the server's tool timeout writes the stop flag of
    the run it started, and that run then stops." Driven through the real `moldina-runner`
    server's JSON-RPC endpoint with a one-second tool timeout; the design adds
    "; stop requested" to the `-32003` message when the run was stopped."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "slow")
    out = tmp_path / "docking_results"
    server = harness.tool_server("moldina_runner", tmp_path, tool_runtime_seconds=1)
    server.runner = runner
    server.setup_tools()
    fake = FakeMoldina(behaviours={"slow": BLOCK})

    with fake_moldina(fake):
        try:
            # The receptor is a path inside the call's work folder that holds no file, so no
            # ATOM coordinates can be read and the box is not weighed against the receptor;
            # the call reaches the engine, which is what this check needs. (Pointing it at the
            # golden receptor instead would leave the call's work folder, which path
            # confinement refuses.)
            reply = _tool_call(server.app.test_client(), "run_docking", {
                "receptor_path": str(tmp_path / "receptor.pdbqt"),
                "ligand_paths": [str(ligands[0])],
                "output_dir": str(out),
                "center": [1.0, 2.0, 3.0],
                "box_size": [20.0, 20.0, 20.0],
                "run_id": "timedout",
            })

            assert reply.get("error", {}).get("code") == -32003, reply
            assert "; stop requested" in reply["error"]["message"], reply
            assert (out / "STOP_REQUESTED_timedout").exists(), files_in(out)
            wait_for(
                lambda: progress_path(out, "timedout").exists()
                and read_progress(out, "timedout")["status"] == "stopped",
                timeout=20, what="the timed-out run to end stopped",
            )
        finally:
            fake.release.set()

    assert fake.terminated, "the engine process of the timed-out run was left running"


def test_the_on_timeout_hook_gets_the_call_arguments_and_cannot_break_the_timeout_reply():
    """EC4 at `common/mcp_base`: `register_mcp_tool(..., on_timeout=...)` is called with the
    call's arguments when the tool times out, and "a failure inside the hook is logged and does
    not change the timeout response" (`-32003`)."""
    from common.mcp_tooling import build_tool_parameters, register_mcp_tool

    release = threading.Event()
    seen = []

    def _blocking_handler(**kwargs):
        release.wait(10)
        return {}

    def _broken_hook(args):
        raise RuntimeError("the hook itself failed")

    server = harness.probe_server([], tool_runtime_seconds=1)
    register_mcp_tool(
        server, name="slow_ok", description="blocks", handler=_blocking_handler,
        parameters=build_tool_parameters([("token", "string", "anything", True)]),
        on_timeout=lambda args: seen.append(dict(args)),
    )
    register_mcp_tool(
        server, name="slow_broken", description="blocks", handler=_blocking_handler,
        parameters=build_tool_parameters([("token", "string", "anything", True)]),
        on_timeout=_broken_hook,
    )
    client = server.app.test_client()
    try:
        ok = _tool_call(client, "slow_ok", {"token": "abc"})
        broken = _tool_call(client, "slow_broken", {"token": "def"})
    finally:
        release.set()

    assert ok["error"]["code"] == -32003, ok
    assert seen == [{"token": "abc"}], seen
    assert "; stop requested" in ok["error"]["message"], ok
    assert broken["error"]["code"] == -32003, broken
    assert "timed out" in broken["error"]["message"], broken


def test_run_docking_declares_the_optional_run_id_parameter(tmp_path):
    """The design's public interface: "`run_id: str | None = None` (tool parameter `run_id`,
    string, optional)" — visible to callers through `tools/list`."""
    server = harness.tool_server("moldina_runner", tmp_path)
    server.setup_tools()
    reply = server.app.test_client().post(
        "/mcp", json={"jsonrpc": "2.0", "id": "l", "method": "tools/list"},
        headers=harness.auth_headers()).get_json()

    tool = next(t for t in reply["result"]["tools"] if t["name"] == "run_docking")
    params = {p["name"]: p for p in tool["parameters"]}
    assert "run_id" in params, sorted(params)
    assert params["run_id"]["type"] == "string"
    assert params["run_id"]["required"] is False


# ---------------------------------------------------------------------------
# EC4 — the orchestrator stops the run it started when its own call fails
# ---------------------------------------------------------------------------

def _dock_ready_session(tmp_path: Path, job_id: str):
    """A session checkpointed up to prepare_protein, ready to dock two ligands."""
    from services.llm_orchestrator import WorkflowStateManager

    params = {
        "protein_id": "6lu7",
        "ligand_ids": ["A", "B"],
        "center": [0.0, 0.0, 0.0],
        "box_size": [20.0, 20.0, 20.0],
    }
    state_manager = WorkflowStateManager(tmp_path / job_id)
    state_manager.save_parameters_checkpoint(params, source="test")
    state_manager.save_execution_state_checkpoint(
        {
            "prepared_protein": "/app/orchestrator_output/x/prepared/receptor.pdbqt",
            "prepared_ligands": [f"/app/orchestrator_output/x/prepared/{name}.pdbqt" for name in ("A", "B")],
        },
        step="prepare_protein",
    )
    return state_manager, params


def _wrapped_read_timeout() -> RuntimeError:
    """What the tool call raises on an HTTP read timeout: the port's no-reply error (a
    `RuntimeError`) whose cause is `requests.Timeout` (design research finding 4)."""
    cause = requests.Timeout("Read timed out. (read timeout=300)")
    error = harness.ToolUnreachableError(
        service="moldina_runner", tool="run_docking", message="MCP call to run_docking timed out")
    error.__cause__ = cause
    return error


def _tool_failure() -> RuntimeError:
    """What the tool call raises when the handler failed: the service's JSON-RPC error
    (`-32000`, HTTP 200, as `common/mcp_base` answers a failing handler)."""
    return harness.ToolRefusedError(
        service="moldina_runner", tool="run_docking", code=-32000,
        message="Tool execution failed: something broke", http_status=200)


FAILURES = {
    "http_timeout": _wrapped_read_timeout,
    "tool_failure": _tool_failure,
}


@pytest.mark.parametrize("failure", list(FAILURES))
def test_the_orchestrator_stops_its_run_when_its_run_docking_call_raises(tmp_path, failure):
    """EC4: "When the orchestrator's own `run_docking` call raises (HTTP timeout or any other
    failure), it writes the stop flag of the run id it passed." The run id is the one in the
    call's arguments, and the workflow still reports the failure."""
    job_id = f"stopjob_{failure}"
    state_manager, params = _dock_ready_session(tmp_path, job_id)
    docking_dir = tmp_path / job_id / "docking_results"
    seen = {}

    def _run_docking(arguments):
        seen["arguments"] = arguments
        raise FAILURES[failure]()

    orchestrator = harness.orchestrator(tmp_path, harness.fake_tools({"run_docking": _run_docking}))

    results = orchestrator.execute_workflow(
        {"services": ["dock"], "parameters": params}, job_id=job_id, state_manager=state_manager,
    )

    run_id = seen["arguments"]["run_id"]
    assert (docking_dir / f"STOP_REQUESTED_{run_id}").exists(), files_in(docking_dir)
    assert results["status"] == "failed", results
    assert "dock" not in results["services_executed"], results


def test_the_orchestrator_mints_a_run_id_and_writes_the_pointer_before_the_call(tmp_path):
    """EC5: "The orchestrator mints the run id, writes `current_docking_run.json` ... **before**
    the call, so a stop pressed before the runner's first progress write still reaches the
    right run, and passes `run_id`." The pointer's shape is `{"run_id", "started_at"}`."""
    import re
    from datetime import datetime

    job_id = "pointerjob"
    state_manager, params = _dock_ready_session(tmp_path, job_id)
    docking_dir = tmp_path / job_id / "docking_results"
    observed = {}

    def _run_docking(arguments):
        observed["arguments"] = arguments
        observed["pointer"] = json.loads((docking_dir / POINTER_NAME).read_text(encoding="utf-8"))
        return {"status": "ok", "stopped": False, "successful": 2, "failed": 0,
                "errors": [], "failed_ligands": [], "results": [], "run_id": arguments["run_id"]}

    orchestrator = harness.orchestrator(tmp_path, harness.fake_tools({"run_docking": _run_docking}))

    results = orchestrator.execute_workflow(
        {"services": ["dock"], "parameters": params}, job_id=job_id, state_manager=state_manager,
    )

    run_id = observed["arguments"]["run_id"]
    assert re.match(RUN_ID_PATTERN, run_id), run_id
    assert observed["pointer"]["run_id"] == run_id, observed["pointer"]
    datetime.fromisoformat(observed["pointer"]["started_at"])
    assert results["status"] == "completed", results
    assert not (docking_dir / f"STOP_REQUESTED_{run_id}").exists(), files_in(docking_dir)
