"""The tool-call port's contract: what every `ToolServices` promises (`common/tool_port.py`),
checked on `FakeToolServices`, on `HttpToolServices` over a scripted wire to real `MCPServer`
envelopes (host tier, no socket), and on `HttpToolServices` against a throwaway stack (`-m docker`).

    python3 -m pytest tests/contract/13 -p no:cacheprovider
    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/contract/13 -m docker -p no:cacheprovider

Stage 13 exit criterion 10 ("`tests/contract/13/` passes for `FakeToolServices` on the host tier
and for `HttpToolServices` against a throwaway stack").

A third implementation joins the scripted part by being listed in `tests/contract/implementations.py`
(the builder's file, not frozen) as `TOOL_SERVICES_IMPLEMENTATIONS = [obj, ...]`, each object having
`id: str`, `build(monkeypatch, tools, *, healthy=True) -> ToolServices` and
`unreachable(monkeypatch, tool) -> ToolServices`, with the meaning `_Fake` below gives them.
"""

from __future__ import annotations

import sys
import types
import uuid
from pathlib import Path
from typing import Any, Callable, Dict

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tool_wire import Wire  # noqa: E402

from tests import harness  # noqa: E402

pytestmark = pytest.mark.acceptance

#: Every argument name a scripted Tool of this suite may be called with (the HTTP side declares
#: them, because a service refuses names its Tool does not declare).
ARGUMENT_NAMES = ("text", "n", "ratio", "flag", "nothing", "items", "nested")

SERVICE_NAMES = ("rcsb_downloader", "ligand_preparer", "protein_preparer", "moldina_runner")


class Failure(Exception):
    """Raised by a scripted Tool: the Tool fails with this reason."""


def _port():
    from common import tool_port

    return tool_port


# ---------------------------------------------------------------------------
# implementations
# ---------------------------------------------------------------------------

class _Fake:
    id = "fake"

    def build(self, _monkeypatch, tools: Dict[str, Callable[[dict], Any]], *, healthy: bool = True):
        from common.tool_fake import FakeToolServices

        port = _port()

        def wrap(run):
            def handler(arguments):
                try:
                    return run(arguments)
                except Failure as exc:
                    raise port.ToolRefusedError(service="", tool="", code=-32000,
                                                message=f"Tool execution failed: {exc}", http_status=200) from exc
            return handler

        return FakeToolServices({name: wrap(run) for name, run in tools.items()}, healthy=healthy)

    def unreachable(self, _monkeypatch, tool: str):
        from common.tool_fake import FakeToolServices

        port = _port()

        def handler(_arguments):
            raise port.ToolUnreachableError(service="", tool=tool, message="connection refused")

        return FakeToolServices({tool: handler})


class _HttpOverWire:
    """`HttpToolServices` whose four URLs reach four real `MCPServer` envelopes (built by
    `harness.probe_server`) through the scripted wire."""

    id = "http-wire"
    URLS = {name: f"http://{name.replace('_', '-')}.test:{8001 + i}" for i, name in enumerate(SERVICE_NAMES)}

    def build(self, monkeypatch, tools: Dict[str, Callable[[dict], Any]], *, healthy: bool = True):
        from common.mcp_base import MCPTool
        from common.mcp_client import HttpToolServices
        from common.schemas import MCPToolParameter

        def handler(run):
            def call(**arguments):
                try:
                    return run(arguments)
                except Failure as exc:
                    # A deliberate refusal (a ValueError), whose message the envelope hands back.
                    raise ValueError(str(exc)) from exc
            return call

        declared = [MCPToolParameter(name=n, type="any", description=n, required=False) for n in ARGUMENT_NAMES]
        wire = Wire(monkeypatch)
        if healthy:
            for url in self.URLS.values():
                probe = harness.probe_server(
                    [MCPTool(name, f"scripted {name}", list(declared), handler(run)) for name, run in tools.items()]
                )
                wire.app(url, probe.app)
        return HttpToolServices(self.URLS, harness.TEST_SECRET)

    def unreachable(self, monkeypatch, tool: str):
        from common.mcp_client import HttpToolServices

        Wire(monkeypatch)  # no route: every request is refused
        return HttpToolServices(self.URLS, harness.TEST_SECRET)


def _registered() -> list:
    if not (Path(__file__).resolve().parents[1] / "implementations.py").exists():
        return []
    from tests.contract import implementations

    return list(getattr(implementations, "TOOL_SERVICES_IMPLEMENTATIONS", ()))


SCRIPTED = [_Fake(), _HttpOverWire(), *_registered()]
every_implementation = pytest.mark.parametrize("impl", SCRIPTED, ids=lambda i: i.id)


def echo(arguments: dict) -> dict:
    return {"got": dict(arguments)}


