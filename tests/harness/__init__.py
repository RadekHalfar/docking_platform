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

The orchestrator, the CLI and the GUI bridge are built here on the tool-call port
(`common.tool_port`), and servers are given their `ServerSettings` and the shared secret.

Imports of the code under test happen inside the functions, so this package imports in a plain
interpreter and inside any service image (no Flask, RDKit or NiceGUI at import time).
"""

from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, NamedTuple, Optional, Sequence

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
    *tools*; *kwargs* (`verbosity`, `on_message`) pass through. Its workspace is the repository
    whatever folder the process started in, so *root*'s paths reach the Tools as they are instead
    of mapped to the containers' `/app`."""
    from services.llm_orchestrator.orchestrator import WorkflowOrchestrator

    built = WorkflowOrchestrator(output_base=str(root), tools=tools, **kwargs)
    built.workspace_root = Path(__file__).resolve().parents[2]
    return built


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


#: Real RCSB replies, recorded once and kept byte for byte ("Recorded fixtures" in the
#: acceptance page beside this folder says how to record them again).
_RCSB_RECORDING = Path(__file__).resolve().parents[2] / "docs" / "stages" / "22" / "rcsb-fixtures"


def _recorded_hits(name: str) -> list:
    document = json.loads((_RCSB_RECORDING / name).read_bytes())
    return [(str(entry["identifier"]), float(entry["score"])) for entry in document["result_set"]]


def structure_source_fixtures() -> Dict[str, Any]:
    """The recorded RCSB replies as keyword arguments for `fake_structure_source`: 6LU7 as PDB,
    HEM as SDF, and the "urea" and "heme" searches (hits in RCSB's order, scores as floats)."""
    return {
        "structures": {"6LU7.pdb": (_RCSB_RECORDING / "6LU7.pdb").read_bytes()},
        "components": {"HEM.sdf": (_RCSB_RECORDING / "HEM_ideal.sdf").read_bytes()},
        "searches": {"urea": _recorded_hits("search_urea.json"), "heme": _recorded_hits("search_heme.json")},
    }


def fake_structure_source(structures: Mapping[str, bytes] = {}, components: Mapping[str, bytes] = {},
                          searches: Mapping[str, Sequence[Any]] = {}, *, fail: Mapping[str, Any] = {}) -> Any:
    """A `FakeStructureSource`: *structures* keyed `"<PDB_ID>.<fmt>"`, *components* keyed
    `"<COMPONENT_ID>.<fmt>"`, *searches* keyed by query text (`(id, score)` pairs), *fail* keyed by
    an ID or query text (the error any call naming it raises). Anything absent: a fetch is
    `NotFound`, a search has no hits."""
    from services.rcsb_downloader.structure_source_fake import FakeStructureSource

    return FakeStructureSource(structures, components, searches, fail=fail)


def structure_source_error(kind: str, url: str) -> Any:
    """The port's error named *kind* (`"NotFound"`, `"SourceUnavailable"`, `"BadResponse"`),
    carrying *url*."""
    from services.rcsb_downloader import structure_source

    return getattr(structure_source, kind)(f"{kind}: {url}", url=url)


def rcsb_downloader_server(root: Path, downloader: Any) -> Any:
    """The real `RCSBDownloaderServer` serving *downloader*, Tools registered; cache under *root*,
    default `ServerSettings` with path roots `(root.parent,)` (so *root* is the calls' work
    folder), `TEST_SECRET`. Opens no socket."""
    from services.rcsb_downloader.server import RCSBDownloaderServer

    server = RCSBDownloaderServer(port=0, host="127.0.0.1", cache_dir=str(Path(root) / "server-cache"),
                                  settings=_work_folder_settings(root, {}), shared_secret=TEST_SECRET,
                                  downloader=downloader)
    server.setup_tools()
    return server


def moldina_runner_printing(root: Path, stdout: str, *, stderr: str = "", poses: int = 2) -> Any:
    """A `MoldinaRunner` (cache under *root*, Linux paths) whose process step exits 0 printing
    *stdout* and *stderr* and writes *poses* `MODEL` records holding the ligand file's text at
    `--out`; everything else is the real runner. Imports without RDKit."""
    from tests import service_stubs

    return service_stubs.stub_moldina_runner(str(root), stdout=stdout, stderr=stderr, poses=poses)


