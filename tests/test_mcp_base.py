"""
Unit tests for MCP base server.
"""
import pytest
import json
import logging
import re
import time
from common.config import ServerSettings
from common.mcp_base import MCPServer, MCPTool, MCPToolError, MCPToolParameter, JSONRPCErrorCodes
from common.mcp_tooling import build_tool_parameters, register_mcp_tool


class MockMCPServer(MCPServer):
    """Mock implementation of MCP server for testing."""
    
    def setup_tools(self):
        """Setup test tools."""
        # Register a simple test tool
        def echo_handler(message: str) -> dict:
            return {"echo": message, "status": "ok"}
        
        echo_tool = MCPTool(
            name="echo",
            description="Echo back a message",
            parameters=[
                MCPToolParameter(
                    name="message",
                    type="string",
                    description="Message to echo",
                    required=True
                )
            ],
            handler=echo_handler,
            returns={"echo": "string", "status": "string"}
        )
        self.register_tool(echo_tool)


SECRET = "unit-test-secret-" + "1" * 20


@pytest.fixture
def test_server():
    """Create a test MCP server instance."""
    server = MockMCPServer("test_server", port=9999, settings=ServerSettings(), shared_secret=SECRET)
    server.setup_tools()
    return server


@pytest.fixture
def test_client(test_server):
    """A test client whose every request carries the server's secret."""
    test_server.app.config['TESTING'] = True
    client = test_server.app.test_client()
    client.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {SECRET}"
    return client


def test_health_endpoint(test_client):
    """Test health check endpoint."""
    response = test_client.get('/health')
    assert response.status_code == 200
    data = json.loads(response.data)
    assert data["status"] == "ok"
    assert data["service"] == "test_server"


def test_tools_list(test_client):
    """Test tools/list endpoint."""
    request_data = {
        "jsonrpc": "2.0",
        "id": "test_1",
        "method": "tools/list"
    }
    response = test_client.post(
        '/mcp',
        data=json.dumps(request_data),
        content_type='application/json'
    )
    assert response.status_code == 200
    data = json.loads(response.data)
    assert data["jsonrpc"] == "2.0"
    assert data["id"] == "test_1"
    assert "result" in data
    assert "tools" in data["result"]
    assert len(data["result"]["tools"]) == 1
    assert data["result"]["tools"][0]["name"] == "echo"


def test_tool_call_success(test_client):
    """Test successful tool call."""
    request_data = {
        "jsonrpc": "2.0",
        "id": "test_2",
        "method": "tool_call",
        "params": {
            "name": "echo",
            "arguments": {
                "message": "Hello, MCP!"
            }
        }
    }
    response = test_client.post(
        '/mcp',
        data=json.dumps(request_data),
        content_type='application/json'
    )
    assert response.status_code == 200
    data = json.loads(response.data)
    assert data["jsonrpc"] == "2.0"
    assert data["id"] == "test_2"
    assert "result" in data
    assert data["result"]["echo"] == "Hello, MCP!"
    assert data["result"]["status"] == "ok"


def test_tool_call_missing_parameter(test_client):
    """Test tool call with missing required parameter."""
    request_data = {
        "jsonrpc": "2.0",
        "id": "test_3",
        "method": "tool_call",
        "params": {
            "name": "echo",
            "arguments": {}
        }
    }
    response = test_client.post(
        '/mcp',
        data=json.dumps(request_data),
        content_type='application/json'
    )
    assert response.status_code == 200
    data = json.loads(response.data)
    assert "error" in data
    assert data["error"]["code"] == JSONRPCErrorCodes.INVALID_PARAMS


def test_tool_call_unknown_tool(test_client):
    """Test tool call for non-existent tool."""
    request_data = {
        "jsonrpc": "2.0",
        "id": "test_4",
        "method": "tool_call",
        "params": {
            "name": "nonexistent_tool",
            "arguments": {}
        }
    }
    response = test_client.post(
        '/mcp',
        data=json.dumps(request_data),
        content_type='application/json'
    )
    assert response.status_code == 200
    data = json.loads(response.data)
    assert "error" in data
    assert data["error"]["code"] == JSONRPCErrorCodes.METHOD_NOT_FOUND


