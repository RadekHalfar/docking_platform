"""Shared pieces of Stage 19's acceptance checks (not a test module).

- `FakeSystem`: what the installer's processes and PATH lookups see in a test (a `docker` that is
  on PATH or not, a daemon that answers, refuses for permissions, or is down; any other command
  succeeding or failing). Passed to `docker_problem(run=..., which=...)` directly, and to
  `harness.installer_world` for `main` and `install_docker`. It records every process started,
  with the bytes of every file its arguments name at the moment it was started, so a check can
  tell which bytes ran.
- The build-script stub's log (`harness.stub_docker`): one JSON object per `docker` invocation,
  `{"argv": [...], "cwd": "..."}`.
- `example_services`: the four Tool services on Stage 13's scripted wire, answering in the v1
  result shapes (the shapes Stage 17's frozen script checks use), with any Tool's answer replaceable.
"""

from __future__ import annotations

import json
import os
import posixpath
import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Callable, Dict, List, Mapping, Optional

REPO = Path(__file__).resolve().parents[3]

sys.path.insert(0, str(REPO / "tests" / "contract" / "13"))

# What a real `docker info` prints to stderr in each situation (docker CLI 27).
PERMISSION_DENIED = (
    "permission denied while trying to connect to the Docker daemon socket at "
    "unix:///var/run/docker.sock: Get \"http://%2Fvar%2Frun%2Fdocker.sock/v1.47/info\": "
    "dial unix /var/run/docker.sock: connect: permission denied\n"
)
DAEMON_DOWN_LINUX = (
    "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. "
    "Is the docker daemon running?\n"
)
DAEMON_DOWN_WINDOWS = (
    "error during connect: Get \"http://%2F%2F.%2Fpipe%2FdockerDesktopLinuxEngine/v1.47/info\": "
    "open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified.\n"
)

DOCKER_GROUP = "add your user to the docker group"
USERMOD = "sudo usermod -aG docker $USER"
RESTART_SHELL = "restart your shell so docker is on PATH"
DID_NOT_START = "did not start"
INSTALL_FAILED = "Installing Docker failed:"

#: A plausible get.docker.com script (shebang, > 1 KiB).
GET_DOCKER_SCRIPT = (b"#!/bin/sh\n# stage 19 acceptance: the script that passed the check\n"
                     + b"# " + b"x" * 2000 + b"\necho installed\n")
#: What an attacker leaves at the fixed name the installer once used.
PLANTED_SCRIPT = b"#!/bin/sh\n# planted\n" + b"# " + b"p" * 2000 + b"\necho planted\n"
#: A plausible Docker Desktop installer / disk image (> 1 MB).
WINDOWS_INSTALLER = b"MZ" + b"\0" * 1_200_000
MAC_DMG = b"\0" * 1_200_000 + b"koly" + b"\0" * 508


@dataclass
class Ran:
    """One process the installer started."""

    argv: List[str]
    input: Optional[bytes]
    files: Dict[str, bytes] = field(default_factory=dict)

    def contents(self) -> List[bytes]:
        """Every byte string this process was given to run: its stdin and the files it named."""
        return ([self.input] if self.input else []) + list(self.files.values())


def _is_docker(program: str) -> bool:
    return PureWindowsPath(program).name.lower() in ("docker", "docker.exe")


class FakeSystem:
    """A host as the installer sees it through `run` (shaped like `subprocess.run`) and `which`
    (shaped like `shutil.which`)."""

    def __init__(self, *, docker_on_path: bool = True, info_rc: int = 0, info_err: str = "",
                 other_rc: int = 0, docker_path: str = "/usr/bin/docker") -> None:
        self.docker_on_path = docker_on_path
        self.info_rc = info_rc
        self.info_err = info_err
        self.other_rc = other_rc
        self.docker_path = docker_path
        self.calls: List[Ran] = []

    def which(self, name, *args: Any, **kwargs: Any) -> Optional[str]:
        if _is_docker(os.fspath(name)) and self.docker_on_path:
            return self.docker_path
        return None

    def run(self, args, **kwargs: Any) -> subprocess.CompletedProcess:
        argv = shlex.split(args) if isinstance(args, str) else [os.fspath(a) for a in args]
        given = kwargs.get("input")
        files = {}
        for arg in argv:
            try:
                if Path(arg).is_file():
                    files[arg] = Path(arg).read_bytes()
            except (OSError, ValueError):
                pass
        self.calls.append(Ran(argv, given.encode() if isinstance(given, str) else given, files))

        out, err = "", ""
        if argv and _is_docker(argv[0]):
            if argv[0] in ("docker", "docker.exe") and not self.docker_on_path:
                raise FileNotFoundError(2, "No such file or directory", argv[0])
            if "info" in argv[1:]:
                rc, err = self.info_rc, (self.info_err if self.info_rc else "")
                out = "" if self.info_rc else "Server Version: 27.3.1\n"
            else:
                rc, out = 0, "Docker version 27.3.1, build ce12230\n"
        else:
            rc = self.other_rc
            err = "" if rc == 0 else "it failed\n"

        text = any(kwargs.get(k) for k in ("text", "universal_newlines", "encoding", "errors"))
        stdout, stderr = (out, err) if text else (out.encode(), err.encode())
        if kwargs.get("check") and rc != 0:
            raise subprocess.CalledProcessError(rc, argv, stdout, stderr)
        return subprocess.CompletedProcess(argv, rc, stdout, stderr)


