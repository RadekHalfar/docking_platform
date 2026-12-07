"""Stage 11, a swappable provider and what imports what: EC5 (Q4), EC7, EC8, and the two fakes.

    python3 -m pytest tests/acceptance/11/test_stage11_swap_and_source.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import configparser
import dataclasses
import json
import subprocess
import sys

import pytest
from stage11_support import PARAMETERS, PARSED, REPO, REQUEST, STEPS, add_provider, error, fake_client, run_cli

pytestmark = pytest.mark.acceptance


# ---------------------------------------------------------------------------
# EC5: one registry entry is a provider
# ---------------------------------------------------------------------------

def test_a_registry_entry_drives_the_cli_to_a_finished_workflow(monkeypatch, tmp_path, capsys):
    """EC5: "drives the CLI's `main()` from request to finished Workflow (Tool services stubbed)"."""
    from session_driver import FakeTools

    from services.llm_orchestrator import WorkflowOrchestrator

    tools, client = FakeTools(), fake_client(PARSED)
    monkeypatch.setattr(WorkflowOrchestrator, "call_mcp_tool", lambda _self, *args, **kwargs: tools(*args, **kwargs))
    built = add_provider(monkeypatch, client)

    code = run_cli(monkeypatch, tmp_path, "--llm-provider", "fake", "--llm-model", "m", "--llm-endpoint", "http://e",
                   "--llm-api-key", "k", "--llm-base-url", "http://b", REQUEST, answers=["y"])

    assert code == 0, capsys.readouterr().out
    [results] = tmp_path.glob("job_*/workflow_results.json")
    results = json.loads(results.read_text(encoding="utf-8"))
    assert results["status"] == "completed" and results["services_executed"] == STEPS
    assert "run_docking" in tools.calls
    assert built == [{"endpoint": "http://e", "model": "m", "api_key": "k", "base_url": "http://b"}]
    [(prompt, system, temperature)] = client.calls
    assert REQUEST in prompt and system and temperature == 0.1


def test_a_registry_entry_drives_the_guis_chat(monkeypatch):
    """EC5: "and the GUI's `build_llm_client` and `chat.parse_message`"."""
    from ui.core import chat
    from ui.settings import build_llm_client

    client = fake_client(PARSED, '{"services_add": [], "parameters": {"ligand_ids": ["HEM"]}}')
    built = add_provider(monkeypatch, client)
    settings = {"provider": "fake", "endpoint": "http://e", "model": "m", "api_key": "k", "base_url": ""}

    assert build_llm_client(settings) is client
    assert len(built) == 1
    parsed, named = chat.parse_message(client, REQUEST, None)
    assert parsed["parameters"] == PARAMETERS and named == set(PARAMETERS)
    parsed, named = chat.parse_message(client, "use HEM instead", parsed)
    assert parsed["parameters"] == {**PARAMETERS, "ligand_ids": ["HEM"]} and named == {"ligand_ids"}


def test_the_registry():
    """Public interface: the names in the GUI's order, also in the unknown-provider error, and a frozen
    dataclass."""
    from services.llm_orchestrator.llm_factory import KNOWN_PROVIDERS, LLM_PROVIDERS, LLMProvider, create_llm_client

    assert list(LLM_PROVIDERS) == ["ollama", "openai", "anthropic", "metacentrum", "openai_compatible"]
    assert [p.takes_api_key for p in LLM_PROVIDERS.values()] == [False, True, True, True, True]
    assert list(KNOWN_PROVIDERS) == list(LLM_PROVIDERS)
    with pytest.raises(ValueError) as raised:
        create_llm_client("gemini", "http://e", "m")
    assert str(raised.value) == ("Unsupported LLM provider: 'gemini'. Choose from: "
                                 "ollama, openai, anthropic, metacentrum, openai_compatible")
    entry = LLM_PROVIDERS["ollama"]
    assert isinstance(entry, LLMProvider)
    with pytest.raises(dataclasses.FrozenInstanceError):
        entry.label = "x"


def test_the_guis_choices_are_none_plus_the_registry():
    """EC5: "The GUI's provider choices are `none` plus the `LLM_PROVIDERS` entries"."""
    from services.llm_orchestrator.llm_factory import LLM_PROVIDERS
    from ui.core.llm_settings import API_KEY_PROVIDERS, PROVIDER_LABELS

    labels = list(dict(PROVIDER_LABELS).items())
    assert labels[0][0] == "none" and labels[1:] == [(name, p.label) for name, p in LLM_PROVIDERS.items()]
    assert list(API_KEY_PROVIDERS) == [name for name, p in LLM_PROVIDERS.items() if p.takes_api_key]


def _python(program: str) -> str:
    """What *program* prints, in a Python of its own."""
    ran = subprocess.run([sys.executable, "-B", "-c", program], cwd=REPO, capture_output=True, encoding="utf-8",
                         timeout=120)
    assert ran.returncode == 0, ran.stderr
    return ran.stdout


def test_a_new_entry_reaches_the_guis_choices():
    """EC5 (Q4): a config entry is all it takes; nothing in the GUI lists providers by itself."""
    printed = _python(
        "import json\n"
        "from services.llm_orchestrator import llm_factory as f\n"
        "f.LLM_PROVIDERS['fake'] = f.LLMProvider(label='A fake', takes_api_key=True, build=None)\n"
        "from ui.core import llm_settings as s\n"
        "print(json.dumps([s.PROVIDER_LABELS['fake'], 'fake' in s.API_KEY_PROVIDERS]))\n")

    assert json.loads(printed) == ["A fake", True]


# ---------------------------------------------------------------------------
# The fakes
# ---------------------------------------------------------------------------

def test_the_fake_client_replays_records_and_runs_out():
    """Public interface, `FakeLLMClient`. Its replies and errors: the port contract suite."""
    client = fake_client("a", error("LLMAuthError")("no"), "b")

    assert client.generate("p1", system="s", temperature=0.5) == "a"
    with pytest.raises(error("LLMAuthError"), match="^no$"):
        client.generate("p2", "s2")
    assert client.generate("p3") == "b"
    with pytest.raises(AssertionError):
        client.generate("p4")
    assert client.calls[:3] == [("p1", "s", 0.5), ("p2", "s2", 0.1), ("p3", None, 0.1)]


def test_the_fake_clients_defaults():
    from services.llm_orchestrator.llm_fake import FakeLLMClient

    client = FakeLLMClient()
    assert (client.endpoint, client.model) == ("fake://llm", "fake")
    assert client.check_health() is True and client.list_models() == ["fake"] and client.calls == []
    with pytest.raises(AssertionError):
        client.generate("p")


def test_the_fake_server_keeps_a_cancelled_model_out():
    """Public interface, `FakeModelServer`: "a finished one adds the name"."""
    from services.llm_orchestrator.llm_fake import FakeModelServer

    server = FakeModelServer(["b"])
    assert server.pull_model("a", should_cancel=lambda: True) is False
    assert server.installed_models() == ["b"]


def test_the_fake_is_not_a_provider_a_user_can_pick():
    """Decided: "The fake is not a selectable provider"."""
    from services.llm_orchestrator.llm_factory import LLM_PROVIDERS

    assert not [name for name in LLM_PROVIDERS if "fake" in name]


# ---------------------------------------------------------------------------
# EC7, EC8: imports
# ---------------------------------------------------------------------------

def _imports(path):
    """Every module *path* imports, at any depth, with the names it takes from it."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            yield node.module or ""
            yield from (f"{node.module or ''}.{alias.name}" for alias in node.names)


