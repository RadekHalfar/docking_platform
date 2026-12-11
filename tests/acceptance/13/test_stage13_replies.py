"""Stage 13, replies reach the caller: EC2 (`HttpToolServices.call` and `call_mcp_tool` over every
kind of reply) and EC3 (a malformed reply fails its Step; no silent `{}`).

Host tier. HTTP goes through the scripted wire (`tests/contract/13/tool_wire.py`, no socket);
the orchestrator is built by `harness.orchestrator` on `FakeToolServices` or `HttpToolServices`.

    python3 -m pytest tests/acceptance/13/test_stage13_replies.py -p no:cacheprovider
"""

from __future__ import annotations

import json

import pytest
import requests
from stage13_support import (
    ALL_STEPS,
    SERVICE_OF_TOOL,
    STEP_OF_TOOL,
    URLS,
    Wire,
    answer,
    read_timeout,
    rpc_error,
    rpc_result,
    workflow,
    world_handlers,
)

from tests import harness

pytestmark = pytest.mark.acceptance


def _port():
    from common import tool_port

    return tool_port


def _http():
    from common.mcp_client import HttpToolServices

    return HttpToolServices(URLS, harness.TEST_SECRET)


def _scripted(monkeypatch, *answers) -> Wire:
    return Wire(monkeypatch).script(URLS["moldina_runner"], *answers)


# ---------------------------------------------------------------------------
# EC2: HttpToolServices.call
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("status", [200, 400, 401, 404, 500, 503])
def test_a_jsonrpc_error_on_any_status_raises_refused_with_the_servers_code_and_message(monkeypatch, status):
    port = _port()
    _scripted(monkeypatch, answer(status, rpc_error(-32000, "Tool execution failed: receptor missing")))

    with pytest.raises(port.ToolRefusedError) as caught:
        _http().call("moldina_runner", "run_docking", {"receptor_path": "/r"})

    error = caught.value
    assert error.code == -32000
    assert error.message == "Tool execution failed: receptor missing"
    assert error.http_status == status
    assert error.service == "moldina_runner" and error.tool == "run_docking"
    assert "Tool execution failed: receptor missing" in str(error)


def test_a_401_with_32004_is_an_auth_error(monkeypatch):
    port = _port()
    _scripted(monkeypatch, answer(401, rpc_error(-32004, "Unauthorized", request_id=None)))

    with pytest.raises(port.ToolAuthError) as caught:
        _http().call("moldina_runner", "run_docking", {})

    assert caught.value.code == -32004 and caught.value.http_status == 401


@pytest.mark.parametrize("code", [-32601, -32602, -32603, -32003])
def test_other_server_codes_arrive_unchanged(monkeypatch, code):
    port = _port()
    _scripted(monkeypatch, answer(200, rpc_error(code, f"the server said {code}")))

    with pytest.raises(port.ToolRefusedError) as caught:
        _http().call("moldina_runner", "run_docking", {})

    assert caught.value.code == code and caught.value.message == f"the server said {code}"
    assert not isinstance(caught.value, port.ToolAuthError)


MALFORMED = {
    "not-json-200": answer(200, raw=b"<html>oops</html>", content_type="text/html"),
    "not-json-502": answer(502, raw=b"<html>Bad Gateway</html>", content_type="text/html"),
    "empty-body": answer(200, raw=b""),
    "neither-result-nor-error": answer(200, {"jsonrpc": "2.0", "id": "1"}),
    "result-is-null": answer(200, rpc_result(None)),
    "result-is-a-list": answer(200, rpc_result([1, 2])),
    "result-is-a-string": answer(200, rpc_result("ok")),
    "body-is-an-array": answer(200, [rpc_result({})]),
    "body-is-a-number": answer(200, 5),
}


@pytest.mark.parametrize("kind", list(MALFORMED))
def test_a_reply_that_is_not_a_usable_jsonrpc_reply_raises_reply_error(monkeypatch, kind):
    port = _port()
    _scripted(monkeypatch, MALFORMED[kind])

    with pytest.raises(port.ToolReplyError) as caught:
        _http().call("moldina_runner", "run_docking", {})

    assert caught.value.service == "moldina_runner" and caught.value.tool == "run_docking"
    assert isinstance(caught.value, port.ToolCallError) and isinstance(caught.value, RuntimeError)