def test_invalid_json_rpc_version(test_client):
    """Test request with invalid JSON-RPC version."""
    request_data = {
        "jsonrpc": "1.0",
        "id": "test_5",
        "method": "tools/list"
    }
    response = test_client.post(
        '/mcp',
        data=json.dumps(request_data),
        content_type='application/json'
    )
    assert response.status_code == 400
    data = json.loads(response.data)
    assert "error" in data


def test_unknown_method(test_client):
    """Test request with unknown method."""
    request_data = {
        "jsonrpc": "2.0",
        "id": "test_6",
        "method": "unknown_method"
    }
    response = test_client.post(
        '/mcp',
        data=json.dumps(request_data),
        content_type='application/json'
    )
    assert response.status_code == 404
    data = json.loads(response.data)
    assert "error" in data
    assert data["error"]["code"] == JSONRPCErrorCodes.METHOD_NOT_FOUND


def test_mcp_tool_validation():
    """Test MCPTool argument validation."""
    tool = MCPTool(
        name="test_tool",
        description="Test tool",
        parameters=[
            MCPToolParameter(name="required_param", type="string", description="Required", required=True),
            MCPToolParameter(name="optional_param", type="int", description="Optional", required=False)
        ],
        handler=lambda **kwargs: kwargs
    )
    
    # Valid arguments
    valid, error = tool.validate_arguments({"required_param": "value"})
    assert valid is True
    assert error is None
    
    # Missing required parameter
    valid, error = tool.validate_arguments({"optional_param": 42})
    assert valid is False
    assert "required_param" in error


def test_build_tool_parameters_short_and_long_specs():
    """Test compact MCP parameter tuple formats."""
    parameters = build_tool_parameters([
        ("required_value", "string", "Required input", True),
        ("optional_value", "number", "Optional input"),
    ])

    assert len(parameters) == 2
    assert parameters[0].name == "required_value"
    assert parameters[0].required is True
    assert parameters[1].name == "optional_value"
    assert parameters[1].required is False


def test_tool_call_timeout_returns_error_without_blocking_forever(test_server, test_client):
    """A handler that runs longer than tool_timeout_seconds must produce a
    TIMEOUT_ERROR response instead of hanging the request indefinitely."""

    def slow_handler() -> dict:
        time.sleep(2)
        return {"status": "ok"}

    slow_tool = MCPTool(
        name="slow",
        description="A tool that never returns in time",
        parameters=[],
        handler=slow_handler,
    )
    test_server.register_tool(slow_tool)
    test_server.tool_timeout_seconds = 0.2

    request_data = {
        "jsonrpc": "2.0",
        "id": "timeout_test",
        "method": "tool_call",
        "params": {"name": "slow", "arguments": {}},
    }
    start = time.monotonic()
    response = test_client.post('/mcp', data=json.dumps(request_data), content_type='application/json')
    elapsed = time.monotonic() - start

    assert elapsed < 2.0, "response must return at the timeout, not wait for the handler to finish"
    data = json.loads(response.data)
    assert "error" in data
    assert data["error"]["code"] == JSONRPCErrorCodes.TIMEOUT_ERROR
    assert data["error"]["message"] == "Tool 'slow' timed out after 0.2s"  # no hook, no stop


def test_tool_call_within_timeout_still_succeeds(test_server, test_client):
    def quick_handler() -> dict:
        return {"status": "ok"}

    quick_tool = MCPTool(name="quick", description="Fast tool", parameters=[], handler=quick_handler)
    test_server.register_tool(quick_tool)
    test_server.tool_timeout_seconds = 5

    request_data = {
        "jsonrpc": "2.0",
        "id": "quick_test",
        "method": "tool_call",
        "params": {"name": "quick", "arguments": {}},
    }
    response = test_client.post('/mcp', data=json.dumps(request_data), content_type='application/json')
    data = json.loads(response.data)
    assert data["result"] == {"status": "ok"}


