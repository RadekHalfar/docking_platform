"""Shared helpers of the Stage 12 acceptance checks (not a test module). The scripted CLI is Stage 11's
(`tests/acceptance/11/stage11_support.py`); the fake Tool services and the Session drivers are Stage 9's.
The CLI's `main()` builds its orchestrator on the fake Tool services through `harness.cli_tools`
(inside `run_cli`); nothing here patches the orchestrator's Tool calls."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "acceptance" / "11"))

from stage11_support import (  # noqa: E402,F401
    LLM_ENV,
    PARAMETERS,
    REQUEST,
    STEPS,
    add_provider,
    fake_client,
    run_cli,
)

PROTEIN_FILE = REPO / "tests" / "fixtures" / "mini_protein.pdb"
LIGAND_FILE = REPO / "tests" / "fixtures" / "benzene.sdf"
FAILED = "❌ Failed to process workflow: "
BOX = {"center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}
#: `REQUEST` with `BOX` (which is also `PARAMETERS`' box) typed into it. An LLM reply keeps a box
#: number only when the user's text holds it, sign included, so every fixture below whose fake reply
#: carries `BOX` or `PARAMETERS` is asked with this text, and the box it answers is the user's own
#: (amended 2026-12-24).
BOXED_REQUEST = f"{REQUEST} with center 1 2 3 and box 20 20 20"


def workflow_reply(services=tuple(STEPS), **parameters) -> str:
    """An LLM's reply to a request."""
    return json.dumps({"services": list(services), "parameters": parameters})


def updates_reply(**updates) -> str:
    """An LLM's reply to a Session command or a clarification answer."""
    return json.dumps({"parameter_updates": updates})


def cli(monkeypatch, out: Path, *args, replies=(), answers=(), asked=None):
    """The CLI's `main()` with an LLM that gives *replies* and fake Tool services (Stage 9's `FakeTools`,
    in the tool-call port's shape, wired by `harness.cli_tools` inside `run_cli`):
    ``(exit code, LLM client, Tool services)``."""
    from session_driver import FakeTools

    tools, client = FakeTools(), fake_client(*replies)
    add_provider(monkeypatch, client)
    code = run_cli(monkeypatch, out, "--llm-provider", "fake", "--llm-model", "m", *args, answers=answers, asked=asked,
                   tools=tools)
    return code, client, tools


def complaints(out: str) -> list[str]:
    return [line for line in out.splitlines() if line.startswith("❌")]


def job_folders(out: Path) -> list[Path]:
    return sorted(p for p in out.iterdir() if p.is_dir()) if out.exists() else []


def saved_parameters(out: Path) -> dict:
    """The latest Parameters of the only Job under *out*."""
    from services.llm_orchestrator import WorkflowStateManager

    [job] = job_folders(out)
    return WorkflowStateManager.open_existing(job).load_latest_parameters()


def sources(parameters: dict) -> dict:
    """The source Parameters that are set."""
    keys = ("protein_id", "protein_file", "ligand_ids", "ligand_files", "ligand_folder")
    return {k: parameters[k] for k in keys if parameters.get(k)}


def gui_state(**form):
    """A fresh GUI client with a filled Docking box."""
    from ui.core.form import BOX_FORM_KEYS
    from ui.core.state import GuiSession
    from ui.worker_cap import WorkerCap

    state = GuiSession(worker_cap=WorkerCap(10, "compose"))
    state.form.update(zip(BOX_FORM_KEYS, map(str, [*BOX["center"], *BOX["box_size"]]), strict=True))
    state.form.update(form)
    return state


def chat(state, client, message: str) -> str:
    """One chat message the LLM parses, as the chat drawer handles it; returns the reply."""
    from ui.core import chat as core

    try:
        parsed, named = core.parse_message(client, message, state.parser.parsed_workflow)
        core.apply_parsed_message(state, parsed, named)
    except Exception as exc:  # the drawer's own boundary
        core.parse_failed(state, exc)
    return state.messages[-1]["content"]
