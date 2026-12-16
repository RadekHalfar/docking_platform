"""The tool-call port's contract with path confinement on (Stage 17, EC1 and EC2 as the port's
caller sees them): Stage 13's suite (`tests/contract/13/test_13_tool_port_contract.py`, frozen,
not edited) re-run on confined Tools, plus the refusal: a call whose path argument escapes its one
work folder reaches the caller as `ToolRefusedError` with code -32602 naming the argument, and the
Tool does not run.

    python3 -m pytest tests/contract/17 -p no:cacheprovider
    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/contract/17 -m docker -p no:cacheprovider

Implementations (host tier):
- `fake`: `FakeToolServices` behind the stage's `common.path_confinement.confine`, mapping
  `PathRefused` to `ToolRefusedError(-32602)` as a scripted service does;
- `http-wire`: `HttpToolServices` over Stage 13's scripted wire to real `MCPServer` envelopes
  (`harness.probe_server`) whose Tools declare `MCPTool.path_arguments` and whose settings name
  the path roots: the refusal is the envelope's own.

Another implementation joins by being listed in `tests/contract/implementations.py` (the builder's
file, not frozen) as `CONFINED_TOOL_SERVICES_IMPLEMENTATIONS = [obj, ...]`, each object having
`id: str`, `build_confined(monkeypatch, tools, *, path_arguments, roots, healthy=True) ->
ToolServices` and `unreachable(monkeypatch, tool) -> ToolServices`, with the meaning the two below
give them.
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Sequence

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "13"))

import test_13_tool_port_contract as base  # noqa: E402
from tool_wire import Wire  # noqa: E402

from tests import harness  # noqa: E402

pytestmark = pytest.mark.acceptance

#: The confined Tools' path arguments: a string, a list of strings, a list-of-objects field.
PATH_ARGUMENTS = ("path", "paths", "entries[].path")
ARGUMENT_NAMES = (*base.ARGUMENT_NAMES, "path", "paths", "entries")


def _port():
    from common import tool_port

    return tool_port


class _ConfinedFake(base._Fake):
    id = "fake-confined"

    def build_confined(self, monkeypatch, tools: Dict[str, Callable[[dict], Any]], *,
                       path_arguments: Sequence[str], roots: Sequence[Any], healthy: bool = True):
        inner = self.build(monkeypatch, tools, healthy=healthy)
        return _Confining(inner, tuple(tools), tuple(path_arguments), tuple(roots))


class _Confining:
    """A `ToolServices` that confines each call to a scripted Tool before *inner* answers it."""

    def __init__(self, inner, tools, path_arguments, roots):
        self._inner, self._tools, self._paths, self._roots = inner, tools, path_arguments, roots

    def call(self, service: str, tool: str, arguments, *, timeout: float = 300) -> dict:
        from common.path_confinement import PathRefused, confine

        if service in base.SERVICE_NAMES and tool in self._tools:
            try:
                confine(dict(arguments), self._paths, self._roots)
            except PathRefused as exc:
                raise _port().ToolRefusedError(service=service, tool=tool, code=-32602,
                                               message=f"Invalid params: {exc}", http_status=200) from exc
        return self._inner.call(service, tool, arguments, timeout=timeout)

    def healthy(self):
        return self._inner.healthy()


class _ConfinedHttp(base._HttpOverWire):
    id = "http-wire-confined"

    def build_confined(self, monkeypatch, tools: Dict[str, Callable[[dict], Any]], *,
                       path_arguments: Sequence[str], roots: Sequence[Any], healthy: bool = True):
        # MCPToolError: Stage 16's deliberate refusal, the one whose reason reaches the caller.
        from common.mcp_base import MCPTool, MCPToolError
        from common.mcp_client import HttpToolServices
        from common.schemas import MCPToolParameter

        def handler(run):
            def call(**arguments):
                try:
                    return run(arguments)
                except base.Failure as exc:
                    raise MCPToolError(str(exc)) from exc
            return call

        declared = [MCPToolParameter(name=n, type="any", description=n, required=False) for n in ARGUMENT_NAMES]
        wire = Wire(monkeypatch)
        if healthy:
            for url in self.URLS.values():
                probe = harness.probe_server(
                    [MCPTool(name, f"scripted {name}", list(declared), handler(run),
                             path_arguments=tuple(path_arguments)) for name, run in tools.items()],
                    path_roots=tuple(str(root) for root in roots))
                wire.app(url, probe.app)
        return HttpToolServices(self.URLS, harness.TEST_SECRET)


def _registered() -> list:
    if not (Path(__file__).resolve().parents[1] / "implementations.py").exists():
        return []
    from tests.contract import implementations

    return list(getattr(implementations, "CONFINED_TOOL_SERVICES_IMPLEMENTATIONS", ()))


CONFINED = [_ConfinedFake(), _ConfinedHttp(), *_registered()]
every_implementation = pytest.mark.parametrize("impl", CONFINED, ids=lambda i: i.id)


class _World:
    """A path root with two work folders and a folder outside it, under one test's temp dir."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.root = tmp / "roots"
        self.work = self.root / "job_k17"
        self.second = self.root / "job_k17b"
        self.outside = tmp / "outside"
        for folder in (self.work, self.second, self.outside):
            folder.mkdir(parents=True)
            (folder / "in.sdf").write_text("x\n", encoding="utf-8")


