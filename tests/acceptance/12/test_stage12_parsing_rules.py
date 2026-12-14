"""Stage 12: EC3 (the split guard), EC4 (the visualize keywords), EC6 (`missing_required`) and EC7 (the MCP
demo output).

    python3 -m pytest tests/acceptance/12/test_stage12_parsing_rules.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import json

import pytest
from stage12_support import BOX, LIGAND_FILE, PROTEIN_FILE, REPO, fake_client

from services.llm_orchestrator import (
    WorkflowParser,
    _llm_split_command_sequence,
    parse_followup_with_llm,
    parse_workflow_with_llm,
)
from services.llm_orchestrator.orchestrator import VERBOSITY_LOW, VERBOSITY_MCP_DEMO, VERBOSITY_NORMAL
from tests import harness

pytestmark = pytest.mark.acceptance


# ---------------------------------------------------------------------------
# EC3: the split guard
# ---------------------------------------------------------------------------

class Splitter:
    """An LLM that splits into *segments*, and takes every segment for a Parameter update."""

    def __init__(self, segments):
        self.replies = [json.dumps({"segments": segments})]

    def generate(self, *_args, **_kwargs):
        return self.replies.pop() if self.replies else '{"intent": "update_parameters"}'


CHAIN = "change ligand to HEM and box to 20 20 20 then rerun"
FAITHFUL = [
    (CHAIN, ["change ligand to HEM", "box to 20 20 20", "rerun"]),
    (CHAIN, ["change ligand to HEM and box to 20 20 20", "then rerun"]),
    (CHAIN, ["Change ligand to hem.", "BOX to 20, 20, 20;", '"rerun!"']),
    ("change ligand to HEM, then rerun; then save results as a.", ["change ligand to HEM", "rerun", "save results as a"]),
    ("set center to -1.5 2 3 then rerun", ["set center to -1.5 2 3", "rerun"]),
    ("set center: 1 2 3 then rerun?", ["set center 1 2 3", "rerun"]),
]
UNFAITHFUL = [
    (CHAIN, ["change ligand to ATP and box to 20 20 20", "rerun"]),
    (CHAIN, ["change ligand to HEM and box to 20 20 20", "rerun", "save results"]),
    (CHAIN, ["change ligand to HEM and box to 20 20", "rerun"]),
    (CHAIN, ["change ligand to HEM and box to 20 20 20 20", "rerun"]),
    (CHAIN, ["change ligand to HEM and box to 20 20 20", "rerun", "rerun"]),
    (CHAIN, ["change ligand to HEM and box HEM 20 20 20", "rerun"]),
    ("set center to -5 2 3 then rerun", ["set center to 5 2 3", "rerun"]),
    ("set center to 5 2 3 then rerun", ["set center to -5 2 3", "rerun"]),
    ("set center to 1.5 2 3 then rerun", ["set center to 15 2 3", "rerun"]),
    ("set center to .5 2 3 then rerun", ["set center to 5 2 3", "rerun"]),
    ("set center to 1,23,4 then rerun", ["set center to 12,3,4", "rerun"]),
]


@pytest.mark.parametrize("text, segments", FAITHFUL)
def test_a_faithful_split_is_accepted(text, segments):
    """EC3: "its segments hold the same words, the same number of times, as the input"."""
    assert _llm_split_command_sequence(Splitter(segments), text) == segments


@pytest.mark.parametrize("text, segments", UNFAITHFUL)
def test_an_unfaithful_split_gives_the_text_back(text, segments):
    """EC3: "a split naming ATP gives the text back unsplit"; "a minus sign and a decimal point belong
    to the word"."""
    assert _llm_split_command_sequence(Splitter(segments), text) == [text]


# ---------------------------------------------------------------------------
# EC4: the visualize keywords
# ---------------------------------------------------------------------------

