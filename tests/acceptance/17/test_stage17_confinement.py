"""Stage 17, EC1 (the confinement rule) and EC2 (every Tool, every path argument).

Host tier: the rule itself (`common.path_confinement.confine`), the envelope on a probe server
(`harness.probe_server`) and the four real servers with their chemistry, RCSB and Moldina stood
in (`harness.stubbed_tool_server`, whose `path_roots` is `(root.parent,)`, so `root` is the
call's one work folder), through Flask's test client with the shared secret. No socket.

    python3 -m pytest tests/acceptance/17/test_stage17_confinement.py -p no:cacheprovider

The symbolic-link cases skip where a link cannot be made (Windows without the privilege); CI's
Linux runners make them.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from stage17_support import (
    DEFAULT_PATH_ROOTS,
    ESCAPES,
    PATH_TOOLS,
    bad_path,
    make_layout,
    names_argument,
    post,
    symlink_or_skip,
    tool_call,
    tree,
    valid_arguments,
    with_bad,
)

from tests import harness

pytestmark = pytest.mark.acceptance


@pytest.fixture
def layout(tmp_path):
    return make_layout(tmp_path)


# ---------------------------------------------------------------------------
# EC1 — the rule: `confine(arguments, path_arguments, roots)`
# ---------------------------------------------------------------------------

def _confinement():
    from common import path_confinement

    return path_confinement


PATHS = ("output_dir", "inputs", "items[].path")


def _arguments(layout, **overrides):
    job = layout.job
    arguments = {"output_dir": str(job / "out"), "inputs": [str(job / "inputs" / "benzene.sdf")],
                 "items": [{"path": str(job / "docking" / "LIG_out.pdbqt"), "name": "LIG"}], "note": "../../x"}
    arguments.update(overrides)
    return arguments


def test_path_refused_is_a_value_error_naming_its_argument():
    """Design: "`class PathRefused(ValueError)` (`argument: str`)"."""
    module = _confinement()

    assert issubclass(module.PathRefused, ValueError)


@pytest.mark.parametrize("as_path", [False, True], ids=["str-roots", "path-roots"])
def test_paths_inside_one_work_folder_pass(layout, as_path):
    """EC1: absolute paths inside one work folder pass; a non-path argument is not
    looked at; roots may be strings or `Path`s."""
    roots = [layout.roots] if as_path else [str(layout.roots)]

    assert _confinement().confine(_arguments(layout), PATHS, roots) is None


def test_the_work_folder_itself_passes(layout):
    """EC1: a path "must resolve … to a work folder or a path below one" — the Job folder itself
    is a valid `output_dir`."""
    arguments = _arguments(layout, output_dir=str(layout.job))

    assert _confinement().confine(arguments, PATHS, [str(layout.roots)]) is None


def test_a_missing_path_inside_the_work_folder_passes(layout):
    """EC1: "The rule judges where a path resolves, not whether it exists"."""
    arguments = _arguments(layout, inputs=[str(layout.job / "not_there" / "ghost.sdf")],
                           output_dir=str(layout.job / "new" / "deeper"))

    assert _confinement().confine(arguments, PATHS, [str(layout.roots)]) is None


def test_an_argument_the_call_does_not_give_is_not_refused(layout):
    """EC1 applies to each path argument a call gives; leaving out an optional one, or giving an
    empty list, leaves nothing to confine."""
    arguments = {"inputs": [], "note": "x"}

    assert _confinement().confine(arguments, PATHS, [str(layout.roots)]) is None


@pytest.mark.parametrize("argument", PATHS)
@pytest.mark.parametrize("kind", ESCAPES)
def test_each_escape_is_refused_naming_the_argument(layout, monkeypatch, argument, kind):
    """EC1: "Each path argument must be absolute and must resolve (symlinks followed, `..`
    collapsed) to a work folder or a path below one, and all path arguments of one call must lie in the
    same work folder" — a plain name, an element of a list, a field of a list of objects."""
    module = _confinement()
    bad = bad_path(layout, kind, "inputs/benzene.sdf", monkeypatch)
    arguments = _arguments(layout)
    if argument == "output_dir":
        arguments["output_dir"] = bad
    elif argument == "inputs":
        arguments["inputs"].append(bad)
    else:
        arguments["items"].append({"path": bad, "name": "LIG2"})

    with pytest.raises(module.PathRefused) as caught:
        module.confine(arguments, PATHS, [str(layout.roots)])

    named = caught.value.argument
    if argument == "items[].path":
        assert "items" in named and "path" in named, named
    else:
        assert named == argument, named


