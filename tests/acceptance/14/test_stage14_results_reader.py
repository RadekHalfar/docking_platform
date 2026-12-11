"""Stage 14, EC7: one Workflow-results reader — `read_results(job_dir, *, strict)` and its typed
`WorkflowResults` (`services/llm_orchestrator/workflow_results.py`) — and nothing else opens
`workflow_results.json` for reading. That today's seven readers keep their answers is
`tests/characterization/14/`.

Host tier, files only.

    python3 -m pytest tests/acceptance/14/test_stage14_results_reader.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import dataclasses
import json
import logging
from pathlib import Path

import pytest
from stage14_support import REPO, UNKNOWN_KEY, UNKNOWN_VALUE

pytestmark = pytest.mark.acceptance

RESULTS = {
    "job_id": "job_s14_reader",
    "job_name": "reader check",
    "status": "completed",
    "services_executed": ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"],
    "results": {
        "get_input_files": {"protein_path": "/app/orchestrator_output/job_s14_reader/downloads/1HSG.pdb",
                            "ligand_paths": ["/app/orchestrator_output/job_s14_reader/downloads/MK1.sdf"]},
        "dock": {"status": "ok", "results": [{"ligand_id": "MK1", "best_affinity": -9.1}]},
    },
    "errors": [],
}


def _module():
    from services.llm_orchestrator import workflow_results

    return workflow_results


def _job(tmp_path: Path, text=None) -> Path:
    job = tmp_path / "job_s14_reader"
    job.mkdir()
    if text is not None:
        (job / "workflow_results.json").write_text(text, encoding="utf-8")
    return job


@pytest.mark.parametrize("strict", [True, False])
def test_a_missing_file_reads_as_none(tmp_path, strict):
    """The design: "`None` when the file is missing" (also when the Job folder is missing)."""
    read_results = _module().read_results

    assert read_results(_job(tmp_path), strict=strict) is None
    assert read_results(tmp_path / "no_such_job", strict=strict) is None


@pytest.mark.parametrize("text", ['{"job_id": "job_s14_reader", "status": "compl', "[1, 2]", "", '"completed"'])
def test_a_corrupt_file_raises_the_corrupt_file_error_when_strict(tmp_path, text):
    """The design: "a corrupt file raises `file_io`'s corrupt-file error when `strict`" — a
    truncated file, and JSON that is not an object (the rule `load_json_dict` already has)."""
    from common.file_io import CorruptJsonError

    job = _job(tmp_path, text)
    with pytest.raises(CorruptJsonError) as raised:
        _module().read_results(job, strict=True)
    assert "workflow_results.json" in str(raised.value)


def test_a_corrupt_file_is_logged_and_read_as_none_when_not_strict(tmp_path, caplog):
    """The design: "… and is logged and read as `None` when not"."""
    job = _job(tmp_path, '{"status": "compl')
    with caplog.at_level(logging.WARNING):
        assert _module().read_results(job, strict=False) is None

    assert any("workflow_results.json" in record.getMessage() and record.levelno >= logging.WARNING
               for record in caplog.records), [r.getMessage() for r in caplog.records]


def test_a_valid_file_gives_its_typed_fields(tmp_path):
    """The design: `WorkflowResults` with `raw`, `job_id`, `status`, `services_executed`
    (a tuple) and `step_result(step)`."""
    results = _module().read_results(_job(tmp_path, json.dumps(RESULTS)), strict=True)

    assert dict(results.raw) == RESULTS
    assert results.job_id == "job_s14_reader"
    assert results.status == "completed"
    assert results.services_executed == tuple(RESULTS["services_executed"])
    assert isinstance(results.services_executed, tuple)
    assert dict(results.step_result("dock")) == RESULTS["results"]["dock"]
    assert results.step_result("visualize") is None


def test_a_str_job_dir_is_read_like_a_path(tmp_path):
    """The design: `job_dir: Path | str`."""
    job = _job(tmp_path, json.dumps(RESULTS))

    assert _module().read_results(str(job), strict=False).raw == _module().read_results(job, strict=False).raw


def test_unknown_keys_stay_in_raw_and_change_no_typed_field(tmp_path):
    """The design: "Unknown keys stay in `raw`"; EC6 for this reader."""
    plain = _module().read_results(_job(tmp_path, json.dumps(RESULTS)), strict=True)
    other = tmp_path / "other"
    other.mkdir()
    extended = _module().read_results(_job(other, json.dumps({**RESULTS, UNKNOWN_KEY: UNKNOWN_VALUE})), strict=True)

    assert extended.raw[UNKNOWN_KEY] == UNKNOWN_VALUE
    for field in ("job_id", "status", "services_executed"):
        assert getattr(extended, field) == getattr(plain, field), field
    assert extended.step_result("dock") == plain.step_result("dock")


def test_missing_optional_keys_read_as_none_and_empty(tmp_path):
    """The plan's policy for the Job folder: readers tolerate missing optional keys."""
    results = _module().read_results(_job(tmp_path, "{}"), strict=True)

    assert results.job_id is None and results.status is None
    assert results.services_executed == ()
    assert results.step_result("dock") is None