@pytest.fixture
def world(tmp_path):
    return _World(tmp_path)


class _Adapter:
    """Stage 13's implementation interface over a confined implementation, so its tests run on it."""

    def __init__(self, impl, world: _World):
        self.impl, self.world = impl, world
        self.id = impl.id

    def build(self, monkeypatch, tools, *, healthy: bool = True):
        return self.impl.build_confined(monkeypatch, tools, path_arguments=PATH_ARGUMENTS,
                                        roots=(self.world.root,), healthy=healthy)

    def unreachable(self, monkeypatch, tool):
        return self.impl.unreachable(monkeypatch, tool)


# ---------------------------------------------------------------------------
# Stage 13's contract, on confined Tools
# ---------------------------------------------------------------------------

def _assert_base_check_holds(check, adapter, monkeypatch, *arguments) -> None:
    """Run one of Stage 13's frozen checks on *adapter*: its own asserts and `pytest.raises` judge
    the implementation; it returns nothing when they hold."""
    outcome = check(adapter, monkeypatch, *arguments)
    assert outcome is None, f"{check.__name__} returned {outcome!r}"


BASE_TESTS = [
    base.test_a_tool_reply_reaches_the_caller_as_the_tools_own_object,
    base.test_arguments_arrive_as_given,
    base.test_arguments_may_be_any_mapping_and_are_left_as_they_were,
    base.test_every_service_name_is_accepted,
    base.test_an_unknown_tool_is_refused_with_32601_naming_service_and_tool,
    base.test_a_failing_tool_reaches_the_caller_with_32000_and_its_reason,
    base.test_no_reply_is_an_unreachable_error,
    base.test_healthy_reports_each_of_the_four_services,
    base.test_unhealthy_services_are_reported_false_not_raised,
]


@every_implementation
@pytest.mark.parametrize("check", BASE_TESTS, ids=lambda f: f.__name__[len("test_"):])
def test_stage_13s_contract_holds_on_confined_tools(impl, check, monkeypatch, world):
    _assert_base_check_holds(check, _Adapter(impl, world), monkeypatch)


@every_implementation
@pytest.mark.parametrize("service", ["", "rcsb-downloader", "ui"])
def test_a_service_outside_the_four_is_still_a_value_error(impl, monkeypatch, world, service):
    _assert_base_check_holds(base.test_a_service_outside_the_four_is_a_value_error,
                             _Adapter(impl, world), monkeypatch, service)


@every_implementation
@pytest.mark.parametrize("reply", [[1, 2], None], ids=["list", "none"])
def test_a_reply_that_is_not_an_object_is_still_a_reply_error(impl, monkeypatch, world, reply):
    _assert_base_check_holds(base.test_a_reply_that_is_not_an_object_is_a_reply_error,
                             _Adapter(impl, world), monkeypatch, reply)


# ---------------------------------------------------------------------------
# The refusal
# ---------------------------------------------------------------------------

def _recording():
    ran = []

    def tool(arguments):
        ran.append(dict(arguments))
        return {"got": dict(arguments)}

    return ran, tool


