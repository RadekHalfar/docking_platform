"""Spec-test harness (playbook rule P-1.10, ADR 0016).

Spec tests (tests/acceptance/<id>/, tests/characterization/<id>/, tests/contract/<id>/,
evals/<id>/) call the system at its public interface. Whatever they need to construct or
wire comes from here: services, application contexts, fakes, temporary roots. The builder owns
this package and keeps it working as the code changes, so a refactor changes the harness, not
the frozen spec tests.

Keep it to construction and fixtures:
- no assertions, no branching, no patching: the spec gate (.playbook/spec_gate.py) refuses a
  test run while this package holds assert, if, a conditional expression, match, while, an
  except handler, a comprehension filter, monkeypatch, setattr, delattr or mock.patch. A line
  that really needs one keeps it with a trailing `# harness-ok: <reason>`; the close report
  lists those lines and the stage-reviewer judges each reason;
- no behaviour the spec tests are meant to exercise in the code itself (the stage-reviewer
  checks this).

The stage design names the functions the spec tests use; when one is missing, the
acceptance-author states its signature in docs/stages/<id>/acceptance.md under
"Harness needed", and the builder adds it here.

The functions below follow docs/stages/13/stage.md ("Harness functions" and "Harness for the
migration"): the orchestrator, the CLI and the GUI bridge are built on a tool-call port
(`common.tool_port`), servers are given their `ServerSettings` and the shared secret.

Imports of the code under test happen inside the functions, so this package imports in a plain
interpreter and inside any service image (no Flask, RDKit or NiceGUI at import time).
"""

from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Sequence

# Fixed, 32+ characters, obviously not a real secret.
TEST_SECRET = "harness-test-secret-" + "0" * 24

# Service name -> (module, server class); imported on use.
_SERVER_CLASSES = {
    "rcsb_downloader": ("services.rcsb_downloader.server", "RCSBDownloaderServer"),
    "ligand_preparer": ("services.ligand_preparer.server", "LigandPreparerServer"),
    "protein_preparer": ("services.protein_preparer.server", "ProteinPreparerServer"),
    "moldina_runner": ("services.moldina_runner.server", "MoldinaRunnerServer"),
}


# --- The tool-call port: its names, errors and call record, a fake and the real adapter ---

from common.tool_port import (  # noqa: E402,F401  (re-exported for the spec tests)
    SERVICE_NAMES,
    ToolAuthError,
    ToolCall,
    ToolCallError,
    ToolRefusedError,
    ToolReplyError,
    ToolUnreachableError,
)


def fake_tools(handlers: Optional[Mapping[str, Callable[[dict], dict]]] = None, *,
               healthy: bool = True) -> Any:
    """`FakeToolServices`: a Tool with no handler raises `ToolRefusedError(code=-32601)`."""
    from common.tool_fake import FakeToolServices

    return FakeToolServices(handlers, healthy=healthy)


def service_urls() -> Dict[str, str]:
    """The service URLs a composition root uses: `MCP_*_URL` over the defaults."""
    import os

    from common.config import MCP_SERVICE_DEFAULT_URLS, MCP_SERVICE_URL_ENV_VARS

    return {name: os.environ.get(MCP_SERVICE_URL_ENV_VARS[name], default)
            for name, default in MCP_SERVICE_DEFAULT_URLS.items()}


def http_tools(urls: Optional[Mapping[str, str]] = None) -> Any:
    """The real tool-call adapter over *urls* (default `service_urls()`), with `TEST_SECRET`."""
    from common.mcp_client import HttpToolServices

    return HttpToolServices(urls or service_urls(), TEST_SECRET)


# --- The orchestrator, the CLI's tool services and the GUI bridge ---

def orchestrator(root: Path, tools: Any, **kwargs: Any) -> Any:
    """The real `WorkflowOrchestrator` on *root* (its `output_base`), its Tool calls going to
    *tools*; *kwargs* (`verbosity`, `on_message`) pass through."""
    from services.llm_orchestrator.orchestrator import WorkflowOrchestrator

    return WorkflowOrchestrator(output_base=str(root), tools=tools, **kwargs)


