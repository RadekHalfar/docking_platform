"""Stage 13, the JSON-RPC envelope (`common/mcp_base.py`): EC4 (error codes), EC5 (unknown
argument names), EC6 (the shared secret, server side), EC9 (one home for the codes).

Host tier: every request goes through Flask's test client of a server the harness builds
(`harness.probe_server`, `harness.tool_server`); no socket.

    python3 -m pytest tests/acceptance/13/test_stage13_envelope.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import json
import re

import pytest
from stage13_support import REPO

from tests import harness

pytestmark = pytest.mark.acceptance

JSON = {"Content-Type": "application/json"}


def _echo_tool(ran: list):
    from common.mcp_base import MCPTool
    from common.schemas import MCPToolParameter

    def handler(**arguments):
        ran.append(arguments)
        return {"echo": arguments}

    return MCPTool(
        "echo", "Echo its arguments",
        [MCPToolParameter(name="text", type="string", description="t", required=True),
         MCPToolParameter(name="n", type="integer", description="n", required=False, default=3)],
        handler,
    )


@pytest.fixture
def ran():
    return []


@pytest.fixture
def client(ran):
    return harness.probe_server([_echo_tool(ran)]).app.test_client()


def _post(client, body, *, raw=False, headers=None):
    data = body if raw else json.dumps(body)
    reply = client.post("/mcp", data=data, headers={**JSON, **(harness.auth_headers() if headers is None else headers)})
    return reply.status_code, reply.get_json(silent=True), reply.get_data(as_text=True)


def _call(name="echo", arguments=None, **extra):
    params = {"name": name, "arguments": {"text": "hi"} if arguments is None else arguments}
    return {"jsonrpc": "2.0", "id": "r1", "method": "tool_call", "params": params, **extra}


def _no_traceback(text: str) -> None:
    assert "Traceback" not in text and 'File "' not in text, text


# ---------------------------------------------------------------------------
# EC4: envelope errors carry the right codes
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw", [
    '{"jsonrpc": "2.0", "id": "1", "method": "tools/l',
    "{not json",
    "",
    '{"jsonrpc": "2.0",}',
], ids=["truncated", "unquoted", "empty", "trailing-comma"])
def test_invalid_json_is_400_and_32700(client, ran, raw):
    status, body, text = _post(client, raw, raw=True)

    assert status == 400, text
    assert body["error"]["code"] == -32700
    assert body["id"] is None and body["jsonrpc"] == "2.0"
    _no_traceback(text)
    assert ran == []


@pytest.mark.parametrize("raw", ["[1, 2]", "[]", "5", '"tools/list"', "null", "true"],
                         ids=["array", "empty-array", "number", "string", "null", "true"])
def test_a_body_that_is_not_an_object_is_400_and_32600(client, ran, raw):
    status, body, text = _post(client, raw, raw=True)

    assert status == 400, text
    assert body["error"]["code"] == -32600
    _no_traceback(text)
    assert ran == []


@pytest.mark.parametrize("envelope", [
    {"jsonrpc": "1.0", "id": "1", "method": "tools/list"},
    {"jsonrpc": 2.0, "id": "1", "method": "tools/list"},
    {"id": "1", "method": "tools/list"},
    {},
    {"jsonrpc": "2.0", "id": "1"},
    {"jsonrpc": "2.0", "id": "1", "method": 5},
    {"jsonrpc": "2.0", "id": "1", "method": None},
    {"jsonrpc": "2.0", "id": "1", "method": ["tool_call"]},
], ids=["jsonrpc-1.0", "jsonrpc-number", "jsonrpc-missing", "empty-object", "method-missing",
        "method-number", "method-null", "method-list"])
def test_a_bad_jsonrpc_or_method_is_400_and_32600(client, ran, envelope):
    status, body, text = _post(client, envelope)

    assert status == 400, text
    assert body["error"]["code"] == -32600
    _no_traceback(text)
    assert ran == []


@pytest.mark.parametrize("params", [[1], "echo", 5, True], ids=["list", "string", "number", "bool"])
def test_tool_call_params_that_are_not_an_object_are_32602(client, ran, params):
    status, body, text = _post(client, {"jsonrpc": "2.0", "id": "1", "method": "tool_call", "params": params})

    assert body["error"]["code"] == -32602, text
    assert status != 500
    _no_traceback(text)
    assert ran == []


@pytest.mark.parametrize("params", [[1], "x"], ids=["list", "string"])
def test_tools_list_params_that_are_not_an_object_are_32602(client, params):
    status, body, text = _post(client, {"jsonrpc": "2.0", "id": "1", "method": "tools/list", "params": params})

    assert body["error"]["code"] == -32602, text
    assert status != 500
    _no_traceback(text)


@pytest.mark.parametrize("arguments", [[1], "text=hi", 7, None], ids=["list", "string", "number", "null"])
def test_arguments_that_are_not_an_object_are_32602(client, ran, arguments):
    envelope = {"jsonrpc": "2.0", "id": "1", "method": "tool_call",
                "params": {"name": "echo", "arguments": arguments}}

    status, body, text = _post(client, envelope)

    assert body["error"]["code"] == -32602, text
    assert status != 500
    _no_traceback(text)
    assert ran == []


def test_none_of_the_envelope_errors_is_32603(client):
    """EC4's last sentence, over every malformed request above at once."""
    bodies = [("{bad", True), ("[1]", True), ("7", True), ({}, False),
              ({"jsonrpc": "2.0", "id": "1"}, False),
              ({"jsonrpc": "2.0", "id": "1", "method": "tool_call", "params": [1]}, False),
              ({"jsonrpc": "2.0", "id": "1", "method": "tool_call", "params": {"name": "echo", "arguments": [1]}},
               False)]
    codes = []
    for body, raw in bodies:
        status, reply, text = _post(client, body, raw=raw)
        codes.append(reply["error"]["code"])
        assert status != 500, text
        _no_traceback(text)

    assert -32603 not in codes, codes


