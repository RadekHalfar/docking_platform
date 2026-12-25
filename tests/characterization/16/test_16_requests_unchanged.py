"""Characterisation for Stage 16: how the four services answer requests from an allowed `Host`
stays as it was, outside what the stage changes on purpose (EC4: a foreign or missing Host is
refused; EC7: an unexpected exception's text and the -32603 text leave the reply, and argument
values leave the log).

Pinned from the code before Stage 16 (2026-12-16) through Flask's test client (its default
`Host: localhost`, which every allowed set holds) of each real server, built with its real
handlers by `harness.stubbed_tool_server` (RCSB's HTTP, the chemistry and the Moldina binary
stood in). Only deliberate refusals (`ValueError`s) are pinned
with their message; Stage 13's characterisation pins the envelope itself.

One row is pinned to a promise instead of to that snapshot: an empty request
(`convert_docked_poses` with `pose_results: []`) follows the rule the four services share --
`status: "failed"` carrying one entry that names the missing input, shaped as `prepare_ligands`'
empty request is (`tool: "request"`). It is red until that rule reaches the converter.

    python3 -m pytest tests/characterization/16 -p no:cacheprovider
"""

from __future__ import annotations

import json

import pytest

from tests import harness

pytestmark = pytest.mark.acceptance

SERVICES = ("rcsb_downloader", "ligand_preparer", "protein_preparer", "moldina_runner")
JSON = {"Content-Type": "application/json"}
TOOLS = {
    "rcsb_downloader": ["search_ligands", "download_structures"],
    "ligand_preparer": ["prepare_ligands", "convert_docked_poses"],
    "protein_preparer": ["prepare_proteins"],
    "moldina_runner": ["run_docking"],
}


def _post(client, body, headers=None):
    reply = client.post("/mcp", data=json.dumps(body),
                        headers={**JSON, **(harness.auth_headers() if headers is None else headers)})
    return reply.status_code, reply.get_json(silent=True)


def _call(name, arguments, request_id="c16"):
    return {"jsonrpc": "2.0", "id": request_id, "method": "tool_call", "params": {"name": name, "arguments": arguments}}


def _work(tmp_path, service):
    """The server's root: its one work folder. Every path a call sends lies under it, so the
    calls stay valid when the services confine path arguments to a work folder."""
    return tmp_path / service


@pytest.fixture
def stubbed(tmp_path):
    return lambda service: harness.stubbed_tool_server(service, _work(tmp_path, service)).app.test_client()


@pytest.mark.parametrize("service", SERVICES)
def test_health_answers_ok_with_the_service_name(stubbed, service):
    reply = stubbed(service).get("/health")

    assert reply.status_code == 200
    assert reply.get_json() == {"status": "ok", "service": service}
    assert reply.headers["Content-Type"].startswith("application/json")


@pytest.mark.parametrize("service", SERVICES)
def test_tools_list_names_each_services_tools_in_order(stubbed, service):
    status, body = _post(stubbed(service), {"jsonrpc": "2.0", "id": 3, "method": "tools/list"})

    assert status == 200 and body["id"] == 3
    assert [tool["name"] for tool in body["result"]["tools"]] == TOOLS[service]


@pytest.mark.parametrize("service", SERVICES)
def test_a_request_without_the_secret_is_401_and_32004_with_a_null_id(stubbed, service):
    status, body = _post(stubbed(service), {"jsonrpc": "2.0", "id": "a", "method": "tools/list"}, headers={})

    assert status == 401
    assert body == {"jsonrpc": "2.0", "id": None, "error": {
        "code": -32004, "message": "Unauthorized: send Authorization: Bearer <MCP_SHARED_SECRET>"}}


@pytest.mark.parametrize("service", SERVICES)
def test_an_unknown_tool_and_a_missing_argument_are_refused_as_before(stubbed, service):
    client = stubbed(service)

    assert _post(client, _call("nope", {}))[1]["error"] == {"code": -32601, "message": "Tool not found: nope"}
    status, body = _post(client, _call(TOOLS[service][0], {}))
    assert status == 200 and body["error"]["code"] == -32602
    assert body["error"]["message"].startswith("Missing required parameter: ")


@pytest.mark.parametrize("service", SERVICES)
def test_get_on_mcp_is_405_and_an_unknown_path_404(stubbed, service):
    client = stubbed(service)

    assert client.get("/mcp", headers=harness.auth_headers()).status_code == 405
    assert client.get("/nope").status_code == 404


