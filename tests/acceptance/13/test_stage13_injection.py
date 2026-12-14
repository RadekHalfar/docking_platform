"""Stage 13, the port is injected: EC1 (no patching of the tool call; Steps call Tools through
`ToolServices`) and EC8 (configuration is read in the composition roots and passed in).

Host tier. Orchestrators and bridges are built by the harness on `FakeToolServices`; the fresh
interpreter for the import check runs with `-B`, from a temp folder.

    python3 -m pytest tests/acceptance/13/test_stage13_injection.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import inspect
import os
import subprocess
import sys
import time

import pytest
from stage13_support import ALL_STEPS, REPO, SERVICE_NAMES, tool_call_patches, workflow, world_handlers

from tests import harness

pytestmark = pytest.mark.acceptance

FIVE_CALLS = [
    ("rcsb_downloader", "download_structures"),
    ("ligand_preparer", "prepare_ligands"),
    ("protein_preparer", "prepare_proteins"),
    ("moldina_runner", "run_docking"),
    ("ligand_preparer", "convert_docked_poses"),
]


def _fake(**kwargs):
    from common.tool_fake import FakeToolServices

    return FakeToolServices(world_handlers(), **kwargs)


# ---------------------------------------------------------------------------
# EC1: no patching of the tool call
# ---------------------------------------------------------------------------

def test_the_orchestrator_has_no_call_mcp_tool_and_no_services(tmp_path):
    from services.llm_orchestrator.orchestrator import WorkflowOrchestrator

    orchestrator = harness.orchestrator(tmp_path, _fake())

    assert not hasattr(WorkflowOrchestrator, "call_mcp_tool")
    assert not hasattr(orchestrator, "call_mcp_tool")
    assert not hasattr(orchestrator, "services")


def test_tools_is_a_required_keyword_of_the_orchestrator():
    from services.llm_orchestrator.orchestrator import WorkflowOrchestrator

    parameter = inspect.signature(WorkflowOrchestrator).parameters["tools"]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
    assert parameter.default is inspect.Parameter.empty


def test_a_full_workflow_runs_offline_through_the_fake(tmp_path):
    """The real-data example's last line: the same Workflow completes through `FakeToolServices`."""
    tools = _fake()
    orchestrator = harness.orchestrator(tmp_path, tools)

    results = orchestrator.execute_workflow(workflow(), job_id="job_offline")

    assert results["status"] == "completed", results["errors"]
    assert results["services_executed"] == ALL_STEPS
    assert [(call.service, call.tool) for call in tools.calls] == FIVE_CALLS


def test_the_fake_records_each_call_as_a_frozen_copy(tmp_path):
    import dataclasses

    from common.tool_port import ToolCall

    tools = _fake()
    arguments = {"name": "heme", "max_results": 10}

    tools.call("rcsb_downloader", "search_ligands", arguments, timeout=12)
    arguments["name"] = "changed"

    (call,) = tools.calls
    assert isinstance(call, ToolCall)
    assert (call.service, call.tool, call.timeout) == ("rcsb_downloader", "search_ligands", 12)
    assert dict(call.arguments) == {"name": "heme", "max_results": 10}
    with pytest.raises(dataclasses.FrozenInstanceError):
        call.tool = "other"


def test_the_fake_records_refused_calls_too():
    from common.tool_fake import FakeToolServices
    from common.tool_port import ToolRefusedError, ToolReplyError

    tools = FakeToolServices({"odd": lambda _a: [1]})

    with pytest.raises(ToolRefusedError) as missing:
        tools.call("ligand_preparer", "absent", {})
    with pytest.raises(ToolReplyError):
        tools.call("ligand_preparer", "odd", {})

    assert missing.value.code == -32601
    assert [(c.service, c.tool) for c in tools.calls] == [("ligand_preparer", "absent"), ("ligand_preparer", "odd")]


