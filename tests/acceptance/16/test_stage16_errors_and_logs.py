"""Stage 16, EC7: a Tool call's log line names the Tool and its argument names, never the values;
an unexpected exception is answered `Tool execution failed: internal error (ref <8 hex>)` with
the ref and the traceback in the service log; a deliberate refusal (`MCPToolError`, `ValueError`)
keeps its message; the envelope's -32603 reply carries no `str(e)`.

Host tier: a probe server (`harness.probe_server`) through Flask's test client; the log is
pytest's `caplog`.

    python3 -m pytest tests/acceptance/16/test_stage16_errors_and_logs.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import logging

import pytest
from stage16_support import INTERNAL_ERROR, tool_call

from tests import harness

pytestmark = pytest.mark.acceptance

JSON = {"Content-Type": "application/json"}
#: Values no log line or reply may carry.
VALUE_ONE = "value-sentinel-ligand-1f9a"
VALUE_TWO = "value-sentinel-token-77c2"
DETAIL = "exception-detail-sentinel-c0ffee /secret/path/job_x"


def _tool(name, handler, *params):
    from common.mcp_base import MCPTool
    from common.schemas import MCPToolParameter

    return MCPTool(name, name, [MCPToolParameter(name=p, type="any", description=p, required=False) for p in params],
                   handler)


def _post(client, body):
    reply = client.post("/mcp", data=json.dumps(body), headers={**JSON, **harness.auth_headers()})
    return reply.status_code, reply.get_json(silent=True), reply.get_data(as_text=True)


def _logged(caplog) -> str:
    return "\n".join(record.getMessage() for record in caplog.records) + "\n" + caplog.text


# ---------------------------------------------------------------------------
# The log line
# ---------------------------------------------------------------------------

def test_a_tool_calls_log_line_names_the_tool_and_its_argument_names_only(caplog):
    """EC7: "A tool call's log line names the Tool and its argument names, with no argument values"."""
    caplog.set_level(logging.DEBUG)
    client = harness.probe_server([_tool("echo_args", lambda **kw: {"ok": True}, "ligand_name", "api_token")]).app.test_client()

    status, body, _ = _post(client, tool_call("echo_args", {"ligand_name": VALUE_ONE, "api_token": VALUE_TWO}))

    assert status == 200 and body["result"] == {"ok": True}, body
    lines = [r.getMessage() for r in caplog.records
             if "echo_args" in r.getMessage() and "ligand_name" in r.getMessage() and "api_token" in r.getMessage()]
    assert lines, [r.getMessage() for r in caplog.records]
    logged = _logged(caplog)
    assert VALUE_ONE not in logged and VALUE_TWO not in logged, logged


def test_argument_values_stay_out_of_the_log_when_the_tool_fails(caplog):
    """EC7 with a failing Tool: the failure is logged, still without the argument values."""
    caplog.set_level(logging.DEBUG)

    def broken(**_):
        raise KeyError("missing-key")

    client = harness.probe_server([_tool("broken", broken, "ligand_name")]).app.test_client()

    _post(client, tool_call("broken", {"ligand_name": VALUE_ONE}))

    assert VALUE_ONE not in _logged(caplog)


# ---------------------------------------------------------------------------
# An unexpected exception
# ---------------------------------------------------------------------------

UNEXPECTED = [
    RuntimeError(DETAIL), KeyError(DETAIL), OSError(2, DETAIL), AttributeError(DETAIL), Exception(DETAIL),
]


@pytest.mark.parametrize("exc", UNEXPECTED, ids=lambda e: type(e).__name__)
def test_an_unexpected_exception_is_answered_with_a_generic_message_and_a_ref(caplog, exc):
    """EC7: "-32000 and the message `Tool execution failed: internal error (ref <8 hex>)`; the
    exception text appears in neither the reply nor its HTTP body, and the same ref and the
    traceback appear in the service log"."""
    caplog.set_level(logging.DEBUG)

    def broken(**_):
        raise exc

    client = harness.probe_server([_tool("broken", broken)]).app.test_client()

    status, body, text = _post(client, tool_call("broken", {}))

    assert status == 200, text
    assert body["error"]["code"] == -32000, body
    match = INTERNAL_ERROR.fullmatch(body["error"]["message"])
    assert match, body["error"]["message"]
    assert DETAIL not in text and "/secret/path" not in text, text
    ref = match.group(1)
    with_ref = [r for r in caplog.records if ref in r.getMessage()]
    assert with_ref, f"ref {ref} is not in the service log"
    assert "Traceback" in caplog.text and DETAIL in caplog.text, caplog.text


