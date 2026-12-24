"""Stage 9, what is stated once and where: EC2 (no `CORE_PARAMS` in the front ends), EC11, EC13.

Amended 2026-12-24 (`/amend-acceptance 9`): the CLI's one remaining `CORE_PARAMS` use, the bare
`rerun`'s "every Step", goes with the one rerun rule (Stage 23 EC1/EC3), so EC2's check asks for
none.

    python3 -m pytest tests/acceptance/9/test_stage9_source_and_docs.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import json
import re

import pytest
from stage9_support import DOCK, JOB_ID, RECORD, REPO, change, new_job, run

from services.llm_orchestrator import WorkflowStateManager
from services.llm_orchestrator.job_cleanup import discard_unstarted_job
from services.llm_orchestrator.workflow_state_manager import ManifestMissingError

pytestmark = pytest.mark.acceptance


def _tree(path):
    return ast.parse(path.read_text(encoding="utf-8"))


def _uses(tree, name):
    """Every use of *name* in code, its import aside."""
    return [n for n in ast.walk(tree)
            if (isinstance(n, ast.Name) and n.id == name) or (isinstance(n, ast.Attribute) and n.attr == name)]


# ---------------------------------------------------------------------------
# EC2
# ---------------------------------------------------------------------------

def test_the_gui_does_not_use_core_params():
    """EC2: "`ui/` and `ui_nice/` have none"."""
    files = [p for folder in ("ui", "ui_nice") for p in (REPO / folder).rglob("*.py")]
    assert len(files) > 10
    offenders = []
    for path in files:
        tree = _tree(path)
        imported = any(isinstance(n, ast.ImportFrom) and any(a.name == "CORE_PARAMS" for a in n.names)
                       for n in ast.walk(tree))
        if imported or _uses(tree, "CORE_PARAMS"):
            offenders.append(path.relative_to(REPO).as_posix())
    assert offenders == []


def test_the_cli_does_not_use_core_params():
    """EC2: "neither front end (`nlp_orchestrator.py`, `ui/`, `ui_nice/`) uses `CORE_PARAMS` to say
    what is pending". EC2's one exception, the bare `rerun` command's "every Step", is gone with the
    one rerun rule (Stage 23 EC1 and EC3), so the CLI holds no use at all."""
    tree = _tree(REPO / "nlp_orchestrator.py")
    using = [f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and _uses(f, "CORE_PARAMS")]
    assert (len(_uses(tree, "CORE_PARAMS")), using) == (0, [])


# ---------------------------------------------------------------------------
# EC11: R3-19
# ---------------------------------------------------------------------------

def _snapshot(folder):
    return sorted((p.relative_to(folder).as_posix(), p.read_bytes() if p.is_file() else None)
                  for p in folder.rglob("*"))


def test_open_existing_returns_none_and_writes_nothing_without_a_history(tmp_path):
    """EC11: "`WorkflowStateManager.open_existing(job_dir)` returns None and writes nothing for a
    folder without Revision history"."""
    job_dir = tmp_path / JOB_ID
    assert WorkflowStateManager.open_existing(job_dir) is None and not job_dir.exists()

    (job_dir / "checkpoints").mkdir(parents=True)
    (job_dir / "workflow_results.json").write_text('{"status": "completed"}')
    before = _snapshot(tmp_path)
    assert WorkflowStateManager.open_existing(job_dir) is None
    assert _snapshot(tmp_path) == before


def test_open_existing_opens_a_job_with_a_history(tmp_path):
    """Public interface: "otherwise as the constructor"."""
    sm = new_job(tmp_path)
    for job_dir in (sm.job_dir, str(sm.job_dir)):
        opened = WorkflowStateManager.open_existing(job_dir)
        assert isinstance(opened, WorkflowStateManager) and opened.get_current_revision() == 1


def test_open_existing_raises_as_the_constructor_does(tmp_path):
    """Public interface: "errors included"."""
    sm = new_job(tmp_path)
    sm.manifest_file.write_text("{not json")
    with pytest.raises(ValueError):
        WorkflowStateManager.open_existing(sm.job_dir)
    sm.manifest_file.unlink()
    with pytest.raises(ManifestMissingError):
        WorkflowStateManager.open_existing(sm.job_dir)


