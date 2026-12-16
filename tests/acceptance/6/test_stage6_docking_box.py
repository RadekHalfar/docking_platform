"""Exit criterion "Docking box": one rule for `center` and `box_size`, applied by the parser,
the CLI's box-size prompt, `MoldinaRunner.run_moldina_docking` and the `run_docking` tool.

The `moldina-runner` server is built by `harness.tool_server` and driven through Flask's test
client with the shared secret (`harness.auth_headers`).

    python3 -m pytest tests/acceptance/6/test_stage6_docking_box.py -p no:cacheprovider
"""

from __future__ import annotations

import math
from pathlib import Path
from unittest.mock import patch

import pytest

from tests import harness

pytestmark = pytest.mark.acceptance

NAN, INF = math.nan, math.inf

#: Invalid for both fields (EC: "NaN, ±inf, a bool element, a string element, a 2- and a
#: 4-element list").
BAD_VECTORS = {
    "nan": [NAN, 2.0, 3.0],
    "plus_inf": [1.0, INF, 3.0],
    "minus_inf": [1.0, 2.0, -INF],
    "bool_element": [True, 2.0, 3.0],
    "string_element": ["1", 2.0, 3.0],
    "two_elements": [1.0, 2.0],
    "four_elements": [1.0, 2.0, 3.0, 4.0],
}
#: Invalid for `box_size` only ("plus any zero or negative element (`[-5, 0, 1]`)").
BAD_SIZES_ONLY = {
    "zero_and_negative": [-5, 0, 1],
    "one_zero": [20.0, 0.0, 20.0],
    "one_negative": [20.0, 20.0, -1.0],
}
BAD_SIZES = {
    "nan": [NAN, 20.0, 20.0],
    "plus_inf": [20.0, INF, 20.0],
    "minus_inf": [20.0, 20.0, -INF],
    "bool_element": [True, 20.0, 20.0],
    "string_element": ["20", 20.0, 20.0],
    "two_elements": [20.0, 20.0],
    "four_elements": [20.0, 20.0, 20.0, 20.0],
    **BAD_SIZES_ONLY,
}
GOOD_CENTER = [1.0, 2.0, 3.0]
GOOD_SIZE = [20.0, 20.0, 20.0]


def _issue(field: str, value):
    from services.llm_orchestrator.workflow_parser import WorkflowParser

    params = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": GOOD_CENTER, "box_size": GOOD_SIZE}
    params[field] = value
    parser = WorkflowParser()
    workflow = parser.validate_workflow({"services": ["dock"], "parameters": params})
    return parser.get_parameter_issue(field), workflow["missing_required"]


# ---------------------------------------------------------------------------
# common/docking_box (the one rule)
# ---------------------------------------------------------------------------

def test_the_shared_rule_accepts_a_good_box_and_returns_float_tuples():
    """Public interface `common/docking_box.py`: `center_issue`/`box_size_issue` give `None`
    for a valid value; `require_docking_box` returns two float triples."""
    from common.docking_box import box_size_issue, center_issue, require_docking_box

    assert center_issue([-5, 0, 1]) is None
    assert center_issue((1, 2.5, -3)) is None
    assert box_size_issue([20, 22.5, 25]) is None
    center, size = require_docking_box([-5, 0, 1], (20, 22.5, 25))
    assert center == (-5.0, 0.0, 1.0) and all(type(v) is float for v in center)
    assert size == (20.0, 22.5, 25.0) and all(type(v) is float for v in size)


@pytest.mark.parametrize("case", sorted(BAD_VECTORS))
def test_the_shared_rule_rejects_a_bad_center(case):
    from common.docking_box import center_issue, require_docking_box

    assert isinstance(center_issue(BAD_VECTORS[case]), str)
    with pytest.raises(ValueError) as caught:
        require_docking_box(BAD_VECTORS[case], GOOD_SIZE)
    assert str(caught.value).startswith("center"), str(caught.value)


@pytest.mark.parametrize("case", sorted(BAD_SIZES))
def test_the_shared_rule_rejects_a_bad_box_size(case):
    from common.docking_box import box_size_issue, require_docking_box

    assert isinstance(box_size_issue(BAD_SIZES[case]), str)
    with pytest.raises(ValueError) as caught:
        require_docking_box(GOOD_CENTER, BAD_SIZES[case])
    assert str(caught.value).startswith("box_size"), str(caught.value)


# ---------------------------------------------------------------------------
# The parser
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("case", sorted(BAD_VECTORS))
def test_the_parser_marks_a_bad_center_invalid(case):
    """EC "Docking box": "The parser marks `center` invalid for NaN, ±inf, a bool element, a
    string element, a 2- and a 4-element list"."""
    from services.llm_orchestrator.workflow_parser import WorkflowParser

    issue, missing = _issue("center", BAD_VECTORS[case])
    assert issue == "invalid"
    assert "center" in missing
    assert WorkflowParser().validate_coordinates(BAD_VECTORS[case]) is False


@pytest.mark.parametrize("case", sorted(BAD_SIZES))
def test_the_parser_marks_a_bad_box_size_invalid(case):
    """EC "Docking box": "`box_size` the same plus any zero or negative element
    (`[-5, 0, 1]`)"."""
    from services.llm_orchestrator.workflow_parser import WorkflowParser

    issue, missing = _issue("box_size", BAD_SIZES[case])
    assert issue == "invalid"
    assert "box_size" in missing
    assert WorkflowParser().validate_box_size(BAD_SIZES[case]) is False


