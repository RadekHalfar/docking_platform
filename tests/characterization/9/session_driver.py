"""One driver per front end for the Session checks of Stage 9 (not a test module).

`CliDriver` drives `nlp_orchestrator._dispatch_intent` with a scripted `input()`; `GuiDriver`
drives `ui/core` with a plain `GuiSession`. Both offer the same commands (`change`, `rerun`,
`undo`, `save`), so one table of Session checks runs against both. Every run is a real
`WorkflowOrchestrator.execute_workflow` on a temp Job folder, the orchestrator built by
`harness.orchestrator` on `FakeTools` (the tool-call port's shape: `call(service, tool, arguments,
*, timeout=300)` and `healthy()`), so nothing here constructs or patches the orchestrator's Tool
calls itself.

`keep_record=False` removes `run_record.json` after each run, which makes the Job one written
before the run record existed.

`CliDriver.change` scripts the LLM's reply (`FakeLLMClient`) instead of patching the reader the
CLI calls, so the driver does not name that reader (`/amend-acceptance 9`, 2026-12-24: Stage 23
retargets `extract_updates_from_command_with_llm` to `read_change`, whose signature and result
differ). Its command text names every value it asks for.
"""

from __future__ import annotations

import contextlib
import io
import json
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from unittest.mock import Mock

import nlp_orchestrator as cli
from services.llm_orchestrator import InteractiveSession, WorkflowParser, WorkflowStateManager
from services.llm_orchestrator.llm_base import BaseLLMClient
from services.llm_orchestrator.llm_fake import FakeLLMClient
from services.llm_orchestrator.orchestrator import VERBOSITY_LOW, WorkflowOrchestrator
from services.llm_orchestrator.workflow_definition import WORKFLOW_STEPS
from tests import harness
from ui.core import run_control, save_results, sessions
from ui.core.form import BOX_FORM_KEYS
from ui.core.state import GuiSession
from ui.worker_cap import WorkerCap

ALL_STEPS: List[str] = list(WORKFLOW_STEPS)
JOB_ID = "job_20261207_000001_sess09"
PARAMS: Dict[str, Any] = {
    "protein_id": "6LU7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0],
}
RECORD = "run_record.json"