def test_api_docs_error_table_lists_every_envelope_code():
    """EC4: "`docs/API.md`'s error table matches"; EC5 and EC6 change two rows."""
    text = (REPO / "docs" / "API.md").read_text(encoding="utf-8")
    rows = {int(m.group(1)): m.group(0) for m in re.finditer(r"^\|\s*(-32\d{3})\s*\|.*$", text, re.MULTILINE)}

    for code in (-32700, -32600, -32601, -32602, -32000, -32003, -32004):
        assert code in rows, f"no row for {code} in docs/API.md's error table"
    assert re.search(r"array|object", rows[-32600], re.IGNORECASE), rows[-32600]
    assert re.search(r"unknown", rows[-32602], re.IGNORECASE), rows[-32602]
    assert re.search(r"401|Authorization|secret", rows[-32004], re.IGNORECASE), rows[-32004]


# ---------------------------------------------------------------------------
# EC5: unknown argument names are refused
# ---------------------------------------------------------------------------

def test_unknown_argument_names_are_32602_naming_every_one_and_the_handler_does_not_run(client, ran):
    status, body, text = _post(client, _call(arguments={"text": "hi", "zz_first": 1, "qq_second": 2}))

    assert body["error"]["code"] == -32602, text
    assert "zz_first" in body["error"]["message"] and "qq_second" in body["error"]["message"]
    assert ran == []
    assert body["id"] == "r1"


def test_declared_arguments_still_run(client, ran):
    status, body, text = _post(client, _call(arguments={"text": "hi", "n": 4}))

    assert status == 200, text
    assert body["result"] == {"echo": {"text": "hi", "n": 4}}
    assert ran == [{"text": "hi", "n": 4}]


def test_a_real_service_refuses_an_unknown_argument_before_its_tool_runs(tmp_path):
    """On `rcsb-downloader` the Tool would reach RCSB; the host tier's socket guard fails the
    test if it ran."""
    server = harness.tool_server("rcsb_downloader", tmp_path)
    server.setup_tools()
    client = server.app.test_client()

    status, body, text = _post(client, _call("download_structures",
                                             {"protein_id": "1HSG", "ligand_ids": [], "save_dir": str(tmp_path),
                                              "protien_id": "1HSG"}))

    assert body["error"]["code"] == -32602, text
    assert "protien_id" in body["error"]["message"]


def test_moldina_runner_refuses_an_unknown_argument_before_docking(tmp_path):
    server = harness.tool_server("moldina_runner", tmp_path)
    server.setup_tools()
    client = server.app.test_client()
    arguments = {"receptor_path": "/app/r.pdbqt", "ligand_paths": ["/app/l.pdbqt"],
                 "output_dir": str(tmp_path / "out"), "center": [0, 0, 0], "box_size": [20, 20, 20],
                 "exhaustivness": 8}

    status, body, text = _post(client, _call("run_docking", arguments))

    assert body["error"]["code"] == -32602, text
    assert "exhaustivness" in body["error"]["message"]
    assert not (tmp_path / "out").exists()


# ---------------------------------------------------------------------------
# EC6: the shared secret, server side
# ---------------------------------------------------------------------------

