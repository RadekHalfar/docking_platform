"""Shared pieces of Stage 27's acceptance checks (not a test module).

What the checks need in common:

* one docking run of the real runner around a stand-in binary that also records the argv of
  every invocation (`harness.moldina_recording`), with a box that holds a receptor atom (Stage
  24's EC2 refuses a box that holds none);
* small readers over what a run leaves behind: the argv's `--seed` value, the
  `parameters_<run_id>.txt` lines, the progress snapshot, the box file;
* the contract schemas and their committed examples, validated with jsonschema;
* the validation launcher (`tools/redocking_run.py`) run over a stand-in `measure`, the one seam
  a hermetic check has: everything else in that script calls the four services over HTTP.

No behaviour under test lives here. The runner, its server and the stand-in binary come from
`tests.harness`; the exception types come from the tool-call port, as `call_mcp_tool` raises
them.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

import pytest

from tests import harness

REPO = Path(__file__).resolve().parents[3]
JSON_HEADERS = {"Content-Type": "application/json"}

#: The Docking box of every hermetic dock here: one receptor atom sits at its centre, so the box
#: holds an ATOM of the receptor (Stage 24's EC2) and nothing is refused before the seed is used.
BOX_CENTRE = (1.0, 2.0, 3.0)
BOX_SIZE = (20.0, 20.0, 20.0)

#: `center_<run_id>.txt` as the runner writes it for that box: EC2 promises these bytes do not
#: change (`tests/characterization/4` compares the file exactly).
CENTER_TEXT = (
    f"center_x = {BOX_CENTRE[0]}\ncenter_y = {BOX_CENTRE[1]}\ncenter_z = {BOX_CENTRE[2]}\n"
    f"size_x = {BOX_SIZE[0]}\nsize_y = {BOX_SIZE[1]}\nsize_z = {BOX_SIZE[2]}\n"
)

#: A seed a caller names, and a second one; both far from 0 ("the binary chooses") and from
#: anything the code could hold as a default.
SEED = 4242
OTHER_SEED = 7

#: The search numbers Stage 24 pins as `applied`; the seed is recorded beside them, never inside.
APPLIED_FIELDS = {"exhaustiveness", "population", "num_modes", "energy_range"}

#: The contracts this stage changes, with the definition that gains `seed` and the committed
#: example used to check that a document carrying one validates.
SEEDED_DEFINITIONS = (
    ("moldina-runner", "run_docking_request", "run_docking_request.ok.json"),
    ("moldina-runner", "run_docking", "run_docking.ok.json"),
    ("job-folder", "docking_progress", "docking_progress.completed.json"),
    ("saved-bundle", "metadata", "metadata.ok.json"),
)
#: Public interface 6: the version each changed page publishes.
CONTRACT_VERSIONS = {"moldina-runner": "1.5.0", "job-folder": "1.4.0", "saved-bundle": "1.3.0"}


# ---------------------------------------------------------------------------
# One docking run
# ---------------------------------------------------------------------------

def ligand_file(folder: Path, stem: str = "LIG") -> Path:
    """A prepared-ligand PDBQT the stand-in binary copies into the poses it writes."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stem}.pdbqt"
    path.write_text("ROOT\nATOM\nENDROOT\nTORSDOF 0\n", encoding="utf-8")
    return path


def dock_arguments(root: Path, *, ligands: Sequence[str] = ("LIG",), **extra: Any) -> Dict[str, Any]:
    """The arguments of one `run_docking` call under *root*: a receptor with an atom at the box
    centre, one prepared ligand PDBQT per stem of *ligands*, the box, and *extra*."""
    root = Path(root)
    receptor = harness.receptor_with_atoms_at(root / "prepared" / "receptor.pdbqt", [BOX_CENTRE])
    return {
        "receptor_path": receptor.pdbqt,
        "ligand_paths": [str(ligand_file(root / "prepared", stem)) for stem in ligands],
        "output_dir": str(root / "docking_results"),
        "center": list(BOX_CENTRE),
        "box_size": list(BOX_SIZE),
        **extra,
    }