def test_two_failures_get_their_own_refs(caplog):
    """Edge: a ref that never changes could not tie a reply to its log entry."""
    def broken(**_):
        raise RuntimeError(DETAIL)

    client = harness.probe_server([_tool("broken", broken)]).app.test_client()

    messages = [_post(client, tool_call("broken", {}))[1]["error"]["message"] for _ in range(3)]
    matches = [INTERNAL_ERROR.fullmatch(message) for message in messages]

    assert all(matches), messages
    assert len({match.group(1) for match in matches}) == 3, messages


# ---------------------------------------------------------------------------
# A deliberate refusal
# ---------------------------------------------------------------------------

def test_mcp_tool_error_is_a_runtime_error():
    """Public interface: `class MCPToolError(RuntimeError)` in `common/mcp_base`."""
    from common.mcp_base import MCPToolError

    assert issubclass(MCPToolError, RuntimeError)


def test_an_mcp_tool_error_keeps_its_message():
    """EC7: "A deliberate refusal (`MCPToolError` …) keeps its message in the reply, as today"."""
    from common.mcp_base import MCPToolError

    def refuses(**_):
        raise MCPToolError("the PDB ID 9ZZZ does not exist")

    client = harness.probe_server([_tool("refuses", refuses)]).app.test_client()

    status, body, _ = _post(client, tool_call("refuses", {}))

    assert status == 200
    assert body["error"] == {"code": -32000, "message": "Tool execution failed: the PDB ID 9ZZZ does not exist"}


def test_a_subclass_of_mcp_tool_error_keeps_its_message():
    from common.mcp_base import MCPToolError

    class LiveRunRefused(MCPToolError):
        pass

    def refuses(**_):
        raise LiveRunRefused("a docking run is already live in /out (run r1)")

    client = harness.probe_server([_tool("refuses", refuses)]).app.test_client()

    assert _post(client, tool_call("refuses", {}))[1]["error"]["message"] == (
        "Tool execution failed: a docking run is already live in /out (run r1)")


def test_a_value_error_keeps_its_message():
    """EC7: "… and `ValueError`) keeps its message in the reply, as today"."""
    class BoxRefused(ValueError):
        pass

    def refuses(**_):
        raise BoxRefused("center: expected 3 numbers, got 2")

    client = harness.probe_server([_tool("refuses", refuses)]).app.test_client()

    assert _post(client, tool_call("refuses", {}))[1]["error"] == {
        "code": -32000, "message": "Tool execution failed: center: expected 3 numbers, got 2"}


def test_the_real_moldina_runner_refusal_keeps_its_message(tmp_path):
    """EC7 through a real service's handler: the Docking-box refusal (a `ValueError`) as before.
    Every path lies under the server's root, its one work folder."""
    client = harness.stubbed_tool_server("moldina_runner", tmp_path).app.test_client()
    job = tmp_path / "job"

    _, body, _ = _post(client, tool_call("run_docking", {
        "receptor_path": str(job / "r.pdbqt"), "ligand_paths": [str(job / "L.pdbqt")],
        "output_dir": str(job / "out"), "center": [0, 0], "box_size": [20, 20, 20]}))

    assert body["error"] == {"code": -32000, "message": "Tool execution failed: center: expected 3 numbers, got 2"}


