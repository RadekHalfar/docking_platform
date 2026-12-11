"""Characterisation for Stage 13: how `common/mcp_base` handles a well-formed, authenticated
request stays as it was.

Pinned from the code before Stage 13 (2026-12-11) by sending these requests through Flask's test
client of a bare `MCPServer`. Stage 13 adds the secret and changes the answers to malformed
envelopes and unknown argument names (exit criteria 4-6); those are its acceptance checks, not
pinned here. Every request below carries `harness.auth_headers()`, which the old server ignored.

    python3 -m pytest tests/characterization/13 -p no:cacheprovider
"""

from __future__ import annotations

import json
import threading
import time

import pytest

from tests import harness

pytestmark = pytest.mark.acceptance


class _Probe:
    def __init__(self):
        self.calls: list = []
        self.timeouts: list = []
        self.release = threading.Event()

    def tools(self):
        from common.mcp_base import MCPTool
        from common.schemas import MCPToolParameter as P

        def echo(**kwargs):
            self.calls.append(kwargs)
            return {"text": kwargs["text"], "n": kwargs.get("n", 3)}

        def boom():
            raise ValueError("bad thing")

        def slow():
            self.release.wait(5)
            return {}

        def hook_raises(_arguments):
            raise OSError("hook failed")

        return [
            MCPTool("echo", "Echo", [P(name="text", type="string", description="t", required=True),
                                     P(name="n", type="integer", description="n", default=3)],
                    echo, returns={"text": "string"}),
            MCPTool("boom", "Raises", [], boom),
            MCPTool("listy", "Returns a list", [], lambda: [1, 2]),
            MCPTool("nothing", "Returns None", [], lambda: None),
            MCPTool("slow", "Outlives the limit", [], slow, on_timeout=self.timeouts.append),
            MCPTool("slow_quiet", "Outlives the limit, no hook", [], slow),
            MCPTool("slow_declines", "Hook stops nothing", [], slow, on_timeout=lambda _a: False),
            MCPTool("slow_hook_raises", "Hook raises", [], slow, on_timeout=hook_raises),
        ]


@pytest.fixture
def probe():
    probe = _Probe()
    yield probe
    probe.release.set()


@pytest.fixture
def client(probe):
    return harness.probe_server(probe.tools(), tool_runtime_seconds=1).app.test_client()


def _post(client, body):
    reply = client.post("/mcp", data=json.dumps(body),
                        headers={"Content-Type": "application/json", **harness.auth_headers()})
    return reply.status_code, reply.get_json()


def _call(name, arguments=None, request_id="a"):
    params = {"name": name} if arguments is None else {"name": name, "arguments": arguments}
    return {"jsonrpc": "2.0", "id": request_id, "method": "tool_call", "params": params}


def test_tools_list_describes_every_tool_in_registration_order(client):
    status, body = _post(client, {"jsonrpc": "2.0", "id": "7", "method": "tools/list"})

    assert status == 200
    assert body["jsonrpc"] == "2.0" and body["id"] == "7"
    tools = body["result"]["tools"]
    assert [t["name"] for t in tools] == ["echo", "boom", "listy", "nothing", "slow", "slow_quiet",
                                          "slow_declines", "slow_hook_raises"]
    assert tools[0] == {
        "name": "echo", "description": "Echo",
        "parameters": [
            {"name": "text", "type": "string", "description": "t", "required": True, "default": None},
            {"name": "n", "type": "integer", "description": "n", "required": False, "default": 3}],
        "returns": {"text": "string"},
    }
    assert tools[1]["returns"] == {} and tools[1]["parameters"] == []


def test_a_tool_call_answers_200_with_the_result_and_the_callers_id(client, probe):
    status, body = _post(client, _call("echo", {"text": "hi"}, request_id=7))

    assert status == 200
    assert body == {"jsonrpc": "2.0", "id": 7, "result": {"text": "hi", "n": 3}}
    assert probe.calls == [{"text": "hi"}]


def test_a_request_without_an_id_is_answered_with_a_null_id(client):
    envelope = _call("echo", {"text": "hi"})
    del envelope["id"]

    status, body = _post(client, envelope)

    assert status == 200 and body["id"] is None and body["result"] == {"text": "hi", "n": 3}