def test_the_parser_keeps_a_negative_center_and_a_good_box_valid():
    """EC "Docking box": "… while `[-5, 0, 1]` stays a valid `center`"."""
    from services.llm_orchestrator.workflow_parser import WorkflowParser

    assert _issue("center", [-5, 0, 1]) == (None, [])
    assert _issue("box_size", [20, 22.5, 25]) == (None, [])
    assert WorkflowParser().validate_coordinates([-5, 0, 1]) is True
    assert WorkflowParser().validate_box_size([20, 22.5, 25]) is True


# ---------------------------------------------------------------------------
# The CLI's box-size prompt
# ---------------------------------------------------------------------------

def test_the_cli_box_size_prompt_refuses_a_non_positive_size(monkeypatch, capsys):
    """EC "Docking box": "The CLI's box-size prompt refuses `[-5, 0, 1]`" — it asks again, and
    only the next, valid answer is taken."""
    import nlp_orchestrator as cli
    from services.llm_orchestrator.workflow_parser import WorkflowParser

    parser = WorkflowParser()
    parser.validate_workflow({"services": ["dock"],
                              "parameters": {"protein_id": "6lu7", "ligand_ids": ["ATP"]}})
    answers = iter(["1,2,3",       # a typed center (no protein file, so no center is offered)
                    "n",           # no default box size
                    "-5,0,1",      # refused
                    "25,30,35"])   # taken
    prompts = []

    def fake_input(prompt=""):
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", fake_input)
    cli._collect_missing_parameters(parser)

    params = parser.parsed_workflow["parameters"]
    assert params["box_size"] == [25.0, 30.0, 35.0]
    assert len(prompts) == 4, prompts
    assert not parser.has_missing_parameters()


# ---------------------------------------------------------------------------
# MoldinaRunner.run_moldina_docking and the run_docking tool
# ---------------------------------------------------------------------------

def _runner(tmp_path: Path):
    """A runner on the Linux/Docker path with no binary at its path (validation precedes it)."""
    from services.moldina_runner import MoldinaRunner

    with patch("services.moldina_runner.platform.system", return_value="Linux"):
        return MoldinaRunner(cache_dir=str(tmp_path / "runner-cache"),
                             moldina_path=str(tmp_path / "bin" / "moldina"))


def _ligand(tmp_path: Path) -> Path:
    folder = tmp_path / "ligands"
    folder.mkdir(exist_ok=True)
    path = folder / "LIG.pdbqt"
    path.write_text("REMARK stand-in ligand\nROOT\nENDROOT\nTORSDOF 0\n", encoding="utf-8")
    return path


CASES = [("center", name, value) for name, value in sorted(BAD_VECTORS.items())] + \
        [("box_size", name, value) for name, value in sorted(BAD_SIZES.items())]


@pytest.mark.parametrize("field,case,value", CASES, ids=[f"{f}-{c}" for f, c, _v in CASES])
def test_the_runner_refuses_a_bad_box_before_creating_output_dir(tmp_path, field, case, value):
    """EC "Docking box": "`MoldinaRunner.run_moldina_docking` raises `ValueError` naming the
    field for each of those, before `output_dir` exists"."""
    runner = _runner(tmp_path)
    out = tmp_path / "docking_results"
    box = {"center": GOOD_CENTER, "box_size": GOOD_SIZE, field: value}

    with pytest.raises(ValueError) as caught:
        runner.run_moldina_docking(
            receptor_path=str(tmp_path / "receptor.pdbqt"),
            ligand_paths=[str(_ligand(tmp_path))],
            output_dir=str(out),
            center=box["center"],
            box_size=box["box_size"],
        )

    assert field in str(caught.value), str(caught.value)
    assert not out.exists(), f"output_dir was created: {sorted(p.name for p in out.iterdir())}"


# NaN and ±inf travel as Python's json module writes and reads them (`NaN`, `Infinity`).
@pytest.mark.parametrize("field,case,value", CASES, ids=[f"{f}-{c}" for f, c, _v in CASES])
def test_the_run_docking_tool_answers_a_bad_box_with_a_tool_error(tmp_path, field, case, value):
    """EC "Docking box": "the `run_docking` tool answers with a JSON-RPC error (`-32000`)", and
    creates nothing.

    Every path of the call lies in one work folder, the server's root (`job`), so the call
    reaches the box check whether or not the server confines paths to work folders."""
    work_folder = tmp_path / "job"
    work_folder.mkdir()
    server = harness.tool_server("moldina_runner", work_folder)
    server.runner = _runner(tmp_path)
    server.setup_tools()
    out = work_folder / "docking_results"
    box = {"center": GOOD_CENTER, "box_size": GOOD_SIZE, field: value}

    reply = server.app.test_client().post("/mcp", json={
        "jsonrpc": "2.0", "id": "s6", "method": "tool_call",
        "params": {"name": "run_docking", "arguments": {
            "receptor_path": str(work_folder / "receptor.pdbqt"),
            "ligand_paths": [str(_ligand(work_folder))],
            "output_dir": str(out),
            "center": box["center"],
            "box_size": box["box_size"],
        }},
    }, headers=harness.auth_headers()).get_json()

    assert reply.get("error", {}).get("code") == -32000, reply
    assert field in reply["error"]["message"], reply
    assert not out.exists()