class FakeTools:
    """The four tool services, played in memory, in the tool-call port's shape: plays each Tool
    and writes the files it writes. ``calls`` lists the Tool names called, in order.

    ``hooks[tool]`` is called (no arguments) before that tool answers and may raise: a
    RuntimeError fails the run, a KeyboardInterrupt interrupts it. ``stop_dock`` makes the dock
    report that it was stopped, which ends the run `cancelled`."""

    def __init__(self):
        self.calls: List[str] = []
        self.hooks: Dict[str, Callable[[], None]] = {}
        self.stop_dock = False

    def call(self, service: str, tool: str, arguments: Dict[str, Any], *, timeout: float = 300) -> Dict[str, Any]:
        return self._play(tool, arguments)

    def healthy(self) -> Dict[str, bool]:
        return {name: True for name in harness.SERVICE_NAMES}

    def __call__(self, _url, tool, arguments, **_kwargs):
        # The old `call_mcp_tool(service_url, tool_name, arguments, ...)` signature, kept only for
        # Stage 11 (`test_stage11_swap_and_source`) and Stage 12 (`stage12_support`), which patch
        # `WorkflowOrchestrator.call_mcp_tool` to call it, until their own amendments; same play.
        return self._play(tool, arguments)

    def _play(self, tool: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        self.calls.append(tool)
        if tool in self.hooks:
            self.hooks[tool]()
        return getattr(self, "_" + tool)(arguments)

    def _search_ligands(self, _a):
        return {"candidates": [{"component_id": "HEM", "name": "HEME", "score": 1.0}]}

    def _download_structures(self, a):
        folder = Path(a["save_dir"])
        folder.mkdir(parents=True, exist_ok=True)
        protein = None
        if a.get("protein_id"):
            protein = folder / f"{a['protein_id']}.pdb"
            protein.write_text(f"PROTEIN {a['protein_id']}\n")
        ligands = [folder / f"{lid}.sdf" for lid in a.get("ligand_ids") or []]
        for ligand in ligands:
            ligand.write_text(f"LIGAND {ligand.stem}\n")
        return {"protein_path": protein and protein.as_posix(), "ligand_paths": [p.as_posix() for p in ligands],
                "failed_ligands": [], "name_resolutions": [], "status": "ok"}

    def _prepare(self, paths, out, key):
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        prepared = []
        for path in paths:
            stem = Path(path).stem
            for name in (f"{stem}.pdbqt", f"{stem}_prepared.pdb"):
                (out / name).write_text("X\n")
            prepared.append({"id": stem, "input_path": path, "pdbqt_path": (out / f"{stem}.pdbqt").as_posix(),
                             "pdb_path": (out / f"{stem}_prepared.pdb").as_posix(), "preparation_version": 2})
        return {key: prepared, "errors": [], "total": len(prepared), "successful": len(prepared), "failed": 0,
                "status": "ok", "preparation_version": 2}

    def _prepare_ligands(self, a):
        return self._prepare(a["ligand_paths"], a["output_dir"], "prepared_ligands")

    def _prepare_proteins(self, a):
        return self._prepare(a["protein_paths"], a["output_dir"], "prepared_proteins")

    def _run_docking(self, a):
        if self.stop_dock:
            return {"status": "stopped", "stopped": True, "results": [], "errors": [], "failed_ligands": [],
                    "total": 1, "successful": 0, "failed": 0, "skipped": 1}
        out = Path(a["output_dir"])
        results = []
        for path in a["ligand_paths"]:
            pose = out / f"{Path(path).stem}_out.pdbqt"
            pose.write_text("MODEL 1\n")
            results.append({"ligand_id": Path(path).stem, "ligand_path": path, "output_path": pose.as_posix(),
                            "best_affinity": -7.0, "modes": [{"mode": 1, "affinity": -7.0}]})
        return {"status": "ok", "stopped": False, "results": results, "errors": [], "failed_ligands": [],
                "total": len(results), "successful": len(results), "failed": 0, "skipped": 0}

    def _convert_docked_poses(self, a):
        return {"converted": [{"ligand_id": r["ligand_id"], "sdf_path": "/x.sdf"} for r in a["pose_results"]],
                "errors": [], "status": "ok"}


@contextlib.contextmanager
def ending(tools: FakeTools, how: str):
    """Runs inside end *how*: ``completed``, ``failed`` (the dock call raises), ``cancelled`` (the
    dock is stopped), ``interrupted`` (Ctrl+C during the dock), or ``failed:<tool>`` /
    ``interrupted:<tool>`` for another tool."""
    kind, _, tool = how.partition(":")

    def raise_(exc):
        raise exc

    saved, saved_stop = dict(tools.hooks), tools.stop_dock
    if kind == "failed":
        tools.hooks[tool or "run_docking"] = lambda: raise_(RuntimeError("the tool service is down"))
    elif kind == "interrupted":
        tools.hooks[tool or "run_docking"] = lambda: raise_(KeyboardInterrupt())
    elif kind == "cancelled":
        tools.stop_dock = True
    else:
        assert how == "completed", how
    try:
        yield
    finally:
        tools.hooks, tools.stop_dock = saved, saved_stop


def change_command(updates: Dict[str, Any]) -> str:
    """The `set ...` command text for *updates*: it names every value, so a reader that keeps a
    box number only when the user's text holds it, sign included, keeps these (Stage 23's R9-14
    rule)."""
    def shown(value: Any) -> str:
        if isinstance(value, (list, tuple)):
            return " ".join(str(item) for item in value)
        return str(value)

    if not updates:
        return "set nothing"
    return "set " + ", ".join(f"{key} to {shown(value)}" for key, value in updates.items())


def make_orchestrator(output_base: Path, tools: FakeTools) -> WorkflowOrchestrator:
    """The real orchestrator on *output_base* whose Tool calls go to *tools* (`harness.orchestrator`)."""
    return harness.orchestrator(Path(output_base), tools, verbosity=VERBOSITY_LOW, on_message=lambda _m: None)


class _Driver:
    """What both drivers share. ``planned`` holds the Steps of every run started, in order."""

    name: str

    def __init__(self, output_base: Path, monkeypatch, keep_record: bool = True, tools: Optional[FakeTools] = None):
        self.output_base = Path(output_base)
        self.output_base.mkdir(parents=True, exist_ok=True)
        self.monkeypatch = monkeypatch
        self.keep_record = keep_record
        self.tools = tools or FakeTools()
        self.planned: List[List[str]] = []

    @property
    def session(self) -> InteractiveSession:
        raise NotImplementedError

    @property
    def sm(self) -> WorkflowStateManager:
        return self.session.state_manager

    @property
    def job_dir(self) -> Path:
        return Path(self.sm.job_dir)

    @property
    def pending(self) -> set:
        return set(self.session.pending_changed_params)

    def saved(self) -> List[str]:
        folder = self.job_dir / "saved_results"
        return sorted(p.name for p in folder.iterdir()) if folder.exists() else []

    def save(self, name: str = "trial"):
        """``(saved, text)``. The text is printed, so a failing check shows it."""
        saved, text = self._save(name)
        print(f"[{self.name} save {name}] {saved}: {text}")
        return saved, text

    def another(self, job_dir: Optional[Path] = None) -> "_Driver":
        """A second Session of the same front end on the same Job (or on the Job in *job_dir*),
        as another process or browser tab opens it."""
        job_dir = Path(job_dir or self.job_dir)
        other = type(self)(job_dir.parent, self.monkeypatch, self.keep_record, self.tools)
        other.open(job_dir)
        return other

    def _run(self, workflow, job_id, state_manager, **kwargs):
        self.planned.append(list(workflow["services"]))
        result = make_orchestrator(self.output_base, self.tools).execute_workflow(
            workflow, job_id=job_id, state_manager=state_manager, **kwargs)
        if not self.keep_record:
            (Path(state_manager.job_dir) / RECORD).unlink(missing_ok=True)
        return result


class CliDriver(_Driver):
    name = "cli"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._session = InteractiveSession()
        # The LLM client `dispatch` hands the CLI: a scripted one while `change` runs, a Mock
        # otherwise (the commands the other methods send ask the LLM nothing).
        self._llm: Optional[BaseLLMClient] = None
        self.orchestrator = make_orchestrator(self.output_base, self.tools)
        self.orchestrator.execute_workflow = (
            lambda workflow, job_id=None, state_manager=None: self._run(workflow, job_id, state_manager))

    @property
    def session(self):
        return self._session

    def start(self, how: str = "completed") -> None:
        """The Job's first run, of every Step."""
        sm = WorkflowStateManager(self.output_base / JOB_ID)
        workflow = WorkflowParser().validate_workflow({"services": ALL_STEPS, "parameters": dict(PARAMS)})
        sm.save_parameters_checkpoint(workflow["parameters"], source="initial_parse")
        with ending(self.tools, how):
            result = self._run({"services": ALL_STEPS, "parameters": workflow["parameters"]}, JOB_ID, sm)
        self._session.activate(JOB_ID, sm, last_results=result)

    def open(self, job_dir: Path) -> None:
        self._session.activate(job_dir.name, WorkflowStateManager(job_dir),
                               last_results=sessions.load_workflow_results(job_dir.parent, job_dir.name))

    def dispatch(self, intent: dict, text: str, *answers):
        """``(the dispatch's value, what it printed)``; a question beyond *answers* fails."""
        left = list(answers)

        def fake_input(prompt=""):
            assert left, f"unexpected question: {prompt!r}"
            return left.pop(0)

        self.monkeypatch.setattr("builtins.input", fake_input)
        out = io.StringIO()
        llm_client = self._llm if self._llm is not None else Mock()
        with contextlib.redirect_stdout(out):
            value = cli._dispatch_intent(intent, text, llm_client, self.orchestrator, WorkflowParser(), self._session,
                                         cli.CLARIFICATION_MODE_HYBRID, None, None, None)
        return value, out.getvalue()

    def chain(self, *segments) -> str:
        """A chained command, every question answered yes; returns what it printed."""
        self.monkeypatch.setattr("builtins.input", lambda _prompt="": "y")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli._run_command_chain(list(segments), Mock(), self.orchestrator, WorkflowParser(), self._session,
                                   cli.CLARIFICATION_MODE_HYBRID, None, None, None)
        return out.getvalue()

    def change(self, **updates) -> None:
        """Change Parameters without running them: the `set ...` command, with the LLM's reply
        scripted to *updates* and a command text that names every value (see the module
        docstring), so the driver works whichever reader the CLI calls."""
        self._llm = FakeLLMClient([json.dumps({"parameter_updates": dict(updates)})])
        try:
            value, _out = self.dispatch({"intent": "update_parameters", "name": None}, change_command(updates))
        finally:
            self._llm = None
        assert value is True

    def rerun(self, how: str = "completed") -> Optional[List[str]]:
        """`rerun`, confirmed: the Steps it was given to run, None when nothing was planned."""
        before = len(self.planned)
        with ending(self.tools, how):
            self.dispatch({"intent": "rerun_steps", "name": None}, "rerun", "y")
        return self.planned[-1] if len(self.planned) > before else None

    def decline(self) -> None:
        value, _out = self.dispatch({"intent": "rerun_steps", "name": None}, "rerun", "n")
        assert value is False

    def undo(self, revision: int) -> str:
        return self.dispatch({"intent": "undo_revision", "name": str(revision)}, f"undo {revision}")[1]

    def _save(self, name: str):
        return self.dispatch({"intent": "save_results", "name": name, "scope": "all"}, f"save results as {name}")


class _InlineBridge:
    """An `OrchestratorBridge` that runs the Workflow inside `start_workflow`."""

    def __init__(self, driver: "GuiDriver"):
        self._driver = driver
        self._result = None

    def start_workflow(self, workflow, job_id, _output_base, job_name="", state_manager=None):
        self._result = self._driver._run(workflow, job_id, state_manager, job_name=job_name,
                                         cancel_event=threading.Event())

    def is_running(self):
        return False

    def request_stop(self):
        pass

    def stop_requested(self):
        return False

    def get_log_lines(self):
        return []

    def get_result(self):
        return self._result

    def get_error(self):
        return None


class GuiDriver(_Driver):
    name = "gui"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.state = GuiSession(worker_cap=WorkerCap(10, "compose"))

    @property
    def session(self):
        return self.state.interactive_session

    @property
    def reply(self) -> str:
        return self.state.messages[-1]["content"]

    def _fill(self, updates: Dict[str, Any]) -> None:
        for key, value in updates.items():
            if key == "ligand_ids":
                self.state.form["param_ligand_ids_text"] = ", ".join(value)
            elif key == "center":
                self.state.form.update(zip(BOX_FORM_KEYS[:3], map(str, value), strict=True))
            elif key == "box_size":
                self.state.form.update(zip(BOX_FORM_KEYS[3:], map(str, value), strict=True))
            else:
                assert f"param_{key}" in self.state.form, key
                self.state.form[f"param_{key}"] = str(value)

    def start(self, how: str = "completed") -> None:
        """Run Docking: the Job's first run, of every Step."""
        self.state.form["input_mode"] = "rcsb"
        self._fill(PARAMS)
        with ending(self.tools, how):
            outcome = run_control.run_docking(self.state, self.output_base, lambda: _InlineBridge(self))
        assert outcome.error is None and self.planned == [ALL_STEPS], (outcome, self.reply)
        run_control.process_docking_bridge(self.state)

    def open(self, job_dir: Path) -> None:
        """Load."""
        loaded = sessions.resume_session(
            self.state, {"job_id": job_dir.name, "job_dir": str(job_dir), "job_name": ""}, job_dir.parent)
        assert loaded is True

    def plan(self) -> Optional[List[str]]:
        """Run Docking on the active Session: the staged plan's Steps, None when none is staged."""
        outcome = run_control.run_docking(self.state, self.output_base, lambda: _InlineBridge(self))
        assert outcome.error is None, outcome
        return self.state.pending_rerun and self.state.pending_rerun["steps"]

    def change(self, **updates) -> None:
        """Change Parameters without running them: edit the form, Run Docking, Cancel the plan."""
        self._fill(updates)
        self.plan()
        run_control.cancel_redock(self.state)

    def rerun(self, how: str = "completed") -> Optional[List[str]]:
        """Run Docking, Confirm redock: the plan's Steps, None when nothing was planned."""
        steps = self.plan()
        if steps is None:
            return None
        with ending(self.tools, how):
            outcome = run_control.confirm_redock(self.state, self.output_base, lambda: _InlineBridge(self))
        assert outcome.error is None, outcome
        run_control.process_docking_bridge(self.state)
        assert self.planned[-1] == steps
        return steps

    def decline(self) -> None:
        assert self.plan() is not None
        run_control.cancel_redock(self.state)

    def undo(self, revision: int) -> str:
        return sessions.undo_to_revision(self.state, revision)

    def _save(self, name: str):
        reply, job = save_results.plan_save(self.state, self.output_base, name, "all")
        if job is None:
            return False, reply
        result = save_results.write_bundle(job)
        return result["success"], save_results.finish_save(self.state, job, result)


DRIVERS = {"cli": CliDriver, "gui": GuiDriver}
