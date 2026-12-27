"""Stand-ins for the Stage 4 characterisation tests (not a test module).

These tests pin what `services/moldina_runner` and `services/rcsb_downloader` do **today**, at
their public interfaces, so the stage's changes can be checked against "behaviour unchanged".
They deliberately leave out the behaviour the stage changes: the named defects (R0-23 to
R0-26, R0-28 to R0-30), the per-run file *names* and the progress file's own states.

The stand-ins are kept separate from the acceptance helpers on purpose: a characterisation
test must describe today's code without depending on the new interface.
"""

from __future__ import annotations

import contextlib
import json
import subprocess
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional
from unittest.mock import patch

import requests

REPO = Path(__file__).resolve().parents[3]
RECEPTOR = REPO / "tests" / "golden" / "2" / "6LU7.receptor.pdbqt"
GOOD_SDF = (REPO / "tests" / "golden" / "3" / "HEM_ideal.sdf").read_bytes()
GOOD_PDB = (REPO / "tests" / "fixtures" / "mini_protein.pdb").read_bytes()

#: A Docking box over ``RECEPTOR``: it holds 467 of that file's 2918 ``ATOM`` records (counted
#: on 2026-12-24; the receptor spans x -51.1..-0.2, y -20.6..46.2, z 28.0..88.0). Nothing pinned
#: here is about the box, but ``run_docking`` refuses a box holding no receptor atom, so a box
#: off the receptor would be refused before a pinned behaviour was reached.
BOX_CENTRE = (-26.0, 13.0, 59.0)
BOX_SIZE = (20.0, 20.0, 20.0)
DEFAULT_AFFINITY = -6.1


def flag_values(cmd: List[str]) -> Dict[str, List[str]]:
    """Map every ``--flag`` of a built command line to the values that follow it.

    A switch that takes no value maps to ``[]``; a flag that takes several values (``--ligand``
    on a co-dock call) maps to all of them. ``cmd[0]``, the engine's own path, is not a flag and
    is left out, so a caller that cares about it reads ``cmd[0]``.

    Reading an invocation this way pins *which flags carry which values* without pinning the
    order they are emitted in or the exact length of the line, which is how the command-line
    tests below state their promise.
    """
    values: Dict[str, List[str]] = {}
    current: Optional[str] = None
    for word in cmd[1:]:
        if word.startswith("--"):
            current = word
            values.setdefault(word, [])
        elif current is not None:
            values[current].append(word)
    return values


def mode_table(best: float) -> str:
    """Moldina's stdout in the shape the real binary prints it (two modes)."""
    return (
        "AutoDock Vina aea4fd5-mod\n"
        "Scoring function : vina\n"
        "\n"
        "mode |   affinity | dist from best mode\n"
        "     | (kcal/mol) | rmsd l.b.| rmsd u.b.\n"
        "-----+------------+----------+----------\n"
        f"   1       {best:.3f}          0          0\n"
        f"   2       {best + 1.0:.3f}      12.27      13.64\n"
        "\n"
    )


def output_pdbqt(best: float) -> str:
    return (
        "MODEL 1\n"
        f"REMARK VINA RESULT:    {best:.3f}      0.000      0.000\n"
        "ROOT\n"
        "ATOM      1  C1  UNL     1     -10.450  18.532  66.085  1.00  0.00     0.000 A \n"
        "ENDROOT\n"
        "TORSDOF 0\n"
        "ENDMDL\n"
    )


class _Proc:
    def __init__(self, returncode: int, stdout: str, stderr: str):
        self.returncode = returncode
        self._out = (stdout, stderr)

    def communicate(self, timeout: Optional[float] = None):
        return self._out

    def terminate(self) -> None:
        pass

    def kill(self) -> None:
        pass


class FakeMoldina:
    """``subprocess.Popen`` stand-in: exit 0 with a real mode table and an output PDBQT,
    or exit 1 for a stem listed in *failing*."""

    def __init__(self, failing: Optional[List[str]] = None,
                 affinities: Optional[Dict[str, float]] = None):
        self.failing = set(failing or [])
        self.affinities = dict(affinities or {})
        self.calls: List[List[str]] = []

    def __call__(self, cmd, *args: Any, **kwargs: Any):
        cmd = [str(part) for part in cmd]
        self.calls.append(cmd)
        ligand = cmd[cmd.index("--ligand") + 1]
        out = cmd[cmd.index("--out") + 1]
        stem = Path(ligand).stem
        if stem in self.failing:
            return _Proc(1, "", f"{stem}: stand-in engine error")
        best = self.affinities.get(stem, DEFAULT_AFFINITY)
        Path(out).write_text(output_pdbqt(best), encoding="utf-8")
        return _Proc(0, mode_table(best), "")


class _SubprocessWithFakePopen:
    def __init__(self, popen):
        self.Popen = popen

    def __getattr__(self, name: str) -> Any:
        return getattr(subprocess, name)


