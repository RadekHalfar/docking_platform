"""Shared helpers of the Stage 23 acceptance checks (not a test module).

The front-end drivers and the fake Tool services are Stage 9's (`tests/characterization/9/
session_driver.py`); the CLI's `main()` with a scripted LLM is Stage 12's (`tests/acceptance/12/
stage12_support.py`, which wires its Tool services through `harness.cli_tools`). The GUI's runs
that must behave as the page's do go through the real `OrchestratorBridge` (`harness.bridge`).

`say` types a message into a front end the way a user does (R10-33, R10-38): the CLI's
`split_commands` and `recognize_intent` (the interactive loop's own path, its deterministic tier:
no LLM), then its dispatch; the GUI chat's `ui.core.chat.submit`, where a run it asks for is Run
Docking and then Confirm redock.
"""

from __future__ import annotations

import ast
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "characterization" / "9"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "12"))

from session_driver import (
    ALL_STEPS,
    DRIVERS,
    JOB_ID,
    PARAMS,
    FakeTools,
    ending,
    make_orchestrator,
)
from stage12_support import (
    STEPS,
    chat,
    cli,
    job_folders,
    saved_parameters,
    updates_reply,
    workflow_reply,
)

from services.llm_orchestrator import WorkflowParser, WorkflowStateManager
from tests import harness

#: What the checks import from here: this module's own names, and those it passes on from Stage 9's
#: and Stage 12's helpers and the Session module.
__all__ = [
    "ALL_STEPS",
    "ALREADY_RUNNING",
    "DOCK",
    "DRIVERS",
    "JOB_ID",
    "NEW_CENTER",
    "PARAMS",
    "REPO",
    "STEPS",
    "FakeTools",
    "WorkflowStateManager",
    "attempt_run",
    "chat",
    "cli",
    "copy_job",
    "docstring_nodes",
    "in_another_thread",
    "job_folders",
    "job_ran",
    "make_orchestrator",
    "opened",
    "product_files",
    "rel",
    "runs",
    "saved_parameters",
    "say",
    "string_constants",
    "tree",
    "updates_reply",
    "wait_for",
    "workflow_reply",
]

REPO = Path(__file__).resolve().parents[3]
NEW_CENTER = [4.0, 5.0, 6.0]
DOCK = ["dock", "visualize"]
#: The key words of the refusal of a second run (the design's "Public interface").
ALREADY_RUNNING = "already running"


# ---------------------------------------------------------------------------
# Typing into a front end
# ---------------------------------------------------------------------------

def say(front, text: str, *answers: str) -> str:
    """*text* typed once into *front* (a Stage 9 driver), *answers* given to the CLI's questions;
    what the front end printed (CLI) or posted (GUI) for it."""
    if front.name == "cli":
        active = front.session.has_active_job()
        from services.llm_orchestrator import recognize_intent, split_commands

        [segment] = split_commands(text, llm_client=None, job_active=active)
        intent = recognize_intent(segment, llm_client=None, job_active=active)
        return front.dispatch(intent, segment, *answers)[1]

    from ui.core import chat as gui_chat

    before = len(front.state.messages)
    gui_chat.submit(front.state, text, front.output_base, lambda: harness.bridge(front.tools),
                    run_save=lambda intent: front.save(intent.get("name") or "trial"),
                    run_docking=lambda: front.rerun())
    return "\n".join(str(m["content"]) for m in front.state.messages[before:])


def runs(job_dir: Path) -> List[Dict[str, Any]]:
    """The Job's recorded runs, oldest first."""
    return WorkflowStateManager(Path(job_dir)).list_runs()


def opened(kind: str, job_dir: Path, monkeypatch, tools: Optional[FakeTools] = None):
    """A *kind* (`cli`, `gui`) Session opened on the Job in *job_dir*, with Tool services of its
    own (*tools*, or new ones), as another process or browser tab opens it."""
    driver = DRIVERS[kind](Path(job_dir).parent, monkeypatch, tools=tools or FakeTools())
    driver.open(Path(job_dir))
    return driver


def copy_job(job_dir: Path, root: Path) -> Path:
    """A copy of the Job folder under *root*, so one Job state can be given to both front ends."""
    target = Path(root) / Path(job_dir).name
    shutil.copytree(job_dir, target)
    return target


