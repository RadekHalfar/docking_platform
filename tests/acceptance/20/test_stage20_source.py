"""Stage 20, what the code names and imports: EC2 (no private name across a module line), EC3 (the
ratchet at zero), EC4 (both front ends call the one module), EC5 (the ADR 0001 note). Comments
and docstrings do not count.

    python3 -m pytest tests/acceptance/20/test_stage20_source.py -p no:cacheprovider
    python3 -m pytest tests/acceptance/20/test_stage20_source.py -m docker -p no:cacheprovider   (lint-imports)
"""

from __future__ import annotations

import ast
import configparser
import importlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[3]
CLI = REPO / "nlp_orchestrator.py"
CHAT = REPO / "ui" / "core" / "chat.py"
# The product code: every package and top-level script; not the tests.
PACKAGES = ("common", "services", "ui", "ui_nice", "installer", "tools")
CODE = sorted([*(p for d in PACKAGES for p in (REPO / d).rglob("*.py") if "__pycache__" not in p.parts),
               *REPO.glob("*.py")])
FRONT_ENDS = [CLI, *sorted((REPO / "ui").rglob("*.py")), *sorted((REPO / "ui_nice").rglob("*.py"))]

# The intent rules a front end applied itself before the stage, by the functions that hold them.
RULES = {"_deterministic_intent", "deterministic_intent", "classify_session_intent", "split_command_sequence",
         "_llm_split_command_sequence", "llm_split_command_sequence", "detect_protein_geometry_command",
         "detect_docking_algorithm_command"}


def _tree(path):
    return ast.parse(path.read_text(encoding="utf-8"))


def _rel(path):
    return path.relative_to(REPO).as_posix()