def test_workflow_results_is_frozen_and_strict_is_keyword_only(tmp_path):
    """The design: "`WorkflowResults` (frozen)"; `read_results(job_dir, *, strict)`."""
    module = _module()
    results = module.read_results(_job(tmp_path, json.dumps(RESULTS)), strict=True)

    with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
        results.status = "failed"
    with pytest.raises(TypeError):
        module.read_results(tmp_path / "job_s14_reader", True)
    with pytest.raises(TypeError):
        module.read_results(tmp_path / "job_s14_reader")


# ---------------------------------------------------------------------------
# The only reader
# ---------------------------------------------------------------------------

EXCLUDED_DIRS = {"tests", ".git", ".scratch", "node_modules", "__pycache__", ".venv", "venv", "evals",
                 "orchestrator_output", ".playbook", "build", "dist", "site-packages"}
OWNER = "services/llm_orchestrator/workflow_results.py"


def _docstring_nodes(tree: ast.AST) -> set:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                found.add(id(body[0].value))
    return found


def results_file_spellings():
    """Each place in the product's Python code that spells the file as a path: a string
    constant (outside a docstring) that is `workflow_results.json` or ends in
    `/workflow_results.json`, or an f-string ending so. A message that only mentions the name
    in its middle is not a path."""
    found = []
    for path in sorted(REPO.rglob("*.py")):
        relative = path.relative_to(REPO)
        if set(relative.parts[:-1]) & EXCLUDED_DIRS:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        docstrings = _docstring_nodes(tree)
        for node in ast.walk(tree):
            text = None
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                text = node.value
            elif isinstance(node, ast.JoinedStr) and node.values and isinstance(node.values[-1], ast.Constant):
                text = str(node.values[-1].value)
            if text is not None and (text == "workflow_results.json" or text.endswith("/workflow_results.json")):
                found.append(f"{relative.as_posix()}:{node.lineno}")
    return found


def test_only_the_results_module_spells_the_results_file_name():
    """EC7: "`read_results(job_dir, *, strict)` is the only code that opens
    `workflow_results.json` for reading (grep asserted outside `workflow_results.py` and
    tests)". Asserted as: outside that module and the tests, no code spells the file's path;
    a writer names it through the module (today seven modules spell it)."""
    spellings = results_file_spellings()

    assert all(place.startswith(OWNER + ":") for place in spellings), [p for p in spellings if not p.startswith(OWNER)]
    assert any(place.startswith(OWNER + ":") for place in spellings), "workflow_results.py does not name the file"


def test_the_public_readers_delegate_to_read_results():
    """The design: "Today's public readers (`ui.core.sessions.load_workflow_results`,
    `job_comparator.load_job_affinities`, the session readers in `interactive_session`) keep
    their names and answers and call it" — each of the seven modules imports it."""
    modules = ("ui/core/sessions.py", "services/llm_orchestrator/job_comparator.py",
               "services/llm_orchestrator/interactive_session.py", "services/llm_orchestrator/orchestrator.py",
               "ui/job_history.py", "nlp_orchestrator.py", "benchmark_docking.py")
    for relative in modules:
        tree = ast.parse((REPO / relative).read_text(encoding="utf-8"))
        names = {alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                 and (node.module or "").endswith("workflow_results") for alias in node.names}
        modules_imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        assert names or any(m.endswith("workflow_results") for m in modules_imported), relative
