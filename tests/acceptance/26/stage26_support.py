"""Shared helpers of the Stage 26 acceptance checks (not a test module).

The scripted CLI is Stage 12's (`tests/acceptance/12/stage12_support.py`): `main()` with a
`FakeLLMClient` fed the replies, its Tool services wired through `harness.cli_tools`, and every
question it asks recorded. Those helpers are loaded by name once this folder is on the path
(`importlib`), so every import statement here stays at the top of the file. The recorded Intent
table is characterisation 20's (`tests/characterization/20/intent_table.json`), read here as data.

Nothing here asserts: the checks do.
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

from services.llm_orchestrator.llm_base import LLMTransportError

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "acceptance" / "12"))

_stage12 = importlib.import_module("stage12_support")

#: Stage 12's scripted CLI and its readers, passed on to the checks.
cli = _stage12.cli
job_folders = _stage12.job_folders
saved_parameters = _stage12.saved_parameters
updates_reply = _stage12.updates_reply
workflow_reply = _stage12.workflow_reply

#: An LLM that cannot word a follow-up question, so the clarification loop falls back to its own
#: wording: the questions the checks read are the deterministic ones ("docking box center",
#: "docking box size", "protein PDB ID").
DOWN = LLMTransportError("no wording")
#: Replies for calls a check does not script. Each ends in a fallback or in "I could not extract a
#: valid value", never in a parameter value, so a turn the check did not expect cannot pass by
#: accident.
SPARE = [DOWN] * 8

#: The CLI's refusal of a Session command with no active Job.
NEEDS_JOB = "No active job yet. Start a workflow first."
#: The confirmation that follows a parsed request: reaching it means a Job was started.
EXECUTE_PROMPT = "Execute this workflow?"

#: The recorded message -> (Intent, reply kind) table of both front ends (characterisation 20).
INTENT_TABLE = json.loads(
    (REPO / "tests" / "characterization" / "20" / "intent_table.json").read_text(encoding="utf-8"))


def row_id(row) -> str:
    """The id characterisation 20 gives a recorded row."""
    return f"{row['message']}|{'job' if row['job_active'] else 'no job'}"
