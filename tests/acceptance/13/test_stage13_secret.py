"""Stage 13, the shared secret: EC6 (configuration, startup refusal, never logged or shown) and
the host-tier half of EC7 (compose, `.env.example`, the installer, the throwaway stack, the
scripts). The `docker` half is `test_stage13_docker.py`.

Host tier. Each service's `main()` runs in a fresh `python -B` from a temp folder, with an
environment lacking a usable secret; it must stop before it serves anything.

    python3 -m pytest tests/acceptance/13/test_stage13_secret.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import textwrap

import pytest
import yaml
from stage13_support import REPO, SERVICE_NAMES, URLS, Wire, answer, files_text, rpc_result

from tests import harness

pytestmark = pytest.mark.acceptance

VAR = "MCP_SHARED_SECRET"
GOOD = "s" * 16 + "e" * 16          # exactly 32 characters
SHORT = "short-secret-of-31-characters!!"
assert len(SHORT) == 31


def _config():
    import common.config

    return common.config


# ---------------------------------------------------------------------------
# EC6: reading the secret
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("environ", [{}, {VAR: ""}, {VAR: SHORT}], ids=["unset", "empty", "31-characters"])
@pytest.mark.parametrize("reader", ["load_shared_secret", "load_tool_service_settings"])
def test_an_unusable_secret_is_a_config_error_naming_the_variable(environ, reader):
    config = _config()

    with pytest.raises(config.ConfigError) as caught:
        getattr(config, reader)(environ)

    assert VAR in str(caught.value)
    assert SHORT not in str(caught.value) and SHORT not in repr(caught.value)


def test_a_32_character_secret_is_read_as_it_is():
    config = _config()

    assert config.load_shared_secret({VAR: GOOD}) == GOOD
    assert config.load_tool_service_settings({VAR: GOOD}).secret == GOOD


def test_the_readers_default_to_the_process_environment(monkeypatch):
    config = _config()
    monkeypatch.setenv(VAR, GOOD)

    assert config.load_shared_secret() == GOOD
    assert config.load_tool_service_settings().secret == GOOD


def test_the_service_urls_default_and_can_be_overridden():
    config = _config()

    default = config.load_tool_service_settings({VAR: GOOD})
    assert default.urls == {"rcsb_downloader": "http://localhost:8001", "ligand_preparer": "http://localhost:8002",
                            "protein_preparer": "http://localhost:8003", "moldina_runner": "http://localhost:8004"}

    moved = config.load_tool_service_settings({VAR: GOOD, "MCP_MOLDINA_RUNNER_URL": "http://moldina-runner:8004",
                                               "MCP_RCSB_DOWNLOADER_URL": "http://rcsb.example:9001"})
    assert moved.urls["moldina_runner"] == "http://moldina-runner:8004"
    assert moved.urls["rcsb_downloader"] == "http://rcsb.example:9001"
    assert moved.urls["ligand_preparer"] == "http://localhost:8002"


def test_the_secret_is_hidden_from_repr():
    config = _config()
    from common.mcp_client import HttpToolServices

    settings = config.load_tool_service_settings({VAR: GOOD})
    adapter = HttpToolServices(URLS, GOOD)

    for shown in (repr(settings), str(settings), repr(adapter), str(adapter)):
        assert GOOD not in shown, shown


# ---------------------------------------------------------------------------
# EC6: a service refuses to start
# ---------------------------------------------------------------------------

def _run_main(service: str, tmp_path, secret):
    env = {k: v for k, v in os.environ.items() if k != VAR}
    env["PYTHONPATH"] = str(REPO)
    if secret is not None:
        env[VAR] = secret
    code = textwrap.dedent(f"""
        import sys
        sys.argv = ["server", "--host", "127.0.0.1", "--port", "0", "--cache-dir", {str(tmp_path / 'cache')!r}]
        from services.{service}.server import main
        main()
    """)
    return subprocess.run([sys.executable, "-B", "-c", code], cwd=str(tmp_path), env=env,
                          capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("secret", [None, "", SHORT], ids=["unset", "empty", "31-characters"])
@pytest.mark.parametrize("service", SERVICE_NAMES)
def test_a_service_refuses_to_start_without_a_usable_secret(tmp_path, service, secret):
    done = _run_main(service, tmp_path, secret)

    output = done.stdout + done.stderr
    assert done.returncode != 0, output
    assert VAR in output, output
    assert SHORT not in output


# ---------------------------------------------------------------------------
# EC6: never logged
# ---------------------------------------------------------------------------

def test_the_secret_reaches_no_log_message_or_file_of_a_run_through_the_real_adapter(tmp_path, monkeypatch, caplog):
    """An MCP-demo run through `HttpToolServices`: the demo blocks print every request, the job
    log records every call, and the logger sees them all."""
    from common.mcp_client import HttpToolServices
    from services.llm_orchestrator.orchestrator import VERBOSITY_MCP_DEMO

    caplog.set_level("DEBUG")
    Wire(monkeypatch).script(URLS["rcsb_downloader"], answer(200, rpc_result({"candidates": []})))
    shown: list = []
    orchestrator = harness.orchestrator(tmp_path / "out", HttpToolServices(URLS, harness.TEST_SECRET),
                                        verbosity=VERBOSITY_MCP_DEMO, on_message=shown.append)

    orchestrator.call_tool("rcsb_downloader", "search_ligands", {"name": "heme"})
    results = orchestrator.execute_workflow(
        {"services": ["get_input_files"], "parameters": {"protein_id": "1HSG", "ligand_ids": ["MK1"]}},
        job_id="job_secret")

    assert shown, "MCP-demo mode showed nothing"
    everything = "\n".join(shown) + caplog.text + files_text(tmp_path) + repr(results)
    assert harness.TEST_SECRET not in everything


# ---------------------------------------------------------------------------
# EC7: the documented setup
# ---------------------------------------------------------------------------

SECRET_CONSUMERS = ("rcsb-downloader", "ligand-preparer", "protein-preparer", "moldina-runner",
                    "script-runner", "chem-runner", "ui")


def _environment(service: dict) -> dict:
    environment = service.get("environment") or {}
    if isinstance(environment, list):
        return dict(item.split("=", 1) if "=" in item else (item, None) for item in environment)
    return dict(environment)


def test_compose_passes_the_secret_to_the_four_services_the_runners_and_the_gui():
    services = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))["services"]

    missing = [name for name in SECRET_CONSUMERS if VAR not in _environment(services[name])]

    assert missing == [], missing


def test_compose_requires_the_secret_rather_than_defaulting_it():
    """`docker compose up` must stop naming the variable when `.env` lacks it: every reference
    uses the required form `${MCP_SHARED_SECRET:?...}`. The `docker` tier runs compose itself."""
    services = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))["services"]

    for name in SECRET_CONSUMERS:
        value = str(_environment(services[name])[VAR])
        assert re.fullmatch(r"\$\{MCP_SHARED_SECRET:\?[^}]*\}", value), (name, value)


def test_env_example_documents_the_secret_without_a_usable_value():
    text = (REPO / ".env.example").read_text(encoding="utf-8")

    assert VAR in text
    values = re.findall(rf"^\s*#?\s*{VAR}\s*=\s*(\S*)", text, re.MULTILINE)
    assert all(len(value) < 32 for value in values), "a copied .env.example would share one known secret"


def _env_value(text: str):
    found = re.findall(rf"^{VAR}=(.*)$", text, re.MULTILINE)
    return found


SAFE = re.compile(r"[^\s\"'$#\\`]{32,}")


def test_the_installer_writes_a_generated_secret_when_none_is_there(tmp_path):
    first, second = tmp_path / "a", tmp_path / "b"
    first.mkdir()
    second.mkdir()

    harness.prepare_install_env(first)
    harness.prepare_install_env(second)

    (one,) = _env_value((first / ".env").read_text(encoding="utf-8"))
    (two,) = _env_value((second / ".env").read_text(encoding="utf-8"))
    assert SAFE.fullmatch(one), one
    assert one != two


def test_the_installer_never_replaces_an_existing_secret(tmp_path):
    env = tmp_path / ".env"
    original = f"LLM_PROVIDER=ollama\n{VAR}={'k' * 40}\nLLM_MODEL=gemma3:4b\n"
    env.write_text(original, encoding="utf-8")

    harness.prepare_install_env(tmp_path)
    harness.prepare_install_env(tmp_path)

    assert env.read_text(encoding="utf-8") == original


def test_the_installer_adds_a_secret_and_keeps_the_rest_of_an_existing_env(tmp_path):
    env = tmp_path / ".env"
    env.write_text("LLM_PROVIDER=ollama\nLLM_MODEL=gemma3:4b\n", encoding="utf-8")

    harness.prepare_install_env(tmp_path)
    after_first = env.read_text(encoding="utf-8")
    harness.prepare_install_env(tmp_path)

    assert "LLM_PROVIDER=ollama" in after_first and "LLM_MODEL=gemma3:4b" in after_first
    (value,) = _env_value(after_first)
    assert SAFE.fullmatch(value), value
    assert env.read_text(encoding="utf-8") == after_first


def test_the_installer_fills_an_empty_secret_copied_from_the_example(tmp_path):
    env = tmp_path / ".env"
    env.write_text(f"LLM_PROVIDER=none\n{VAR}=\n", encoding="utf-8")

    harness.prepare_install_env(tmp_path)

    (value,) = _env_value(env.read_text(encoding="utf-8"))
    assert SAFE.fullmatch(value), value


def _stack_harness():
    from tools import stack_harness

    return stack_harness


class _Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((list(argv), dict(kwargs.get("env") or {})))
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")


def test_every_throwaway_stack_has_its_own_secret():
    stack_harness = _stack_harness()

    one = stack_harness.ThrowawayStack(runner=_Recorder())
    two = stack_harness.ThrowawayStack(runner=_Recorder())

    assert len(one.secret) >= 32 and len(two.secret) >= 32
    assert one.secret != two.secret
    assert one.secret not in repr(one)


def test_a_throwaway_stack_starts_its_services_and_run_containers_with_its_secret():
    stack_harness = _stack_harness()
    recorder = _Recorder()
    stack = stack_harness.ThrowawayStack(runner=recorder)

    stack.up()
    stack.run("script-runner", "python", "-V")

    (up_argv, up_env), = [(a, e) for a, e in recorder.calls if "up" in a]
    assert up_env.get(VAR) == stack.secret
    (run_argv, run_env), = [(a, e) for a, e in recorder.calls if "run" in a]
    assert run_env.get(VAR) == stack.secret or f"{VAR}={stack.secret}" in run_argv


SCRIPTS = ("benchmark_docking.py", "example_complete_workflow.py", "example_prepare_ligand.py",
           "tools/redocking_run.py")


@pytest.mark.parametrize("script", SCRIPTS)
def test_the_scripts_read_the_secret_and_send_it(script):
    source = (REPO / script).read_text(encoding="utf-8")
    tree = ast.parse(source)
    bound = {alias.asname or alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
             and node.module == "common.mcp_client" for alias in node.names if alias.name == "call_mcp_tool"}
    unsent = [node.lineno for node in ast.walk(tree)
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in bound
              and not any(k.arg == "secret" for k in node.keywords)]

    assert re.search(r"MCP_SHARED_SECRET|load_shared_secret|load_tool_service_settings", source), script
    assert unsent == [], f"{script}: call_mcp_tool without secret= at lines {unsent}"