def test_run_serves_via_waitress_not_flask_dev_server(test_server, monkeypatch):
    """run() must use the production WSGI server (waitress), not Flask's
    app.run() dev server -- the dev server has no bound on concurrent
    request threads and isn't meant to serve real traffic."""
    from common.config import ServerSettings

    calls = []
    test_server.settings = ServerSettings(tool_runtime_seconds=60, tool_threads=9, health_reserve_threads=3)

    def _fake_serve(app, host, port, threads, max_request_body_size):
        calls.append({"app": app, "host": host, "port": port, "threads": threads,
                      "max_request_body_size": max_request_body_size})

    monkeypatch.setattr("waitress.serve", _fake_serve)

    test_server.host = "127.0.0.1"
    test_server.run()

    assert len(calls) == 1
    assert calls[0]["app"] is test_server.app
    assert calls[0]["host"] == "127.0.0.1"
    assert calls[0]["port"] == 9999
    assert calls[0]["threads"] == 12
    assert calls[0]["max_request_body_size"] == 8 * 1024 * 1024


def test_waitress_thread_pool_is_larger_than_tool_executor_pool():
    """waitress's pool must never be sized equal to (or smaller than) the
    tool-executor pool: every in-flight tool call occupies one thread in
    each pool at once, so equal sizing would let enough concurrent long
    tool calls starve /health of any free waitress thread. Regression test
    for that exact bug."""
    from common.config import ServerSettings

    settings = ServerSettings(tool_runtime_seconds=60, tool_threads=8, health_reserve_threads=1)
    assert settings.waitress_threads > settings.tool_threads
    assert settings.waitress_threads == 9


def test_register_mcp_tool_helper_registers_tool(test_server):
    """Test register_mcp_tool helper integrates with MCPServer."""

    def passthrough_handler(value: str) -> dict:
        return {"value": value}

    register_mcp_tool(
        test_server,
        name="passthrough",
        description="Simple passthrough tool",
        handler=passthrough_handler,
        parameters=build_tool_parameters([
            ("value", "string", "Value to return", True),
        ]),
        returns={"value": "string"},
    )

    assert "passthrough" in test_server.tools
    valid, error = test_server.tools["passthrough"].validate_arguments({"value": "x"})
    assert valid is True
    assert error is None


def _slow_tool_call(test_server, test_client, on_timeout):
    import threading

    release = threading.Event()

    def slow_handler(token: str) -> dict:
        release.wait(5)
        return {"status": "ok"}

    test_server.register_tool(MCPTool(
        name="slow_hooked", description="blocks",
        parameters=[MCPToolParameter(name="token", type="string", description="t", required=True)],
        handler=slow_handler,
        on_timeout=on_timeout,
    ))
    test_server.tool_timeout_seconds = 0.2
    request_data = {"jsonrpc": "2.0", "id": "t", "method": "tool_call",
                    "params": {"name": "slow_hooked", "arguments": {"token": "abc"}}}
    try:
        response = test_client.post('/mcp', data=json.dumps(request_data), content_type='application/json')
    finally:
        release.set()
    return json.loads(response.data)


def test_on_timeout_hook_gets_the_arguments_and_marks_the_reply(test_server, test_client):
    seen = []
    data = _slow_tool_call(test_server, test_client, lambda args: seen.append(args))

    assert seen == [{"token": "abc"}]
    assert data["error"]["code"] == JSONRPCErrorCodes.TIMEOUT_ERROR
    assert data["error"]["message"].endswith("; stop requested")


def test_on_timeout_hook_returning_false_leaves_the_reply_unmarked(test_server, test_client):
    data = _slow_tool_call(test_server, test_client, lambda args: False)

    assert data["error"]["code"] == JSONRPCErrorCodes.TIMEOUT_ERROR
    assert "stop requested" not in data["error"]["message"]


