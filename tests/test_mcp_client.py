"""Builder tests for common.mcp_client beyond the Stage 13 spec tests: the cases they leave out
(a reply whose `error` is not a JSON-RPC error, an injected session, the default health check)."""
from __future__ import annotations

from unittest.mock import Mock, patch

import pytest
import requests

from common.mcp_client import HttpToolServices, call_mcp_tool, service_is_healthy
from common.tool_port import SERVICE_NAMES, ToolReplyError, ToolUnreachableError
from tests.scripted_wire import Wire, answer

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