def _names(tree):
    """Every name the code uses, reads off an object, or imports."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            yield node.id
        elif isinstance(node, ast.Attribute):
            yield node.attr
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            yield from (alias.name.rpartition(".")[2] for alias in node.names)


def _private(name):
    return name.startswith("_") and not (name.startswith("__") and name.endswith("__"))


def test_these_checks_look_at_the_code():
    assert CLI in CODE and CHAT in CODE and len(CODE) > 100


# ---------------------------------------------------------------------------
# EC2
# ---------------------------------------------------------------------------

def test_no_module_imports_an_underscore_name_from_another_module():
    """EC2: "No product module (outside `tests/` and `evals/`) imports an underscore name from
    another module" (a local alias such as
    `outcome_notes as _outcome_notes` is allowed: the name imported is public)."""
    found = []
    for path in CODE:
        for node in ast.walk(_tree(path)):
            if isinstance(node, ast.ImportFrom) and node.module != "__future__":
                found += [f"{_rel(path)}:{node.lineno} {node.module} {a.name}" for a in node.names if _private(a.name)]
            elif isinstance(node, ast.Import):
                found += [f"{_rel(path)}:{node.lineno} {a.name}" for a in node.names
                          if any(_private(part) for part in a.name.split("."))]
    assert found == []


def _dotted(path):
    parts = list(path.relative_to(REPO).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _assigns_all(node):
    if isinstance(node, ast.Assign):
        targets = node.targets
    elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
        targets = [node.target]
    else:
        return False
    return any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets)


def test_no_all_lists_an_underscore_name():
    """EC2: "No `__all__` lists an underscore name". A computed `__all__` is read from the imported
    module."""
    found = []
    for path in CODE:
        for node in ast.walk(_tree(path)):
            if not _assigns_all(node) or node.value is None:
                continue
            if isinstance(node.value, (ast.List, ast.Tuple)):
                names = [e.value for e in node.value.elts if isinstance(e, ast.Constant)]
            else:
                names = list(importlib.import_module(_dotted(path)).__all__)
            found += [f"{_rel(path)}: {name}" for name in names if _private(str(name))]
    assert found == []


def test_the_orchestrator_package_exports_no_underscore_name():
    """EC2 and R5-26: the package `services.llm_orchestrator` listed `_llm_split_command_sequence`."""
    import services.llm_orchestrator as package

    assert [name for name in package.__all__ if _private(name)] == []


# ---------------------------------------------------------------------------
# EC3
# ---------------------------------------------------------------------------

def test_importlinter_has_no_ignore_imports_entry():
    """EC3: "`.importlinter` has no `ignore_imports` line"."""
    config = configparser.ConfigParser()
    assert config.read(REPO / ".importlinter", encoding="utf-8"), ".importlinter was not read"
    entries = [f"[{section}] {line.strip()}" for section in config.sections()
               for line in config.get(section, "ignore_imports", fallback="").splitlines()
               if line.strip() and not line.strip().startswith(("#", ";"))]
    assert entries == []


def test_the_ratchet_counts_no_import_exception():
    """EC3: "`tools/ratchet.py count` reports 0 import exceptions"."""
    result = subprocess.run([sys.executable, "tools/ratchet.py", "count"], cwd=REPO, capture_output=True,
                            text=True, encoding="utf-8", timeout=60)

    assert result.returncode == 0, result.stderr
    assert re.search(r"\bimportlinter_ignores=0\b", result.stdout), result.stdout


def test_the_gui_imports_nothing_from_the_services():
    """EC3: with the three exceptions gone, `ui_nice` reaches `services` only through `ui.core`
    (which re-exports `NO_LLM_PROVIDER`, `SAVED_RESULTS_DIRNAME` and the request parser)."""
    found = []
    for path in sorted((REPO / "ui_nice").rglob("*.py")):
        for node in ast.walk(_tree(path)):
            if isinstance(node, ast.ImportFrom) and node.level == 0:
                modules = [node.module or ""]
            elif isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            else:
                continue
            found += [f"{_rel(path)}:{node.lineno} {m}" for m in modules if m.split(".")[0] == "services"]
    assert found == []


def test_the_architecture_doc_counts_no_ratchet_exception():
    """EC3: "`docs/architecture.md`'s "3 ratchet exceptions" is updated"."""
    text = (REPO / "docs" / "architecture.md").read_text(encoding="utf-8")

    assert re.findall(r"\b[1-9]\d* ratchet exceptions?\b", text) == []


@pytest.mark.docker
def test_lint_imports_passes():
    """EC3: "and `lint-imports` passes" (import-linter 2.15 in a throwaway container, as CLAUDE.md
    runs it; the CI `architecture` job runs it too)."""
    result = subprocess.run(
        ["docker", "run", "--rm", "-v", f"{REPO}:/w:ro", "-w", "/w", "python:3.12-slim", "sh", "-c",
         "pip install -q import-linter==2.15 && lint-imports --no-cache"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)

    assert result.returncode == 0, result.stdout + result.stderr
    assert re.search(r"\b0 broken\b", result.stdout), result.stdout


# ---------------------------------------------------------------------------
# EC4
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("path", [CLI, CHAT], ids=_rel)
def test_both_front_ends_call_recognize_intent(path):
    """EC4: "`nlp_orchestrator.py` and `ui/core/chat.py` both call `recognize_intent`"."""
    called = {node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
              for node in ast.walk(_tree(path)) if isinstance(node, ast.Call)}

    assert "recognize_intent" in called


def test_the_cli_splits_through_split_commands():
    """Public interface: "`nlp_orchestrator.py` calls `recognize_intent` and `split_commands`"."""
    assert "split_commands" in set(_names(_tree(CLI)))


def test_no_front_end_applies_an_intent_rule_of_its_own():
    """EC4: "neither applies an intent rule of its own (its pre-checks become rules inside the
    module)": no front end names the functions that hold the rules. `detect_run_command` is not in
    the list: it stays the GUI's bare-run test, called from the intent module (public interface)."""
    found = [f"{_rel(path)}: {name}" for path in FRONT_ENDS for name in sorted(set(_names(_tree(path))) & RULES)]

    assert found == []


# ---------------------------------------------------------------------------
# EC5
# ---------------------------------------------------------------------------

def test_adr_0001_records_flat_parts_and_the_trigger_for_slices():
    """EC5: "ADR 0001 gains a note: the parts stay flat modules inside; the trigger for slices is the
    Future Work row (a third inbound adapter, a second engine or a second use-case family) (CF-11)"."""
    text = " ".join((REPO / "docs" / "adr" / "0001-architecture-level.md").read_text(encoding="utf-8").split()).lower()

    assert "cf-11" in text
    assert "flat" in text and "slice" in text
    for trigger in (r"third inbound adapter", r"second engine", r"second use[- ]case famil"):
        assert re.search(trigger, text), trigger