@contextlib.contextmanager
def fake_moldina(fake: FakeMoldina) -> Iterator[FakeMoldina]:
    with patch("services.moldina_runner.subprocess", _SubprocessWithFakePopen(fake)):
        yield fake


def make_runner(tmp_path: Path):
    from services.moldina_runner import MoldinaRunner

    with patch("services.moldina_runner.platform.system", return_value="Linux"):
        return MoldinaRunner(cache_dir=str(tmp_path / "runner-cache"),
                             moldina_path=str(tmp_path / "bin" / "moldina"))


def make_ligands(folder: Path, *stems: str) -> List[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for stem in stems:
        path = folder / f"{stem}.pdbqt"
        path.write_text("REMARK stand-in ligand\nROOT\nENDROOT\nTORSDOF 0\n", encoding="utf-8")
        paths.append(path)
    return paths


def dock(runner, ligands, output_dir: Path, **kwargs: Any) -> Dict[str, Any]:
    """A docking call that passes no run id."""
    kwargs.setdefault("center", BOX_CENTRE)
    kwargs.setdefault("box_size", BOX_SIZE)
    return runner.run_moldina_docking(
        receptor_path=str(RECEPTOR),
        ligand_paths=[str(path) for path in ligands],
        output_dir=str(output_dir),
        **kwargs,
    )


# ---------------------------------------------------------------------------
# RCSB
# ---------------------------------------------------------------------------

class FakeResponse:
    def __init__(self, status_code: int, content: bytes, payload: Any = None, url: str = ""):
        self.status_code = status_code
        self.content = content
        self._payload = payload
        self.url = url
        self.reason = "OK" if status_code < 400 else "Not Found"

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        if self._payload is not None:
            return self._payload
        return json.loads(self.content.decode("utf-8"))

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error for url: {self.url}",
                                     response=self)


class FakeRCSB:
    """``files.rcsb.org`` and ``search.rcsb.org`` as the downloader sees them today."""

    def __init__(self, files: Optional[Dict[str, Any]] = None, hits: Optional[List[str]] = None,
                 search_status: int = 200):
        self.files = dict(files or {})
        self.hits = list(hits or [])
        self.search_status = search_status
        self.gets: List[str] = []
        self.posts: List[Any] = []

    def get(self, url: str, *args: Any, **kwargs: Any) -> FakeResponse:
        self.gets.append(url)
        name = url.rstrip("/").rsplit("/", 1)[-1]
        status, body = self.files.get(name, (404, b"<html>404</html>"))
        return FakeResponse(status, body, url=url)

    def post(self, url: str, *args: Any, json: Any = None, **kwargs: Any) -> FakeResponse:  # noqa: A002
        self.posts.append(json)
        if self.search_status >= 400:
            return FakeResponse(self.search_status, b"bad query", url=url)
        if not self.hits:
            return FakeResponse(204, b"", url=url)
        payload = {"result_set": [
            {"identifier": hit, "score": round(1.0 - 0.05 * rank, 3)}
            for rank, hit in enumerate(self.hits)
        ]}
        return FakeResponse(200, b"{}", payload=payload, url=url)


#: The fakes of the ``fake_rcsb`` blocks now open, innermost last.
_ACTIVE_FAKES: List[FakeRCSB] = []


class _RequestsWithFakeNetwork:
    """The ``requests``-shaped client every ``downloader(...)`` receives through
    ``RCSBDownloader(http=...)``: the network calls go to the innermost open ``fake_rcsb``
    block's fake (outside every block: ``requests`` itself, the downloader's default client)."""

    @staticmethod
    def _network() -> Any:
        return _ACTIVE_FAKES[-1] if _ACTIVE_FAKES else requests

    def get(self, *args: Any, **kwargs: Any) -> FakeResponse:
        return self._network().get(*args, **kwargs)

    def post(self, *args: Any, **kwargs: Any) -> FakeResponse:
        return self._network().post(*args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(requests, name)


@contextlib.contextmanager
def fake_rcsb(fake: FakeRCSB) -> Iterator[FakeRCSB]:
    """Within the block, every downloader built by ``downloader(...)`` talks to *fake*."""
    _ACTIVE_FAKES.append(fake)
    try:
        yield fake
    finally:
        _ACTIVE_FAKES.remove(fake)


def good_files() -> Dict[str, Any]:
    return {
        "HEM_ideal.sdf": (200, GOOD_SDF),
        "1HSG.pdb": (200, GOOD_PDB),
        "1HSG.cif": (200, b"data_1HSG\n_entry.id 1HSG\n#\n"),
    }


def downloader(tmp_path: Path):
    from services.rcsb_downloader import RCSBDownloader

    return RCSBDownloader(cache_dir=str(tmp_path / "cache"), http=_RequestsWithFakeNetwork())