class MoldinaRecording(NamedTuple):
    """One recording docking runner: the runner, a real server over it, and the argv of every
    invocation of the binary, in call order."""

    runner: Any
    server: Any
    commands: list


def moldina_recording(root: Path, *, stdout: Optional[str] = None, poses: Optional[int] = None) -> MoldinaRecording:
    """A `MoldinaRunner` as `moldina_runner_printing` builds it (its process step the stand-in
    that writes *poses* poses and prints *stdout*, the stand-in's own defaults when neither is
    given), the real `MoldinaRunnerServer` serving it (Tools registered, `TEST_SECRET`, path roots
    `(root.parent,)`, cache under *root*), and the full command line of every invocation: nothing
    on disk records the command line the binary is given."""
    from tests import service_stubs

    root = Path(root)
    runner = service_stubs.stub_moldina_runner(str(root / "stub-cache"),
                                              stdout=stdout or service_stubs.MODE_TABLE, poses=poses)
    commands: list = []
    invoke = runner._run_process

    def record(cmd: Sequence[str], stop_check: Callable[[], bool]) -> Any:
        commands.append(list(cmd))
        return invoke(cmd, stop_check)

    runner._run_process = record
    module, name = _SERVER_CLASSES["moldina_runner"]
    server_class = getattr(importlib.import_module(module), name)
    server = server_class(port=0, host="127.0.0.1", cache_dir=str(Path(root) / "server-cache"),
                          settings=_work_folder_settings(root, {}), shared_secret=TEST_SECRET,
                          runner=runner)
    server.setup_tools()
    return MoldinaRecording(runner, server, commands)


def dock_requests(root: Path, *, runs: int = 2,
                  parameters: Optional[Mapping[str, Any]] = None) -> list:
    """The `run_docking` arguments of each of *runs* successive Workflow runs of one Job under
    *root*, one entry per run in run order. The real orchestrator runs the four Steps of a dock
    Workflow on `fake_tools` answering as the Tools' contract examples do
    (`tests/harness/workflow_replies.py`), its Parameters *parameters* over the Workflow's own
    defaults."""
    from services.llm_orchestrator import WorkflowParser, WorkflowStateManager
    from services.llm_orchestrator.orchestrator import VERBOSITY_LOW
    from tests.harness.workflow_replies import DOCK_STEPS, WorkflowReplies

    root = Path(root)
    job = "job_dock_requests"
    replies = WorkflowReplies()
    workflow = WorkflowParser().validate_workflow(
        {"services": list(DOCK_STEPS), "parameters": dict(parameters or {})})
    state_manager = WorkflowStateManager(root / job)
    state_manager.save_parameters_checkpoint(dict(workflow["parameters"]), source="initial_parse")
    built = orchestrator(root, fake_tools(replies.handlers()), verbosity=VERBOSITY_LOW,
                         on_message=lambda _message: None)
    for _run in range(runs):
        built.execute_workflow({"services": list(DOCK_STEPS), "parameters": dict(workflow["parameters"])},
                              job_id=job, state_manager=state_manager)
    return replies.dock_arguments


class ReceptorFiles(NamedTuple):
    """A prepared receptor: its PDBQT and the prepared PDB beside it."""

    pdbqt: str
    pdb: str


def receptor_with_atoms_at(path: Path, coords: Sequence[Sequence[float]]) -> ReceptorFiles:
    """A prepared receptor pair: *path* (a PDBQT) and the prepared PDB beside it
    (`common.receptor_files.prepared_pdb_path`), each holding one `ATOM` record per
    `(x, y, z)` of *coords*; parent folders created."""
    from common.receptor_files import prepared_pdb_path

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = "".join(
        f"ATOM  {serial:5d}  CA  ALA A{serial:4d}    {x:8.3f}{y:8.3f}{z:8.3f}"
        "  1.00  0.00     0.000 C\n"
        for serial, (x, y, z) in enumerate(coords, start=1))
    pdb = Path(prepared_pdb_path(str(path)))
    path.write_text(lines + "TER\n", encoding="utf-8")
    pdb.write_text(lines.replace("     0.000 C\n", "           C\n") + "END\n", encoding="utf-8")
    return ReceptorFiles(str(path), str(pdb))


