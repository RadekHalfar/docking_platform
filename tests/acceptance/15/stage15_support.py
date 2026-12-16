"""Shared pieces of Stage 15's acceptance checks (not a test module).

The scripted Tools and the run driver are the characterisation's
(`tests/characterization/15/char15_support.py`), used as they are, so the acceptance checks and
the characterisation drive `execute_workflow` the same way.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Dict, Iterator, Tuple

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "characterization" / "15"))

from char15_support import (  # noqa: E402,F401
    BOX,
    JOB,
    PARAMETERS,
    STEPS,
    TOOL_OF_STEP,
    World,
    checkpoints,
    new_state_manager,
    run,
    runs,
)

PACKAGE = REPO / "services" / "llm_orchestrator"
ORCHESTRATOR = PACKAGE / "orchestrator.py"


def snapshot(folder: Path) -> Dict[str, bytes]:
    """Every file under *folder* (relative POSIX path -> content), and every folder (-> b"<dir>")."""
    return {path.relative_to(folder).as_posix(): (path.read_bytes() if path.is_file() else b"<dir>")
            for path in sorted(Path(folder).rglob("*"))}


def tree(path: Path) -> ast.Module:
    return ast.parse(Path(path).read_text(encoding="utf-8"), filename=str(path))


def method(path: Path, class_name: str, name: str) -> ast.FunctionDef:
    """The method *name* of the top-level class *class_name* in *path*."""
    for node in tree(path).body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == name:
                    return item
    raise AssertionError(f"{class_name}.{name} not found in {path}")


def string_constants(node: ast.AST) -> Iterator[Tuple[int, str]]:
    """(line, value) of every string constant under *node*."""
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            yield child.lineno, child.value


def defined_names(path: Path) -> set:
    """Names of every function, method and class defined anywhere in *path*."""
    return {node.name for node in ast.walk(tree(path))
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


def modules_defining(name: str) -> list:
    """The modules of the orchestrator package that define a top-level function *name*."""
    return [path for path in sorted(PACKAGE.glob("*.py"))
            if any(isinstance(n, ast.FunctionDef) and n.name == name for n in tree(path).body)]