def _inside(world: _World) -> dict:
    return {"path": str(world.work / "out"), "paths": [str(world.work / "in.sdf")],
            "entries": [{"id": "a", "path": str(world.work / "a_out.pdbqt")}], "n": 1}


@every_implementation
def test_a_call_inside_one_work_folder_is_answered_as_it_was(impl, monkeypatch, world):
    ran, tool = _recording()
    tools = _Adapter(impl, world).build(monkeypatch, {"write": tool})

    reply = tools.call("ligand_preparer", "write", _inside(world))

    assert reply == {"got": _inside(world)}
    assert ran == [_inside(world)]


def _escape(world: _World, kind: str, monkeypatch) -> str:
    if kind == "outside-every-root":
        return str(world.outside / "in.sdf")
    if kind == "dotdot-escape":
        return str(world.work) + os.sep + os.path.join("..", "..", "outside", "in.sdf")
    if kind == "relative":
        monkeypatch.chdir(world.work)
        return "in.sdf"
    if kind == "second-work-folder":
        return str(world.second / "in.sdf")
    if kind == "symlink-escape":
        link = world.work / "link"
        try:
            os.symlink(world.outside, link, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"cannot create a symbolic link here: {exc}")
        return str(link / "in.sdf")
    raise AssertionError(kind)


def _with(arguments: dict, argument: str, bad: str) -> dict:
    if argument == "path":
        return {**arguments, "path": bad}
    if argument == "paths":
        return {**arguments, "paths": [*arguments["paths"], bad]}
    return {**arguments, "entries": [*arguments["entries"], {"id": "b", "path": bad}]}


@every_implementation
@pytest.mark.parametrize("argument", ["path", "paths", "entries[].path"])
@pytest.mark.parametrize("kind", ["outside-every-root", "dotdot-escape", "symlink-escape", "relative",
                                  "second-work-folder"])
def test_an_escaping_path_is_refused_with_32602_naming_the_argument(impl, monkeypatch, world, argument, kind):
    port = _port()
    ran, tool = _recording()
    tools = _Adapter(impl, world).build(monkeypatch, {"write": tool})
    arguments = _with(_inside(world), argument, _escape(world, kind, monkeypatch))

    with pytest.raises(port.ToolRefusedError) as caught:
        tools.call("moldina_runner", "write", arguments)

    error = caught.value
    assert error.code == -32602
    assert error.service == "moldina_runner" and error.tool == "write"
    named = ("entries", "path") if argument == "entries[].path" else (argument,)
    assert all(part in error.message for part in named), error.message
    assert not isinstance(error, port.ToolAuthError)
    assert isinstance(error, port.ToolCallError)
    assert ran == [], "the Tool ran"


@every_implementation
def test_a_path_that_is_not_a_string_is_refused_with_32602(impl, monkeypatch, world):
    port = _port()
    ran, tool = _recording()
    tools = _Adapter(impl, world).build(monkeypatch, {"write": tool})

    with pytest.raises(port.ToolRefusedError) as caught:
        tools.call("rcsb_downloader", "write", {**_inside(world), "path": 7})

    assert caught.value.code == -32602 and "path" in caught.value.message
    assert ran == []


# ---------------------------------------------------------------------------
# HttpToolServices against a throwaway stack (docker tier)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def live(throwaway_stack):
    return harness.stack_tool_services(throwaway_stack)


@pytest.mark.docker
def test_live_an_output_dir_outside_the_roots_is_refused_with_32602(live):
    port = _port()

    with pytest.raises(port.ToolRefusedError) as caught:
        live.call("ligand_preparer", "prepare_ligands",
                  {"ligand_paths": [], "output_dir": f"/tmp/contract17_{uuid.uuid4().hex[:8]}"}, timeout=120)

    assert caught.value.code == -32602
    assert "output_dir" in caught.value.message
    assert caught.value.service == "ligand_preparer" and caught.value.tool == "prepare_ligands"


@pytest.mark.docker
def test_live_an_output_dir_in_a_work_folder_is_answered(live):
    out = f"/app/orchestrator_output/contract17_{uuid.uuid4().hex[:8]}/prepared"

    reply = live.call("ligand_preparer", "prepare_ligands", {"ligand_paths": [], "output_dir": out}, timeout=120)

    assert isinstance(reply, dict) and "status" in reply, reply
