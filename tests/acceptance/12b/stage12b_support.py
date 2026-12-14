"""Shared helpers of the Stage 12b acceptance checks (not a test module).

The Moldina binary is faked by patching ``services.moldina_runner.subprocess``: every
invocation is recorded with its whole argv, and each one writes the pose file its own
``--out`` names plus a mode table on stdout, so the runner counts it as a real dock
(the same shape as ``tests/test_moldina_runner.py``'s ``mock_subprocess``).

The Tool services are faked by :class:`RecordingTools`, in the tool-call port's shape, which
records every call's arguments and timeout; the orchestrator is built on it by
``harness.orchestrator``, so nothing here patches the orchestrator's Tool calls. The CLI driver
and the GUI state helpers come from Stage 12's support module.
"""

from __future__ import annotations

import contextlib
import json
import subprocess as real_subprocess
import sys
import types
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "acceptance" / "12"))
sys.path.insert(0, str(REPO / "tests" / "characterization" / "9"))

from stage12_support import BOX, STEPS, cli, gui_state, job_folders, saved_parameters  # noqa: E402,F401

from tests import harness  # noqa: E402

MODE_TABLE = (
    "mode |   affinity | dist from best mode\n"
    "     | (kcal/mol) | rmsd l.b.| rmsd u.b.\n"
    "-----+------------+----------+----------\n"
    "   1       -4.500          0          0\n"
    "   2       -4.100      11.27      13.64\n"
)
POSE_PDBQT = (
    "MODEL 1\n"
    "REMARK VINA RESULT:    -4.500      0.000      0.000\n"
    "ENDMDL\n"
)


class _FinishedProcess:
    """A ``Popen`` stand-in for a process that has already exited."""

    def __init__(self, returncode: int, stdout: str, stderr: str) -> None:
        self.returncode = returncode
        self._stdout = stdout
        self._stderr = stderr

    def communicate(self, timeout=None):  # noqa: ARG002 - the signature Popen has
        return self._stdout, self._stderr

    def terminate(self) -> None:
        pass

    def kill(self) -> None:
        pass


class FakeMoldina:
    """Every Moldina invocation, in order, with what it was asked to do."""

    def __init__(self, returncode: int = 0) -> None:
        self.commands: List[List[str]] = []
        self.returncode = returncode

    # -- the fake binary -------------------------------------------------
    def popen(self, cmd, **_kwargs):
        self.commands.append(list(cmd))
        if self.returncode == 0:
            out = cmd[cmd.index("--out") + 1]
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            Path(out).write_text(POSE_PDBQT, encoding="utf-8")
            return _FinishedProcess(0, f"Reading input ... done.\n{MODE_TABLE}", "")
        return _FinishedProcess(self.returncode, "", "Moldina refused the ligands")

    # -- reading what it was asked --------------------------------------
    @property
    def invocations(self) -> int:
        return len(self.commands)

    def ligands(self, index: int = 0) -> List[str]:
        """The paths on invocation *index*'s one ``--ligand`` flag, in order."""
        return ligand_arguments(self.commands[index])

    def out(self, index: int = 0) -> str:
        cmd = self.commands[index]
        return cmd[cmd.index("--out") + 1]


def ligand_arguments(cmd: List[str]) -> List[str]:
    """The paths a Moldina command line gives on its single ``--ligand`` flag."""
    assert cmd.count("--ligand") == 1, f"expected one --ligand flag, got {cmd}"
    start = cmd.index("--ligand") + 1
    paths: List[str] = []
    for argument in cmd[start:]:
        if argument.startswith("--"):
            break
        paths.append(argument)
    return paths


@contextlib.contextmanager
def moldina(returncode: int = 0):
    """A :class:`FakeMoldina` in place of the binary, for the length of the block."""
    fake = FakeMoldina(returncode)
    module = types.SimpleNamespace(
        Popen=fake.popen,
        TimeoutExpired=real_subprocess.TimeoutExpired,
        SubprocessError=real_subprocess.SubprocessError,
        run=lambda *a, **k: _FinishedProcess(0, "", ""),
        PIPE=real_subprocess.PIPE,
    )
    with patch("services.moldina_runner.subprocess", module), patch(
        "services.moldina_runner.platform.system", return_value="Linux"
    ):
        yield fake


