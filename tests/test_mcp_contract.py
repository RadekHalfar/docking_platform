"""Orchestrator -> MCP tool -> service method, with only the services' work faked.

MCP calls cross a JSON-RPC boundary, so a renamed parameter is a runtime break,
not a type error, and the orchestrator's other tests use a fake tool-call port. Here the
real orchestrator posts through the real adapter (HttpToolServices) to each real
MCPServer's route (the scripted wire of tests/contract/13, no socket),
and each service class is autospecced: anything its real method doesn't take
fails the call. Replies are canned, so this checks what is sent, not what a
service answers (tests/test_real_docking.py and test_docker_integration.py do).
"""
import inspect
import types
from unittest.mock import create_autospec

import pytest

pytest.importorskip("rdkit")

import nlp_orchestrator as cli
from common.config import ServerSettings
from common.mcp_client import HttpToolServices
from services.ligand_preparer import LigandPreparer
from services.ligand_preparer.server import LigandPreparerServer
from services.llm_orchestrator import WorkflowOrchestrator
from services.moldina_runner import MoldinaRunner
from services.moldina_runner.server import MoldinaRunnerServer
from services.protein_preparer import ProteinPreparer
from services.protein_preparer.server import ProteinPreparerServer
from services.rcsb_downloader import RCSBDownloader
from services.rcsb_downloader.server import RCSBDownloaderServer
from tests.scripted_wire import Wire

# (server key, tool, attribute holding the service object, its method)
TOOLS = [
    ("rcsb_downloader", "search_ligands", "downloader", "search_ligands"),
    ("rcsb_downloader", "download_structures", "downloader", "download_structures"),
    ("ligand_preparer", "prepare_ligands", "preparer", "prepare_ligands"),
    ("ligand_preparer", "convert_docked_poses", "preparer", "convert_docked_poses"),
    ("protein_preparer", "prepare_proteins", "preparer", "prepare_proteins"),
    ("moldina_runner", "run_docking", "runner", "run_moldina_docking"),
]

SAMPLE_BY_TYPE = {"string": "x", "array": ["sdf"], "number": 1, "integer": 1, "boolean": True,
                  "object": {}}
#: The Workflow's Job id: its folder under the output base is the work folder every path lies in.
JOB = "contract"

WORKFLOW = {
    "services": ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"],
    "parameters": {
        "protein_id": "6lu7",
        "ligand_ids": ["ATP"],
        "formats": {"protein": "cif", "ligand": "mol"},
        "ph": 6.5,
        "add_hydrogens": False,
        "generate_3d": False,
        "optimize": False,
        "remove_waters": False,
        "center": [10.0, 20.0, 30.0],
        "box_size": [25.0, 26.0, 27.0],
        "population": 100,
        "exhaustiveness": 16,
        "num_modes": 5,
        "energy_range": 3.0,
        "docking_algorithm": "vina",
    },
}


SECRET = "contract-test-secret-" + "0" * 16
URLS = {name: f"http://{name.replace('_', '-')}.test" for name in
        ("rcsb_downloader", "ligand_preparer", "protein_preparer", "moldina_runner")}


