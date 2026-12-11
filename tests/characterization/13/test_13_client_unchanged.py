"""Characterisation for Stage 13: what `common/mcp_client.call_mcp_tool` sends and how it treats
a well-formed reply, and `service_is_healthy`, stay as they were.

Pinned from the code before Stage 13 (2026-12-11). Stage 13 adds the required `secret=` keyword
and the `Authorization` header, and changes the answers to error bodies on non-2xx statuses,
`raise_on_error=False` and replies without a result (exit criterion 2); those are its acceptance
checks, not pinned here. HTTP goes through the scripted wire (`tests/contract/13/tool_wire.py`).

    python3 -m pytest tests/characterization/13 -p no:cacheprovider
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import requests

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "contract" / "13"))
from tool_wire import Wire, answer, read_timeout, rpc_error, rpc_result  # noqa: E402

from tests import harness  # noqa: E402

pytestmark = pytest.mark.acceptance

URL = "http://ligand-preparer.test:8002"


def _call(*args, **kwargs):
    from common.mcp_client import call_mcp_tool

    return call_mcp_tool(*args, secret=harness.TEST_SECRET, **kwargs)


def test_the_request_is_a_jsonrpc_tool_call_posted_to_mcp(monkeypatch):
    wire = Wire(monkeypatch).script(URL, answer(200, rpc_result({"ok": True})))

    _call(URL, "prepare_ligands", {"ligand_paths": ["/a.sdf"], "ph": 7.4})

    (sent,) = wire.sent
    assert sent.method == "POST"
    assert sent.url == URL + "/mcp"
    assert sent.headers["Content-Type"] == "application/json"
    assert sent.json() == {"jsonrpc": "2.0", "id": "1", "method": "tool_call",
                           "params": {"name": "prepare_ligands", "arguments": {"ligand_paths": ["/a.sdf"], "ph": 7.4}}}
    assert read_timeout(sent.timeout) == 300


def test_a_url_that_already_ends_in_mcp_is_used_as_it_is(monkeypatch):
    wire = Wire(monkeypatch).script(URL, answer(200, rpc_result({})))

    _call(URL + "/mcp", "t", {})

    assert wire.sent[0].url == URL + "/mcp"


def test_the_request_id_and_timeout_are_the_callers(monkeypatch):
    wire = Wire(monkeypatch).script(URL, answer(200, rpc_result({})))

    _call(URL, "t", {}, request_id="job_7_abc", timeout=77)

    assert wire.sent[0].json()["id"] == "job_7_abc"
    assert read_timeout(wire.sent[0].timeout) == 77


def test_the_result_object_is_returned(monkeypatch):
    Wire(monkeypatch).script(URL, answer(200, rpc_result({"prepared_ligands": [{"id": "MK1"}], "status": "ok"})))

    assert _call(URL, "t", {}) == {"prepared_ligands": [{"id": "MK1"}], "status": "ok"}


def test_the_hooks_see_the_request_before_it_is_sent_and_the_whole_reply(monkeypatch):
    reply = rpc_result({"x": 1}, request_id="1")
    wire = Wire(monkeypatch).script(URL, answer(200, reply))
    seen = []

    _call(URL, "t", {"a": 1},
          on_request=lambda payload: seen.append(("request", payload, len(wire.sent))),
          on_response=lambda data: seen.append(("response", data, len(wire.sent))))

    assert seen == [
        ("request", {"jsonrpc": "2.0", "id": "1", "method": "tool_call", "params": {"name": "t", "arguments": {"a": 1}}}, 0),
        ("response", reply, 1),
    ]


def test_a_jsonrpc_error_on_200_raises_a_runtime_error_with_the_message(monkeypatch):
    Wire(monkeypatch).script(URL, answer(200, rpc_error(-32000, "Tool execution failed: bad SDF")))

    with pytest.raises(RuntimeError) as caught:
        _call(URL, "t", {})

    assert "Tool execution failed: bad SDF" in str(caught.value)


def test_no_connection_raises_the_requests_error_by_default(monkeypatch):
    """`example_complete_workflow.py` catches `requests.exceptions.ConnectionError` for its message."""
    Wire(monkeypatch).script(URL, requests.ConnectionError("refused"))

    with pytest.raises(requests.ConnectionError):
        _call(URL, "t", {})


def test_no_connection_raises_a_runtime_error_naming_the_tool_when_wrapped(monkeypatch):
    Wire(monkeypatch).script(URL, requests.ConnectionError("refused"))

    with pytest.raises(RuntimeError) as caught:
        _call(URL, "prepare_ligands", {}, wrap_connection_errors=True)

    assert "prepare_ligands" in str(caught.value)


@pytest.mark.parametrize("reply, healthy", [
    (answer(200, {"status": "ok", "service": "ligand_preparer"}), True),
    (answer(500, {"status": "down"}), False),
    (answer(404, raw=b"not found", content_type="text/plain"), False),
    (requests.ConnectionError("refused"), False),
    (requests.ReadTimeout("slow"), False),
])
def test_service_is_healthy_is_true_only_for_a_200_from_health(monkeypatch, reply, healthy):
    from common.mcp_client import service_is_healthy

    wire = Wire(monkeypatch).script(URL, reply)

    assert service_is_healthy(URL) is healthy
    (sent,) = wire.sent
    assert sent.method == "GET" and sent.url == URL + "/health"
    assert read_timeout(sent.timeout) == 5