def desktop_docker_exe(program_files: Path) -> Path:
    """Docker Desktop's own CLI where its installer puts it:
    `%ProgramFiles%\\Docker\\Docker\\resources\\bin\\docker.exe`."""
    path = Path(program_files) / "Docker" / "Docker" / "resources" / "bin" / "docker.exe"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"MZ")
    return path


def compose_file(folder: Path, name: str = "docker-compose.yml") -> Path:
    path = Path(folder) / name
    path.write_text("services: {}\n", encoding="utf-8")
    return path


# --- the build scripts' docker stub ---------------------------------------------------------------

DOCKERFILES = {
    "docker/base.Dockerfile": "base",
    "docker/rcsb_downloader.Dockerfile": "rcsb-downloader",
    "docker/ligand_preparer.Dockerfile": "ligand-preparer",
    "docker/protein_preparer.Dockerfile": "protein-preparer",
    "docker/moldina_runner.Dockerfile": "moldina-runner",
    "Dockerfile.ui": "ui",
}
ALL_SERVICES = ("base", "rcsb-downloader", "ligand-preparer", "protein-preparer", "moldina-runner", "ui")


def docker_calls(log: Path) -> List[dict]:
    if not Path(log).exists():
        return []
    return [json.loads(line) for line in Path(log).read_text(encoding="utf-8").splitlines() if line.strip()]


def _service_of(dockerfile: str) -> str:
    posix = dockerfile.replace("\\", "/")
    for suffix, service in DOCKERFILES.items():
        if posix == suffix or posix.endswith("/" + suffix):
            return service
    return posix


def builds(log: Path) -> List[dict]:
    """The `docker build` invocations, each with `service` (from its `-f` Dockerfile) added."""
    found = []
    for call in docker_calls(log):
        argv = call["argv"]
        if "build" not in argv[:2] or "-f" not in argv:
            continue
        found.append({**call, "service": _service_of(argv[argv.index("-f") + 1])})
    return found


def same_dir(a: str, b: Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(str(b)))


# --- the example scripts' services ---------------------------------------------------------------

#: Every argument any of the services' Tools takes (a probe refuses names it does not declare).
ARGUMENTS = {
    "download_structures": ("protein_id", "ligand_ids", "enable_name_resolution", "formats", "save_dir"),
    "search_ligands": ("name", "max_results"),
    "prepare_ligands": ("ligand_paths", "output_dir", "ph", "add_hydrogens", "generate_3d", "optimize"),
    "convert_docked_poses": ("pose_results", "output_dir", "formats"),
    "prepare_proteins": ("protein_paths", "output_dir", "ph", "add_hydrogens", "remove_waters",
                         "remove_heteroatoms", "keep_residues"),
    "run_docking": ("receptor_path", "ligand_paths", "output_dir", "center", "box_size", "cpu", "population",
                    "exhaustiveness", "num_modes", "energy_range", "parallel", "max_workers",
                    "docking_algorithm", "co_dock", "run_id"),
}
SERVICE_TOOLS = {
    "rcsb_downloader": ("download_structures", "search_ligands"),
    "ligand_preparer": ("prepare_ligands", "convert_docked_poses"),
    "protein_preparer": ("prepare_proteins",),
    "moldina_runner": ("run_docking",),
}
URL_VARS = {
    "rcsb_downloader": "MCP_RCSB_DOWNLOADER_URL",
    "ligand_preparer": "MCP_LIGAND_PREPARER_URL",
    "protein_preparer": "MCP_PROTEIN_PREPARER_URL",
    "moldina_runner": "MCP_MOLDINA_RUNNER_URL",
}
#: Where these checks put the services (not the defaults, so a script that ignores `MCP_*_URL`
#: reaches nothing).
TEST_URLS = {
    "rcsb_downloader": "http://rcsb.s19.test:18001",
    "ligand_preparer": "http://ligands.s19.test:18002",
    "protein_preparer": "http://proteins.s19.test:18003",
    "moldina_runner": "http://moldina.s19.test:18004",
}
CONTAINER_ROOT = "/app/demo_output"