@pytest.fixture
def stack(tmp_path, monkeypatch):
    output_base = tmp_path / "output"
    job = output_base / JOB
    built = {"settings": ServerSettings(path_roots=(str(output_base),)), "shared_secret": SECRET}
    servers = {
        "rcsb_downloader": RCSBDownloaderServer(port=0, cache_dir=str(tmp_path / "cache"), **built),
        "ligand_preparer": LigandPreparerServer(port=0, cache_dir=str(tmp_path / "cache"), **built),
        "protein_preparer": ProteinPreparerServer(port=0, cache_dir=str(tmp_path / "cache"), **built),
        "moldina_runner": MoldinaRunnerServer(port=0, cache_dir=str(tmp_path / "cache"), **built),
    }
    for server in servers.values():
        server.setup_tools()

    downloader = create_autospec(RCSBDownloader, instance=True)
    downloader.search_ligands.return_value = []
    downloader.download_structures.return_value = {"protein_path": f"{job}/6lu7.pdb",
                                                   "ligand_paths": [f"{job}/ATP.sdf"]}
    ligand_preparer = create_autospec(LigandPreparer, instance=True)
    ligand_preparer.prepare_ligands.return_value = {"prepared_ligands": [{"pdbqt_path": f"{job}/ATP.pdbqt"}]}
    ligand_preparer.convert_docked_poses.return_value = {"converted": [], "errors": [], "status": "ok"}
    protein_preparer = create_autospec(ProteinPreparer, instance=True)
    protein_preparer.prepare_proteins.return_value = {
        "prepared_proteins": [{"pdbqt_path": f"{job}/6lu7.pdbqt", "pdb_path": f"{job}/6lu7_prepared.pdb"}],
        "status": "ok",
    }
    runner = create_autospec(MoldinaRunner, instance=True)
    runner.run_moldina_docking.return_value = {
        "results": [{"ligand_id": "ATP", "output_path": f"{job}/ATP_out.pdbqt", "best_affinity": -8.5, "modes": []}],
        "successful": 1,
    }
    servers["rcsb_downloader"].downloader = downloader
    servers["ligand_preparer"].preparer = ligand_preparer
    servers["protein_preparer"].preparer = protein_preparer
    servers["moldina_runner"].runner = runner

    wire = Wire(monkeypatch)
    for name, server in servers.items():
        wire.app(URLS[name], server.app)
    orchestrator = WorkflowOrchestrator(output_base=str(output_base), tools=HttpToolServices(URLS, SECRET))
    return types.SimpleNamespace(
        job=job,
        servers=servers,
        orchestrator=orchestrator,
        downloader=downloader,
        ligand_preparer=ligand_preparer,
        protein_preparer=protein_preparer,
        runner=runner,
    )


def _post_tool_call(server, tool, arguments):
    return server.app.test_client().post("/mcp", headers={"Authorization": f"Bearer {SECRET}"}, json={
        "jsonrpc": "2.0", "id": "1", "method": "tool_call", "params": {"name": tool, "arguments": arguments},
    }).get_json()


def _sample(stack, registered, parameter):
    """A value of *parameter*'s type; a path argument's lies in the Job's work folder."""
    path = str(stack.job / "x")
    fields = [a.split("[].", 1)[1] for a in registered.path_arguments if a.startswith(f"{parameter.name}[].")]
    if fields:  # a list of objects with a path field
        return [{field: path for field in fields}]
    if parameter.name not in registered.path_arguments:
        return SAMPLE_BY_TYPE[parameter.type]
    return [path] if parameter.type == "array" else path


def _service_method(stack, key, attribute, method):
    return getattr(getattr(stack.servers[key], attribute), method)


def test_full_workflow_reaches_every_service_method_with_the_workflow_parameters(stack):
    results = stack.orchestrator.execute_workflow(WORKFLOW, job_id=JOB)
    job = stack.job

    assert results["errors"] == []
    assert results["status"] == "completed"

    download = stack.downloader.download_structures.call_args.kwargs
    assert download["protein_id"] == "6lu7"
    assert download["ligand_ids"] == ["ATP"]
    assert download["formats"] == {"protein": "cif", "ligand": "mol"}

    ligands = stack.ligand_preparer.prepare_ligands.call_args.kwargs
    assert ligands["ligand_paths"] == [f"{job}/ATP.sdf"]
    assert (ligands["ph"], ligands["add_hydrogens"], ligands["generate_3d"], ligands["optimize"]) == (
        6.5, False, False, False,
    )

    protein = stack.protein_preparer.prepare_proteins.call_args.kwargs
    assert protein["protein_paths"] == [f"{job}/6lu7.pdb"]
    assert (protein["ph"], protein["add_hydrogens"], protein["remove_waters"]) == (6.5, False, False)

    dock = stack.runner.run_moldina_docking.call_args.kwargs
    assert dock["receptor_path"] == f"{job}/6lu7.pdbqt"
    assert dock["ligand_paths"] == [f"{job}/ATP.pdbqt"]
    assert dock["center"] == (10.0, 20.0, 30.0)
    assert dock["box_size"] == (25.0, 26.0, 27.0)
    assert (dock["population"], dock["exhaustiveness"], dock["num_modes"], dock["energy_range"]) == (100, 16, 5, 3.0)
    assert dock["docking_algorithm"] == "vina"

    poses = stack.ligand_preparer.convert_docked_poses.call_args.kwargs
    assert poses["pose_results"][0]["output_path"] == f"{job}/ATP_out.pdbqt"