@pytest.mark.parametrize("failure", [requests.ConnectionError("refused"), requests.ReadTimeout("read timed out"),
                                     requests.ConnectTimeout("connect timed out")],
                         ids=["refused", "read-timeout", "connect-timeout"])
def test_no_reply_raises_unreachable(monkeypatch, failure):
    port = _port()
    _scripted(monkeypatch, failure)

    with pytest.raises(port.ToolUnreachableError) as caught:
        _http().call("moldina_runner", "run_docking", {})

    assert caught.value.service == "moldina_runner" and caught.value.tool == "run_docking"
    assert isinstance(caught.value, port.ToolCallError) and isinstance(caught.value, RuntimeError)


def test_a_result_object_is_returned_as_it_came(monkeypatch):
    result = {"status": "ok", "results": [{"ligand_id": "MK1", "best_affinity": -9.1}], "nested": {"a": None}}
    _scripted(monkeypatch, answer(200, rpc_result(result)))

    assert _http().call("moldina_runner", "run_docking", {}) == result


def test_the_request_is_a_tool_call_with_the_secret_and_the_timeout(monkeypatch):
    wire = _scripted(monkeypatch, answer(200, rpc_result({})))
    arguments = {"receptor_path": "/app/r.pdbqt", "center": [1.0, 2.0, 3.0]}

    _http().call("moldina_runner", "run_docking", arguments, timeout=42)

    (sent,) = wire.posts()
    assert sent.url == URLS["moldina_runner"] + "/mcp"
    assert sent.headers["Authorization"] == f"Bearer {harness.TEST_SECRET}"
    body = sent.json()
    assert body["jsonrpc"] == "2.0" and body["method"] == "tool_call"
    assert body["params"] == {"name": "run_docking", "arguments": arguments}
    assert "id" in body
    assert read_timeout(sent.timeout) == 42


def test_each_service_is_called_at_its_own_url(monkeypatch):
    wire = Wire(monkeypatch)
    for url in URLS.values():
        wire.script(url, answer(200, rpc_result({})))
    tools = _http()

    for service in URLS:
        tools.call(service, "t", {})

    assert [s.url for s in wire.posts()] == [URLS[s] + "/mcp" for s in URLS]


def test_an_unknown_service_sends_nothing(monkeypatch):
    wire = Wire(monkeypatch)

    with pytest.raises(ValueError):
        _http().call("ui", "anything", {})

    assert wire.sent == []


def test_healthy_asks_each_health_endpoint(monkeypatch):
    wire = Wire(monkeypatch)
    wire.script(URLS["rcsb_downloader"], answer(200, {"status": "ok"}))
    wire.script(URLS["ligand_preparer"], answer(503, {"status": "starting"}))
    wire.script(URLS["protein_preparer"], requests.ConnectionError("refused"))
    wire.script(URLS["moldina_runner"], requests.ReadTimeout("slow"))

    assert _http().healthy() == {"rcsb_downloader": True, "ligand_preparer": False,
                                 "protein_preparer": False, "moldina_runner": False}
    assert {s.url for s in wire.sent} == {url + "/health" for url in URLS.values()}


# ---------------------------------------------------------------------------
# EC2: call_mcp_tool, the scripts' lower-level call
# ---------------------------------------------------------------------------

def _call_mcp_tool(**kwargs):
    from common.mcp_client import call_mcp_tool

    return call_mcp_tool(URLS["moldina_runner"], "run_docking", {"a": 1}, secret=harness.TEST_SECRET, **kwargs)


@pytest.mark.parametrize("status", [200, 400, 404, 500])
def test_raise_on_error_false_returns_the_error_object_on_any_status(monkeypatch, status):
    _scripted(monkeypatch, answer(status, rpc_error(-32000, "Tool execution failed: no receptor")))

    returned = _call_mcp_tool(raise_on_error=False)

    assert returned == {"code": -32000, "message": "Tool execution failed: no receptor"}