def dock(recording: Any, root: Path, *, ligands: Sequence[str] = ("LIG",), **extra: Any) -> Dict[str, Any]:
    """One `run_moldina_docking` call on the recording runner; returns the batch result."""
    arguments = dock_arguments(root, ligands=ligands)
    return recording.runner.run_moldina_docking(
        receptor_path=arguments["receptor_path"],
        ligand_paths=arguments["ligand_paths"],
        output_dir=arguments["output_dir"],
        center=BOX_CENTRE,
        box_size=BOX_SIZE,
        **extra,
    )


def dock_over_the_envelope(recording: Any, root: Path, **extra: Any) -> Dict[str, Any]:
    """One `run_docking` Tool call through the real server's `/mcp`; returns `(status, body)`."""
    client = recording.server.app.test_client()
    body = {"jsonrpc": "2.0", "id": "s27", "method": "tool_call",
            "params": {"name": "run_docking", "arguments": dock_arguments(root, **extra)}}
    reply = client.post("/mcp", data=json.dumps(body),
                        headers={**JSON_HEADERS, **harness.auth_headers()})
    return reply.status_code, reply.get_json(silent=True)


def tools_list(server: Any) -> Dict[str, Any]:
    """`tools/list` as a real server answers it, by Tool name."""
    client = server.app.test_client()
    reply = client.post("/mcp", data=json.dumps({"jsonrpc": "2.0", "id": "s27-list", "method": "tools/list"}),
                        headers={**JSON_HEADERS, **harness.auth_headers()})
    assert reply.status_code == 200, reply.get_data(as_text=True)
    return {entry["name"]: entry for entry in reply.get_json()["result"]["tools"]}


# ---------------------------------------------------------------------------
# What a run leaves behind
# ---------------------------------------------------------------------------

def seed_on_the_command_line(command: Sequence[str]) -> Optional[str]:
    """The value after `--seed` in one invocation's argv; None when the flag is absent."""
    parts = list(command)
    if "--seed" not in parts:
        return None
    return parts[parts.index("--seed") + 1]


def parameter_lines(result: Mapping[str, Any]) -> Dict[str, str]:
    """`parameters_<run_id>.txt` as `{key: value}` for its `key = value` lines."""
    text = Path(result["parameters_file"]).read_text(encoding="utf-8")
    found: Dict[str, str] = {}
    for line in text.splitlines():
        key, sep, value = line.partition(" = ")
        if sep and not key.startswith("#"):
            found[key.strip()] = value.strip()
    return found


def progress_snapshot(result: Mapping[str, Any]) -> Dict[str, Any]:
    """The run's `docking_progress_<run_id>.json`."""
    path = Path(result["progress_file"])
    assert path.is_file(), f"no progress file at {path}"
    return json.loads(path.read_text(encoding="utf-8"))


def box_file_text(result: Mapping[str, Any]) -> str:
    return Path(result["config_file"]).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# The contracts
# ---------------------------------------------------------------------------

def definition(contract: str, name: str) -> Dict[str, Any]:
    schema = harness.contract_schema(contract)
    assert name in schema.get("$defs", {}), f"{contract}: no $defs.{name}"
    return schema["$defs"][name]


def example(contract: str, file_name: str) -> Any:
    path = REPO / "contracts" / contract / "examples" / file_name
    assert path.is_file(), f"missing example {path}"
    return json.loads(path.read_text(encoding="utf-8"))


def problems(contract: str, name: str, document: Any) -> List[str]:
    """Every validation error of *document* against `$defs[name]` of *contract*'s v1 schema."""
    from jsonschema import Draft202012Validator

    schema = harness.contract_schema(contract)
    wrapper = {"$schema": "https://json-schema.org/draft/2020-12/schema",
               "$defs": schema["$defs"], "$ref": f"#/$defs/{name}"}
    errors = sorted(Draft202012Validator(wrapper).iter_errors(document),
                    key=lambda error: list(error.absolute_path))
    return [f"/{'/'.join(str(part) for part in error.absolute_path)}: {error.message}"
            for error in errors]


