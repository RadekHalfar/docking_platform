"""Shared pieces of Stage 17's acceptance checks (not a test module).

The world every service check builds (`Layout`): a temp folder holding one *path root*
(`roots/`), the call's *work folder* inside it (`roots/job_s17_a/`, the folder the harness is given
as `root`, so its `path_roots` is `(roots/,)`), a second work folder (`roots/job_s17_b/`), and a
folder outside every root (`outside/`). Each of the three holds the same input files, so a refused
call is refused for where its paths point, never because a file is missing.

`bad_path(layout, kind, relative)` builds the five escapes EC2 names, and `with_bad(...)` puts one
into a valid call. `tree(path)` lists everything under a folder (without following links), so a
check can show that a refused call wrote or created nothing.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pytest

from tests import harness

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "tests" / "fixtures"

#: The five Tools with path arguments: Tool -> (service, its path arguments).
PATH_TOOLS: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    "download_structures": ("rcsb_downloader", ("save_dir",)),
    "prepare_ligands": ("ligand_preparer", ("ligand_paths", "output_dir")),
    "convert_docked_poses": ("ligand_preparer", ("pose_results[].output_path", "output_dir")),
    "prepare_proteins": ("protein_preparer", ("protein_paths", "output_dir")),
    "run_docking": ("moldina_runner", ("receptor_path", "ligand_paths", "output_dir")),
}

#: Path arguments that name a folder the Tool writes into (the others name input files).
OUTPUT_ARGUMENTS = {"save_dir", "output_dir"}

#: The default path roots (EC1).
DEFAULT_PATH_ROOTS = ("/app/orchestrator_output", "/app/demo_output", "/app/cache/validation")

#: EC3's default body limit: 8 MiB.
DEFAULT_BODY_LIMIT = 8 * 1024 * 1024

#: The escapes of EC2, by name.
ESCAPES = ("outside-every-root", "dotdot-escape", "symlink-escape", "relative", "second-work-folder")

JSON = {"Content-Type": "application/json"}
BOX = {"center": [0.0, 0.0, 0.0], "box_size": [20.0, 20.0, 20.0]}
MODES = [{"mode": 1, "affinity": -9.1, "rmsd_lb": 0.0, "rmsd_ub": 0.0},
         {"mode": 2, "affinity": -8.4, "rmsd_lb": 1.9, "rmsd_ub": 3.2}]

LIGAND_PDBQT = "ROOT\nHETATM    1 C   UNL     1       0.000   0.000   0.000  1.00  0.00    +0.000 C \nENDROOT\nTORSDOF 0\n"
RECEPTOR_PDBQT = "ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00  0.00    +0.000 C \n"
POSE_PDBQT = "MODEL 1\nREMARK VINA RESULT:    -9.100      0.000      0.000\n" + LIGAND_PDBQT + "ENDMDL\n"


@dataclass
class Layout:
    tmp: Path
    roots: Path     # the one path root
    job: Path       # the call's work folder (the harness's `root`)
    other: Path     # a second work folder under the same root
    outside: Path   # outside every root


#: Input files each folder of the layout holds, relative to it.
INPUTS = {
    "inputs/benzene.sdf": (FIXTURES / "benzene.sdf").read_text(encoding="utf-8"),
    "inputs/mini_protein.pdb": (FIXTURES / "mini_protein.pdb").read_text(encoding="utf-8"),
    "prepared/receptor.pdbqt": RECEPTOR_PDBQT,
    "prepared/LIG.pdbqt": LIGAND_PDBQT,
    "docking/LIG_out.pdbqt": POSE_PDBQT,
}


def make_layout(tmp_path: Path) -> Layout:
    layout = Layout(tmp=tmp_path, roots=tmp_path / "roots", job=tmp_path / "roots" / "job_s17_a",
                    other=tmp_path / "roots" / "job_s17_b", outside=tmp_path / "outside")
    for folder in (layout.job, layout.other, layout.outside):
        for relative, text in INPUTS.items():
            path = folder / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    return layout


def symlink_or_skip(link: Path, target: Path) -> None:
    """Make *link* point at *target*, or skip the check where links cannot be made (Windows
    without the privilege); CI's Linux runners make them."""
    try:
        os.symlink(target, link, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"cannot create a symbolic link here: {exc}")


