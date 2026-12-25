"""Stage 24, EC1: the envelope checks each argument against its declared type, and answers a
wrong shape `-32602` naming the argument and its declared type, before the Tool's handler runs.

Host tier: every request goes through Flask's test client of a server the harness builds
(`harness.probe_server` for a tool of declared types, `harness.tool_server` for the real six
Tools); no socket, and a refused call runs nothing.

    python3 -m pytest tests/acceptance/24/test_stage24_declared_types.py -p no:cacheprovider
"""

from __future__ import annotations

import pytest
from stage24_support import (
    TOOL_PAIRS,
    call,
    declared_parameters,
    files_under,
    post,
    valid_arguments,
    work,
)

from tests import harness

pytestmark = pytest.mark.acceptance

#: The declared types of the probe tool's parameters.
PROBE_TYPES = {"text": "string", "count": "number", "flag": "boolean", "items": "array",
               "mapping": "object", "whole": "integer", "anything": "any"}


def _probe_tool(ran: list):
    from common.mcp_base import MCPTool
    from common.schemas import MCPToolParameter

    def handler(**arguments):
        ran.append(arguments)
        return {"echo": sorted(arguments)}

    parameters = [MCPToolParameter(name=name, type=declared, description=name,
                                   required=(name == "text"))
                  for name, declared in PROBE_TYPES.items()]
    return MCPTool("probe", "A parameter of every declared type", parameters, handler)


@pytest.fixture
def ran():
    return []


@pytest.fixture
def client(ran):
    return harness.probe_server([_probe_tool(ran)]).app.test_client()


def _valid_probe_arguments() -> dict:
    return {"text": "hi", "count": 1.5, "flag": True, "items": ["a"], "mapping": {"k": "v"},
            "whole": 3, "anything": {"any": ["shape"]}}


# ---------------------------------------------------------------------------
# EC1: a wrong JSON type is -32602, naming the argument and its declared type
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("argument, value", [
    ("items", "a,b"),
    ("text", ["hi"]),
    ("count", "8"),
    ("count", True),
    ("mapping", ["k"]),
], ids=["string-for-array", "list-for-string", "string-for-number", "bool-for-number",
        "list-for-object"])
def test_a_wrong_argument_type_is_32602_naming_the_argument_and_its_declared_type(
        client, ran, argument, value):
    """EC1: "A Tool call whose argument has the wrong JSON type gets `-32602`, with a message
    that names the argument and its declared type. The Tool's handler is not called.\""""
    arguments = {**_valid_probe_arguments(), argument: value}

    status, body = post(client, call("probe", arguments))

    assert body["error"]["code"] == -32602, body
    assert status != 500
    message = body["error"]["message"]
    assert argument in message and PROBE_TYPES[argument] in message, message
    assert ran == []


def test_a_bool_is_not_an_integer_either(client, ran):
    """EC1's "a boolean where `number` is declared", for the `integer` declaration too: a bool
    is a Python int, so it has to be refused deliberately."""
    status, body = post(client, call("probe", {**_valid_probe_arguments(), "whole": False}))

    assert body["error"]["code"] == -32602, body
    assert "whole" in body["error"]["message"] and "integer" in body["error"]["message"]
    assert ran == []


# ---------------------------------------------------------------------------
# EC1: what still passes
# ---------------------------------------------------------------------------

def test_an_integer_where_number_is_declared_still_runs(client, ran):
    """EC1: "Both of these still pass: an integer where `number` is declared"."""
    status, body = post(client, call("probe", {**_valid_probe_arguments(), "count": 8}))

    assert status == 200 and "error" not in body, body
    assert ran == [{**_valid_probe_arguments(), "count": 8}]


def test_arguments_that_match_their_declarations_still_run(client, ran):
    """EC1: "and a call whose arguments match their declarations"."""
    status, body = post(client, call("probe", _valid_probe_arguments()))

    assert status == 200, body
    assert body["result"] == {"echo": sorted(PROBE_TYPES)}
    assert ran == [_valid_probe_arguments()]


@pytest.mark.parametrize("value", [7, "text", ["a"], {"k": "v"}, True, None],
                         ids=["number", "string", "array", "object", "bool", "null"])
def test_a_parameter_declared_any_takes_any_shape(client, ran, value):
    """`any` is the declaration the spec-test probes of Stages 13, 16, 17 and 19 and the port
    contract suites use for every argument, so the type check must let every shape through
    it; without this they would all turn red."""
    status, body = post(client, call("probe", {**_valid_probe_arguments(), "anything": value}))

    assert status == 200 and "error" not in body, body
    assert ran == [{**_valid_probe_arguments(), "anything": value}]


def test_an_optional_argument_sent_as_null_is_taken_as_absent(client, ran):
    """The orchestrator's own `download_structures` call sends `protein_id: None` (a `string`
    declaration) whenever only ligands come from RCSB (`step_table.py`), so a null optional
    argument cannot become `-32602`."""
    status, body = post(client, call("probe", {"text": "hi", "count": None, "items": None}))

    assert status == 200 and "error" not in body, body
    assert ran == [{"text": "hi", "count": None, "items": None}]


# ---------------------------------------------------------------------------
# EC1: the two existing messages, byte for byte (Stage 13's characterisation)
# ---------------------------------------------------------------------------

def test_a_missing_required_argument_keeps_its_message(client, ran):
    """EC1: "The two existing messages stay byte for byte ... `Missing required parameter:
    <name>`"."""
    status, body = post(client, call("probe", {"count": 1}))

    assert status == 200
    assert body["error"] == {"code": -32602, "message": "Missing required parameter: text"}
    assert ran == []