ADDS = [
    "dock it and visualize", "visualise the poses", "with a visualization", "dock, visualizing the poses",
    "I want it VISUALISED", "render it", "it renders them", "rendered please", "dock with rendering",
    "make an image", "and images", "a picture of it", "two pictures", "a photo", "photos too", "create vis",
    "view it", "view the best pose", "display it", "display the complex", "show results", "show me the docking results",
    "show the poses", "show every pose", "see results", "let me see the best poses", "see the result",
    "show me the parameters and render an image",
]
DOES_NOT = [
    "dock it", "review the setup and dock", "preview it", "open it in the viewer", "show me the parameters",
    "show the ligand", "show state", "see the settings", "see what happens", "view the parameters",
    "view current settings", "display the docking state", "display status", "view the revision history",
    "display my parameter", "surrender", "imagine a box", "photon energy",
    "show how to dock ATP into the protein for good results",
]
ADDED_BY = {
    "parse_workflow_with_llm": lambda text, named: parse_workflow_with_llm(
        fake_client(json.dumps({"services": ["dock", *named], "parameters": {}})), text)["services"],
    "parse_followup_with_llm": lambda text, named: parse_followup_with_llm(
        fake_client(json.dumps({"services_add": ["dock", *named], "parameters": {}})), text, {"ph": 7}, [])["services_add"],
}
both_parsers = pytest.mark.parametrize("parser", ADDED_BY)


@both_parsers
@pytest.mark.parametrize("text", ADDS)
def test_the_request_adds_a_visualize_step(text, parser):
    assert ADDED_BY[parser](text, []) == ["dock", "visualize"]


@both_parsers
@pytest.mark.parametrize("text", DOES_NOT)
def test_the_request_adds_no_visualize_step(text, parser):
    assert ADDED_BY[parser](text, []) == ["dock"]


@both_parsers
@pytest.mark.parametrize("text", ["show me the parameters", "render it"])
def test_a_visualize_the_llm_names_is_kept(text, parser):
    assert ADDED_BY[parser](text, ["visualize"]) == ["dock", "visualize"]


# ---------------------------------------------------------------------------
# EC6: missing_required
# ---------------------------------------------------------------------------

COMPLETE = {"protein_id": "6LU7", "ligand_ids": ["ATP"], **BOX}
UPDATES = {
    "an invalid protein ID stays missing": ({**COMPLETE, "protein_id": None}, {"protein_id": "toolong"}, ["protein_id"]),
    "a valid one does not": ({**COMPLETE, "protein_id": None}, {"protein_id": "6LU7"}, []),
    "a valid value made invalid is missing": (COMPLETE, {"box_size": [20, 20]}, ["box_size"]),
    "a value taken away is missing": (COMPLETE, {"center": None}, ["center"]),
    "a local file stands in for the protein ID": (
        {**COMPLETE, "protein_id": None}, {"protein_file": str(PROTEIN_FILE)}, []),
    "a local file stands in for the ligands": ({**COMPLETE, "ligand_ids": None}, {"ligand_files": [str(LIGAND_FILE)]}, []),
    "one of two": ({"protein_id": "6LU7", "ligand_ids": ["ATP"]}, {"center": [1, 2, 3]}, ["box_size"]),
    "an unrelated value": ({"protein_id": "6LU7", "ligand_ids": ["ATP"]}, {"ph": 6.5}, ["center", "box_size"]),
    "an unknown algorithm": (COMPLETE, {"docking_algorithm": "gnina"}, ["docking_algorithm"]),
    "a known one": ({**COMPLETE, "docking_algorithm": "gnina"}, {"docking_algorithm": "PSO"}, []),
}


@pytest.mark.parametrize("case", UPDATES)
def test_missing_required_after_an_update(case):
    """EC6: "`missing_required` is what `validate_workflow` would give for the same services and Parameters"."""
    start, updates, missing = UPDATES[case]
    parser = WorkflowParser()
    parser.validate_workflow({"services": ["dock"], "parameters": dict(start)})

    parser.update_parameters(updates)

    again = WorkflowParser().validate_workflow(
        {"services": ["dock"], "parameters": dict(parser.parsed_workflow["parameters"])})
    assert parser.get_missing_parameters() == missing == again["missing_required"]
    assert parser.has_missing_parameters() is bool(missing)


