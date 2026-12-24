"""Stage 17, EC6 (the Ligand folder): a `ligand_folder` outside the orchestrator's
`ligand_folder_roots` is refused (the Step fails naming the folder), a folder holding more ligand
files than `max_ligand_files` fails naming the count and the cap, before anything is copied; the
roots default to the output base plus `DOCKING_LIGAND_FOLDER_ROOTS`, the CLI adds its working
directory, and the cap defaults to 1000.

Host tier: `common.file_utils.scan_ligand_folder`, `common.config.load_ligand_folder_roots`, the
real orchestrator (`harness.orchestrator`) on fake Tool services (`harness.fake_tools` with
Stage 13's scripted world), and the CLI's `main()` on Stage 9's fake Tools (Stage 12's driver).

    python3 -m pytest tests/acceptance/17/test_stage17_ligand_folder.py -p no:cacheprovider
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from stage17_support import REPO, symlink_or_skip

from tests import harness

sys.path.insert(0, str(REPO / "tests" / "acceptance" / "13"))
sys.path.insert(0, str(REPO / "tests" / "acceptance" / "12"))

from stage13_support import ALL_STEPS, world_handlers  # noqa: E402

pytestmark = pytest.mark.acceptance

BOX = {"center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}
#: The CLI request of the three A18 rows. It holds `BOX`'s numbers because a box number an LLM
#: reply carries is kept only when the user's text holds it, sign included (R9-14); Stage 12's
#: `REQUEST`, which names no number, would have both boxes dropped and the CLI would ask for the
#: box instead of docking the folder. The folder rows are about the folder, not the box.
REQUEST = "Download 6lu7 and ATP, prepare and dock, center 1 2 3, box 20 20 20"
SDF = (REPO / "tests" / "fixtures" / "benzene.sdf").read_text(encoding="utf-8")


def _folder(path: Path, count: int, *, extra: int = 0) -> Path:
    """*count* ligand files (and *extra* files that are not ligands) in *path*."""
    path.mkdir(parents=True, exist_ok=True)
    for i in range(count):
        (path / f"lig{i:04d}.sdf").write_text(SDF.replace("benzene", f"lig{i:04d}", 1), encoding="utf-8")
    for i in range(extra):
        (path / f"notes{i}.txt").write_text("not a ligand\n", encoding="utf-8")
    return path


class Recording:
    """Stage 13's scripted Tool world, recording each call's Tool and arguments."""

    def __init__(self):
        self.calls = []
        handlers = world_handlers()
        self.tools = harness.fake_tools({name: self._recorded(name, run) for name, run in handlers.items()})

    def _recorded(self, name, run):
        def handler(arguments):
            self.calls.append((name, dict(arguments)))
            return run(arguments)
        return handler

    def names(self):
        return [name for name, _ in self.calls]

    def ligands_prepared(self):
        return [arguments["ligand_paths"] for name, arguments in self.calls if name == "prepare_ligands"]


def _run(base: Path, folder, recording: Recording, **kwargs):
    built = harness.orchestrator(base, recording.tools, on_message=lambda _m: None, **kwargs)
    return built.execute_workflow({"services": list(ALL_STEPS),
                                   "parameters": {"protein_id": "1HSG", "ligand_folder": str(folder), **BOX}})


def _copied(base: Path) -> list:
    """Every ligand file copied into any Job's local inputs."""
    return sorted(p.name for p in base.glob("*/local/ligands/**/*") if p.is_file())


@pytest.fixture
def base(tmp_path):
    path = tmp_path / "orchestrator_output"
    path.mkdir()
    return path


# ---------------------------------------------------------------------------
# The orchestrator
# ---------------------------------------------------------------------------

def test_a_folder_under_the_output_base_still_runs(base):
    """EC6's default roots hold the output base; the real-data example's eight files dock."""
    recording = Recording()
    folder = _folder(base / "ligands_eight", 8)

    result = _run(base, folder, recording)

    assert result["status"] == "completed", result["errors"]
    [prepared] = recording.ligands_prepared()
    assert len(prepared) == 8