def test_a_local_protein_sends_no_protein_id_to_the_downloader(stack, tmp_path):
    uploads = tmp_path / "output" / "uploads"  # local inputs must sit under the allowed roots
    uploads.mkdir(parents=True)
    protein_file = uploads / "local.pdb"
    protein_file.write_text("ATOM\n")
    workflow = {
        "services": ["get_input_files"],
        "parameters": {"protein_file": str(protein_file), "ligand_ids": ["ATP"]},
    }

    results = stack.orchestrator.execute_workflow(workflow, job_id="contract_local")

    assert results["errors"] == []
    download = stack.downloader.download_structures.call_args.kwargs
    assert download["protein_id"] is None
    assert download["ligand_ids"] == ["ATP"]


def test_cli_ligand_search_reaches_the_downloader(stack):
    assert cli._search_and_select_ligand_id(stack.orchestrator, "aspirin") is None

    stack.downloader.search_ligands.assert_called_once_with(name="aspirin", max_results=10)


def test_every_registered_tool_is_covered_here(stack):
    registered = {(key, tool) for key, server in stack.servers.items() for tool in server.tools}

    assert registered == {(key, tool) for key, tool, _, _ in TOOLS}


def test_each_services_path_table_names_its_registered_tools_and_parameters(stack):
    for server in stack.servers.values():
        assert server.TOOL_PATH_ARGUMENTS, server.name
        server.check_path_arguments()


@pytest.mark.parametrize("key, tool, attribute, method", TOOLS, ids=[t[1] for t in TOOLS])
class TestEveryTool:
    def test_declared_parameters_are_the_handlers_parameters(self, stack, key, tool, attribute, method):
        registered = stack.servers[key].tools[tool]
        signature = inspect.signature(registered.handler).parameters
        required = {p.name for p in registered.parameters if p.required}
        without_default = {n for n, p in signature.items() if p.default is inspect.Parameter.empty}

        assert {p.name for p in registered.parameters} == set(signature)
        assert without_default <= required, "the tool would crash on a call its schema allows"

    def test_every_declared_parameter_reaches_the_service_method(self, stack, key, tool, attribute, method):
        registered = stack.servers[key].tools[tool]
        arguments = {p.name: _sample(stack, registered, p) for p in registered.parameters}

        reply = _post_tool_call(stack.servers[key], tool, arguments)

        assert "error" not in reply, reply
        called = _service_method(stack, key, attribute, method).call_args.kwargs
        assert set(called) == set(arguments)

    def test_required_parameters_alone_are_enough(self, stack, key, tool, attribute, method):
        registered = stack.servers[key].tools[tool]
        arguments = {p.name: _sample(stack, registered, p) for p in registered.parameters if p.required}

        reply = _post_tool_call(stack.servers[key], tool, arguments)

        assert "error" not in reply, reply
        _service_method(stack, key, attribute, method).assert_called_once()



# Tools whose parameters are all optional; the missing-parameter check has nothing to omit there.
# None: every Tool that writes needs its folder named.
NO_REQUIRED_PARAMETERS: set[str] = set()
TOOLS_WITH_REQUIRED = [t for t in TOOLS if t[1] not in NO_REQUIRED_PARAMETERS]


def test_exactly_the_listed_tools_have_no_required_parameters(stack):
    without = {tool for server in stack.servers.values()
               for tool, registered in server.tools.items()
               if not any(p.required for p in registered.parameters)}

    assert without == NO_REQUIRED_PARAMETERS


@pytest.mark.parametrize("key, tool, attribute, method", TOOLS_WITH_REQUIRED,
                         ids=[t[1] for t in TOOLS_WITH_REQUIRED])
def test_a_missing_required_parameter_is_refused(stack, key, tool, attribute, method):
    registered = stack.servers[key].tools[tool]
    required = [p.name for p in registered.parameters if p.required]
    arguments = {p.name: _sample(stack, registered, p) for p in registered.parameters if p.name != required[0]}

    reply = _post_tool_call(stack.servers[key], tool, arguments)

    assert required[0] in reply["error"]["message"]
    _service_method(stack, key, attribute, method).assert_not_called()
