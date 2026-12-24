"""Shared pieces of Stage 24's acceptance checks (not a test module).

What the checks need in common: posting a `tool_call` to a server's Flask test client, a valid
call of each of the six Tools whose every path lies in the server's one work folder, and small
readers over a reply (the entries that name a missing input, every string in a document, the
files under a folder).

No behaviour under test lives here: the servers, the stand-in chemistry and the stand-in binary
come from `tests.harness`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterator, List

from tests import harness

REPO = Path(__file__).resolve().parents[3]

JSON = {"Content-Type": "application/json"}

SERVICES = ("rcsb_downloader", "ligand_preparer", "protein_preparer", "moldina_runner")
#: Every Tool of the four services, by the service that serves it.
TOOLS = {
    "rcsb_downloader": ("search_ligands", "download_structures"),
    "ligand_preparer": ("prepare_ligands", "convert_docked_poses"),
    "protein_preparer": ("prepare_proteins",),
    "moldina_runner": ("run_docking",),
}
#: The six Tools as (service, tool) pairs, in service order.
TOOL_PAIRS = tuple((service, tool) for service, tools in TOOLS.items() for tool in tools)

BOX = {"center": [1.0, 2.0, 3.0], "box_size": [24.0, 24.0, 24.0]}

MODES = [{"mode": 1, "affinity": -9.1, "rmsd_lb": 0.0, "rmsd_ub": 0.0}]


def work(tmp_path: Path, service: str) -> Path:
    """The one work folder of *service*'s calls (`harness.tool_server`'s root)."""
    return tmp_path / service


def post(client, body: Any, *, raw: bool = False, headers: Dict[str, str] = None):
    """POST *body* to `/mcp` with the shared secret; `(status, parsed body)`."""
    data = body if raw else json.dumps(body)
    reply = client.post("/mcp", data=data,
                        headers={**JSON, **(harness.auth_headers() if headers is None else headers)})
    return reply.status_code, reply.get_json(silent=True)


def call(tool: str, arguments: Dict[str, Any], request_id: str = "s24") -> Dict[str, Any]:
    """A `tool_call` envelope."""
    return {"jsonrpc": "2.0", "id": request_id, "method": "tool_call",
            "params": {"name": tool, "arguments": arguments}}


def valid_arguments(tool: str, root: Path) -> Dict[str, Any]:
    """A call of *tool* whose every argument matches its declared type and whose every path
    lies inside the work folder *root*. The inputs need not exist: these checks read the
    envelope's answer, not the Tool's work."""
    if tool == "search_ligands":
        return {"name": "indinavir", "max_results": 3}
    if tool == "download_structures":
        return {"protein_id": "1HSG", "ligand_ids": ["MK1"], "enable_name_resolution": False,
                "formats": {"protein": "pdb", "ligand": "sdf"}, "save_dir": str(root / "downloads")}
    if tool == "prepare_ligands":
        return {"ligand_paths": [str(root / "inputs" / "benzene.sdf")],
                "output_dir": str(root / "prepared_ligands"), "ph": 7.4}
    if tool == "convert_docked_poses":
        return {"pose_results": [{"ligand_id": "LIG", "output_path": str(root / "docking" / "LIG_out.pdbqt"),
                                  "modes": list(MODES)}],
                "output_dir": str(root / "visualization"), "formats": ["sdf"]}
    if tool == "prepare_proteins":
        return {"protein_paths": [str(root / "inputs" / "mini_protein.pdb")],
                "output_dir": str(root / "prepared_receptor"), "keep_residues": ["HEM"]}
    if tool == "run_docking":
        return {"receptor_path": str(root / "prepared" / "receptor.pdbqt"),
                "ligand_paths": [str(root / "prepared" / "LIG.pdbqt")],
                "output_dir": str(root / "docking_results"), **BOX}
    raise AssertionError(tool)


def declared_parameters(server, tool: str) -> List[Dict[str, Any]]:
    """`tools/list`'s declaration of *tool*'s parameters: `{name, type, required}` each."""
    status, body = post(server.app.test_client(), {"jsonrpc": "2.0", "id": "s24-list", "method": "tools/list"})
    assert status == 200, body
    [listed] = [entry for entry in body["result"]["tools"] if entry["name"] == tool]
    return listed["parameters"]


def request_entries(reply: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every entry of *reply* that reports the request itself (`tool: "request"`), whichever
    list field of the reply carries it (`errors`, `failed_ligands`, ...)."""
    found: List[Dict[str, Any]] = []
    for value in reply.values():
        if isinstance(value, list):
            found += [entry for entry in value
                      if isinstance(entry, dict) and entry.get("tool") == "request"]
    return found


def strings(document: Any) -> Iterator[str]:
    """Every string value inside *document* (keys left out)."""
    if isinstance(document, dict):
        for value in document.values():
            yield from strings(value)
    elif isinstance(document, list):
        for value in document:
            yield from strings(value)
    elif isinstance(document, str):
        yield document


def names_input(text: str, argument: str) -> bool:
    """Whether *text* names the input *argument*, written as the argument name or in words
    (`ligand_paths`, "ligand paths")."""
    lowered = (text or "").lower()
    return argument in lowered or argument.replace("_", " ") in lowered


def files_under(folder: Path) -> List[str]:
    """Every file under *folder*, relative and sorted (empty when there is no folder)."""
    folder = Path(folder)
    if not folder.exists():
        return []
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file())


def numbers_named(document: Any, key: str) -> List[Any]:
    """Every value *document* carries under *key*, at any depth."""
    found: List[Any] = []
    if isinstance(document, dict):
        for name, value in document.items():
            if name == key:
                found.append(value)
            found += numbers_named(value, key)
    elif isinstance(document, list):
        for value in document:
            found += numbers_named(value, key)
    return found


def check_one_unreadable_record(result: Dict[str, Any], stem: str, path: Path) -> None:
    """EC4's whole promise for an SDF of three records whose second RDKit cannot read, asserted
    the same way at the host tier and at the chemistry tier:

    "two prepared ligands with ids `<stem>_1` and `<stem>_3`", "one `errors` entry naming the
    file and record 2", "`status: "partial"`", and "`molecule_index` and `molecule_count` are
    file positions and the file's record count"."""
    import re

    prepared = result["prepared_ligands"]
    assert [entry["id"] for entry in prepared] == [f"{stem}_1", f"{stem}_3"], prepared
    assert result["status"] == "partial", result["status"]
    assert [entry["molecule_index"] for entry in prepared] == [1, 3], prepared
    assert [entry["molecule_count"] for entry in prepared] == [3, 3], prepared

    [entry] = result["errors"]
    blob = json.dumps(entry)
    assert Path(path).name in blob, entry
    assert re.search(r"(?<![0-9])2(?![0-9])", blob), entry


def pose_file(folder: Path, ligand_id: str = "LIG", affinity: str = "-9.100") -> Path:
    """A docked-pose PDBQT of one `MODEL`, as the runner's output looks."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{ligand_id}_out.pdbqt"
    path.write_text(f"MODEL 1\nREMARK VINA RESULT: {affinity} 0.000 0.000\nROOT\nENDROOT\nTORSDOF 0\nENDMDL\n",
                    encoding="utf-8")
    return path


def ligand_file(folder: Path, stem: str = "LIG") -> Path:
    """A prepared-ligand PDBQT the stand-in binary copies into the poses it writes."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stem}.pdbqt"
    path.write_text("ROOT\nATOM\nENDROOT\nTORSDOF 0\n", encoding="utf-8")
    return path