def test_a_path_root_itself_is_not_inside_a_work_folder(layout):
    """EC1: a work folder is a first-level directory under a path root; the root is not one."""
    module = _confinement()

    with pytest.raises(module.PathRefused) as caught:
        module.confine(_arguments(layout, output_dir=str(layout.roots)), PATHS, [str(layout.roots)])

    assert caught.value.argument == "output_dir"


def test_a_sibling_folder_sharing_the_roots_name_prefix_is_outside(layout, tmp_path):
    """EC1: "inside" is by path, not by string prefix: `roots_evil/...` is not under `roots/`."""
    module = _confinement()
    evil = tmp_path / "roots_evil" / "job_s17_a" / "out"

    with pytest.raises(module.PathRefused):
        module.confine(_arguments(layout, output_dir=str(evil)), PATHS, [str(layout.roots)])


def test_a_link_inside_the_work_folder_to_inside_it_is_allowed(layout):
    """EC1: symlinks are followed: one that stays inside the work folder passes."""
    link = layout.job / "link_to_inputs"
    symlink_or_skip(link, layout.job / "inputs")

    arguments = _arguments(layout, inputs=[str(link / "benzene.sdf")])

    assert _confinement().confine(arguments, PATHS, [str(layout.roots)]) is None


def test_two_roots_each_hold_work_folders_but_one_call_stays_in_one(layout, tmp_path):
    """EC1: every root has its own work folders; a call whose paths lie in one work folder of
    either root passes, a call spanning two (in different roots) is refused."""
    module = _confinement()
    second_root = tmp_path / "second_root"
    (second_root / "job_c" / "inputs").mkdir(parents=True)
    roots = [str(layout.roots), str(second_root)]
    in_second = {"output_dir": str(second_root / "job_c" / "out"),
                 "inputs": [str(second_root / "job_c" / "inputs" / "x.sdf")]}

    assert module.confine(in_second, PATHS, roots) is None
    with pytest.raises(module.PathRefused):
        module.confine({**in_second, "inputs": [str(layout.job / "inputs" / "benzene.sdf")]}, PATHS, roots)


@pytest.mark.parametrize("value", [42, {"path": "/x"}, ["ok", 7]], ids=["number", "object", "list-with-number"])
def test_a_path_argument_that_is_not_a_string_is_refused(layout, value):
    """EC1: a path argument is a string or a list of strings; anything else cannot be checked,
    so it is refused rather than passed on."""
    module = _confinement()
    arguments = _arguments(layout)
    if isinstance(value, list):
        arguments["inputs"] = [str(layout.job / "inputs" / "benzene.sdf"), value[1]]
        argument = "inputs"
    else:
        arguments["output_dir"] = value
        argument = "output_dir"

    with pytest.raises(module.PathRefused) as caught:
        module.confine(arguments, PATHS, [str(layout.roots)])

    assert caught.value.argument == argument


# ---------------------------------------------------------------------------
# EC1 — in the envelope: -32602 before the handler runs, nothing written
# ---------------------------------------------------------------------------

def _probe(layout, ran, **settings):
    from common.mcp_base import MCPTool
    from common.schemas import MCPToolParameter

    def handler(**arguments):
        ran.append(arguments)
        Path(arguments.get("output_dir") or layout.tmp / "written_by_handler").mkdir(parents=True, exist_ok=True)
        return {"ok": True}

    parameters = [MCPToolParameter(name=name, type="any", description=name, required=False)
                  for name in ("output_dir", "inputs", "items", "note")]
    tool = MCPTool("write_files", "writes into output_dir", parameters, handler,
                   path_arguments=("output_dir", "inputs", "items[].path"))
    settings.setdefault("path_roots", (str(layout.roots),))
    return harness.probe_server([tool], **settings).app.test_client()


def test_a_call_inside_one_work_folder_runs(layout):
    ran = []
    client = _probe(layout, ran)

    status, body = post(client, tool_call("write_files", _arguments(layout)))

    assert status == 200 and body.get("result") == {"ok": True}, body
    assert len(ran) == 1 and (layout.job / "out").is_dir()