def test_a_failing_on_timeout_hook_does_not_change_the_reply(test_server, test_client):
    def broken(args):
        raise RuntimeError("hook broke")

    data = _slow_tool_call(test_server, test_client, broken)

    assert data["error"]["code"] == JSONRPCErrorCodes.TIMEOUT_ERROR
    assert "timed out" in data["error"]["message"]
    assert "stop requested" not in data["error"]["message"]


def test_register_mcp_tool_passes_on_timeout(test_server):
    def hook(args):
        return None

    tool = register_mcp_tool(test_server, name="hooked", description="d", handler=lambda: {},
                             parameters=[], on_timeout=hook)
    assert tool.on_timeout is hook


def test_a_failing_on_timeout_hook_is_logged(test_server, test_client, caplog):
    def broken(args):
        raise RuntimeError("hook broke")

    with caplog.at_level("ERROR"):
        _slow_tool_call(test_server, test_client, broken)

    records = [r for r in caplog.records if "on_timeout hook of 'slow_hooked' failed: hook broke" in r.getMessage()]
    assert len(records) == 1 and records[0].exc_info is not None


def _call(**params):
    return {"jsonrpc": "2.0", "id": "7", "method": "tool_call", "params": params}


ENVELOPE_ERRORS = [
    # (raw body, with secret, HTTP status, code, reply id, message)
    (json.dumps(_call(name="echo", arguments={"message": "m"})), False, 401, -32004, None,
     "Unauthorized: send Authorization: Bearer <MCP_SHARED_SECRET>"),
    ('{"jsonrpc": "2.0", "id": "7", "meth', True, 400, -32700, None, "Parse error: Invalid JSON"),
    ("[1, 2]", True, 400, -32600, None,
     "Invalid Request: the body must be a JSON object, not an array or a value"),
    (json.dumps({**_call(name="echo"), "jsonrpc": "1.0"}), True, 400, -32600, "7",
     "Invalid Request: jsonrpc must be '2.0'"),
    (json.dumps({**_call(name="echo"), "method": 5}), True, 400, -32600, "7",
     "Invalid Request: method must be a string"),
    (json.dumps({**_call(), "params": []}), True, 200, -32602, "7", "Invalid params: params must be an object"),
    (json.dumps(_call(name="echo", arguments=[])), True, 200, -32602, "7",
     "Invalid params: arguments must be an object"),
    (json.dumps(_call(arguments={})), True, 200, -32602, "7", "Missing 'name' in params"),
    (json.dumps(_call(name=["echo"], arguments={})), True, 200, -32602, "7",
     "Invalid params: name must be a string"),
    (json.dumps(_call(name="echo", arguments={"message": "m", "b": 1, "a": 2})), True, 200, -32602, "7",
     "Unknown parameter(s): b, a"),  # in the order the request names them
    # A body nested past the interpreter's recursion limit: json raises RecursionError, not
    # ValueError, and an unparseable body is a parse error whatever the parser raised.
    ("[" * 20000 + "]" * 20000, True, 400, -32700, None, "Parse error: Invalid JSON"),
]


@pytest.mark.parametrize("body, with_secret, status, code, reply_id, message", ENVELOPE_ERRORS,
                         ids=["no-secret", "bad-json", "array", "jsonrpc", "method", "params", "arguments",
                              "no-name", "name-not-a-string", "unknown-names", "nested-past-the-limit"])
def test_each_envelope_error_has_its_status_code_id_and_message(test_server, body, with_secret, status, code,
                                                                 reply_id, message):
    client = test_server.app.test_client()
    headers = {"Authorization": f"Bearer {SECRET}"} if with_secret else {}

    response = client.post("/mcp", data=body, content_type="application/json", headers=headers)

    assert response.status_code == status
    assert json.loads(response.data) == {"jsonrpc": "2.0", "id": reply_id,
                                         "error": {"code": code, "message": message}}