DISCARDS = [discard_unstarted_job, lambda job_dir: WorkflowStateManager.discard_if_unstarted(job_dir)]


@pytest.mark.parametrize("discard", DISCARDS, ids=["discard_unstarted_job", "discard_if_unstarted"])
def test_discard_removes_an_unstarted_job_only(tmp_path, discard):
    """EC11: "`discard_unstarted_job` keeps its behaviour" (its full table is Stage 8's EC5)."""
    sm = new_job(tmp_path)
    change(sm, ph=6.5)
    sm.save_execution_state_checkpoint({}, step="get_input_files")
    assert discard(sm.job_dir) is False and sm.manifest_file.exists()

    fresh = new_job(tmp_path / "fresh")
    assert discard(fresh.job_dir) is True and not fresh.job_dir.exists()
    assert discard(fresh.job_dir) is False


@pytest.mark.parametrize("discard", DISCARDS, ids=["discard_unstarted_job", "discard_if_unstarted"])
def test_a_folder_with_a_run_record_is_never_discarded(tmp_path, discard):
    """EC11: "A folder holding `run_record.json` is never discarded"."""
    sm = new_job(tmp_path)
    sm.begin_run(DOCK)
    assert discard(sm.job_dir) is False
    assert sm.manifest_file.exists() and (sm.job_dir / RECORD).exists()


@pytest.mark.parametrize("path", ["services/llm_orchestrator/job_cleanup.py", "ui/core/sessions.py"])
def test_the_revision_file_names_are_not_spelled_outside_the_state_manager(path):
    """EC11: "the Revision file names (`workflow_manifest.json`, `rev_*`) are no longer spelled in"
    these modules' code (docstrings aside)."""
    tree = _tree(REPO / path)
    docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                  if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef))
                  and n.body and isinstance(n.body[0], ast.Expr)}
    spelled = [n.value for n in ast.walk(tree)
               if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings
               and re.search(r"workflow_manifest|\brev_", n.value)]
    assert spelled == []


# ---------------------------------------------------------------------------
# EC13
# ---------------------------------------------------------------------------

RUN_FIELDS = ("run", "status", "started_at", "ended_at", "services", "services_executed",
              "parameters_revisions", "end_revision", "preparation_version")


def test_the_job_folder_contract_describes_the_run_record():
    """EC13: "`docs/contracts/job-folder.md` describes `run_record.json`: writer, readers, fields,
    one example"."""
    text = (REPO / "docs" / "contracts" / "job-folder.md").read_text(encoding="utf-8")
    assert RECORD in text and "WorkflowStateManager" in text
    assert re.search(r"(?i)\b(writer|written by|producer)\b", text)
    assert re.search(r"(?i)\b(readers?|read by|consumers?)\b", text)
    for word in (*RUN_FIELDS, "running", "completed", "failed", "cancelled"):
        assert f"`{word}`" in text, word


def test_the_contract_example_is_a_record_the_reader_accepts(tmp_path):
    """EC13: the example is real: `list_runs` reads it."""
    text = (REPO / "docs" / "contracts" / "job-folder.md").read_text(encoding="utf-8")
    examples = [json.loads(block) for block in re.findall(r"```json\n(.*?)```", text, re.DOTALL)]
    (example,) = [e for e in examples if isinstance(e, dict) and "runs" in e]
    sm = new_job(tmp_path)
    (sm.job_dir / RECORD).write_text(json.dumps(example), encoding="utf-8")

    assert example["version"] == 1 and "job_id" in example
    assert sm.list_runs() == example["runs"] != []
    assert all(set(entry) == set(RUN_FIELDS) for entry in example["runs"])


def test_the_glossary_defines_the_run_record():
    """EC13: "`GLOSSARY.md` defines **Run record**"."""
    text = (REPO / "GLOSSARY.md").read_text(encoding="utf-8")
    assert re.search(r"^\*\*Run record\*\*:\n\S", text, re.MULTILINE)


def test_the_recorded_run_has_exactly_the_contract_fields(tmp_path):
    """EC13 against the code: what is written is what the page describes."""
    sm = new_job(tmp_path)
    run(sm)
    assert set(sm.list_runs()[0]) == set(RUN_FIELDS)