@pytest.mark.parametrize("where", ["outside", "dotdot", "symlink", "sibling-prefix"])
def test_a_folder_outside_the_roots_fails_the_step_naming_it_before_anything_is_copied(base, tmp_path, where):
    """EC6: "A `ligand_folder` outside the orchestrator's `ligand_folder_roots` is refused (the
    Step fails with a message naming the folder)"; nothing is copied and no ligand is prepared."""
    outside = _folder(tmp_path / "elsewhere" / "ligs", 3)
    if where == "outside":
        folder = str(outside)
    elif where == "dotdot":
        folder = f"{base}{os.sep}..{os.sep}elsewhere{os.sep}ligs"
    elif where == "symlink":
        link = base / "ligs_link"
        symlink_or_skip(link, outside)
        folder = str(link)
    else:
        folder = str(_folder(tmp_path / "orchestrator_output_evil" / "ligs", 3))
    recording = Recording()

    result = _run(base, folder, recording)

    assert result["status"] == "failed", result
    named = (folder, str(Path(folder).resolve()))
    assert any(name in error for error in result["errors"] for name in named), result["errors"]
    assert "prepare_ligands" not in recording.names()
    assert _copied(base) == []


def test_a_folder_under_a_named_root_runs(base, tmp_path):
    """EC6: `WorkflowOrchestrator(..., ligand_folder_roots=...)` widens where a folder may be."""
    shared = tmp_path / "shared"
    folder = _folder(shared / "screen", 2)
    recording = Recording()

    result = _run(base, folder, recording, ligand_folder_roots=[shared])

    assert result["status"] == "completed", result["errors"]
    assert [len(p) for p in recording.ligands_prepared()] == [2]


def test_named_roots_replace_the_output_base(base, tmp_path):
    """`ligand_folder_roots` given: those roots only (`None` is "the output base only")."""
    folder = _folder(base / "ligs", 2)
    recording = Recording()

    result = _run(base, folder, recording, ligand_folder_roots=[tmp_path / "shared"])

    assert result["status"] == "failed" and "prepare_ligands" not in recording.names()


def test_more_files_than_the_cap_fails_naming_the_count_and_the_cap(base):
    """EC6: "a folder holding more ligand files than `max_ligand_files` fails with the count and
    the cap named, before anything is copied"."""
    folder = _folder(base / "ligs", 7)
    recording = Recording()

    result = _run(base, folder, recording, max_ligand_files=5)

    assert result["status"] == "failed", result
    message = " ".join(result["errors"])
    assert "7" in message and "5" in message, message
    assert "prepare_ligands" not in recording.names() and _copied(base) == []


def test_the_cap_counts_ligand_files_only_and_is_inclusive(base):
    """Five ligand files and four notes under a cap of five: the run goes ahead."""
    folder = _folder(base / "ligs", 5, extra=4)
    recording = Recording()

    result = _run(base, folder, recording, max_ligand_files=5)

    assert result["status"] == "completed", result["errors"]
    assert [len(p) for p in recording.ligands_prepared()] == [5]


def test_the_default_cap_is_1000(base):
    """EC6: "the cap is 1000" — 1001 files fail naming both numbers, 1000 run."""
    over = _folder(base / "over", 1001)
    at = _folder(base / "at", 1000)

    recording = Recording()
    result = _run(base, over, recording)
    assert result["status"] == "failed" and "prepare_ligands" not in recording.names()
    message = " ".join(result["errors"])
    assert "1001" in message and "1000" in message, message

    recording = Recording()
    result = _run(base, at, recording)
    assert result["status"] == "completed", result["errors"]
    assert [len(p) for p in recording.ligands_prepared()] == [1000]


# ---------------------------------------------------------------------------
# scan_ligand_folder, LigandFolderError, load_ligand_folder_roots
# ---------------------------------------------------------------------------

def test_scan_finds_the_ligand_files_inside_its_roots(tmp_path):
    from common.file_utils import scan_ligand_folder

    folder = _folder(tmp_path / "root" / "ligs", 3, extra=2)

    found = scan_ligand_folder(str(folder), roots=[tmp_path / "root"], max_files=10)

    assert [Path(p).name for p in found] == ["lig0000.sdf", "lig0001.sdf", "lig0002.sdf"]


def test_scan_refuses_a_folder_outside_its_roots_with_a_ligand_folder_error(tmp_path):
    from common.file_utils import LigandFolderError, scan_ligand_folder

    folder = _folder(tmp_path / "elsewhere", 2)

    assert issubclass(LigandFolderError, ValueError)
    with pytest.raises(LigandFolderError) as caught:
        scan_ligand_folder(str(folder), roots=[str(tmp_path / "root")], max_files=10)
    assert str(folder) in str(caught.value)