def runner(tmp_path: Path):
    """A Linux ``MoldinaRunner`` whose binary is the faked ``/usr/bin/Moldina``."""
    from services.moldina_runner import MoldinaRunner

    with patch("services.moldina_runner.platform.system", return_value="Linux"), patch.object(
        MoldinaRunner, "_find_moldina_executable", return_value="/usr/bin/Moldina"
    ):
        return MoldinaRunner(cache_dir=str(tmp_path / "cache"))


def prepared(tmp_path: Path, *stems: str) -> List[str]:
    """One prepared-ligand PDBQT per stem, in ``prepared/``; a repeated stem is one file."""
    folder = tmp_path / "prepared"
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for stem in stems:
        path = folder / f"{stem}.pdbqt"
        if not path.exists():
            path.write_text("ROOT\nATOM\nENDROOT\nTORSDOF 1\n", encoding="utf-8")
        paths.append(str(path))
    return paths


def receptor(tmp_path: Path) -> str:
    path = tmp_path / "receptor.pdbqt"
    path.write_text("ATOM\n", encoding="utf-8")
    return str(path)


def files_under(folder: Path) -> List[str]:
    """Every file under *folder*, relative and sorted ("" when there is no folder)."""
    if not folder.exists():
        return []
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


def dock(run, tmp_path: Path, stems, *, output="docking_results", **kwargs) -> Dict[str, Any]:
    """``run_moldina_docking`` on *stems* with the usual box."""
    return run.run_moldina_docking(
        receptor_path=receptor(tmp_path),
        ligand_paths=prepared(tmp_path, *stems),
        output_dir=str(tmp_path / output),
        center=(1.0, 2.0, 3.0),
        box_size=(24.0, 24.0, 24.0),
        **kwargs,
    )


def progress_of(folder: Path) -> Dict[str, Any]:
    """The one docking progress snapshot written into *folder*."""
    [snapshot] = sorted(folder.glob("docking_progress*.json"))
    return json.loads(snapshot.read_text(encoding="utf-8"))