def call_tool(built: Any, service: str, tool: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """One Tool call through the orchestrator's own tool-call method; returns the result."""
    return built.call_tool(service, tool, arguments)


def cli_tools(monkeypatch: Any, tools: Any) -> None:  # harness-ok: the test's monkeypatch undoes this at teardown
    """The CLI's `main()` then builds its orchestrator on *tools* (no secret, no service URL
    needed). A test's own later replacement of `nlp_orchestrator.WorkflowOrchestrator` still wins."""
    import nlp_orchestrator
    from common.config import ToolServiceSettings

    settings = ToolServiceSettings(urls=service_urls(), secret=TEST_SECRET)
    monkeypatch.setattr(nlp_orchestrator, "load_tool_service_settings", lambda: settings)  # harness-ok: main() is the CLI's composition root and reads the settings itself; the test supplies them
    monkeypatch.setattr(nlp_orchestrator, "HttpToolServices", lambda _urls, _secret: tools)  # harness-ok: main() builds the real adapter; the test gives it *tools* instead


def bridge(tools: Any) -> Any:
    """The real GUI `OrchestratorBridge` on *tools*."""
    from ui.orchestrator_bridge import OrchestratorBridge

    return OrchestratorBridge(tools)


# --- Servers ---

def _settings(settings: Mapping[str, Any]) -> Any:
    from common.config import ServerSettings

    return ServerSettings(**settings)


def _work_folder_settings(root: Path, settings: Mapping[str, Any]) -> Any:
    """`ServerSettings` from *settings*, with `path_roots=(root.parent,)` unless they name others,
    so *root* is the one work folder of the server's calls."""
    return _settings({"path_roots": (str(Path(root).parent),), **settings})


#: The servers whose real collaborator needs RDKit to be built.
_NEEDS_RDKIT = ("ligand_preparer", "protein_preparer")


def tool_server(service: str, root: Path, **settings: Any) -> Any:
    """One of the four service servers by service name, its cache under *root*, `ServerSettings`
    from *settings* over the defaults (its path roots `(root.parent,)`, so *root* is the calls'
    work folder), `TEST_SECRET`; Tools not yet registered (`setup_tools()`),
    no socket. Where RDKit is not installed (the host), the two preparers are built around their
    `tests.service_stubs` chemistry, as `stubbed_tool_server` builds them: the envelope (`MCPServer`)
    is the same, only the chemistry behind the handlers is the stand-in."""
    module, name = _SERVER_CLASSES[service]
    server_class = getattr(importlib.import_module(module), name)
    collaborators: Dict[str, Any] = {}
    if service in _NEEDS_RDKIT and importlib.util.find_spec("rdkit") is None:  # harness-ok: the preparers cannot be built without RDKit; the stand-in keeps their envelope checkable on the host
        from tests import service_stubs

        collaborators = service_stubs.collaborators(service, Path(root))
    return server_class(port=0, host="127.0.0.1", cache_dir=str(Path(root) / "server-cache"),
                        settings=_work_folder_settings(root, settings), shared_secret=TEST_SECRET,
                        **collaborators)


def stubbed_tool_server(service: str, root: Path) -> Any:
    """One of the four service servers with its Tools registered, built around the stand-ins of
    `tests.service_stubs` (RCSB's HTTP API, the chemistry, the Moldina binary), so its real
    handlers run on the host; caches under *root*, default `ServerSettings` with path roots
    `(root.parent,)` (so *root* is the calls' work folder), `TEST_SECRET`."""
    from tests import service_stubs

    module, name = _SERVER_CLASSES[service]
    server_class = getattr(importlib.import_module(module), name)
    server = server_class(port=0, host="127.0.0.1", cache_dir=str(Path(root) / "server-cache"),
                          settings=_work_folder_settings(root, {}), shared_secret=TEST_SECRET,
                          **service_stubs.collaborators(service, Path(root)))
    server.setup_tools()
    return server


def contract_schema(name: str) -> Dict[str, Any]:
    """The v1 schema of contract *name*: `contracts/<name>/<name>.v1.schema.json`."""
    path = Path(__file__).resolve().parents[2] / "contracts" / name / f"{name}.v1.schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


def probe_server(tools: Sequence[Any], **settings: Any) -> Any:
    """A bare `MCPServer` serving *tools* (registered now), `ServerSettings` from *settings* over
    the defaults, `TEST_SECRET`; more Tools may be registered later; no socket until `run()`."""
    from common.mcp_base import MCPServer

    class ProbeServer(MCPServer):
        def setup_tools(self) -> None:
            for tool in tools:
                self.register_tool(tool)

    server = ProbeServer("probe", 0, "127.0.0.1", settings=_settings(settings), shared_secret=TEST_SECRET)
    server.setup_tools()
    return server


def auth_headers(secret: str = TEST_SECRET) -> Dict[str, str]:
    """The header every `/mcp` request carries."""
    return {"Authorization": f"Bearer {secret}"}


def service_env() -> Dict[str, str]:
    """The environment a composition root's `main()` needs beyond the test's own."""
    return {"MCP_SHARED_SECRET": TEST_SECRET}


# --- Throwaway stacks (tools/stack_harness.py) ---

def stack_call(stack: Any, service: str, tool: str, arguments: Dict[str, Any],
               **kwargs: Any) -> Dict[str, Any]:
    """The raw JSON-RPC reply of one Tool call to a throwaway stack's service; an error is
    returned in the reply, not raised. *kwargs* (`timeout`) go to the client."""
    from common.mcp_client import call_mcp_tool

    reply: Dict[str, Any] = {}
    call_mcp_tool(stack.url(service.replace("_", "-")), tool, arguments, secret=stack.secret,
                  raise_on_error=False, on_response=reply.update, **kwargs)
    return reply


def stack_headers(stack: Any) -> Dict[str, str]:
    """The headers a raw `/mcp` request to a throwaway stack needs: its secret."""
    return auth_headers(stack.secret)


def stack_tool_services(stack: Any) -> Any:
    """The real tool-call adapter for a throwaway stack: its four URLs and its secret."""
    from common.mcp_client import HttpToolServices

    return HttpToolServices({name: stack.url(name.replace("_", "-")) for name in SERVICE_NAMES}, stack.secret)


def real_workflow(stack: Any, root: Path) -> Path:
    """The real-data Workflow (1HSG with MK1, all five Steps) run in *stack*'s `script-runner`
    against its services; returns a host copy of its whole Job folder under *root*. The
    container's output is kept in `root/real_workflow.log`; a failed run raises."""
    import uuid
    from datetime import datetime

    job_id = f"job_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}"
    root = Path(root)
    result = stack.run("script-runner", "python", "-I", "tests/real_workflow_job.py", job_id,
                       volumes=(f"{root}:/out",))
    (root / "real_workflow.log").write_text(result.stdout + result.stderr, encoding="utf-8")
    result.check_returncode()
    return root / job_id


def real_workflow_runs(stack: Any, root: Path, runs: Sequence[Mapping[str, Any]]) -> Path:
    """Run one Job in *stack*'s `script-runner` against its services: for each entry of *runs*
    (`{"services": [...], "parameters": {...}}`), in order, save its parameters as the Job's next
    Revision (source `initial_parse` for the first, `rerun` after) with the Job's
    `WorkflowStateManager`, and call `execute_workflow` with that state manager and the stack's
    `HttpToolServices`. Then copy the whole Job folder to *root*; return the copy. The list of
    each call's returned results is written to `root / "real_workflow_runs.json"` (outside the
    Job folder) and the container's output to `root / "real_workflow_runs.log"`; a script that
    raises fails the call. The loop lives in `tests/real_workflow_runs_job.py`."""
    import json
    import uuid
    from datetime import datetime

    job_id = f"job_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}"
    root = Path(root)
    (root / "real_workflow_runs_input.json").write_text(json.dumps(list(runs)), encoding="utf-8")
    result = stack.run("script-runner", "python", "-I", "tests/real_workflow_runs_job.py", job_id,
                       volumes=(f"{root}:/out",))
    (root / "real_workflow_runs.log").write_text(result.stdout + result.stderr, encoding="utf-8")
    result.check_returncode()
    return root / job_id


def prepare_install_env(install_dir: Path) -> None:
    """The installer's preparation of an install folder: the `.env` step (a generated shared secret
    when none is set), then the settings step (`ui_settings/`, and a settings file left in `cache/`
    moved there)."""
    from installer.install import ensure_env_secret, move_settings_file

    ensure_env_secret(Path(install_dir))
    move_settings_file(Path(install_dir))


# --- Build scripts, the installer and the example scripts (Stage 19) ---


def stub_docker(bin_dir: Path, fail_on: Sequence[str] = ()) -> Path:
    """A logging `docker` stub in *bin_dir* (`docker` for bash, `docker.cmd` for PowerShell and
    cmd): one JSON line `{"argv": [...], "cwd": "..."}` per call, exit 1 when an argument contains
    one of *fail_on*. Returns the log's path (`tests/docker_stub.py`)."""
    from tests import docker_stub

    return docker_stub.write_stub(Path(bin_dir), list(fail_on))


def run_build_script(script: str, args: Sequence[str], stub_dir: Path) -> Any:
    """*script* run from the repository root by bash (Git for Windows' on Windows) or PowerShell
    (`.ps1`), with `PATH` = *stub_dir* and the shell's own tools only; the exit is returned."""
    from tests import docker_stub

    return docker_stub.run_script(script, list(args), Path(stub_dir))


def run_example(stack: Any, script: str) -> Any:
    """`python <script>` in *stack*'s `script-runner` (its services, its secret, the services'
    `demo_output` volume); the exit is returned, not raised."""
    return stack.run("script-runner", "python", script)


def installer_world(monkeypatch: Any, root: Path, *, os_name: str, machine: str, run: Any, which: Any,  # harness-ok: the test's monkeypatch undoes the world at teardown
                    downloads: Mapping[str, bytes]) -> Any:
    """`installer.install`'s surroundings for one test (`tests/installer_fakes.py`): its OS and
    machine, its processes to *run*, its PATH lookups to *which*, a fake clock (`waited`), URL
    fetches from *downloads* (`fetched`), `temp_dir` as the temp folder and `program_files` as
    `ProgramFiles`; undone by *monkeypatch* at teardown."""
    import platform
    import shutil
    import subprocess
    import tempfile
    import time
    import urllib.request
    import webbrowser

    from installer import install
    from tests.installer_fakes import World

    world = World(Path(root), os_name=os_name, machine=machine, run=run, which=which, downloads=downloads)
    real = {"subprocess": subprocess, "shutil": shutil, "time": time, "urllib": urllib,
            "platform": platform, "webbrowser": webbrowser}
    for name, stand_in in world.modules(real).items():
        monkeypatch.setattr(install, name, stand_in)  # harness-ok: the installer's module seams, undone at teardown
    monkeypatch.setattr(install, "detect_os", lambda: os_name)  # harness-ok: the OS under test
    monkeypatch.setattr(tempfile, "tempdir", str(world.temp_dir))  # harness-ok: the temp folder under test
    for variable in ("TMP", "TEMP", "TMPDIR"):
        monkeypatch.setenv(variable, str(world.temp_dir))  # harness-ok: the temp folder under test
    monkeypatch.setenv("ProgramFiles", str(world.program_files))  # harness-ok: Docker Desktop's install root under test
    return world


def run_installer_in_container(argv: Sequence[str] = ()) -> Any:
    """`installer/install.py` as a non-root user, not in the docker group, in a throwaway
    container with the docker CLI and a root-owned dummy socket (never the host's), under
    `timeout 50`; the exit is returned (`tests/docker_stub.py`)."""
    from tests import docker_stub

    return docker_stub.run_installer_in_container(list(argv))