def test_a_handler_may_raise_any_tool_call_error_and_it_arrives_unchanged(tmp_path):
    from common.tool_fake import FakeToolServices
    from common.tool_port import ToolUnreachableError

    error = ToolUnreachableError(service="moldina_runner", tool="run_docking", message="connection refused")

    def down(_arguments):
        raise error

    orchestrator = harness.orchestrator(tmp_path, FakeToolServices({"run_docking": down}))

    with pytest.raises(ToolUnreachableError) as caught:
        orchestrator.call_tool("moldina_runner", "run_docking", {})

    assert caught.value is error


def test_call_tool_returns_the_tools_reply(tmp_path):
    orchestrator = harness.orchestrator(tmp_path, _fake())

    reply = orchestrator.call_tool("rcsb_downloader", "search_ligands", {"name": "heme"})

    assert reply == {"candidates": [{"component_id": "HEM", "name": "HEME", "score": 1.0}]}


@pytest.mark.parametrize("healthy", [True, False])
def test_check_services_health_is_the_ports_answer(tmp_path, healthy):
    orchestrator = harness.orchestrator(tmp_path, _fake(healthy=healthy))

    assert orchestrator.check_services_health() == {name: healthy for name in SERVICE_NAMES}


def test_no_test_outside_the_spec_folders_patches_the_tool_call():
    """EC1's count, 44 on 2026-12-11, must be 0."""
    counts = tool_call_patches()

    assert sum(counts.values()) == 0, counts


def test_the_cli_searches_ligands_through_the_port(tmp_path, monkeypatch):
    """A name of five or more characters: the CLI reads 1-4 letters or digits as a component ID."""
    import nlp_orchestrator as cli
    from common.tool_fake import FakeToolServices

    handlers = world_handlers()
    handlers["search_ligands"] = lambda _a: {
        "candidates": [{"component_id": "AIN", "name": "ACETYLSALICYLIC ACID", "score": 1.0}]}
    tools = FakeToolServices(handlers)
    orchestrator = harness.orchestrator(tmp_path, tools)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "1")
    request = {"services": list(ALL_STEPS), "parameters": {"ligand_ids": ["aspirin"]}}

    assert cli._auto_resolve_named_ligands_for_workflow(orchestrator, request) is True

    assert request["parameters"]["ligand_ids"] == ["AIN"]
    assert [(c.service, c.tool, dict(c.arguments)) for c in tools.calls] == [
        ("rcsb_downloader", "search_ligands", {"name": "aspirin", "max_results": 10})]


def test_the_cli_reads_no_orchestrator_services():
    source = (REPO / "nlp_orchestrator.py").read_text(encoding="utf-8")

    assert "orchestrator.services" not in source


def test_the_gui_bridge_runs_through_the_injected_port(tmp_path):
    tools = _fake()
    bridge = harness.bridge(tools)

    bridge.start_workflow(workflow(), job_id="job_bridge", output_base=str(tmp_path))
    deadline = time.monotonic() + 60
    while bridge.is_running() and time.monotonic() < deadline:
        time.sleep(0.05)

    assert bridge.get_error() is None, bridge.get_error()
    assert bridge.get_result()["status"] == "completed"
    assert [(c.service, c.tool) for c in tools.calls] == FIVE_CALLS


def test_the_bridge_takes_the_port():
    from ui.orchestrator_bridge import OrchestratorBridge

    assert "tools" in inspect.signature(OrchestratorBridge).parameters


# ---------------------------------------------------------------------------
# EC8: configuration is injected
# ---------------------------------------------------------------------------

def _names_used(path) -> set:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.ImportFrom):
            names.update(alias.name for alias in node.names)
    return names


@pytest.mark.parametrize("module", ["orchestrator.py", "workflow_definition.py"])
def test_the_orchestrator_modules_read_no_environment_variable(module):
    used = _names_used(REPO / "services" / "llm_orchestrator" / module)

    assert not used & {"environ", "getenv", "environb", "getenvb", "putenv"}, used & {"environ", "getenv"}


