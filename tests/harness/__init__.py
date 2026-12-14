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
migration"). They are written against today's code, where the orchestrator calls Tools through
its own `call_mcp_tool(service_url, ...)`, servers load their settings themselves and no
shared secret exists yet. Stage 13 replaces their bodies: the lines marked
`# harness-ok: until Stage 13 ...` go, and the port's real fake, adapter and errors take the
place of the stand-ins here.

Imports of the code under test happen inside the functions, so this package imports in a plain
interpreter and inside any service image (no Flask, RDKit or NiceGUI at import time).
"""

from __future__ import annotations

import dataclasses
import importlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Sequence

# Fixed, 32+ characters, obviously not a real secret.
TEST_SECRET = "harness-test-secret-" + "0" * 24

SERVICE_NAMES = ("rcsb_downloader", "ligand_preparer", "protein_preparer", "moldina_runner")

# Service name -> (module, server class); imported on use.
_SERVER_CLASSES = {
    "rcsb_downloader": ("services.rcsb_downloader.server", "RCSBDownloaderServer"),
    "ligand_preparer": ("services.ligand_preparer.server", "LigandPreparerServer"),
    "protein_preparer": ("services.protein_preparer.server", "ProteinPreparerServer"),
    "moldina_runner": ("services.moldina_runner.server", "MoldinaRunnerServer"),
}


# --- The tool-call port's errors and call record (Stage 13 re-exports common.tool_port's) ---

class ToolCallError(RuntimeError):
    """A Tool call failed; carries the service and Tool names."""

    def __init__(self, *, service: str, tool: str, message: str):
        super().__init__(message)
        self.service = service
        self.tool = tool
        self.message = message


class ToolUnreachableError(ToolCallError):
    """No reply: connection refused or read timeout."""


class ToolReplyError(ToolCallError):
    """The reply is not a JSON-RPC reply, or has neither result nor error."""


class ToolRefusedError(ToolCallError):
    """The service answered with a JSON-RPC error."""

    def __init__(self, *, service: str, tool: str, code: int, message: str, http_status: int):
        super().__init__(service=service, tool=tool, message=message)
        self.code = code
        self.http_status = http_status


class ToolAuthError(ToolRefusedError):
    """The service refused the shared secret (-32004)."""


@dataclass(frozen=True)
class ToolCall:
    service: str
    tool: str
    arguments: Dict[str, Any]
    timeout: float


# --- Tool services: a fake and the real HTTP adapter, in the port's shape ---

class _FakeTools:
    """Stage 13's `FakeToolServices`, before it exists: `handlers` maps a Tool name to a function
    of the arguments; every call is recorded in `calls` before it is answered."""

    def __init__(self, handlers: Optional[Mapping[str, Callable[[dict], dict]]] = None, *,
                 healthy: bool = True):
        self._handlers = dict(handlers or {})
        self._healthy = healthy
        self.calls: list[ToolCall] = []

    def call(self, service: str, tool: str, arguments: Mapping[str, Any], *,
             timeout: float = 300) -> dict:
        self.calls.append(ToolCall(service, tool, dict(arguments), timeout))
        return self._handlers.get(tool, _refusal(service, tool))(dict(arguments))

    def healthy(self) -> Dict[str, bool]:
        return dict.fromkeys(SERVICE_NAMES, self._healthy)


def _refusal(service: str, tool: str) -> Callable[[dict], dict]:
    """The answer for a Tool with no handler: the service's unknown-Tool error."""

    def refuse(_arguments: dict) -> dict:
        raise ToolRefusedError(service=service, tool=tool, code=-32601,
                               message=f"Unknown tool: {tool}", http_status=404)

    return refuse


class _HttpTools:
    """Stage 13's `HttpToolServices`, before it exists: today's client over *urls*."""

    def __init__(self, urls: Mapping[str, str], secret: str):
        self.urls = dict(urls)
        self._secret = secret

    def call(self, service: str, tool: str, arguments: Mapping[str, Any], *,
             timeout: float = 300) -> dict:
        from common.mcp_client import call_mcp_tool

        return call_mcp_tool(self.urls[service], tool, dict(arguments), timeout=timeout)

    def healthy(self) -> Dict[str, bool]:
        from common.mcp_client import service_is_healthy

        return {name: service_is_healthy(url) for name, url in self.urls.items()}


def fake_tools(handlers: Optional[Mapping[str, Callable[[dict], dict]]] = None, *,
               healthy: bool = True) -> _FakeTools:
    """An in-memory Tool fake; a Tool with no handler raises `ToolRefusedError(code=-32601)`."""
    return _FakeTools(handlers, healthy=healthy)


def service_urls() -> Dict[str, str]:
    """The service URLs a composition root uses: `MCP_*_URL` over the defaults."""
    from services.llm_orchestrator.workflow_definition import get_service_urls_from_env

    return get_service_urls_from_env()


def http_tools(urls: Optional[Mapping[str, str]] = None) -> _HttpTools:
    """The real tool-call adapter over *urls* (default `service_urls()`), with `TEST_SECRET`."""
    return _HttpTools(urls or service_urls(), TEST_SECRET)


# --- The orchestrator, the CLI's tool services and the GUI bridge ---