def bad_path(layout: Layout, kind: str, relative: str, monkeypatch) -> str:
    """A path to *relative* that escapes the call's work folder in the way *kind* names."""
    sep = os.sep
    rel = relative.replace("/", sep)
    if kind == "outside-every-root":
        return str(layout.outside / relative)
    if kind == "dotdot-escape":
        # roots/job_s17_a/../../outside/<relative>: absolute, and collapses to outside every root.
        return f"{layout.job}{sep}..{sep}..{sep}outside{sep}{rel}"
    if kind == "symlink-escape":
        link = layout.job / "link_to_outside"
        if not link.exists():
            symlink_or_skip(link, layout.outside)
        return str(link / relative)
    if kind == "relative":
        # Resolved against the working directory it would land inside the work folder; it is
        # refused for not being absolute.
        monkeypatch.chdir(layout.job)
        return rel
    if kind == "second-work-folder":
        return str(layout.other / relative)
    raise AssertionError(kind)


def valid_arguments(tool: str, layout: Layout) -> Dict[str, Any]:
    """A call of *tool* whose every path lies inside the work folder `layout.job`."""
    job = layout.job
    if tool == "download_structures":
        return {"protein_id": "1HSG", "ligand_ids": ["MK1"], "save_dir": str(job / "downloads")}
    if tool == "prepare_ligands":
        return {"ligand_paths": [str(job / "inputs" / "benzene.sdf")], "output_dir": str(job / "prepared_ligands")}
    if tool == "prepare_proteins":
        return {"protein_paths": [str(job / "inputs" / "mini_protein.pdb")],
                "output_dir": str(job / "prepared_receptor")}
    if tool == "run_docking":
        return {"receptor_path": str(job / "prepared" / "receptor.pdbqt"),
                "ligand_paths": [str(job / "prepared" / "LIG.pdbqt")],
                "output_dir": str(job / "docking_results"), **BOX}
    if tool == "convert_docked_poses":
        return {"pose_results": [{"ligand_id": "LIG", "output_path": str(job / "docking" / "LIG_out.pdbqt"),
                                  "modes": MODES}],
                "output_dir": str(job / "visualization"), "formats": ["sdf"]}
    raise AssertionError(tool)


#: Path argument -> the file or folder a bad value of it names, relative to a layout folder.
BAD_TARGET = {
    "save_dir": "downloads_elsewhere",
    "output_dir": "written_elsewhere",
    "ligand_paths": "prepared/LIG.pdbqt",
    "protein_paths": "inputs/mini_protein.pdb",
    "receptor_path": "prepared/receptor.pdbqt",
    "pose_results[].output_path": "docking/LIG_out.pdbqt",
}


def with_bad(tool: str, argument: str, layout: Layout, kind: str, monkeypatch) -> Dict[str, Any]:
    """`valid_arguments(tool)` with one value of *argument* escaping as *kind* names: a list
    argument gains the bad path as a second element, `pose_results` a second entry."""
    arguments = copy.deepcopy(valid_arguments(tool, layout))
    target = BAD_TARGET[argument]
    if tool == "prepare_ligands" and argument == "ligand_paths":
        target = "inputs/benzene.sdf"
    bad = bad_path(layout, kind, target, monkeypatch)
    if argument == "pose_results[].output_path":
        arguments["pose_results"].append({"ligand_id": "LIG2", "output_path": bad, "modes": MODES})
    elif isinstance(arguments[argument], list):
        arguments[argument].append(bad)
    else:
        arguments[argument] = bad
    return arguments


def names_argument(message: str, argument: str) -> bool:
    """Whether a refusal *message* names *argument* (`pose_results[].output_path` by both parts)."""
    if argument == "pose_results[].output_path":
        return "pose_results" in message and "output_path" in message
    return argument in message


def tree(path: Path) -> List[Tuple[str, str, int]]:
    """Every entry under *path*: (relative path, kind, size), links not followed."""
    entries = []
    for folder, dirnames, filenames in os.walk(path, followlinks=False):
        for name in dirnames + filenames:
            full = Path(folder) / name
            kind = "link" if full.is_symlink() else ("dir" if full.is_dir() else "file")
            size = 0 if kind != "file" else full.stat().st_size
            entries.append((full.relative_to(path).as_posix(), kind, size))
    return sorted(entries)


def tool_call(name: str, arguments: Dict[str, Any], request_id: str = "s17") -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "method": "tool_call",
            "params": {"name": name, "arguments": arguments}}


def post(client, body: Any, headers=None) -> Tuple[int, Any]:
    """One `/mcp` request through Flask's test client (its `Host` is `localhost`)."""
    reply = client.post("/mcp", data=json.dumps(body),
                        headers={**JSON, **(harness.auth_headers() if headers is None else headers)})
    return reply.status_code, reply.get_json(silent=True)


def copy_fixture(name: str, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FIXTURES / name, destination)
    return destination