@pytest.mark.parametrize("status", [200, 500])
def test_raise_on_error_true_raises_with_the_servers_code_and_message_on_any_status(monkeypatch, status):
    port = _port()
    _scripted(monkeypatch, answer(status, rpc_error(-32603, "Internal error: disk full")))

    with pytest.raises(port.ToolRefusedError) as caught:
        _call_mcp_tool()

    assert caught.value.code == -32603
    assert "Internal error: disk full" in str(caught.value)
    assert isinstance(caught.value, RuntimeError)


@pytest.mark.parametrize("raise_on_error", [True, False])
@pytest.mark.parametrize("kind", ["neither-result-nor-error", "result-is-a-list", "not-json-200"])
def test_call_mcp_tool_raises_reply_error_instead_of_returning_none(monkeypatch, kind, raise_on_error):
    port = _port()
    _scripted(monkeypatch, MALFORMED[kind])

    with pytest.raises(port.ToolReplyError):
        _call_mcp_tool(raise_on_error=raise_on_error)


def test_call_mcp_tool_sends_the_secret(monkeypatch):
    wire = _scripted(monkeypatch, answer(200, rpc_result({"ok": True})))

    assert _call_mcp_tool() == {"ok": True}
    (sent,) = wire.posts()
    assert sent.headers["Authorization"] == f"Bearer {harness.TEST_SECRET}"


def test_call_mcp_tool_requires_the_secret_by_keyword():
    import inspect

    from common.mcp_client import call_mcp_tool

    parameter = inspect.signature(call_mcp_tool).parameters["secret"]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
    assert parameter.default is inspect.Parameter.empty


# ---------------------------------------------------------------------------
# EC3: no silent success
# ---------------------------------------------------------------------------

def _reply_error_message(service: str, tool: str) -> str:
    """What the fake raises for a Tool that answers with no object."""
    from common.tool_fake import FakeToolServices

    port = _port()
    with pytest.raises(port.ToolReplyError) as caught:
        FakeToolServices({tool: lambda _a: None}).call(service, tool, {})
    return str(caught.value)


@pytest.mark.parametrize("tool", list(STEP_OF_TOOL))
def test_a_step_whose_reply_is_malformed_fails_with_the_reply_error_message(tmp_path, tool):
    from common.tool_fake import FakeToolServices

    handlers = world_handlers()
    handlers[tool] = lambda _a: None
    orchestrator = harness.orchestrator(tmp_path, FakeToolServices(handlers))

    results = orchestrator.execute_workflow(workflow(), job_id="job_ec3")

    step = STEP_OF_TOOL[tool]
    assert results["status"] == "failed", results
    assert step not in results["services_executed"]
    assert results["results"].get(step) != {}
    expected = _reply_error_message(SERVICE_OF_TOOL[tool], tool)
    assert any(expected in error for error in results["errors"]), (expected, results["errors"])
    executed_before = ALL_STEPS[: ALL_STEPS.index(step)]
    assert results["services_executed"] == executed_before
    on_disk = json.loads((tmp_path / "job_ec3" / "workflow_results.json").read_text(encoding="utf-8"))
    assert on_disk["status"] == "failed"


def test_a_malformed_http_reply_fails_its_step_through_the_real_adapter(tmp_path, monkeypatch):
    port = _port()
    Wire(monkeypatch).script(URLS["rcsb_downloader"], answer(200, {"jsonrpc": "2.0", "id": "x"}))
    with pytest.raises(port.ToolReplyError) as caught:
        _http().call("rcsb_downloader", "download_structures", {})
    expected = str(caught.value)
    orchestrator = harness.orchestrator(tmp_path, _http())

    results = orchestrator.execute_workflow(workflow(), job_id="job_ec3_http")

    assert results["status"] == "failed"
    assert results["services_executed"] == []
    assert results["results"].get("get_input_files") != {}
    assert any(expected in error for error in results["errors"]), (expected, results["errors"])