# ---------------------------------------------------------------------------
# scripted implementations (host tier)
# ---------------------------------------------------------------------------

@every_implementation
def test_a_tool_reply_reaches_the_caller_as_the_tools_own_object(impl, monkeypatch):
    tools = impl.build(monkeypatch, {"echo": echo})

    reply = tools.call("ligand_preparer", "echo", {"text": "hi", "n": 3})

    assert reply == {"got": {"text": "hi", "n": 3}}
    assert isinstance(reply, dict)


@every_implementation
def test_arguments_arrive_as_given(impl, monkeypatch):
    tools = impl.build(monkeypatch, {"echo": echo})
    arguments = {"text": "été \N{GREEK SMALL LETTER ALPHA}", "n": -7, "ratio": 2.5, "flag": False,
                 "nothing": None, "items": [1, "two", [3.0]], "nested": {"a": {"b": [True, None]}}}

    assert tools.call("moldina_runner", "echo", arguments) == {"got": arguments}


@every_implementation
def test_arguments_may_be_any_mapping_and_are_left_as_they_were(impl, monkeypatch):
    tools = impl.build(monkeypatch, {"echo": echo})
    original = {"text": "x", "items": [1, 2]}
    view = types.MappingProxyType(original)

    assert tools.call("rcsb_downloader", "echo", view) == {"got": {"text": "x", "items": [1, 2]}}
    assert original == {"text": "x", "items": [1, 2]}


@every_implementation
def test_every_service_name_is_accepted(impl, monkeypatch):
    tools = impl.build(monkeypatch, {"echo": echo})

    for service in SERVICE_NAMES:
        assert tools.call(service, "echo", {"n": 1}) == {"got": {"n": 1}}, service


@every_implementation
@pytest.mark.parametrize("service", ["", "rcsb-downloader", "ui", "RCSB_DOWNLOADER", "ollama"])
def test_a_service_outside_the_four_is_a_value_error(impl, monkeypatch, service):
    tools = impl.build(monkeypatch, {"echo": echo})

    with pytest.raises(ValueError):
        tools.call(service, "echo", {})


def test_the_ports_service_names_are_the_four_tool_services():
    assert tuple(_port().SERVICE_NAMES) == SERVICE_NAMES


@every_implementation
def test_an_unknown_tool_is_refused_with_32601_naming_service_and_tool(impl, monkeypatch):
    port = _port()
    tools = impl.build(monkeypatch, {"echo": echo})

    with pytest.raises(port.ToolRefusedError) as caught:
        tools.call("protein_preparer", "no_such_tool", {})

    error = caught.value
    assert error.code == -32601
    assert error.service == "protein_preparer" and error.tool == "no_such_tool"
    assert isinstance(error.message, str) and error.message
    assert isinstance(error.http_status, int)
    assert isinstance(error, port.ToolCallError) and isinstance(error, RuntimeError)
    assert not isinstance(error, port.ToolAuthError)


@every_implementation
def test_a_failing_tool_reaches_the_caller_with_32000_and_its_reason(impl, monkeypatch):
    port = _port()

    def broken(_arguments):
        raise Failure("the PDB ID 9ZZZ does not exist")

    tools = impl.build(monkeypatch, {"broken": broken})

    with pytest.raises(port.ToolRefusedError) as caught:
        tools.call("rcsb_downloader", "broken", {})

    assert caught.value.code == -32000
    assert "the PDB ID 9ZZZ does not exist" in caught.value.message
    assert "the PDB ID 9ZZZ does not exist" in str(caught.value)


@every_implementation
@pytest.mark.parametrize("reply", [[1, 2], None, "ok", 3], ids=["list", "none", "string", "number"])
def test_a_reply_that_is_not_an_object_is_a_reply_error(impl, monkeypatch, reply):
    port = _port()
    tools = impl.build(monkeypatch, {"odd": lambda _a: reply})

    with pytest.raises(port.ToolReplyError) as caught:
        tools.call("ligand_preparer", "odd", {})

    assert caught.value.service == "ligand_preparer" and caught.value.tool == "odd"
    assert isinstance(caught.value, port.ToolCallError) and isinstance(caught.value, RuntimeError)


@every_implementation
def test_no_reply_is_an_unreachable_error(impl, monkeypatch):
    port = _port()
    tools = impl.unreachable(monkeypatch, "echo")

    with pytest.raises(port.ToolUnreachableError) as caught:
        tools.call("moldina_runner", "echo", {})

    assert caught.value.tool == "echo"
    assert isinstance(caught.value, port.ToolCallError) and isinstance(caught.value, RuntimeError)


@every_implementation
def test_healthy_reports_each_of_the_four_services(impl, monkeypatch):
    tools = impl.build(monkeypatch, {"echo": echo})

    health = tools.healthy()

    assert health == {name: True for name in SERVICE_NAMES}


