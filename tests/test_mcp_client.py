"""Builder tests for common.mcp_client beyond the Stage 13 spec tests: the cases they leave out
(a reply whose `error` is not a JSON-RPC error, an injected session, the default health check)."""
from __future__ import annotations

import re
from unittest.mock import Mock, patch

import pytest
import requests

from common.mcp_client import HttpToolServices, call_mcp_tool, service_is_healthy
from common.tool_port import SERVICE_NAMES, ToolRefusedError, ToolReplyError, ToolUnreachableError
from tests.scripted_wire import Wire, answer, read_timeout, rpc_error, rpc_result

URLS = {name: f"http://{name}.test" for name in SERVICE_NAMES}
SECRET = "m" * 32


@pytest.mark.parametrize("error", ["boom", {"message": "no code"}, {"code": "x", "message": "m"}],
                         ids=["string", "no-code", "code-not-int"])
def test_an_error_that_is_not_a_jsonrpc_error_is_a_reply_error(monkeypatch, error):
    Wire(monkeypatch).script(URLS["rcsb_downloader"], answer(200, {"jsonrpc": "2.0", "id": "1", "error": error}))

    with pytest.raises(ToolReplyError, match="search_ligands on rcsb_downloader"):
        HttpToolServices(URLS, SECRET).call("rcsb_downloader", "search_ligands", {"name": "x"})
    with pytest.raises(ToolReplyError):
        call_mcp_tool(URLS["rcsb_downloader"], "search_ligands", {}, secret=SECRET, raise_on_error=False)


def test_the_adapter_uses_the_session_it_is_given():
    session = Mock(spec=requests.Session)
    session.post.return_value = Mock(status_code=200, json=Mock(return_value={"result": {"ok": 1}}))
    session.get.return_value = Mock(status_code=200)

    tools = HttpToolServices(URLS, SECRET, session=session)

    assert tools.call("moldina_runner", "run_docking", {}) == {"ok": 1}
    assert session.post.call_args.kwargs["headers"] == {"Authorization": f"Bearer {SECRET}"}
    assert tools.healthy() == dict.fromkeys(SERVICE_NAMES, True)


def test_a_wrapped_connection_failure_is_unreachable_and_names_the_tool(monkeypatch):
    Wire(monkeypatch)

    with pytest.raises(ToolUnreachableError, match="Failed to call prepare_ligands"):
        call_mcp_tool("http://down.test", "prepare_ligands", {}, secret=SECRET, wrap_connection_errors=True)


def test_the_adapter_needs_all_four_urls():
    with pytest.raises(KeyError):
        HttpToolServices({"rcsb_downloader": "http://x"}, SECRET)


class TestServiceIsHealthy:
    @pytest.mark.parametrize("answer, healthy", [
        ({"return_value": Mock(status_code=200)}, True),
        ({"return_value": Mock(status_code=503)}, False),
        ({"side_effect": requests.ConnectionError("refused")}, False),
        ({"side_effect": requests.Timeout("slow")}, False),
    ], ids=["200", "503", "unreachable", "slow"])
    def test_only_a_200_is_healthy(self, answer, healthy):
        with patch("common.mcp_client._session.get", **answer) as get:
            assert service_is_healthy("http://service:8001") is healthy
        get.assert_called_once_with("http://service:8001/health", timeout=5)


RCSB = URLS["rcsb_downloader"]
BAD_REPLIES = [
    (answer(502, raw=b"<html>bad gateway</html>", content_type="text/html"),
     "the reply is not JSON (HTTP 502)"),
    (answer(200, [1, 2]), "the reply is not a JSON-RPC object (HTTP 200)"),
    (answer(200, {"jsonrpc": "2.0", "id": "1"}), "the reply has neither result nor error"),
    (answer(200, rpc_result([1])), "the reply's result is not an object (a list)"),
]


@pytest.mark.parametrize("reply, reason", BAD_REPLIES, ids=["not-json", "not-object", "empty", "result-list"])
def test_a_reply_error_names_the_tool_the_service_and_the_reason(monkeypatch, reply, reason):
    Wire(monkeypatch).script(RCSB, reply)

    with pytest.raises(ToolReplyError) as adapter:
        HttpToolServices(URLS, SECRET).call("rcsb_downloader", "search_ligands", {})
    with pytest.raises(ToolReplyError) as client:
        call_mcp_tool(RCSB, "search_ligands", {}, secret=SECRET)

    assert (adapter.value.service, adapter.value.tool) == ("rcsb_downloader", "search_ligands")
    assert str(adapter.value) == f"search_ligands on rcsb_downloader: {reason}"
    assert (client.value.service, client.value.tool) == (RCSB, "search_ligands")
    assert str(client.value) == f"search_ligands on {RCSB}: {reason}"


def test_an_error_object_that_is_not_jsonrpc_names_the_url_and_tool_in_call_mcp_tool(monkeypatch):
    Wire(monkeypatch).script(RCSB, answer(200, {"jsonrpc": "2.0", "id": "1", "error": "boom"}))

    with pytest.raises(ToolReplyError) as caught:
        call_mcp_tool(RCSB, "search_ligands", {}, secret=SECRET)

    assert (caught.value.service, caught.value.tool) == (RCSB, "search_ligands")


def test_call_mcp_tool_raises_the_refusal_with_its_url_tool_and_status(monkeypatch):
    Wire(monkeypatch).script(RCSB, answer(503, rpc_error(-32000, "busy")))

    with pytest.raises(ToolRefusedError) as caught:
        call_mcp_tool(RCSB, "search_ligands", {}, secret=SECRET)

    error = caught.value
    assert (error.service, error.tool, error.code, error.message, error.http_status) == (
        RCSB, "search_ligands", -32000, "busy", 503)


def test_a_refusal_without_a_message_has_an_empty_message(monkeypatch):
    Wire(monkeypatch).script(RCSB, answer(400, {"jsonrpc": "2.0", "id": "1", "error": {"code": -32602}}))

    with pytest.raises(ToolRefusedError) as caught:
        HttpToolServices(URLS, SECRET).call("rcsb_downloader", "search_ligands", {})

    assert caught.value.message == ""


def test_a_wrapped_connection_failure_names_the_url_and_the_tool(monkeypatch):
    Wire(monkeypatch)

    with pytest.raises(ToolUnreachableError) as caught:
        call_mcp_tool("http://down.test", "prepare_ligands", {}, secret=SECRET, wrap_connection_errors=True)

    assert (caught.value.service, caught.value.tool) == ("http://down.test", "prepare_ligands")


def test_the_adapter_says_which_tool_got_no_reply(monkeypatch):
    Wire(monkeypatch)

    with pytest.raises(ToolUnreachableError) as caught:
        HttpToolServices(URLS, SECRET).call("ligand_preparer", "prepare_ligands", {})

    assert str(caught.value).startswith("prepare_ligands on ligand_preparer: no reply (")


def test_the_adapter_sends_a_request_id_naming_the_tool_and_waits_300s_by_default(monkeypatch):
    wire = Wire(monkeypatch).script(RCSB, answer(200, rpc_result({"ok": 1})))

    HttpToolServices(URLS, SECRET).call("rcsb_downloader", "search_ligands", {})

    (sent,) = wire.posts()
    assert re.fullmatch(r"search_ligands-[0-9a-f]{8}", sent.json()["id"])
    assert read_timeout(sent.timeout) == 300