def _stem(path: str) -> str:
    return PurePosixPath(path).stem


def contract_example(service: str, name: str) -> dict:
    return json.loads((REPO / "contracts" / service / "examples" / name).read_text(encoding="utf-8"))


def ok_replies(local_root: Path) -> Dict[str, Callable[[dict], dict]]:
    """Each Tool's `ok` answer, built from the folders its call names (v1 result shapes). The
    docking answer also leaves its pose files where the script sees the shared volume
    (`<local_root>/...` for `/app/demo_output/...`), as the real service does."""
    def download(a):
        save = a["save_dir"]
        protein = posixpath.join(save, f"{a['protein_id'].upper()}.pdb") if a.get("protein_id") else None
        ligands = [posixpath.join(save, f"{lid}.sdf") for lid in a.get("ligand_ids") or []]
        return {"status": "ok", "protein_path": protein, "ligand_paths": ligands,
                "sources": {"protein": None, "ligands": []}, "checksums": {"protein": None, "ligands": []},
                "failed_ligands": [], "name_resolutions": []}

    def prepared(paths, out, key):
        entries = [{"id": _stem(p), "input_path": p, "pdbqt_path": posixpath.join(out, f"{_stem(p)}.pdbqt"),
                    "pdb_path": posixpath.join(out, f"{_stem(p)}_prepared.pdb"), "conversion_method": "meeko",
                    "rotatable_bonds": 0, "initial_atoms": 10, "final_atoms": 9, "atoms_removed": 1,
                    "preparation_version": 2, "warnings": []} for p in paths]
        return {"status": "ok", key: entries, "errors": [], "successful": len(entries), "failed": 0,
                "total": len(entries), "preparation_version": 2}

    def dock(a):
        out = a["output_dir"]
        results = []
        for p in a["ligand_paths"]:
            output = posixpath.join(out, f"{_stem(p)}_out.pdbqt")
            if output.startswith(CONTAINER_ROOT + "/"):
                local = Path(local_root) / output[len(CONTAINER_ROOT) + 1:]
                local.parent.mkdir(parents=True, exist_ok=True)
                local.write_text("MODEL 1\nENDMDL\n", encoding="utf-8")
            results.append({"ligand_id": _stem(p), "ligand_path": p, "output_path": output,
                            "log_path": posixpath.join(out, f"{_stem(p)}.log"), "best_affinity": -7.0,
                            "num_modes_found": 1, "modes": [{"mode": 1, "affinity": -7.0, "rmsd_lb": 0.0,
                                                             "rmsd_ub": 0.0}]})
        return {"status": "ok", "stopped": False, "results": results, "errors": [], "failed_ligands": [],
                "total": len(results), "successful": len(results), "failed": 0, "skipped": 0,
                "workers": a.get("max_workers") or 1, "output_dir": out}

    def convert(a):
        out = a["output_dir"]
        return {"status": "ok", "errors": [], "converted": [
            {"ligand_id": r["ligand_id"], "sdf_path": posixpath.join(out, f"{r['ligand_id']}_poses.sdf")}
            for r in a["pose_results"]]}

    return {
        "download_structures": download,
        "search_ligands": lambda a: {"query": a["name"], "candidates": []},
        "prepare_ligands": lambda a: prepared(a["ligand_paths"], a["output_dir"], "prepared_ligands"),
        "prepare_proteins": lambda a: prepared(a["protein_paths"], a["output_dir"], "prepared_proteins"),
        "run_docking": dock,
        "convert_docked_poses": convert,
    }


def example_services(monkeypatch, local_root: Path,
                     replace: Optional[Mapping[str, Callable[[dict], dict]]] = None,
                     urls: Mapping[str, str] = TEST_URLS):
    """The four services on the scripted wire at *urls*, each Tool answering as `ok_replies` does
    unless *replace* names it. Returns `(calls, wire)`: the Tool calls made, as `(tool, arguments)`,
    and the wire (its `sent` holds every request)."""
    from tool_wire import Wire

    from common.mcp_base import MCPTool
    from common.schemas import MCPToolParameter
    from tests import harness

    calls = []
    replies = {**ok_replies(local_root), **(replace or {})}

    def handler(tool):
        def run(**arguments):
            calls.append((tool, arguments))
            return replies[tool](arguments)
        return run

    wire = Wire(monkeypatch)
    for service, tools in SERVICE_TOOLS.items():
        probe = harness.probe_server([
            MCPTool(tool, tool, [MCPToolParameter(name=n, type="any", description=n, required=False)
                                 for n in ARGUMENTS[tool]], handler(tool)) for tool in tools])
        wire.app(urls[service], probe.app)
    return calls, wire