class RecordingTools:
    """Tool services in the tool-call port's shape (``call(service, tool, arguments, *,
    timeout=300)`` and ``healthy()``) that record each call's whole arguments and its timeout.

    Plays the four tool services well enough for a whole Workflow: it writes the files
    the orchestrator expects to find, one prepared PDBQT per distinct input, and one dock
    result per entry of ``ligand_paths`` — or, for a ``co_dock`` call, one assembly entry,
    so the orchestrator's own co-dock handling is what the checks read.
    """

    def __init__(self) -> None:
        self.calls: List[tuple] = []
        self.timeouts: List[tuple] = []

    # -- the port -------------------------------------------------------
    def call(self, service, tool, arguments, *, timeout=300):  # noqa: ARG002 - the port's signature
        self.calls.append((tool, arguments))
        self.timeouts.append((tool, timeout))
        return getattr(self, "_" + tool)(arguments)

    def healthy(self) -> Dict[str, bool]:
        return {name: True for name in harness.SERVICE_NAMES}

    # -- what was asked -------------------------------------------------

    def named(self, tool: str) -> List[Dict[str, Any]]:
        return [arguments for name, arguments in self.calls if name == tool]

    def only(self, tool: str) -> Dict[str, Any]:
        [arguments] = self.named(tool)
        return arguments

    def tools(self) -> List[str]:
        return [name for name, _ in self.calls]

    # -- the services ---------------------------------------------------
    def _search_ligands(self, _a):
        return {"candidates": [{"component_id": "HEM", "name": "HEME", "score": 1.0}]}

    def _download_structures(self, a):
        folder = Path(a["save_dir"])
        folder.mkdir(parents=True, exist_ok=True)
        protein = None
        if a.get("protein_id"):
            protein = folder / f"{a['protein_id']}.pdb"
            protein.write_text(f"PROTEIN {a['protein_id']}\n", encoding="utf-8")
        ligands = []
        for ligand_id in a.get("ligand_ids") or []:
            path = folder / f"{ligand_id}.sdf"
            path.write_text(f"LIGAND {ligand_id}\n", encoding="utf-8")
            if path not in ligands:
                ligands.append(path)
        return {
            "protein_path": protein and protein.as_posix(),
            "ligand_paths": [p.as_posix() for p in ligands],
            "failed_ligands": [], "name_resolutions": [], "status": "ok",
        }

    def _prepare(self, paths, out, key):
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        prepared_entries = []
        for path in paths:
            stem = Path(path).stem
            pdbqt = out / f"{stem}.pdbqt"
            pdbqt.write_text("ROOT\nTORSDOF 1\n", encoding="utf-8")
            (out / f"{stem}_prepared.pdb").write_text("ATOM\n", encoding="utf-8")
            prepared_entries.append({
                "id": stem, "input_path": path, "pdbqt_path": pdbqt.as_posix(),
                "pdb_path": (out / f"{stem}_prepared.pdb").as_posix(), "preparation_version": 2,
            })
        return {key: prepared_entries, "errors": [], "total": len(paths),
                "successful": len(prepared_entries), "failed": 0, "status": "ok",
                "preparation_version": 2}

    def _prepare_ligands(self, a):
        return self._prepare(a["ligand_paths"], a["output_dir"], "prepared_ligands")

    def _prepare_proteins(self, a):
        return self._prepare(a["protein_paths"], a["output_dir"], "prepared_proteins")

    def _run_docking(self, a):
        out = Path(a["output_dir"])
        out.mkdir(parents=True, exist_ok=True)
        paths = list(a["ligand_paths"])
        if a.get("co_dock") and len(paths) > 1:
            entries = [self._dock_entry(assembly_id(paths), out, paths=paths)]
        else:
            entries = [self._dock_entry(Path(p).stem, out, path=p) for p in paths]
        return {"status": "ok", "stopped": False, "run_id": a.get("run_id"),
                "co_dock": bool(a.get("co_dock")) and len(paths) > 1,
                "workers": 1, "results": entries, "errors": [], "failed_ligands": [],
                "total": len(entries), "successful": len(entries), "failed": 0, "skipped": 0}

    @staticmethod
    def _dock_entry(ligand_id, out: Path, *, path=None, paths=None):
        pose = out / f"{ligand_id}_out.pdbqt"
        pose.write_text(POSE_PDBQT, encoding="utf-8")
        entry = {
            "ligand_id": ligand_id,
            "output_path": pose.as_posix(),
            "best_affinity": -4.5,
            "modes": [{"mode": 1, "affinity": -4.5, "rmsd_lb": 0.0, "rmsd_ub": 0.0}],
            "num_modes_found": 1,
        }
        if paths is None:
            entry.update({"ligand_path": path, "affinity_scope": "ligand", "co_dock": False})
        else:
            entry.update({
                "ligand_paths": paths, "ligand_ids": [Path(p).stem for p in paths],
                "affinity_scope": "assembly", "co_dock": True,
            })
        return entry

    def _convert_docked_poses(self, a):
        out = Path(a["output_dir"])
        out.mkdir(parents=True, exist_ok=True)
        converted = []
        for pose in a["pose_results"]:
            sdf = out / f"{pose['ligand_id']}_poses.sdf"
            sdf.write_text("ethanol\n\n\n$$$$\n", encoding="utf-8")
            converted.append({"ligand_id": pose["ligand_id"], "sdf_path": sdf.as_posix(),
                              "num_poses": 1, "conversion_method": "meeko"})
        return {"converted": converted, "errors": [], "status": "ok"}