#: One SDF record of a single carbon atom; `{name}` is its title line.
_SDF_RECORD = """{name}
     RDKit          3D

  1  0  0  0  0  0  0  0  0  0999 V2000
    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
M  END
$$$$
"""

#: The same record with a counts line that promises two atoms and one atom line: RDKit's
#: `SDMolSupplier` yields None for it, and the stand-in reader of `tests/service_stubs.py`
#: reports the same record as unreadable.
_SDF_BAD_RECORD = """{name}
     RDKit          3D

  2  0  0  0  0  0  0  0  0  0999 V2000
    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
M  END
$$$$
"""


def sdf_with_unreadable_record(path: Path, *, records: int = 3, bad: Any = 2) -> Path:
    """An SDF of *records* records at *path*; *bad* is the 1-based position of the record
    RDKit cannot read (`0`: no bad record, `"all"`: every record). Parent folders created."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    templates = {False: _SDF_RECORD, True: _SDF_BAD_RECORD}
    blocks = [templates[bad in ("all", position)].format(name=f"record{position}")
              for position in range(1, records + 1)]
    path.write_text("".join(blocks), encoding="utf-8", newline="\n")
    return path


def docking_bounds() -> Dict[str, Any]:
    """The checked-in bounds as `{name: (low, high)}` for the five bounded parameters
    (`common/docking_bounds.py`)."""
    from common.docking_bounds import load_bounds

    bounds = load_bounds()
    return {name: (bounds.low(name), bounds.high(name)) for name in bounds.names()}


def form_params(**fields: Any) -> Dict[str, Any]:
    """The Parameters `ui.core.form.collect_form_params` reads from a plain `GuiSession` whose
    form holds *fields* over the defaults, its Docking Box filled so only the field under test
    can refuse the form. A `FormError` propagates to the caller."""
    from ui.core.form import collect_form_params
    from ui.core.state import GuiSession
    from ui.worker_cap import WorkerCap

    state = GuiSession(worker_cap=WorkerCap(10, "compose"))
    state.form = {**state.form_defaults, "input_mode": "rcsb",
                  "param_protein_id": "1HSG", "param_ligand_ids_text": "MK1",
                  "param_center_x": "1", "param_center_y": "2", "param_center_z": "3",
                  "param_box_x": "20", "param_box_y": "20", "param_box_z": "20",
                  **fields}
    return collect_form_params(state)


def cli_parameter_issues(parameters: Mapping[str, Any]) -> Any:
    """The CLI's own parameter validation of a dock Workflow carrying *parameters*: the
    parameter names it refuses, and the prompt it shows for them
    (`WorkflowParser.validate_workflow` with `format_missing_prompt`, which the CLI's
    clarification loop reads)."""
    from services.llm_orchestrator.workflow_parser import WorkflowParser

    parser = WorkflowParser()
    parser.validate_workflow({
        "services": ["dock"],
        "parameters": {"protein_id": "1HSG", "ligand_ids": ["MK1"], "center": [1.0, 2.0, 3.0],
                       "box_size": [20.0, 20.0, 20.0], **parameters},
    })
    return parser.get_missing_parameters(), parser.format_missing_prompt()


def _dropping_none(**fields: Any) -> Dict[str, Any]:
    """*fields* minus those named None: a record whose field a caller named None does not carry
    the key at all (a dock result from before the seed was recorded has no `seed`)."""
    return {key: value for key, value in fields.items() if value is not None}  # harness-ok: a field named None is absent from the record, not null in it


def saved_bundle_metadata(root: Path, *, parameters: Mapping[str, Any],
                          applied: Mapping[str, Any],
                          seed: Optional[int] = None) -> Dict[str, Any]:
    """The `metadata.json` of a results bundle saved from a Job under *root* whose dock Step
    reported a result carrying *applied* and the top-level *seed* (a result with no seed at all
    when it is None), and whose Parameters are *parameters*."""
    import json

    from services.llm_orchestrator.interactive_session import save_results_bundle

    job_dir = Path(root) / "job_bundle"
    (job_dir / "docking_results").mkdir(parents=True, exist_ok=True)
    (job_dir / "docking_results" / "LIG_out.pdbqt").write_text("MODEL 1\nENDMDL\n", encoding="utf-8")
    results = {
        "job_id": job_dir.name,
        "status": "completed",
        "results": {
            "dock": {"status": "ok", "applied": dict(applied),
                     "results": [{"ligand_id": "LIG", "best_affinity": -9.1}],
                     **_dropping_none(seed=seed)},
        },
    }
    (job_dir / "workflow_results.json").write_text(json.dumps(results), encoding="utf-8")
    outcome = save_results_bundle(job_dir, "bundle", "docking", 1, dict(parameters))
    return json.loads((Path(outcome["bundle_path"]) / "metadata.json").read_text(encoding="utf-8"))


def moldina_runner_writing_nothing(root: Path, stdout: str, *, stderr: str = "") -> Any:
    """As `moldina_runner_printing`, but its process step exits 0 printing *stdout* and writes
    no pose file at all (a Moldina run that writes nothing)."""
    from tests import service_stubs

    return service_stubs.stub_moldina_runner_writing_nothing(str(root), stdout=stdout, stderr=stderr)


def stubbed_ligand_preparer(root: Path) -> Any:
    """The stand-in `LigandPreparer` of `tests.service_stubs` (cache under *root*); its
    pose-writing step appends the `modes` list it is handed to `tagged_modes`, one entry per
    converted ligand, in call order."""
    from tests import service_stubs

    return service_stubs.stub_ligand_preparer(str(root))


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


# --- Build scripts, the installer and the example scripts ---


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


def guarded_repo(root: Path, files: Mapping[str, str]) -> Path:
    """A throwaway git repository at *root* (created) whose own default-tier guards watch it: this
    suite's `pytest.ini`, a tracked `ruff.toml`, the `tests` package files the plugin needs, a root
    `conftest.py` loading them, and *files* (test modules, written as given), in one commit.

    A probe may rewrite or truncate a tracked file there without touching this working tree
    (`tests/guarded_repos.py`)."""
    from tests import guarded_repos

    return guarded_repos.build(Path(root), files)


def installer_world(_patcher: Any, root: Path, *, os_name: str, machine: str, run: Any, which: Any,
                    downloads: Mapping[str, bytes], wsl: bool = False) -> Any:
    """`installer.install`'s surroundings for one test, as the host it takes
    (`tests/installer_fakes.py`): its OS and machine, its processes to *run*, its PATH lookups to
    *which*, a fake clock (`waited`), URL fetches from *downloads* (`fetched`), `temp_dir` as the
    temp folder, `program_files` as `ProgramFiles`, and a kernel release that names Microsoft when
    *wsl*.

    Nothing is patched: `main(argv, host=world)` takes the world, and a world also registers
    itself as the installer's current host, which `tests/conftest.py` releases after each test.
    The first parameter is ignored: the checks pass pytest's patcher there, and it is kept so
    they keep calling as they do."""
    from tests.installer_fakes import World

    return World(Path(root), os_name=os_name, machine=machine, run=run, which=which,
                 downloads=downloads, wsl=wsl)


def run_installer_in_container(argv: Sequence[str] = ()) -> Any:
    """`installer/install.py` as a non-root user, not in the docker group, in a throwaway
    container with the docker CLI and a root-owned dummy socket (never the host's), under
    `timeout 50`; the exit is returned (`tests/docker_stub.py`)."""
    from tests import docker_stub

    return docker_stub.run_installer_in_container(list(argv))


# --- One chat message through each front end ---

class Turn(NamedTuple):
    """One chat message through a front end.

    `intent`: the Intent the front end recognised for the message and acted on (None when it
    recognised none, or when the CLI took the message as a command chain). `reply_kind`: what
    the front end did with it, one word of the reply-kind vocabulary in
    docs/stages/20/acceptance.md (`+` joins two, e.g. `algorithm+rerun`). `output`: what it
    printed or posted, for failure messages only."""

    intent: Optional[Dict[str, Any]]
    reply_kind: str
    output: str


TURN_JOB_ID = "job_20261218_000001_turn20"
#: The Parameters of the active Job a turn with `job_active=True` runs on.
TURN_PARAMETERS: Dict[str, Any] = {
    "protein_id": "6LU7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0],
}

#: The CLI's reply functions, the reply kind each one is, and what its stand-in returns
#: (the value the real one returns on success, so the dispatch goes on as it would).
_CLI_REPLIES: Dict[str, tuple] = {
    "_print_interactive_help": ("help", None),
    "_handle_show_history": ("history", None),
    "_handle_undo_revision": ("undo", True),
    "_handle_save_results": ("save", True),
    "_rerun_pending": ("rerun", True),
    "_handle_update_parameters": ("update", set()),
    "_handle_set_protein_geometry": ("geometry", set()),
    "_handle_set_docking_algorithm": ("algorithm", set()),
    "_handle_search_ligand": ("search", False),
    "process_workflow": ("workflow", 0),
    "_run_command_chain": ("chain", None),
}

#: What the CLI's dispatch prints itself, and the reply kind it is.
_CLI_PRINTED: Dict[str, str] = {
    "Session State:": "state",
    "No active job in this session yet.": "state",
    "Goodbye!": "end",
    "No active job yet.": "needs_job",
    "I didn't understand that command.": "not_understood",
    "is not recognised. Use 'moldina'": "algorithm_unknown",
}


def _stand_in(events: list, kind: str, value: Any) -> Callable[..., Any]:
    def reply(*_args: Any, **_kwargs: Any) -> Any:
        events.append(kind)
        return value
    return reply


def _turn_job(root: Path) -> Any:
    """A Job folder under *root* with one Parameters Revision (`TURN_PARAMETERS`); its state manager."""
    from services.llm_orchestrator import WorkflowParser, WorkflowStateManager

    state_manager = WorkflowStateManager(Path(root) / TURN_JOB_ID)
    workflow = WorkflowParser().validate_workflow({"services": ["get_input_files", "prepare_ligands",
                                                               "prepare_protein", "dock"],
                                                  "parameters": dict(TURN_PARAMETERS)})
    state_manager.save_parameters_checkpoint(workflow["parameters"], source="initial_parse")
    return state_manager


def cli_turn(text: str, *, llm_replies: Sequence[Any] = (), job_active: bool) -> Turn:
    """*text* typed once at the CLI's interactive prompt (`_run_interactive_loop`, then end of
    input), with or without an active Job (`TURN_PARAMETERS`, in a temp folder), the LLM a
    `FakeLLMClient` fed *llm_replies*.

    The recognition and the dispatch are the CLI's own; only the reply functions the dispatch
    picks (`_CLI_REPLIES`) are stand-ins that record their reply kind, so no Workflow runs and
    no question is asked. `intent` is what the dispatch (`_dispatch_intent`) was given."""
    import contextlib
    import io
    import tempfile
    from unittest import mock

    import nlp_orchestrator as cli
    from services.llm_orchestrator import InteractiveSession, WorkflowParser
    from services.llm_orchestrator.llm_fake import FakeLLMClient
    from services.llm_orchestrator.orchestrator import VERBOSITY_LOW

    events: list = []
    intents: list = []
    printed = io.StringIO()
    real_dispatch = cli._dispatch_intent

    def dispatch(intent_result: Any, *args: Any, **kwargs: Any) -> Any:
        intents.append(intent_result)
        with contextlib.redirect_stdout(printed):
            return real_dispatch(intent_result, *args, **kwargs)

    answers = iter((text,))

    def scripted_input(_prompt: str = "") -> str:
        for answer in answers:  # harness-ok: the one typed message, then end of input as the terminal gives it
            return answer
        raise EOFError

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, contextlib.ExitStack() as stack:
        root = Path(tmp)
        session = InteractiveSession()
        if job_active:  # harness-ok: the test asks for a Session with or without an active Job
            session.activate(TURN_JOB_ID, _turn_job(root))
        stand_ins = {name: _stand_in(events, kind, value) for name, (kind, value) in _CLI_REPLIES.items()}
        stand_ins.update(_dispatch_intent=dispatch, InteractiveSession=lambda: session)
        for name, value in stand_ins.items():
            stack.enter_context(mock.patch.object(cli, name, value))  # harness-ok: records what the CLI decided; the decision itself runs unpatched
        stack.enter_context(mock.patch("builtins.input", scripted_input))  # harness-ok: the one typed message, then end of input
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        built = orchestrator(root, fake_tools(), verbosity=VERBOSITY_LOW, on_message=lambda _m: None)
        cli._run_interactive_loop(FakeLLMClient(llm_replies), built, WorkflowParser(),
                                  cli.CLARIFICATION_MODE_HYBRID)
    output = printed.getvalue()
    kinds = events + [kind for marker, kind in _CLI_PRINTED.items() if marker in output]  # harness-ok: names the replies the dispatch printed
    return Turn(next(iter(intents), None), "+".join(kinds) or "none", output)  # harness-ok: "none" names a turn with no reply


#: The GUI's two revision replies (`sessions.history_chat_reply`), by the Intent they answer.
_GUI_REVISION_REPLIES = {"show_history": "history", "undo_revision": "undo"}


def gui_turn(text: str, *, llm_replies: Sequence[Any] = (), job_active: bool, llm: bool = True) -> Turn:
    """*text* sent once in the GUI chat (`ui.core.chat.submit`) of a plain `GuiSession`, with or
    without an active Job (`TURN_PARAMETERS`, Loaded from a temp folder), its LLM a
    `FakeLLMClient` fed *llm_replies* (none set up when *llm* is False).

    `reply_kind`: `save` and `run` when `submit` called its *run_save* / *run_docking*,
    `geometry` when it took a geometry command (a stand-in: no receptor is read or prepared),
    `algorithm`, `history` and `undo` for its own replies, `no_llm` for its no-LLM reply, and
    `parse` when it left the message to `parse_message` (returned False).
    `intent` is the Intent `submit`'s recognition returned (None when it called none)."""
    import contextlib
    import tempfile
    from unittest import mock

    from services.llm_orchestrator.llm_fake import FakeLLMClient
    from ui.core import chat, sessions
    from ui.core.state import GuiSession
    from ui.worker_cap import WorkerCap

    events: list = []
    intents: list = []
    real_recognize = chat.recognize_intent
    real_history_reply = sessions.history_chat_reply
    real_algorithm = chat.docking_algorithm_command

    def recognize(message: str, **kwargs: Any) -> Any:
        intent = real_recognize(message, **kwargs)
        intents.append(intent)
        return intent

    def history_reply(state: Any, intent: dict) -> str:
        events.append(_GUI_REVISION_REPLIES[intent["intent"]])
        return real_history_reply(state, intent)

    def algorithm(*args: Any, **kwargs: Any) -> None:
        events.append("algorithm")
        real_algorithm(*args, **kwargs)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, contextlib.ExitStack() as stack:
        root = Path(tmp)
        state = GuiSession(worker_cap=WorkerCap(10, "compose"))
        state.llm_client = {True: FakeLLMClient(llm_replies), False: None}[llm]  # harness-ok: the test asks for a GUI with or without an LLM
        if job_active:  # harness-ok: the test asks for a Session with or without an active Job
            sessions.resume_session(state, {"job_id": TURN_JOB_ID, "job_dir": str(_turn_job(root).job_dir),
                                            "job_name": ""}, root)
        stack.enter_context(mock.patch.object(chat, "recognize_intent", recognize))  # harness-ok: records the Intent submit recognised
        stack.enter_context(mock.patch.object(sessions, "history_chat_reply", history_reply))  # harness-ok: records the reply, then gives the real one
        stack.enter_context(mock.patch.object(chat, "docking_algorithm_command", algorithm))  # harness-ok: records the reply, then gives the real one
        stack.enter_context(mock.patch.object(chat, "protein_geometry_command", _stand_in(events, "geometry", None)))  # harness-ok: a geometry command would read or prepare a receptor
        handled = chat.submit(state, text, root, lambda: bridge(fake_tools()),
                              run_save=_stand_in(events, "save", None),
                              run_docking=_stand_in(events, "run", None))
        output = state.messages[-1]["content"]
    kind = "+".join(events) or {True: "no_llm", False: "parse"}[handled]  # harness-ok: names what submit did when no handler was recorded
    return Turn(next(iter(intents), None), kind, output)