# ---------------------------------------------------------------------------
# EC7: the MCP demo output
# ---------------------------------------------------------------------------

OK = {"result": {"candidates": ["a-candidate"]}}
REFUSED = {"error": {"code": -32000, "message": "no such ligand"}}


def _call(monkeypatch, tmp_path, verbosity, answer, **kwargs):
    """One `search_ligands` call through the orchestrator's own Tool call (`harness.call_tool`), on an
    orchestrator built by `harness.orchestrator` over the HTTP Tool services (`harness.http_tools()`),
    with the HTTP call stubbed to answer *answer*.

    The stub is on `requests.Session.request`, on the class: `Session.post` and `Session.get` call it,
    so it catches the shared session of `common.mcp_client` (which posts) and the HTTP adapter's
    retry session, however it sends. It sits above the transport adapters, so no retry runs. Patching
    the shared instance would leave an attribute on it that hides every later test's patch of the
    class (amended 2026-12-09). Moved into `tests/harness/` 2026-12-14."""
    import requests

    def answered(_session, method, url, *_args, **_kwargs):
        response = requests.Response()
        response.status_code, response.url, response.encoding = 200, url, "utf-8"
        response.headers["Content-Type"] = "application/json"
        response._content = json.dumps({"jsonrpc": "2.0", "id": "1", **answer}).encode("utf-8")
        return response

    monkeypatch.setattr(requests.Session, "request", answered)
    orchestrator = harness.orchestrator(tmp_path, harness.http_tools(), verbosity=verbosity, **kwargs)
    return harness.call_tool(orchestrator, "rcsb_downloader", "search_ligands", {"name": "adenosine"})


@pytest.mark.parametrize("answer, says", [(OK, "a-candidate"), (REFUSED, "no such ligand")], ids=["result", "error"])
def test_the_demo_goes_to_on_message(answer, says, monkeypatch, tmp_path, capsys):
    """EC7: "a tool call writes nothing to stdout, and `on_message` gets the request and the response";
    decided: "Demo blocks are one message each".

    Amended 2026-12-14 (owner's decision): the blocks are no longer checked for the service URL,
    `"method": "tool_call"` or `"jsonrpc": "2.0"`, because Stage 13 shows the service, the Tool, its
    arguments and its result (or error) instead of the JSON-RPC envelope."""
    messages: list = []

    if answer is OK:
        assert _call(monkeypatch, tmp_path, VERBOSITY_MCP_DEMO, answer, on_message=messages.append) == OK["result"]
    else:
        with pytest.raises(RuntimeError, match=says):
            _call(monkeypatch, tmp_path, VERBOSITY_MCP_DEMO, answer, on_message=messages.append)

    assert capsys.readouterr().out == ""
    request, response = messages
    assert all(part in request for part in ("search_ligands", "adenosine"))
    assert says in response


def test_the_clis_demo_is_still_printed(monkeypatch, tmp_path, capsys):
    """"as its default `on_message` it stays"."""
    _call(monkeypatch, tmp_path, VERBOSITY_MCP_DEMO, OK)

    printed = capsys.readouterr().out
    assert "adenosine" in printed and "a-candidate" in printed


@pytest.mark.parametrize("verbosity", [VERBOSITY_LOW, VERBOSITY_NORMAL])
def test_no_other_verbosity_shows_the_messages(verbosity, monkeypatch, tmp_path, capsys):
    messages: list = []

    _call(monkeypatch, tmp_path, verbosity, OK, on_message=messages.append)

    assert messages == [] and capsys.readouterr().out == ""


def test_the_orchestrator_calls_print_nowhere():
    """EC7: "`orchestrator.py` calls the builtin `print` nowhere"."""
    tree = ast.parse((REPO / "services" / "llm_orchestrator" / "orchestrator.py").read_text(encoding="utf-8"))
    calls = [n.lineno for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "print"]

    assert calls == []