def test_importing_the_orchestrator_package_imports_no_llm_adapter(tmp_path):
    code = ("import sys, services.llm_orchestrator\n"
            "print(sorted(m for m in sys.modules if 'llm_adapters' in m))")
    env = {**os.environ, "PYTHONPATH": str(REPO)}

    done = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(tmp_path), env=env,
                          capture_output=True, text=True, timeout=120)

    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]", done.stdout


def test_get_max_tool_runtime_seconds_is_gone():
    import common.config

    assert not hasattr(common.config, "get_max_tool_runtime_seconds")


def test_the_server_classes_take_settings_and_secret_by_keyword():
    from common.mcp_base import MCPServer
    from services.ligand_preparer.server import LigandPreparerServer
    from services.moldina_runner.server import MoldinaRunnerServer
    from services.protein_preparer.server import ProteinPreparerServer
    from services.rcsb_downloader.server import RCSBDownloaderServer

    for cls in (MCPServer, RCSBDownloaderServer, LigandPreparerServer, ProteinPreparerServer, MoldinaRunnerServer):
        parameters = inspect.signature(cls).parameters
        for name in ("settings", "shared_secret"):
            assert name in parameters, (cls.__name__, name)
            assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY, (cls.__name__, name)
            assert parameters[name].default is inspect.Parameter.empty, (cls.__name__, name)


def _tools_list_status(server, headers):
    reply = server.app.test_client().post(
        "/mcp", json={"jsonrpc": "2.0", "id": "1", "method": "tools/list"}, headers=headers)
    return reply.status_code


def test_a_server_loads_nothing_from_the_environment(tmp_path, monkeypatch):
    """Bad server variables and no secret in the environment: building a server still works,
    and it holds the settings and secret it was given, not the environment's (R3-24)."""
    monkeypatch.setenv("MAX_JOB_RUNTIME_SECONDS", "not-a-number")
    monkeypatch.setenv("MCP_SERVER_THREADS", "0")
    monkeypatch.setenv("MCP_HEALTH_RESERVE_THREADS", "-4")
    monkeypatch.setenv("MAX_CO_DOCK_LIGANDS", "1")
    monkeypatch.delenv("MCP_SHARED_SECRET", raising=False)

    servers = {
        "probe": harness.probe_server([], tool_runtime_seconds=5),
        "rcsb_downloader": harness.tool_server("rcsb_downloader", tmp_path, tool_runtime_seconds=5),
        "moldina_runner": harness.tool_server("moldina_runner", tmp_path, tool_runtime_seconds=5),
    }

    for name, server in servers.items():
        settings = server.settings
        assert settings.tool_runtime_seconds == 5, name
        assert settings.tool_threads >= 1, (name, settings)
        assert settings.health_reserve_threads >= 0, (name, settings)
        assert settings.co_dock_ligands != 1, (name, settings)
        assert _tools_list_status(server, harness.auth_headers()) == 200, name
        assert _tools_list_status(server, {}) == 401, name

    # A secret in the environment is not the server's secret either.
    environment_secret = "environment-secret-" + "9" * 24
    monkeypatch.setenv("MCP_SHARED_SECRET", environment_secret)
    server = harness.probe_server([])

    assert _tools_list_status(server, harness.auth_headers(environment_secret)) == 401
    assert _tools_list_status(server, harness.auth_headers()) == 200


def test_the_cli_and_the_gui_read_the_settings_in_their_composition_roots():
    cli = _names_used(REPO / "nlp_orchestrator.py")
    gui = set().union(*(_names_used(p) for p in (REPO / "ui_nice").rglob("*.py")))

    assert "load_tool_service_settings" in cli
    assert "load_tool_service_settings" in gui


def test_the_gui_builds_its_bridges_with_a_port():
    bare = []
    for path in [*(REPO / "ui_nice").rglob("*.py"), *(REPO / "ui").rglob("*.py")]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
                if name == "OrchestratorBridge" and not node.args and not node.keywords:
                    bare.append(f"{path.relative_to(REPO)}:{node.lineno}")

    assert bare == []