def test_a_search_answers_its_result(stubbed):
    status, body = _post(stubbed("rcsb_downloader"), _call("search_ligands", {"name": "indinavir"}))

    assert status == 200
    assert body == {"jsonrpc": "2.0", "id": "c16", "result": {
        "candidates": [{"component_id": "MK1", "name": "MK1", "score": 1.0}], "query": "indinavir"}}


def _refusals(work):
    """(service, tool, arguments, message): every path of a call lies under its server's work
    folder (`work(service) / "job"`)."""
    rcsb, moldina = work("rcsb_downloader") / "job", work("moldina_runner") / "job"
    return {
        "invalid-pdb-id": ("rcsb_downloader", "download_structures",
                           {"protein_id": "no!", "save_dir": str(rcsb / "d")}, "Invalid PDB ID: no!"),
        # A number the handler's own guard refuses: it takes every finite number (a negative, a
        # zero and an oversized one are clamped into 1..50), so a non-finite one is what reaches
        # the refusal. A string here is answered by the envelope's declared-type check instead,
        # before the handler runs.
        "max-results": ("rcsb_downloader", "search_ligands",
                        {"name": "indinavir", "max_results": float("inf")},
                        "max_results must be a number, got inf"),
        "docking-box": ("moldina_runner", "run_docking",
                        {"receptor_path": str(moldina / "r.pdbqt"), "ligand_paths": [str(moldina / "L.pdbqt")],
                         "output_dir": str(moldina / "out"), "center": [0, 0], "box_size": [20, 20, 20]},
                        "center: expected 3 numbers, got 2"),
        "duplicate-stem": ("moldina_runner", "run_docking",
                           {"receptor_path": str(moldina / "r.pdbqt"),
                            "ligand_paths": [str(moldina / "a" / "L.pdbqt"), str(moldina / "b" / "L.pdbqt")],
                            "output_dir": str(moldina / "out"), "center": [0, 0, 0], "box_size": [20, 20, 20]},
                           f"duplicate ligand stem 'L': {moldina / 'a' / 'L.pdbqt'}, {moldina / 'b' / 'L.pdbqt'}"),
    }


@pytest.mark.parametrize("case", ["invalid-pdb-id", "max-results", "docking-box", "duplicate-stem"])
def test_a_deliberate_refusal_reaches_the_caller_with_its_message(stubbed, tmp_path, case):
    """A `ValueError` raised by a real handler: -32000, HTTP 200, `Tool execution failed: <message>`."""
    service, tool, arguments, message = _refusals(lambda name: _work(tmp_path, name))[case]

    status, body = _post(stubbed(service), _call(tool, arguments))

    assert status == 200
    assert body == {"jsonrpc": "2.0", "id": "c16", "error": {"code": -32000, "message": f"Tool execution failed: {message}"}}


@pytest.mark.parametrize("service, tool, key", [
    ("protein_preparer", "prepare_proteins", "protein"),
    ("ligand_preparer", "prepare_ligands", "ligand"),
])
def test_a_missing_input_file_is_a_failed_result_not_an_error(stubbed, tmp_path, service, tool, key):
    """A per-item failure is reported inside the result (status `failed`), not as a JSON-RPC
    error; the item's error text travels in the result, as before."""
    job = _work(tmp_path, service) / "job"
    missing = job / f"missing_{key}.pdb"
    paths = "protein_paths" if key == "protein" else "ligand_paths"

    status, body = _post(stubbed(service), _call(tool, {paths: [str(missing)], "output_dir": str(job / "o")}))

    assert status == 200 and "error" not in body, body
    result = body["result"]
    assert result["status"] == "failed" and result["successful"] == 0 and result["failed"] == 1
    assert len(result["errors"]) == 1 and result["errors"][0][key] == str(missing)
    assert missing.name in result["errors"][0]["error"]


def test_a_conversion_of_no_poses_is_a_failed_result_naming_the_missing_input(stubbed, tmp_path):
    """An empty request follows the one rule the four services share: `status: "failed"` with one
    entry naming the missing input, shaped as `prepare_ligands`' empty request is
    (`tool: "request"`). Nothing is converted, and the refusal is a result, not a JSON-RPC error."""
    status, body = _post(stubbed("ligand_preparer"), _call("convert_docked_poses",
                                                            {"pose_results": [], "output_dir": str(_work(tmp_path, "ligand_preparer") / "job" / "c")}))

    assert status == 200 and "error" not in body, body
    result = body["result"]
    assert result["status"] == "failed", result
    assert result["converted"] == [], result
    assert len(result["errors"]) == 1, result
    entry = result["errors"][0]
    assert entry.get("tool") == "request", entry
    assert "pose" in str(entry.get("error", "")).lower(), entry