def _importing(module, paths):
    return [p.relative_to(REPO).as_posix() for p in paths
            if any(m == module or m.startswith(f"{module}.") for m in _imports(p))]


def test_only_the_adapters_import_requests():
    """EC7: "In `services/llm_orchestrator/` only `llm_adapters.py` imports it; `ui/`, `ui_nice/` and
    `nlp_orchestrator.py` do not"."""
    orchestrator = sorted((REPO / "services" / "llm_orchestrator").rglob("*.py"))
    front_ends = [REPO / "nlp_orchestrator.py", *(REPO / "ui").rglob("*.py"), *(REPO / "ui_nice").rglob("*.py")]
    assert len(orchestrator) > 10 and len(front_ends) > 20

    assert _importing("requests", orchestrator) == ["services/llm_orchestrator/llm_adapters.py"]
    assert _importing("requests", front_ends) == []


def test_the_port_and_the_fake_load_no_http_library():
    """EC7: "`llm_base` and `llm_fake` load no HTTP library of their own": imported without the package's
    `__init__`, which loads every adapter (Stage 13 trims it)."""
    printed = _python(
        "import sys, types\n"
        "package = types.ModuleType('services.llm_orchestrator')\n"
        "package.__path__ = ['services/llm_orchestrator']\n"
        "sys.modules['services.llm_orchestrator'] = package\n"
        "import services.llm_orchestrator.llm_base, services.llm_orchestrator.llm_fake\n"
        "print([m for m in ('requests', 'urllib3', 'httpx', 'aiohttp', 'http.client') if m in sys.modules])\n")

    assert printed.strip() == "[]"


def test_the_ratchet_lost_the_ollama_line():
    """EC8: "`.importlinter` has 3 exceptions; the `ui.ollama_models` line is gone". A later stage may
    delete more, so fewer pass."""
    config = configparser.ConfigParser()
    config.read(REPO / ".importlinter", encoding="utf-8")
    exceptions = {line.strip() for section in config.sections()
                  for line in config.get(section, "ignore_imports", fallback="").splitlines()
                  if "->" in line and not line.strip().startswith("#")}

    assert exceptions <= {
        "ui_nice.chat_drawer -> services.llm_orchestrator.workflow_llm_parser",
        "ui_nice.results_tab -> services.llm_orchestrator.interactive_session",
        "ui_nice.settings_dialog -> services.llm_orchestrator",
    }


def test_no_front_end_imports_an_adapter():
    """EC8: what the deleted line excused; the CLI, which import-linter cannot see, included."""
    paths = [REPO / "nlp_orchestrator.py", *(REPO / "ui").rglob("*.py"), *(REPO / "ui_nice").rglob("*.py")]

    assert _importing("services.llm_orchestrator.llm_adapters", paths) == []