def test_a_missing_required_argument_is_200_and_32602(client, probe):
    status, body = _post(client, _call("echo", {}))

    assert status == 200
    assert body == {"jsonrpc": "2.0", "id": "a",
                    "error": {"code": -32602, "message": "Missing required parameter: text"}}
    assert probe.calls == []


def test_params_without_arguments_mean_no_arguments(client):
    status, body = _post(client, _call("echo"))

    assert status == 200 and body["error"] == {"code": -32602, "message": "Missing required parameter: text"}


def test_params_without_a_name_are_200_and_32602(client):
    status, body = _post(client, {"jsonrpc": "2.0", "id": "a", "method": "tool_call", "params": {"arguments": {}}})

    assert status == 200 and body["error"] == {"code": -32602, "message": "Missing 'name' in params"}


def test_an_unknown_tool_is_200_and_32601(client):
    status, body = _post(client, _call("nope", {}))

    assert status == 200 and body["error"] == {"code": -32601, "message": "Tool not found: nope"}
    assert body["id"] == "a"


def test_an_unknown_method_is_404_and_32601(client):
    status, body = _post(client, {"jsonrpc": "2.0", "id": "a", "method": "tools/call", "params": {}})

    assert status == 404
    assert body == {"jsonrpc": "2.0", "id": "a", "error": {"code": -32601, "message": "Method not found: tools/call"}}


def test_a_wrong_jsonrpc_version_is_400_and_32600_with_the_callers_id(client):
    status, body = _post(client, {"jsonrpc": "1.0", "id": "a", "method": "tools/list"})

    assert status == 400
    assert body["id"] == "a" and body["error"]["code"] == -32600 and "jsonrpc" in body["error"]["message"]


def test_a_tool_that_raises_is_200_and_32000_with_its_message(client):
    status, body = _post(client, _call("boom", {}))

    assert status == 200 and body["error"] == {"code": -32000, "message": "Tool execution failed: bad thing"}


@pytest.mark.parametrize("tool, result", [("listy", [1, 2]), ("nothing", None)])
def test_a_tool_result_that_is_not_an_object_is_passed_through(client, tool, result):
    """Odd but pinned: the server does not check its own Tools' results; the port's client does."""
    status, body = _post(client, _call(tool, {}))

    assert status == 200 and "result" in body and body["result"] == result


@pytest.mark.parametrize("tool, message, hooked", [
    ("slow", "Tool 'slow' timed out after 1s; stop requested", True),
    ("slow_quiet", "Tool 'slow_quiet' timed out after 1s", False),
    ("slow_declines", "Tool 'slow_declines' timed out after 1s", False),
    ("slow_hook_raises", "Tool 'slow_hook_raises' timed out after 1s", False),
])
def test_a_tool_past_its_limit_is_200_and_32003(client, probe, tool, message, hooked):
    started = time.monotonic()

    status, body = _post(client, _call(tool, {}))

    assert status == 200 and body["error"] == {"code": -32003, "message": message}
    assert time.monotonic() - started < 4
    assert probe.timeouts == ([{}] if hooked else [])


@pytest.mark.parametrize("service", ["rcsb_downloader", "moldina_runner"])
def test_health_names_the_service(tmp_path, service):
    reply = harness.tool_server(service, tmp_path).app.test_client().get("/health")

    assert reply.status_code == 200 and reply.get_json() == {"status": "ok", "service": service}


def test_get_on_mcp_is_405(client):
    assert client.get("/mcp", headers=harness.auth_headers()).status_code == 405


def test_the_real_services_offer_the_same_tools(tmp_path):
    names = {}
    for service in ("rcsb_downloader", "moldina_runner"):
        server = harness.tool_server(service, tmp_path / service)
        server.setup_tools()
        status, body = _post(server.app.test_client(), {"jsonrpc": "2.0", "id": "1", "method": "tools/list"})
        names[service] = {t["name"]: [(p["name"], p["required"]) for p in t["parameters"]]
                          for t in body["result"]["tools"]}

    assert names["rcsb_downloader"]["search_ligands"] == [("name", True), ("max_results", False)]
    assert set(names["rcsb_downloader"]) == {"download_structures", "search_ligands"}
    assert names["moldina_runner"]["run_docking"][:5] == [
        ("receptor_path", True), ("ligand_paths", True), ("output_dir", True), ("center", True), ("box_size", True)]