def test_scan_refuses_a_folder_over_the_cap_naming_both_numbers(tmp_path):
    from common.file_utils import LigandFolderError, scan_ligand_folder

    folder = _folder(tmp_path / "root" / "ligs", 4)
    (folder / "deeper").mkdir()
    _folder(folder / "deeper", 0)
    (folder / "deeper" / "x.mol2").write_text("x\n", encoding="utf-8")

    with pytest.raises(LigandFolderError) as caught:
        scan_ligand_folder(str(folder), roots=[tmp_path / "root"], max_files=4)
    assert "5" in str(caught.value) and "4" in str(caught.value)


def test_the_roots_default_to_the_output_base(tmp_path):
    """EC6: "the roots are the output base plus the comma-separated `DOCKING_LIGAND_FOLDER_ROOTS`"."""
    from common.config import load_ligand_folder_roots

    roots = load_ligand_folder_roots(tmp_path / "out", {})

    assert [Path(r).resolve() for r in roots] == [(tmp_path / "out").resolve()]


def test_docking_ligand_folder_roots_adds_comma_separated_roots(tmp_path):
    from common.config import load_ligand_folder_roots

    first, second = tmp_path / "a", tmp_path / "b"
    roots = load_ligand_folder_roots(tmp_path / "out", {"DOCKING_LIGAND_FOLDER_ROOTS": f"{first},{second}"})

    assert [Path(r).resolve() for r in roots] == [p.resolve() for p in (tmp_path / "out", first, second)]


def test_the_roots_read_the_process_environment_by_default(tmp_path, monkeypatch):
    from common.config import load_ligand_folder_roots

    monkeypatch.setenv("DOCKING_LIGAND_FOLDER_ROOTS", str(tmp_path / "shared"))

    roots = load_ligand_folder_roots(tmp_path / "out")

    assert (tmp_path / "shared").resolve() in [Path(r).resolve() for r in roots]


# ---------------------------------------------------------------------------
# The CLI: its working directory is a root too
# ---------------------------------------------------------------------------

def _cli(monkeypatch, tmp_path, folder):
    from stage12_support import cli, workflow_reply

    return cli(monkeypatch, tmp_path / "out", "--ligand-folder", str(folder), REQUEST,
               replies=[workflow_reply(protein_id="1HSG", **BOX)], answers=["y", "y"])


def test_the_cli_takes_a_folder_under_its_working_directory(monkeypatch, tmp_path, capsys):
    """EC6: "the CLI adds its working directory"."""
    work = tmp_path / "work"
    folder = _folder(work / "ligs", 3)
    monkeypatch.chdir(work)
    monkeypatch.delenv("DOCKING_LIGAND_FOLDER_ROOTS", raising=False)

    code, _client, tools = _cli(monkeypatch, tmp_path, folder)

    assert code == 0, capsys.readouterr().out
    assert "prepare_ligands" in tools.calls


def test_the_cli_refuses_a_folder_outside_its_roots(monkeypatch, tmp_path, capsys):
    work = tmp_path / "work"
    work.mkdir()
    folder = _folder(tmp_path / "elsewhere" / "ligs", 3)
    monkeypatch.chdir(work)
    monkeypatch.delenv("DOCKING_LIGAND_FOLDER_ROOTS", raising=False)

    code, _client, tools = _cli(monkeypatch, tmp_path, folder)

    out = capsys.readouterr().out
    assert "prepare_ligands" not in tools.calls
    assert str(folder) in out, out


def test_the_cli_takes_a_folder_under_docking_ligand_folder_roots(monkeypatch, tmp_path, capsys):
    work = tmp_path / "work"
    work.mkdir()
    folder = _folder(tmp_path / "shared" / "ligs", 3)
    monkeypatch.chdir(work)
    monkeypatch.setenv("DOCKING_LIGAND_FOLDER_ROOTS", str(tmp_path / "shared"))

    code, _client, tools = _cli(monkeypatch, tmp_path, folder)

    assert code == 0, capsys.readouterr().out
    assert "prepare_ligands" in tools.calls