class _PortCall:
    """Today's `call_mcp_tool(service_url, tool_name, arguments, timeout)` answered through a
    port-shaped `tools.call(service, tool, arguments, timeout=...)`."""

    def __init__(self, services: Mapping[str, str], tools: Any):
        self._names = {url: name for name, url in services.items()}
        self._tools = tools

    def __call__(self, service_url: str, tool_name: str, arguments: Dict[str, Any],
                 timeout: float = 300) -> Dict[str, Any]:
        return self._tools.call(self._names[service_url], tool_name, arguments, timeout=timeout)


def _route_to(built: Any, tools: Any) -> None:
    built.call_mcp_tool = _PortCall(built.services, tools)  # harness-ok: until Stage 13 injects the port, the orchestrator's Tool calls reach `tools` only through its own method
    built.check_services_health = tools.healthy  # harness-ok: until Stage 13 injects the port, as above


def _keep(built: Any, tools: Any) -> None:
    """The real adapter: the orchestrator keeps its own tool-call method (and its demo blocks)."""


# How each kind of Tool services reaches the orchestrator before Stage 13.
_WIRING = {_HttpTools: _keep}


def orchestrator(root: Path, tools: Any, **kwargs: Any) -> Any:
    """The real `WorkflowOrchestrator` on *root* (its `output_base`), its Tool calls going to
    *tools*; *kwargs* (`verbosity`, `on_message`) pass through."""
    from services.llm_orchestrator.orchestrator import WorkflowOrchestrator

    built = WorkflowOrchestrator(output_base=str(root), **kwargs)
    _WIRING.get(type(tools), _route_to)(built, tools)  # harness-ok: until Stage 13, a fake is routed in and the real adapter is the orchestrator's own path
    return built


def call_tool(built: Any, service: str, tool: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """One Tool call through the orchestrator's own tool-call method; returns the result."""
    return built.call_mcp_tool(built.services[service], tool, arguments)


def _class_call(tools: Any) -> Callable[..., Dict[str, Any]]:
    def call_mcp_tool(self: Any, service_url: str, tool_name: str, arguments: Dict[str, Any],
                      timeout: float = 300) -> Dict[str, Any]:
        return _PortCall(self.services, tools)(service_url, tool_name, arguments, timeout)

    return call_mcp_tool


def _class_health(tools: Any) -> Callable[[Any], Dict[str, bool]]:
    def check_services_health(self: Any) -> Dict[str, bool]:
        return tools.healthy()

    return check_services_health


def cli_tools(monkeypatch: Any, tools: Any) -> None:  # harness-ok: the test's monkeypatch undoes this at teardown
    """The CLI's `main()` then builds its orchestrator on *tools* (no secret, no service URL
    needed). A test's own later replacement of `nlp_orchestrator.WorkflowOrchestrator` still wins."""
    from services.llm_orchestrator.orchestrator import WorkflowOrchestrator

    monkeypatch.setattr(WorkflowOrchestrator, "call_mcp_tool", _class_call(tools))  # harness-ok: until Stage 13, main() builds its orchestrator itself and has no way to be given Tool services
    monkeypatch.setattr(WorkflowOrchestrator, "check_services_health", _class_health(tools))  # harness-ok: until Stage 13, as above


def bridge(tools: Any) -> Any:
    """The real GUI `OrchestratorBridge` (Stage 13 passes it *tools*)."""
    from ui.orchestrator_bridge import OrchestratorBridge

    return OrchestratorBridge()


# --- Servers ---

def _with_settings(server: Any, settings: Mapping[str, Any]) -> Any:
    server.settings = dataclasses.replace(server.settings, **settings)  # harness-ok: until Stage 13 passes ServerSettings in, the given settings replace the loaded ones (pool sizes stay)
    server.tool_timeout_seconds = server.settings.tool_runtime_seconds  # harness-ok: until Stage 13, as above
    return server


def tool_server(service: str, root: Path, **settings: Any) -> Any:
    """One of the four service servers by service name, its cache under *root*, *settings* over
    its `ServerSettings`; Tools not yet registered (`setup_tools()`), no socket."""
    module, name = _SERVER_CLASSES[service]
    server_class = getattr(importlib.import_module(module), name)
    server = server_class(port=0, host="127.0.0.1", cache_dir=str(Path(root) / "server-cache"))
    return _with_settings(server, settings)


def probe_server(tools: Sequence[Any], **settings: Any) -> Any:
    """A bare `MCPServer` serving *tools* (registered now), *settings* over its `ServerSettings`;
    more Tools may be registered later; no socket until `run()`."""
    from common.mcp_base import MCPServer

    class ProbeServer(MCPServer):
        def setup_tools(self) -> None:
            for tool in tools:
                self.register_tool(tool)

    server = ProbeServer("probe", 0, "127.0.0.1")
    server.setup_tools()
    return _with_settings(server, settings)


def auth_headers(secret: str = TEST_SECRET) -> Dict[str, str]:
    """The header every `/mcp` request carries (servers ignore it until Stage 13)."""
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
    call_mcp_tool(stack.url(service.replace("_", "-")), tool, arguments, raise_on_error=False,
                  on_response=reply.update, **kwargs)
    return reply


def stack_headers(stack: Any) -> Dict[str, str]:
    """The headers a raw `/mcp` request to a throwaway stack needs (its secret after Stage 13)."""
    return auth_headers()