def test_a_failing_tool_answers_with_the_callers_id(test_server, test_client):
    def broken(message: str) -> dict:
        raise MCPToolError("boom")

    test_server.tools["echo"].handler = broken

    response = test_client.post("/mcp", data=json.dumps(_call(name="echo", arguments={"message": "m"})),
                                content_type="application/json")

    assert json.loads(response.data) == {"jsonrpc": "2.0", "id": "7", "error": {
        "code": JSONRPCErrorCodes.TOOL_EXECUTION_ERROR, "message": "Tool execution failed: boom"}}


def test_a_timed_out_call_answers_with_the_callers_id(test_server, test_client):
    reply = _slow_tool_call(test_server, test_client, on_timeout=None)

    assert reply["id"] == "t"
    assert reply["error"]["message"] == "Tool 'slow_hooked' timed out after 0.2s"



def test_a_server_listens_on_every_interface_unless_given_a_host():
    """In a container the published port reaches the server only on 0.0.0.0."""
    default = MockMCPServer("s", port=9999, settings=ServerSettings(), shared_secret=SECRET)
    local = MockMCPServer("s", 9999, "127.0.0.1", settings=ServerSettings(), shared_secret=SECRET)

    assert (default.host, local.host) == ("0.0.0.0", "127.0.0.1")


def _post_call(test_client, **params):
    return json.loads(test_client.post("/mcp", data=json.dumps(_call(**params)), content_type="application/json").data)


def test_a_tool_call_is_logged_by_its_name_and_sorted_argument_names(test_server, test_client, caplog):
    caplog.set_level(logging.INFO, logger="test_server")

    _post_call(test_client, name="echo", arguments={"message": "a value"})

    assert "Executing tool: echo with arguments: ['message']" in [r.getMessage() for r in caplog.records]


def test_a_refusal_is_logged_as_a_warning_with_its_message(test_server, test_client, caplog):
    def refuses(message: str) -> dict:
        raise ValueError("no such box")

    test_server.tools["echo"].handler = refuses
    caplog.set_level(logging.INFO, logger="test_server")

    _post_call(test_client, name="echo", arguments={"message": "m"})

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert [r.getMessage() for r in warnings] == ["Tool 'echo' refused: no such box"]


def test_an_unexpected_failure_answers_the_callers_id_with_a_ref_logged_with_its_traceback(
        test_server, test_client, caplog):
    def broken(message: str) -> dict:
        raise KeyError("inner detail")

    test_server.tools["echo"].handler = broken
    caplog.set_level(logging.INFO, logger="test_server")

    reply = _post_call(test_client, name="echo", arguments={"message": "m"})

    message = reply["error"]["message"]
    match = re.fullmatch(r"Tool execution failed: internal error \(ref ([0-9a-f]{8})\)", message)
    assert match, message
    assert reply == {"jsonrpc": "2.0", "id": "7",
                     "error": {"code": JSONRPCErrorCodes.TOOL_EXECUTION_ERROR, "message": message}}
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert [r.getMessage() for r in errors] == [f"Tool 'echo' failed (ref {match.group(1)})"]
    assert errors[0].exc_info and errors[0].exc_info[0] is KeyError


def _path_server(tmp_path, calls, required=True):
    def write(save_dir=None) -> dict:
        calls.append(save_dir)
        return {}

    tool = MCPTool(name="write", description="d", handler=write, path_arguments=("save_dir",),
                   parameters=[MCPToolParameter(name="save_dir", type="string", description="where",
                                                  required=required)])
    server = MockMCPServer("paths", port=9999, settings=ServerSettings(path_roots=(str(tmp_path),)),
                           shared_secret=SECRET)
    server.register_tool(tool)
    client = server.app.test_client()
    client.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {SECRET}"
    return client


def test_null_for_a_required_path_argument_is_refused_before_the_tool_runs(tmp_path):
    calls = []

    reply = _post_call(_path_server(tmp_path, calls), name="write", arguments={"save_dir": None})

    assert reply["error"] == {"code": -32602, "message": "Invalid params: save_dir: must be a path (a string)"}
    assert calls == []