@pytest.mark.parametrize("argument", ["output_dir", "inputs", "items"])
@pytest.mark.parametrize("kind", ESCAPES)
def test_an_escape_is_answered_32602_naming_the_argument_before_the_handler_runs(layout, monkeypatch, argument, kind):
    """EC1: "Otherwise the call is answered -32602 with a message naming the argument, before the
    handler runs, and nothing is written or created"."""
    ran = []
    client = _probe(layout, ran)
    bad = bad_path(layout, kind, "written_elsewhere", monkeypatch)
    arguments = _arguments(layout)
    if argument == "output_dir":
        arguments["output_dir"] = bad
    elif argument == "inputs":
        arguments["inputs"].append(bad)
    else:
        arguments["items"].append({"path": bad, "name": "LIG2"})
    before = tree(layout.tmp)

    status, body = post(client, tool_call("write_files", arguments))

    assert status == 200 and "result" not in body, body
    assert body["error"]["code"] == -32602, body
    assert argument in body["error"]["message"], body
    assert ran == []
    assert tree(layout.tmp) == before


def test_a_missing_input_inside_the_work_folder_reaches_the_handler(layout):
    """EC1: "a missing input inside the work folder still reaches the handler, which reports it
    as today"."""
    ran = []
    client = _probe(layout, ran)
    arguments = _arguments(layout, inputs=[str(layout.job / "ghost.sdf")], output_dir=str(layout.job))

    status, body = post(client, tool_call("write_files", arguments))

    assert status == 200 and body.get("result") == {"ok": True}, body
    assert len(ran) == 1


def test_the_argument_name_check_comes_first(layout):
    """Design: "the confinement runs after the argument-name check, inside the -32602 rule": an
    unknown argument is what the refusal names, even beside an escaping path."""
    ran = []
    client = _probe(layout, ran)

    status, body = post(client, tool_call("write_files", _arguments(layout, output_dir=str(layout.outside), bogus=1)))

    assert body["error"]["code"] == -32602 and "bogus" in body["error"]["message"], body
    assert ran == []


def test_without_the_secret_the_call_is_401_and_runs_nothing(layout):
    """Authentication still comes first (Stage 13): an escaping call without the secret is 401."""
    ran = []
    client = _probe(layout, ran)

    status, body = post(client, tool_call("write_files", _arguments(layout, output_dir=str(layout.outside))), headers={})

    assert status == 401 and body["error"]["code"] == -32004, body
    assert ran == [] and not (layout.outside / "out").exists()


def test_a_tool_without_path_arguments_is_not_confined(layout):
    """Only the arguments a Tool declares as paths are confined: Stage 13's Tools keep working."""
    from common.mcp_base import MCPTool
    from common.schemas import MCPToolParameter

    tool = MCPTool("echo", "echo", [MCPToolParameter(name="text", type="string", description="t", required=False)],
                   lambda **a: {"got": a})
    client = harness.probe_server([tool], path_roots=(str(layout.roots),)).app.test_client()

    status, body = post(client, tool_call("echo", {"text": str(layout.outside)}))

    assert body.get("result") == {"got": {"text": str(layout.outside)}}, body


def test_an_mcp_tool_declares_no_path_arguments_by_default():
    """Design: "`MCPTool(..., path_arguments: tuple[str, ...] = ())`"."""
    from common.mcp_base import MCPTool

    tool = MCPTool("t", "d", [], lambda **a: {})

    assert tuple(tool.path_arguments) == ()


# ---------------------------------------------------------------------------
# EC1 — the settings: `ServerSettings.path_roots`, `MCP_PATH_ROOTS`
# ---------------------------------------------------------------------------

def test_the_default_path_roots():
    """EC1: "default `/app/orchestrator_output`, `/app/demo_output`, `/app/cache/validation`"."""
    from common.config import ServerSettings

    assert tuple(str(r) for r in ServerSettings().path_roots) == DEFAULT_PATH_ROOTS


def test_a_service_reads_its_path_roots_from_mcp_path_roots(monkeypatch, tmp_path):
    """EC1: "env `MCP_PATH_ROOTS`, `os.pathsep`-separated" — what a service's `main()` reads."""
    from common.mcp_bootstrap import load_server_config

    first, second = str(tmp_path / "first"), str(tmp_path / "second")
    monkeypatch.setenv("MCP_SHARED_SECRET", harness.TEST_SECRET)
    monkeypatch.setenv("MCP_PATH_ROOTS", os.pathsep.join([first, second]))

    settings, _secret = load_server_config()

    assert tuple(str(r) for r in settings.path_roots) == (first, second)


def test_without_mcp_path_roots_a_service_uses_the_defaults(monkeypatch):
    from common.mcp_bootstrap import load_server_config

    monkeypatch.setenv("MCP_SHARED_SECRET", harness.TEST_SECRET)
    monkeypatch.delenv("MCP_PATH_ROOTS", raising=False)

    settings, _secret = load_server_config()

    assert tuple(str(r) for r in settings.path_roots) == DEFAULT_PATH_ROOTS


