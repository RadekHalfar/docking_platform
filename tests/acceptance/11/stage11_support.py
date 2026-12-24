"""Shared helpers of the Stage 11 acceptance checks (not a test module). The scripted HTTP is the port
contract suite's (`tests/contract/11/llm_wire.py`); the fake Tool services are Stage 9's
(`session_driver.FakeTools`) or `harness.fake_tools()`, and the CLI's `main()` builds its
orchestrator on them through `harness.cli_tools`."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "contract" / "11"))
sys.path.insert(0, str(REPO / "tests" / "characterization" / "9"))

from llm_wire import (  # noqa: E402,F401
    ANTHROPIC,
    FIVE,
    KEY,
    MODEL,
    OLLAMA,
    OPENAI,
    OPENAI_COMPATIBLE,
    PULLED,
    SAID,
    URL,
    Answer,
    error,
    lines,
    ok,
    status,
    tags,
)

from tests import harness  # noqa: E402

ERRORS = ["LLMTransportError", "LLMAuthError", "LLMRequestError", "LLMResponseError", "LLMEmptyResponseError"]
STEPS = ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"]
PARAMETERS = {"protein_id": "6LU7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}
REQUEST = "Download 6lu7 and ATP, prepare and dock"
#: `REQUEST` with the box of `PARAMETERS` typed in it, as a user who gives one writes it. A reply's
#: `center` or `box_size` is kept only when the request text holds each of its numbers, sign included
#: (Stage 23 EC5), so every check whose reply is `PARSED` sends this text and not `REQUEST`. The
#: numbers are written with commas, which no copy count reads as a ligand ("20 20" would).
BOXED_REQUEST = f"{REQUEST} at center 1, 2, 3 and a box of 20, 20, 20"
PARSED = json.dumps({"services": STEPS, "parameters": PARAMETERS})
LLM_ENV = ("LLM_PROVIDER", "LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY", "LLM_BASE_URL", "CLARIFICATION_MODE")


def fake_client(*replies):
    from services.llm_orchestrator.llm_fake import FakeLLMClient

    return FakeLLMClient(replies)


def add_provider(monkeypatch, client, name="fake") -> list:
    """One registry entry that builds *client*; returns what each build was given."""
    from services.llm_orchestrator.llm_factory import LLM_PROVIDERS, LLMProvider

    built: list = []

    def build(*, endpoint, model, api_key, base_url):
        built.append({"endpoint": endpoint, "model": model, "api_key": api_key, "base_url": base_url})
        return client

    monkeypatch.setitem(LLM_PROVIDERS, name, LLMProvider(label="A fake", takes_api_key=False, build=build))
    return built


def run_cli(monkeypatch, output_dir, *args, answers=(), asked=None, tools=None) -> int:
    """`nlp_orchestrator.main()` with *args*; a question beyond *answers* ends its input. The
    questions are added to *asked*. Its orchestrator's Tool calls go to *tools*
    (`harness.cli_tools`; by default `harness.fake_tools()`, which answers no Tool)."""
    import nlp_orchestrator

    harness.cli_tools(monkeypatch, tools if tools is not None else harness.fake_tools())

    left = list(answers)

    def scripted_input(prompt=""):
        if asked is not None:
            asked.append(prompt)
        if not left:
            raise EOFError
        return left.pop(0)

    for name in LLM_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("builtins.input", scripted_input)
    monkeypatch.setattr("sys.argv", ["nlp_orchestrator.py", "--output-dir", str(output_dir), *args])
    return nlp_orchestrator.main()