@pytest.mark.parametrize("module, name", [
    ("services.moldina_runner", "DockingRunInProgressError"),
    ("services.protein_preparer.receptor", "ReceptorPreparationError"),
    ("services.rcsb_downloader", "InvalidStructureBody"),
    ("services.rcsb_downloader", "LigandNotFound"),
])
def test_the_named_service_refusals_are_mcp_tool_errors(module, name):
    """EC7: "These become `MCPToolError`s: `DockingRunInProgressError`, `ReceptorPreparationError`,
    `InvalidStructureBody`, `LigandNotFound` …"."""
    import importlib

    from common.mcp_base import MCPToolError

    assert issubclass(getattr(importlib.import_module(module), name), MCPToolError)


@pytest.mark.parametrize("module, name", [
    ("services.ligand_preparer", "LigandPreparationError"),
    ("services.moldina_runner", "DuplicateLigandStemError"),
    ("services.moldina_runner", "CoDockLimitError"),
    ("services.moldina_runner", "CoDockBudgetError"),
])
def test_the_value_error_refusals_stay_value_errors(module, name):
    """EC7: "a `ValueError` (which covers `LigandPreparationError`, `DuplicateLigandStemError`,
    `CoDockLimitError`, `CoDockBudgetError`)" keeps its message."""
    import importlib

    assert issubclass(getattr(importlib.import_module(module), name), ValueError)


def test_a_mistyped_pdb_id_still_names_itself(tmp_path):
    """EC7: rcsb-downloader's "Failed to download" becomes an `MCPToolError` "so a mistyped PDB id
    still names itself" (the stand-in RCSB answers 404 for 9ZZZ)."""
    client = harness.stubbed_tool_server("rcsb_downloader", tmp_path).app.test_client()

    _, body, _ = _post(client, tool_call("download_structures", {"protein_id": "9ZZZ", "save_dir": str(tmp_path / "job" / "d")}))

    assert body["error"]["code"] == -32000, body
    assert body["error"]["message"].startswith("Tool execution failed: Failed to download 9ZZZ"), body


def test_moldina_failing_for_every_ligand_keeps_its_message(tmp_path):
    """EC7: moldina-runner's "Moldina execution failed for all ligands" becomes an `MCPToolError`
    (here the only ligand file is missing, so its one run fails)."""
    client = harness.stubbed_tool_server("moldina_runner", tmp_path).app.test_client()
    job = tmp_path / "job"
    job.mkdir()
    receptor = job / "r.pdbqt"
    receptor.write_text("X\n", encoding="utf-8")

    _, body, _ = _post(client, tool_call("run_docking", {
        "receptor_path": str(receptor), "ligand_paths": [str(job / "none" / "L.pdbqt")],
        "output_dir": str(job / "out"), "center": [0, 0, 0], "box_size": [20, 20, 20]}))

    assert body["error"]["code"] == -32000, body
    assert body["error"]["message"].startswith(
        "Tool execution failed: Moldina execution failed for all ligands: L:"), body


# ---------------------------------------------------------------------------
# The envelope's -32603
# ---------------------------------------------------------------------------

class _ExplodingParameter:
    """A Tool parameter whose description cannot be built: `tools/list` fails inside the envelope."""

    name = "x"
    required = False

    def model_dump(self):
        raise RuntimeError(DETAIL)


def test_the_envelopes_internal_error_carries_no_exception_text(caplog):
    """EC7: "The envelope's -32603 reply likewise carries no `str(e)`"; the log keeps the detail."""
    from common.mcp_base import MCPTool

    caplog.set_level(logging.DEBUG)
    server = harness.probe_server([MCPTool("odd", "odd", [_ExplodingParameter()], lambda **_: {})])

    reply = server.app.test_client().post("/mcp", data=json.dumps({"jsonrpc": "2.0", "id": "i", "method": "tools/list"}),
                                          headers={**JSON, **harness.auth_headers()})

    text = reply.get_data(as_text=True)
    assert reply.status_code == 500, text
    assert reply.get_json()["error"]["code"] == -32603, text
    assert DETAIL not in text and "/secret/path" not in text, text
    assert DETAIL in caplog.text, "the detail must stay in the service log"
