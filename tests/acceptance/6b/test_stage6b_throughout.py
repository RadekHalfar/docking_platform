"""Stage 6b, throughout: EC15 ("no new `except Exception` appears").

The ceilings are the counts in each file the stage changes, measured on the code the stage
starts from (2026-12-05), with the one catch the stage narrows taken off: the `except Exception:
pass` around `docking_box.json` in `interactive_session.py`. A handler counts when it catches
`Exception` or `BaseException` (alone or in a tuple) or is a bare `except:`. The new modules
start at zero. "Each catch this stage narrows logs what it swallows" is checked where each catch
is (`test_stage6b_tolerant_readers.py`: the `docking_box.json` read and the failed restore).

    python3 -m pytest tests/acceptance/6b/test_stage6b_throughout.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[3]

CEILINGS = {
    "common/batch_status.py": 0,
    "common/config.py": 0,
    "common/job_log.py": 0,
    "common/mcp_base.py": 3,
    "services/llm_orchestrator/step_outcome.py": 0,
    "services/llm_orchestrator/orchestrator.py": 4,
    "services/llm_orchestrator/workflow_definition.py": 0,
    "services/llm_orchestrator/job_comparator.py": 0,
    "services/llm_orchestrator/interactive_session.py": 0,
    "services/ligand_preparer/status.py": 0,
    "services/protein_preparer/__init__.py": 3,
    "services/moldina_runner/__init__.py": 4,
    "ui/job_history.py": 0,
    "ui/results.py": 0,
    "ui/settings.py": 0,
    "ui/core/run_control.py": 1,
    "ui/core/results_view.py": 0,
    "ui_nice/results_tab.py": 2,
    "ui_nice/sessions_tab.py": 2,
    "nlp_orchestrator.py": 4,
    "tools/redocking_run.py": 0,
}

BROAD = {"Exception", "BaseException"}


def broad_handlers(path: Path) -> int:
    count = 0
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.ExceptHandler):
            continue
        if node.type is None:
            count += 1
            continue
        types = node.type.elts if isinstance(node.type, ast.Tuple) else [node.type]
        names = {getattr(t, "id", None) or getattr(t, "attr", None) for t in types}
        if names & BROAD:
            count += 1
    return count


@pytest.mark.parametrize("rel", sorted(CEILINGS))
def test_no_new_broad_catch_in_a_file_this_stage_changes(rel):
    """EC15: "no new `except Exception` appears" — and the narrowed `docking_box.json` catch is
    gone from `interactive_session.py`."""
    path = REPO / rel
    assert path.is_file(), f"{rel} does not exist (the stage design lists it)"
    assert broad_handlers(path) <= CEILINGS[rel], rel