def contract_page(name: str) -> str:
    return (REPO / "docs" / "contracts" / f"{name}.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# The validation launcher (tools/redocking_run.py)
# ---------------------------------------------------------------------------

#: The exception types a hung or malformed Tool call raises out of `common.mcp_client`: the
#: port's own errors, and `requests`' (the launcher calls `call_mcp_tool` without
#: `wrap_connection_errors`, so a timeout surfaces as `requests.exceptions.ReadTimeout`).
def call_failures() -> Dict[str, Exception]:
    import requests

    from common.tool_port import ToolCallError, ToolRefusedError, ToolUnreachableError

    return {
        "ToolCallError": ToolCallError(service="moldina_runner", tool="run_docking",
                                       message="the call failed"),
        "ToolUnreachableError": ToolUnreachableError(service="moldina_runner", tool="run_docking",
                                                     message="connection refused"),
        "ToolRefusedError": ToolRefusedError(service="moldina_runner", tool="run_docking", code=-32000,
                                             message="refused", http_status=200),
        "ReadTimeout": requests.exceptions.ReadTimeout("timed out after 3600 s"),
        "ConnectionError": requests.exceptions.ConnectionError("connection refused"),
    }


def run_launcher(monkeypatch: Any, tmp_path: Path, measure: Any) -> Dict[str, Any]:
    """`tools/redocking_run.py`'s `main()` over a stand-in *measure*, in a work folder of its own.

    *measure* is called as the real one is (`measure(complex_entry, tier_repeats)`). Returns
    `{"exit": <main()'s return, or None when it raised>, "raised": <the exception or None>,
    "report": <the report on disk, or None when none was written>}`.
    """
    from tools import redocking_run

    work = Path(tmp_path) / "report"
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO / "docs" / "benchmarks" / "redocking_baseline.json", work / "baseline.json")
    monkeypatch.setenv("DOCKING_VALIDATION_WORK", str(work))
    monkeypatch.delenv("DOCKING_VALIDATION_REPEATS", raising=False)
    monkeypatch.setattr(redocking_run, "WORK", work)
    monkeypatch.setattr(redocking_run, "SHARED", Path(tmp_path) / "shared")
    monkeypatch.setattr(redocking_run, "measure", measure)

    outcome: Dict[str, Any] = {"exit": None, "raised": None, "report": None}
    try:
        outcome["exit"] = redocking_run.main()
    except Exception as raised:  # noqa: BLE001 - what escapes the launcher is the finding itself
        outcome["raised"] = raised
    report = work / "report.json"
    if report.is_file():
        outcome["report"] = json.loads(report.read_text(encoding="utf-8"))
    return outcome


def baseline_ids() -> List[str]:
    """The PDB ids of the committed baseline's complexes, upper case."""
    payload = json.loads((REPO / "docs" / "benchmarks" / "redocking_baseline.json").read_text(encoding="utf-8"))
    return [str(entry["pdb_id"]).upper() for entry in payload["complexes"]]


def measured_stub(pdb_id: str) -> Dict[str, Any]:
    """A measured entry shaped as the launcher's own, for a complex that did get measured."""
    return {"pdb_id": pdb_id, "comp_id": "LIG", "runs": {}}


def validation_fixture() -> Any:
    """`tests/validation/test_redocking.py`, imported as a module (its checks are not run)."""
    import importlib

    return importlib.import_module("tests.validation.test_redocking")


def skip_without(reason: str, value: Any) -> Any:
    """*value*, or a skip with *reason* when it is missing (the image tier's binary)."""
    if not value:
        pytest.skip(reason)
    return value