def assembly_id(paths) -> str:
    """The assembly id the design specifies, computed here so the checks do not have to
    import the function they are checking in order to build fixtures."""
    stems = [Path(p).stem for p in paths]
    counted: Dict[str, int] = {}
    for stem in stems:
        counted[stem] = counted.get(stem, 0) + 1
    parts = [stem if counted[stem] == 1 else f"{counted[stem]}x{stem}" for stem in dict.fromkeys(stems)]
    return "complex_" + "_".join(parts)


def run_workflow(tmp_path: Path, parameters: Dict[str, Any], *, services=None, tools=None,
                 as_front_end: bool = False):
    """One whole Workflow through the orchestrator (built by ``harness.orchestrator`` on
    faked Tool services, a :class:`RecordingTools` unless *tools* is given): ``(results, tools)``.

    With *as_front_end*, the Workflow is driven the way the CLI and the GUI drive it: a
    ``WorkflowStateManager`` for the Job folder saves the Parameters as the Job's first
    Revision and is handed to ``execute_workflow`` as its ``state_manager``. Without it no
    Parameters are saved."""
    from services.llm_orchestrator import WorkflowStateManager

    tools = RecordingTools() if tools is None else tools
    orchestrator = harness.orchestrator(tmp_path, tools, on_message=lambda _m: None)
    workflow = {"services": list(services or STEPS), "parameters": {**BOX, **parameters}}
    extra: Dict[str, Any] = {}
    if as_front_end:
        state_manager = WorkflowStateManager(tmp_path / "job_x")
        state_manager.save_parameters_checkpoint(workflow["parameters"], source="initial_parse")
        extra["state_manager"] = state_manager
    results = orchestrator.execute_workflow(workflow, job_id="job_x", **extra)
    return results, tools


def results_file(job_dir: Path, dock_entries, *, job_name: Optional[str] = None, visualize=None) -> Path:
    """A ``workflow_results.json`` holding *dock_entries*, as a front end reads it."""
    job_dir.mkdir(parents=True, exist_ok=True)
    data: Dict[str, Any] = {
        "job_id": job_dir.name, "status": "completed",
        "results": {"dock": {"results": list(dock_entries), "docking_algorithm": "moldina"}},
    }
    if job_name is not None:
        data["job_name"] = job_name
    if visualize is not None:
        data["results"]["visualize"] = {"converted": list(visualize), "errors": [], "status": "ok"}
    (job_dir / "workflow_results.json").write_text(json.dumps(data), encoding="utf-8")
    return job_dir


def assembly_entry(output_path="", **extra) -> Dict[str, Any]:
    """A co-docked dock-result entry, as EC1 specifies it."""
    entry = {
        "ligand_id": "complex_2xATP", "ligand_ids": ["ATP", "ATP"],
        "ligand_paths": ["/app/prepared/ATP.pdbqt", "/app/prepared/ATP.pdbqt"],
        "co_dock": True, "affinity_scope": "assembly",
        "output_path": output_path, "best_affinity": -4.5,
        "modes": [{"mode": 1, "affinity": -4.5, "rmsd_lb": 0.0, "rmsd_ub": 0.0},
                  {"mode": 2, "affinity": -4.1, "rmsd_lb": 1.2, "rmsd_ub": 3.4}],
        "num_modes_found": 2,
    }
    entry.update(extra)
    return entry


def ligand_entry(ligand_id="ATP", affinity=-8.4, **extra) -> Dict[str, Any]:
    """A per-ligand dock-result entry, as every run before this stage wrote it."""
    entry = {
        "ligand_id": ligand_id, "ligand_path": f"/app/prepared/{ligand_id}.pdbqt",
        "co_dock": False, "affinity_scope": "ligand", "output_path": "",
        "best_affinity": affinity,
        "modes": [{"mode": 1, "affinity": affinity, "rmsd_lb": 0.0, "rmsd_ub": 0.0}],
        "num_modes_found": 1,
    }
    entry.update(extra)
    return entry
