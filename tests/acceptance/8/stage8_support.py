"""Shared stand-ins for the Stage 8 acceptance checks (not a test module).

The seams are the ones the stage design names ("Test seams"): the CLI's functions with an
in-process orchestrator whose Workflow runs are scripted, a temp Job folder and a scripted
`input()`; `main()` in-process with `sys.argv`; `ui/core` with a plain `GuiSession`. Job folders
are real `WorkflowStateManager` folders under a tmp `output_base`. A parameter change is typed as
a command and answered by a scripted LLM (`updates_client`), so no check names the reader.

`FakeOrchestrator` is the real orchestrator, built by `harness.orchestrator` on a Tool fake
(`harness.fake_tools`) that answers the ligand search, with only `execute_workflow` played in
memory: every other attribute the CLI reaches (its Tool calls among them) is the real
orchestrator's, so the checks neither name nor patch the orchestrator's tool-call method.
`FakeOrchestrator.execute_workflow` does what the real one does to the Job folder: one state
checkpoint per Step that ran, and `workflow_results.json` merged with the one already there
(Steps this call ran replace their entries; Steps it was asked to run but did not finish are no
longer executed). It returns the merged result, as the real one does.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import Mock

import nlp_orchestrator as cli
from services.llm_orchestrator import InteractiveSession, WorkflowParser, WorkflowStateManager
from services.llm_orchestrator.llm_fake import FakeLLMClient
from services.llm_orchestrator.workflow_definition import WORKFLOW_STEPS
from tests import harness

REPO = Path(__file__).resolve().parents[3]
PARAMS: Dict[str, Any] = {
    "protein_id": "6lu7",
    "ligand_ids": ["ATP"],
    "center": [1.0, 2.0, 3.0],
    "box_size": [20.0, 20.0, 20.0],
}
SERVICES: List[str] = list(WORKFLOW_STEPS)
PROMPT_NO_JOB = "🧬 > "


def prompt_for(job_id: str) -> str:
    return f"🧬 [{job_id}] > "


# ---------------------------------------------------------------------------
# Scripted input(): an exhausted script fails the test instead of hanging it. (The interactive
# loop catches Exception and re-prompts; a BaseException it does not catch.)
# ---------------------------------------------------------------------------

class OutOfAnswers(BaseException):
    pass


def script(monkeypatch, *answers) -> List[str]:
    """Feed *answers* to input(); exception instances in the list are raised. Returns the prompts."""
    pending = list(answers)
    prompts: List[str] = []

    def fake_input(prompt=""):
        prompts.append(prompt)
        if not pending:
            raise OutOfAnswers(f"input() called after {len(prompts) - 1} answers: {prompt!r}")
        answer = pending.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr("builtins.input", fake_input)
    return prompts


# ---------------------------------------------------------------------------
# The orchestrator
# ---------------------------------------------------------------------------

class FakeOrchestrator:
    """``execute_workflow`` ends each call with the next scripted ending.

    An ending is a status, or ``(status, steps_that_ran)``. Defaults: ``completed`` runs every
    Step asked for; ``failed`` runs none (the download fails); ``cancelled`` runs every Step
    before ``dock`` (a stopped dock). ``candidates`` maps a lower-case ligand search to its
    RCSB candidates: the Tool fake's ``search_ligands`` answers from it (read at call time) and
    records the searched name in ``searches``; any other Tool is refused by the fake.

    Everything but ``execute_workflow`` and the attributes set here is the real orchestrator's
    (``harness.orchestrator(output_base, tools)``), so the CLI's ligand search goes through the
    orchestrator's own tool call to ``tools``.
    """

    def __init__(self, output_base: Path, *endings, candidates: Optional[dict] = None):
        self.output_base = Path(output_base)
        self.endings = list(endings)
        self.candidates = candidates or {}
        self.runs: List[dict] = []
        self.searches: List[str] = []
        self.tools = harness.fake_tools({"search_ligands": self._search_ligands})
        self._real = harness.orchestrator(self.output_base, self.tools)

    def __getattr__(self, name):
        if name == "_real":  # not built yet
            raise AttributeError(name)
        return getattr(self._real, name)

    def _search_ligands(self, arguments: dict) -> dict:
        self.searches.append(arguments["name"])
        return {"candidates": copy.deepcopy(self.candidates.get(arguments["name"].lower(), []))}

    def execute_workflow(self, workflow, job_id=None, state_manager=None):
        assert self.endings, "execute_workflow called more often than scripted"
        ending = self.endings.pop(0)
        status, ran_count = ending if isinstance(ending, tuple) else (ending, None)
        asked = [s for s in WORKFLOW_STEPS if s in workflow["services"]]
        if ran_count is None:
            if status == "completed":
                ran_count = len(asked)
            elif status == "cancelled":
                ran_count = len([s for s in asked if WORKFLOW_STEPS.index(s) < WORKFLOW_STEPS.index("dock")])
            else:
                ran_count = 0
        ran = asked[:ran_count]
        self.runs.append({"workflow": copy.deepcopy(workflow), "job_id": job_id})

        job_dir = state_manager.job_dir if state_manager is not None else self.output_base / job_id
        for step in ran:
            state_manager.save_execution_state_checkpoint({f"{step}_output": f"/out/{step}"}, step=step)
        errors = {
            "completed": [],
            "failed": ["Failed to download the protein from RCSB"],
            "cancelled": ["Workflow cancelled by user request"],
        }[status]
        result = {
            "job_id": job_id,
            "status": status,
            "services_executed": list(ran),
            "results": {step: {"success": True} for step in ran},
            "errors": list(errors),
        }
        results_file = Path(job_dir) / "workflow_results.json"
        if results_file.exists():
            existing = json.loads(results_file.read_text(encoding="utf-8"))
            merged = dict(existing.get("results", {}))
            merged.update(result["results"])
            for step in set(asked) - set(ran):
                merged.pop(step, None)
            before = set(existing.get("services_executed", [])) - set(asked)
            result["results"] = merged
            result["services_executed"] = [s for s in WORKFLOW_STEPS if s in ran or s in before]
        results_file.write_text(json.dumps(result), encoding="utf-8")
        return copy.deepcopy(result)


# ---------------------------------------------------------------------------
# Sessions and Jobs
# ---------------------------------------------------------------------------

def completed_job(output_base: Path, job_id: str, params: Optional[dict] = None):
    """A Session on a Job whose first run completed: ``(session, state_manager, orchestrator)``.

    The orchestrator has no endings left; append to ``orchestrator.endings`` for later runs."""
    params = dict(params or PARAMS)
    sm = WorkflowStateManager(Path(output_base) / job_id)
    validated = WorkflowParser().validate_workflow({"services": list(SERVICES), "parameters": params})
    sm.save_parameters_checkpoint(validated["parameters"], source="initial_parse")
    orchestrator = FakeOrchestrator(output_base, "completed")
    results = orchestrator.execute_workflow(
        {"services": list(SERVICES), "parameters": validated["parameters"]}, job_id=job_id, state_manager=sm
    )
    session = InteractiveSession()
    session.activate(job_id, sm, last_results=results)
    return session, sm, orchestrator


def dispatch(intent: Optional[dict], text: str, session, orchestrator, llm_client=None,
             clarification_mode: Optional[str] = None):
    return cli._dispatch_intent(
        intent, text, llm_client or Mock(), orchestrator, WorkflowParser(), session,
        clarification_mode or cli.CLARIFICATION_MODE_HYBRID, None, None, None,
    )


def updates_client(**updates) -> FakeLLMClient:
    """An LLM whose one reply holds *updates*, for the CLI's reader of a parameter change.

    The checks script the LLM instead of replacing the reader: the reader's name and signature are
    the Session module's business (Stage 23 retargets
    ``extract_updates_from_command_with_llm`` to ``read_change(user_input, *, llm, current)``),
    while what a user types and what the provider answers are the interface these checks drive.
    """
    return FakeLLMClient([json.dumps({"parameter_updates": dict(updates)})])


def set_protein(session, orchestrator, protein: str = "9ZZX") -> bool:
    """``set protein to <protein>`` through the dispatch, the change read from a scripted reply."""
    return dispatch({"intent": "update_parameters", "name": None}, f"set protein to {protein}", session,
                    orchestrator, llm_client=updates_client(protein_id=protein))


def parse_as(monkeypatch, by_text: Dict[str, dict]) -> None:
    """Fake ``parse_workflow_with_llm``: the parsed Workflow for each request text."""
    def fake_parse(_llm, text):
        for key, parsed in by_text.items():
            if key in text:
                return copy.deepcopy(parsed)
        raise AssertionError(f"no parse scripted for {text!r}")

    monkeypatch.setattr(cli, "parse_workflow_with_llm", fake_parse)


def full_request(**overrides) -> dict:
    params = dict(PARAMS)
    params.update(overrides)
    return {"services": list(SERVICES), "parameters": params}


def job_dirs(output_base: Path) -> List[str]:
    base = Path(output_base)
    return sorted(p.name for p in base.iterdir() if p.is_dir()) if base.exists() else []


def folder_snapshot(folder: Path) -> Dict[str, bytes]:
    """Every file under *folder* with its bytes (directories as ``b"<dir>"``)."""
    folder = Path(folder)
    return {
        str(p.relative_to(folder)).replace("\\", "/"): (p.read_bytes() if p.is_file() else b"<dir>")
        for p in sorted(folder.rglob("*"))
    }