# ---------------------------------------------------------------------------
# EC2 — every Tool, every path argument, through the four real servers
# ---------------------------------------------------------------------------

def _cases():
    for tool, (service, arguments) in PATH_TOOLS.items():
        for argument in arguments:
            for kind in ESCAPES:
                if kind == "second-work-folder" and len(arguments) == 1:
                    continue  # one path argument: its folder is the call's one work folder
                yield pytest.param(service, tool, argument, kind, id=f"{tool}-{argument}-{kind}")


@pytest.mark.parametrize("service, tool, argument, kind", list(_cases()))
def test_every_path_argument_of_every_tool_is_confined(layout, monkeypatch, service, tool, argument, kind):
    """EC2: "EC1 holds for the five Tools with path arguments … parametrised over the four
    services and these arguments, with a path outside every root, a `..` escape, a symlink
    escape, a relative path and a path in a second work folder. Each refusal holds with a valid
    shared secret"."""
    client = harness.stubbed_tool_server(service, layout.job).app.test_client()
    arguments = with_bad(tool, argument, layout, kind, monkeypatch)
    before = tree(layout.tmp)

    status, body = post(client, tool_call(tool, arguments))

    assert status == 200 and "result" not in body, body
    assert body["error"]["code"] == -32602, body
    assert names_argument(body["error"]["message"], argument), body
    assert tree(layout.tmp) == before


@pytest.mark.parametrize("tool", list(PATH_TOOLS))
def test_the_same_call_inside_one_work_folder_runs(layout, tool):
    """EC2's control: each Tool's call with every path inside the work folder is answered with
    its result, so the refusals above are about where the paths point."""
    service, _arguments = PATH_TOOLS[tool]
    client = harness.stubbed_tool_server(service, layout.job).app.test_client()

    status, body = post(client, tool_call(tool, valid_arguments(tool, layout)))

    assert status == 200 and "error" not in body, body
    assert body["result"]["status"] == "ok", body["result"]


@pytest.mark.parametrize("tool", list(PATH_TOOLS))
def test_a_tools_path_arguments_are_visible_on_it(layout, tool):
    """EC2: "A Tool's declared path arguments are visible on its `MCPTool.path_arguments`"."""
    service, expected = PATH_TOOLS[tool]
    server = harness.stubbed_tool_server(service, layout.job)

    assert set(server.tools[tool].path_arguments) == set(expected)


def test_search_ligands_has_no_path_arguments(layout):
    server = harness.stubbed_tool_server("rcsb_downloader", layout.job)

    assert tuple(server.tools["search_ligands"].path_arguments) == ()


#: The path arguments that had a relative default: Tool -> (service, argument).
FORMERLY_DEFAULTED = {"download_structures": ("rcsb_downloader", "save_dir"),
                      "prepare_ligands": ("ligand_preparer", "output_dir")}


@pytest.mark.parametrize("tool", list(FORMERLY_DEFAULTED))
def test_an_omitted_formerly_defaulted_path_is_refused_and_nothing_is_written(layout, monkeypatch, tool):
    """EC1: "A Tool whose path argument had a relative default … refuses a call that omits it
    with -32602" — and nothing lands relative to the service's working directory."""
    service, argument = FORMERLY_DEFAULTED[tool]
    cwd = layout.tmp / "service_cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    client = harness.stubbed_tool_server(service, layout.job).app.test_client()
    arguments = {k: v for k, v in valid_arguments(tool, layout).items() if k != argument}
    before = tree(layout.tmp)

    status, body = post(client, tool_call(tool, arguments))

    assert status == 200 and "result" not in body, body
    assert body["error"]["code"] == -32602 and argument in body["error"]["message"], body
    assert tree(cwd) == []
    assert tree(layout.tmp) == before


@pytest.mark.parametrize("tool", list(FORMERLY_DEFAULTED))
def test_a_formerly_defaulted_path_is_declared_required(layout, tool):
    """EC1: the Tool "now declares it required" (what `tools/list` tells a caller)."""
    service, argument = FORMERLY_DEFAULTED[tool]
    client = harness.stubbed_tool_server(service, layout.job).app.test_client()

    status, body = post(client, {"jsonrpc": "2.0", "id": "s17", "method": "tools/list"})

    [listed] = [t for t in body["result"]["tools"] if t["name"] == tool]
    [parameter] = [p for p in listed["parameters"] if p["name"] == argument]
    assert parameter["required"] is True, parameter