@every_implementation
def test_unhealthy_services_are_reported_false_not_raised(impl, monkeypatch):
    tools = impl.build(monkeypatch, {"echo": echo}, healthy=False)

    health = tools.healthy()

    assert set(health) == set(SERVICE_NAMES)
    assert all(value is False for value in health.values()), health


def test_the_error_types_form_one_family():
    port = _port()

    assert issubclass(port.ToolCallError, RuntimeError)
    for name in ("ToolUnreachableError", "ToolRefusedError", "ToolReplyError", "ToolAuthError"):
        assert issubclass(getattr(port, name), port.ToolCallError), name
    assert issubclass(port.ToolAuthError, port.ToolRefusedError)
    for a, b in (("ToolUnreachableError", "ToolRefusedError"), ("ToolUnreachableError", "ToolReplyError"),
                 ("ToolRefusedError", "ToolReplyError")):
        assert not issubclass(getattr(port, a), getattr(port, b)), (a, b)
        assert not issubclass(getattr(port, b), getattr(port, a)), (b, a)


# ---------------------------------------------------------------------------
# HttpToolServices against a throwaway stack (docker tier)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def live(throwaway_stack):
    return harness.stack_tool_services(throwaway_stack)


@pytest.mark.docker
def test_live_a_tool_reply_reaches_the_caller(live):
    """`prepare_ligands` with no ligands does no chemistry and answers with a failed batch: a
    Tool's reply, which the port hands over as it is."""
    out = f"/app/orchestrator_output/contract13_{uuid.uuid4().hex[:8]}"

    reply = live.call("ligand_preparer", "prepare_ligands", {"ligand_paths": [], "output_dir": out}, timeout=120)

    assert isinstance(reply, dict)
    assert reply["status"] == "failed" and reply["errors"], reply


@pytest.mark.docker
def test_live_an_unknown_tool_is_refused_with_32601(live):
    port = _port()

    with pytest.raises(port.ToolRefusedError) as caught:
        live.call("rcsb_downloader", "no_such_tool", {}, timeout=60)

    assert caught.value.code == -32601
    assert caught.value.service == "rcsb_downloader" and caught.value.tool == "no_such_tool"


@pytest.mark.docker
def test_live_a_missing_required_argument_is_refused_with_32602(live):
    port = _port()

    with pytest.raises(port.ToolRefusedError) as caught:
        live.call("moldina_runner", "run_docking", {}, timeout=60)

    assert caught.value.code == -32602


@pytest.mark.docker
def test_live_a_failing_tool_reaches_the_caller_with_32000(live):
    """Five copies with `co_dock` are over the cap: `moldina-runner` refuses before any work.
    Every path lies in the call's one work folder (none of the inputs need exist)."""
    port = _port()
    work = f"/app/orchestrator_output/contract13_{uuid.uuid4().hex[:8]}"
    five = [f"{work}/prepared/L{i}.pdbqt" for i in range(5)]

    with pytest.raises(port.ToolRefusedError) as caught:
        live.call("moldina_runner", "run_docking",
                  {"receptor_path": f"{work}/prepared/r.pdbqt", "ligand_paths": five,
                   "output_dir": f"{work}/docking_results",
                   "center": [0.0, 0.0, 0.0], "box_size": [20.0, 20.0, 20.0], "co_dock": True}, timeout=120)

    assert caught.value.code == -32000
    assert "MAX_CO_DOCK_LIGANDS" in caught.value.message


@pytest.mark.docker
def test_live_healthy_reports_all_four(live):
    assert live.healthy() == {name: True for name in SERVICE_NAMES}


@pytest.mark.docker
def test_live_a_wrong_secret_is_an_auth_error(throwaway_stack, live):
    from common.mcp_client import HttpToolServices

    port = _port()
    urls = {name: throwaway_stack.url(name.replace("_", "-")) for name in SERVICE_NAMES}
    wrong = HttpToolServices(urls, "w" * 48)

    with pytest.raises(port.ToolAuthError) as caught:
        wrong.call("rcsb_downloader", "search_ligands", {"name": "heme"}, timeout=60)

    assert caught.value.code == -32004 and caught.value.http_status == 401


@pytest.mark.docker
def test_live_no_service_is_an_unreachable_error():
    from common.mcp_client import HttpToolServices

    port = _port()
    closed = {name: "http://127.0.0.1:9" for name in SERVICE_NAMES}
    tools = HttpToolServices(closed, harness.TEST_SECRET)

    with pytest.raises(port.ToolUnreachableError):
        tools.call("rcsb_downloader", "search_ligands", {"name": "heme"}, timeout=10)
    assert tools.healthy() == {name: False for name in SERVICE_NAMES}