def test_unknown_argument_names_keep_their_message(client, ran):
    """EC1: "... and `Unknown parameter(s): …`"."""
    status, body = post(client, call("probe", {"text": "hi", "zz_first": 1, "qq_second": 2}))

    assert status == 200
    assert body["error"] == {"code": -32602, "message": "Unknown parameter(s): zz_first, qq_second"}
    assert ran == []


def test_a_missing_required_argument_is_named_before_a_wrong_type(client, ran):
    """One answer per request: the request that breaks both rules keeps the message Stage 13
    pins, so the existing check cannot be answered with a type complaint instead."""
    status, body = post(client, call("probe", {"count": "8"}))

    assert body["error"] == {"code": -32602, "message": "Missing required parameter: text"}
    assert ran == []


def test_the_error_code_set_is_unchanged():
    """EC1: "The code set is unchanged.\""""
    from common.mcp_base import JSONRPCErrorCodes

    codes = {name: value for name, value in vars(JSONRPCErrorCodes).items() if not name.startswith("_")}

    assert codes == {"PARSE_ERROR": -32700, "INVALID_REQUEST": -32600, "METHOD_NOT_FOUND": -32601,
                     "INVALID_PARAMS": -32602, "INTERNAL_ERROR": -32603, "TOOL_EXECUTION_ERROR": -32000,
                     "VALIDATION_ERROR": -32001, "RESOURCE_NOT_FOUND": -32002, "TIMEOUT_ERROR": -32003,
                     "UNAUTHORIZED": -32004}


# ---------------------------------------------------------------------------
# EC1: through the real MCPServer of the six Tools
# ---------------------------------------------------------------------------

#: The wrong value sent for a declaration: a string for an `array`, a list for an `object`.
WRONG_VALUE = {"array": "MK1", "object": ["protein", "pdb"]}


@pytest.fixture
def real(tmp_path):
    def build(service):
        server = harness.tool_server(service, work(tmp_path, service))
        server.setup_tools()
        return server
    return build


@pytest.mark.parametrize("service, tool", TOOL_PAIRS, ids=[t for _s, t in TOOL_PAIRS])
def test_every_array_and_object_argument_of_every_tool_is_type_checked(real, tmp_path, service, tool):
    """EC1: "Checked through the real `MCPServer` on every `array` and `object` parameter of
    the six Tools". A Tool that declares none of them has nothing to refuse and holds the
    promise with an empty map: `search_ligands` declares only `name: "string"` and
    `max_results: "number"`. That the suite really exercises both declarations is
    `test_the_six_tools_together_declare_an_array_and_an_object_parameter`. Nothing is written:
    the handler never runs."""
    server = real(service)
    client = server.app.test_client()
    parameters = declared_parameters(server, tool)
    declared = {p["name"]: p["type"] for p in parameters if p["type"] in WRONG_VALUE}

    refused, problems = [], []
    for argument, kind in declared.items():
        arguments = {**valid_arguments(tool, work(tmp_path, service)), argument: WRONG_VALUE[kind]}
        status, body = post(client, call(tool, arguments))
        error = (body or {}).get("error") or {}
        if error.get("code") != -32602 or argument not in error.get("message", "") \
                or kind not in error.get("message", ""):
            problems.append((argument, kind, status, body))
        else:
            refused.append(argument)

    assert problems == []
    assert sorted(refused) == sorted(declared), (refused, declared)
    assert [p["name"] for p in parameters], f"{tool} declares no parameters at all"
    assert files_under(work(tmp_path, service)) == []


def test_the_six_tools_together_declare_an_array_and_an_object_parameter(real):
    """The row above runs per Tool, and a Tool with no `array` or `object` parameter refuses
    nothing, so on its own that row could pass with the type check never reached. Over the six
    Tools the real services must declare at least one `array` and at least one `object`
    parameter, so the check above is exercised on both shapes."""
    declared = {}
    for service, tool in TOOL_PAIRS:
        for parameter in declared_parameters(real(service), tool):
            if parameter["type"] in WRONG_VALUE:
                declared.setdefault(parameter["type"], []).append(f"{tool}.{parameter['name']}")

    assert sorted(declared) == sorted(WRONG_VALUE), declared


@pytest.mark.parametrize("service, tool, argument, value", [
    ("rcsb_downloader", "download_structures", "ligand_ids", "MK1"),
    ("ligand_preparer", "prepare_ligands", "ligand_paths", "a.sdf"),
], ids=["ligand_ids", "ligand_paths"])
def test_the_two_named_bare_strings_are_refused(real, tmp_path, service, tool, argument, value):
    """EC1: "including `ligand_ids: "MK1"` and `ligand_paths: "a.sdf"`". Today the first
    fetches M, K and 1, and the second is wrapped into a list by the path check."""
    client = real(service).app.test_client()
    root = work(tmp_path, service)
    arguments = {**valid_arguments(tool, root), argument: value}

    status, body = post(client, call(tool, arguments))

    assert body["error"]["code"] == -32602, body
    assert argument in body["error"]["message"] and "array" in body["error"]["message"]
    assert files_under(root) == []


@pytest.mark.parametrize("service, tool", TOOL_PAIRS, ids=[t for _s, t in TOOL_PAIRS])
def test_every_tool_still_names_a_missing_required_argument_the_same_way(real, tmp_path, service, tool):
    """EC1: the two existing messages, through the real services too (Stage 16's
    characterisation pins the same sentence)."""
    client = real(service).app.test_client()

    status, body = post(client, call(tool, {}))

    assert status == 200
    assert body["error"]["code"] == -32602
    assert body["error"]["message"].startswith("Missing required parameter: ")
    assert files_under(work(tmp_path, service)) == []