def job_ran(root: Path, steps: Sequence[str], how: str = "completed", tools: Optional[FakeTools] = None) -> Path:
    """A Job under *root* (Parameters `PARAMS`) whose first run was asked for *steps* and ended
    *how* (`session_driver.ending`), run by the real orchestrator; its folder. A run interrupted
    by Ctrl+C leaves the Job as the interrupted process left it."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    tools = tools or FakeTools()
    sm = WorkflowStateManager(root / JOB_ID)
    workflow = WorkflowParser().validate_workflow({"services": list(steps), "parameters": dict(PARAMS)})
    sm.save_parameters_checkpoint(workflow["parameters"], source="initial_parse")
    try:
        with ending(tools, how):
            make_orchestrator(root, tools).execute_workflow(
                {"services": list(steps), "parameters": workflow["parameters"]}, job_id=JOB_ID, state_manager=sm)
    except KeyboardInterrupt:
        pass
    return root / JOB_ID


def wait_for(predicate: Callable[[], bool], timeout: float = 60.0, what: str = "condition") -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError(f"{what} not met in {timeout} s")
        time.sleep(0.05)


def in_another_thread(action: Callable[[], Any]) -> Any:
    """*action*'s value, computed in a thread of its own (joined); its exception is raised here."""
    box: Dict[str, Any] = {}

    def run() -> None:
        try:
            box["value"] = action()
        except BaseException as exc:  # handed back to the test's thread
            box["error"] = exc

    thread = threading.Thread(target=run)
    thread.start()
    thread.join(120)
    assert not thread.is_alive(), "the other Session did not finish in 120 s"
    if "error" in box:
        raise box["error"]
    return box["value"]


def gui_run_attempt(gui) -> str:
    """Run Docking on *gui*'s page and, when it stages a plan, Confirm redock, its run on the real
    `OrchestratorBridge` over *gui*'s Tool services, waited for and collected as the page's timer
    does. Returns everything the page showed: the inline errors and the chat replies."""
    from ui.core import run_control

    before = len(gui.state.messages)
    shown: List[str] = []

    def factory():
        return harness.bridge(gui.tools)

    outcome = run_control.run_docking(gui.state, gui.output_base, factory)
    shown.append(outcome.error or "")
    if gui.state.pending_rerun:
        outcome = run_control.confirm_redock(gui.state, gui.output_base, factory)
        shown.append(outcome.error or "")
        bridge = gui.state.bridge
        if bridge is not None:
            wait_for(lambda: not bridge.is_running(), 60.0, "the GUI's run to end")
            run_control.process_docking_bridge(gui.state)
    shown += [str(m["content"]) for m in gui.state.messages[before:]]
    return "\n".join(shown)


def attempt_run(front) -> str:
    """A run asked for in *front* the way its user asks: the CLI's `rerun`, confirmed; the GUI's
    Run Docking then Confirm redock (on the real bridge). What the front end showed."""
    if front.name == "cli":
        return say(front, "rerun", "y")
    return gui_run_attempt(front)


# ---------------------------------------------------------------------------
# Reading the source
# ---------------------------------------------------------------------------

def tree(path: Path) -> ast.Module:
    return ast.parse(Path(path).read_text(encoding="utf-8"))


def rel(path: Path) -> str:
    return Path(path).relative_to(REPO).as_posix()


def docstring_nodes(module: ast.Module) -> set:
    """The ids of the docstring constants of *module*, its classes and functions."""
    found = set()
    for node in ast.walk(module):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                found.add(id(first.value))
    return found


def string_constants(path: Path) -> List[ast.Constant]:
    """The string constants of *path*'s code, docstrings left out."""
    module = tree(path)
    skip = docstring_nodes(module)
    return [n for n in ast.walk(module)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip]


def product_files() -> List[Path]:
    """The product's Python: the top-level modules and the product packages (no tests)."""
    roots = ("common", "services", "ui", "ui_nice")
    top = [p for p in sorted(REPO.glob("*.py")) if p.name != "conftest.py"]
    return [*top, *(p for r in roots for p in sorted((REPO / r).rglob("*.py")))]