WRONG_KINDS = ["none", "other-secret", "no-scheme", "basic-scheme", "secret-plus-one", "secret-minus-one",
               "empty-bearer"]


def _wrong(kind: str) -> dict:
    """Headers that do not carry `Authorization: Bearer <secret>`."""
    secret = harness.TEST_SECRET
    return {
        "none": {},
        "other-secret": {"Authorization": "Bearer " + "x" * 40},
        "no-scheme": {"Authorization": secret},
        "basic-scheme": {"Authorization": "Basic " + secret},
        "secret-plus-one": {"Authorization": "Bearer " + secret + "x"},
        "secret-minus-one": {"Authorization": "Bearer " + secret[:-1]},
        "empty-bearer": {"Authorization": "Bearer "},
    }[kind]


@pytest.mark.parametrize("kind", WRONG_KINDS)
@pytest.mark.parametrize("method", ["tools/list", "tool_call"])
def test_without_the_secret_every_mcp_request_is_401_and_32004_and_runs_nothing(client, ran, kind, method):
    envelope = _call() if method == "tool_call" else {"jsonrpc": "2.0", "id": "r1", "method": "tools/list"}

    status, body, text = _post(client, envelope, headers=_wrong(kind))

    assert status == 401, text
    assert body["error"]["code"] == -32004
    assert body["id"] is None
    assert "result" not in body
    assert ran == []
    assert harness.TEST_SECRET not in text


def test_the_secret_is_checked_before_the_body_is_parsed(client):
    status, body, text = _post(client, "{not json", raw=True, headers={})

    assert status == 401, text
    assert body["error"]["code"] == -32004


def test_with_the_secret_tools_list_answers(client):
    status, body, text = _post(client, {"jsonrpc": "2.0", "id": "r1", "method": "tools/list"})

    assert status == 200, text
    assert [tool["name"] for tool in body["result"]["tools"]] == ["echo"]


def test_health_answers_200_without_the_secret(client):
    reply = client.get("/health")

    assert reply.status_code == 200


@pytest.mark.parametrize("service", ["rcsb_downloader", "moldina_runner"])
def test_a_real_service_requires_the_secret(tmp_path, service):
    """The other two services need RDKit to be built; the `docker` tier checks all four."""
    server = harness.tool_server(service, tmp_path)
    server.setup_tools()
    client = server.app.test_client()
    listing = {"jsonrpc": "2.0", "id": "r1", "method": "tools/list"}

    assert _post(client, listing, headers={})[0] == 401
    assert _post(client, listing, headers={"Authorization": "Bearer " + "y" * 40})[0] == 401
    assert _post(client, listing)[0] == 200
    assert client.get("/health").status_code == 200


def test_unauthorized_is_one_of_the_codes():
    from common.mcp_base import JSONRPCErrorCodes as codes

    assert codes.UNAUTHORIZED == -32004
    assert (codes.PARSE_ERROR, codes.INVALID_REQUEST, codes.METHOD_NOT_FOUND, codes.INVALID_PARAMS,
            codes.INTERNAL_ERROR) == (-32700, -32600, -32601, -32602, -32603)
    assert (codes.TOOL_EXECUTION_ERROR, codes.TIMEOUT_ERROR) == (-32000, -32003)


def test_the_secret_appears_in_no_log_line_of_the_server(client, caplog):
    caplog.set_level("DEBUG")

    _post(client, _call())
    _post(client, _call(arguments={"text": "hi", "zz": 1}))
    _post(client, {"jsonrpc": "2.0", "id": "r1", "method": "tools/list"})
    _post(client, _call(), headers={"Authorization": "Bearer " + "z" * 40})

    logged = "\n".join(record.getMessage() for record in caplog.records) + caplog.text
    assert harness.TEST_SECRET not in logged


def test_the_secret_appears_in_no_repr_of_a_server():
    server = harness.probe_server([])

    assert harness.TEST_SECRET not in repr(server)
    assert harness.TEST_SECRET not in str(server)


# ---------------------------------------------------------------------------
# EC9: one home for the codes
# ---------------------------------------------------------------------------

def test_no_literal_jsonrpc_code_outside_the_codes_class():
    path = REPO / "common" / "mcp_base.py"
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    classes = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and node.name == "JSONRPCErrorCodes"]
    assert len(classes) == 1
    inside = set(range(classes[0].lineno, classes[0].end_lineno + 1))

    stray = [f"{number}: {line.strip()}" for number, line in enumerate(source.splitlines(), start=1)
             if number not in inside and re.search(r"(?<![\w.])-?\s*32\d{3}\b", line)]

    assert stray == [], stray