def test_null_for_an_optional_path_argument_still_reaches_the_tool(tmp_path):
    calls = []

    reply = _post_call(_path_server(tmp_path, calls, required=False), name="write", arguments={"save_dir": None})

    assert "error" not in reply and calls == [None]


def test_a_path_holding_a_nul_byte_is_refused_not_an_internal_error(tmp_path):
    calls = []

    reply = _post_call(_path_server(tmp_path, calls), name="write",
                       arguments={"save_dir": str(tmp_path / "job" / "a\x00b")})

    assert reply["error"]["code"] == -32602 and reply["error"]["message"].startswith("Invalid params: save_dir: ")
    assert calls == []


def _table_server(tmp_path, table):
    class Tabled(MockMCPServer):
        TOOL_PATH_ARGUMENTS = table

    server = Tabled("paths", port=9999, settings=ServerSettings(path_roots=(str(tmp_path),)),
                    shared_secret=SECRET)
    server.register_tool(MCPTool(
        name="write", description="d", handler=lambda **_: {},
        parameters=[MCPToolParameter(name="save_dir", type="string", description="where"),
                    MCPToolParameter(name="results", type="array", description="items")]))
    return server


def test_a_path_table_naming_registered_tools_and_parameters_passes(tmp_path):
    server = _table_server(tmp_path, {"write": ("save_dir", "results[].output_path")})

    assert server.check_path_arguments() is None
    assert server.tools["write"].path_arguments == ("save_dir", "results[].output_path")


@pytest.mark.parametrize("table, named", [
    ({"wirte": ("save_dir",)}, "wirte"),
    ({"write": ("save_dri",)}, "save_dri"),
    ({"write": ("reslts[].output_path",)}, "reslts[].output_path"),
])
def test_a_path_table_naming_an_unknown_tool_or_parameter_stops_the_service(tmp_path, table, named):
    with pytest.raises(ValueError, match=f"TOOL_PATH_ARGUMENTS.*{re.escape(named)}"):
        _table_server(tmp_path, table).check_path_arguments()


def test_a_path_refusal_echoes_the_callers_request_id(tmp_path):
    reply = _post_call(_path_server(tmp_path, []), name="write", arguments={"save_dir": "/elsewhere/x"})

    assert reply["error"]["code"] == -32602
    assert reply["id"] == _call(name="write", arguments={})["id"]


def test_a_tool_registered_without_path_arguments_takes_them_from_the_services_table(tmp_path):
    server = _table_server(tmp_path, {"write": ("save_dir",)})

    assert server.tools["write"].path_arguments == ("save_dir",)


def _typed_tool(declared: str, *, required: bool = False) -> MCPTool:
    return MCPTool(name="typed", description="one typed argument",
                   parameters=[MCPToolParameter(name="value", type=declared, description="v",
                                                required=required)],
                   handler=lambda **kwargs: kwargs)


@pytest.mark.parametrize("declared, value, message", [
    ("integer", 3.5, "Invalid params: value must be an integer, not a number"),
    ("integer", 3.0, None),
    ("integer", 3, None),
    ("array", "MK1", "Invalid params: value must be an array, not a string"),
    ("object", [1], "Invalid params: value must be an object, not an array"),
    ("string", 7, "Invalid params: value must be a string, not a number"),
    ("number", False, "Invalid params: value must be a number, not a boolean"),
    ("boolean", 1, "Invalid params: value must be a boolean, not a number"),
    ("string", None, None),
])
def test_an_argument_is_checked_against_its_declared_json_type(declared, value, message):
    valid, error = _typed_tool(declared).validate_arguments({"value": value})

    assert (valid, error) == (message is None, message)


def test_a_required_argument_sent_as_null_is_left_to_the_tool():
    """A null is taken as absent by the type check; whether a required argument may be null is
    the Tool's own rule (the path check refuses a null path)."""
    assert _typed_tool("array", required=True).validate_arguments({"value": None}) == (True, None)
