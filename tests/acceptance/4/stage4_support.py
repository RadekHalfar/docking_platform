"""Shared helpers for the Stage 4 acceptance checks.

Not a test module. The seams are the ones the stage design names ("Test seams"):

- the Moldina binary is replaced by a stand-in for ``subprocess.Popen`` inside
  ``services.moldina_runner`` (every other ``subprocess`` attribute, ``TimeoutExpired`` and
  ``PIPE`` included, stays real); a *missing* binary is the real ``Popen`` on a path that does
  not exist, so the ``FileNotFoundError`` is the operating system's own;
- the RCSB file and search APIs are replaced by a ``requests``-shaped stand-in that the
  downloader receives through its own seam, ``RCSBDownloader(cache_dir=..., http=rcsb_http())``;
  inside a ``fake_rcsb(fake)`` block its ``get``/``post`` are *fake*'s (``requests``' exception
  classes stay real);
- the shared output volume is ``tmp_path``.

The stand-in Moldina prints the mode table the real binary prints (measured by the
acceptance author on 2026-12-03 in ``mcp-moldina-runner:r1close`` against
``tests/golden/2/6LU7.receptor.pdbqt``) and writes a ``MODEL``/``ENDMDL`` output PDBQT at
``--out``, so a ligand it "docks" is a real success by the stage's own rule (exit criterion 2).
"""

from __future__ import annotations

import contextlib
import json
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional
from unittest.mock import patch

import requests

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "tests" / "fixtures"
RECEPTOR = REPO / "tests" / "golden" / "2" / "6LU7.receptor.pdbqt"

#: The run-id rule of the design: ``^[A-Za-z0-9_-]{1,64}$``.
RUN_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
POINTER_NAME = "current_docking_run.json"
TERMINAL_STATES = {"completed", "failed", "stopped"}

#: A Docking box over ``RECEPTOR``: it holds 467 of that file's 2918 ``ATOM`` records (counted
#: on 2026-12-24; the receptor spans x -51.1..-0.2, y -20.6..46.2, z 28.0..88.0). None of these
#: checks is about the box, but ``run_docking`` refuses a box holding no receptor atom, so a box
#: off the receptor would be refused before a check reached what it does test.
BOX_CENTRE = (-26.0, 13.0, 59.0)
BOX_SIZE = (20.0, 20.0, 20.0)

#: Raised by the stand-in for "any other exception inside the batch" (EC1).
BOOM = "stand-in failure that is neither OSError nor SubprocessError"

# ---------------------------------------------------------------------------
# Moldina stand-in
# ---------------------------------------------------------------------------

#: Behaviours the stand-in knows, chosen per ligand stem.
OK = "ok"                    # exit 0, mode table, non-empty output PDBQT
EXIT_1 = "exit1"             # exit 1 with a message on stderr
NO_TABLE = "no_table"        # exit 0, no mode table, output PDBQT written
NO_FILE = "no_file"          # exit 0, mode table, no output PDBQT
EMPTY_FILE = "empty_file"    # exit 0, mode table, empty output PDBQT
RAISE_OTHER = "raise_other"  # Popen raises RuntimeError(BOOM)
BLOCK = "block"              # runs until released or terminated

DEFAULT_AFFINITY = -6.1


def mode_table(best: float) -> str:
    """Moldina's stdout, in the shape the real binary prints it (two modes)."""
    return (
        "AutoDock Vina aea4fd5-mod\n"
        "Scoring function : vina\n"
        "Performing docking (random seed: 1) ... \n"
        "0%   10   20   30   40   50   60   70   80   90   100%\n"
        "|----|----|----|----|----|----|----|----|----|----|\n"
        "***************************************************\n"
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


def _arg_after(cmd: List[str], flag: str) -> str:
    return cmd[cmd.index(flag) + 1]


class _FinishedProc:
    def __init__(self, returncode: int, stdout: str, stderr: str):
        self.returncode = returncode
        self._out = (stdout, stderr)

    def communicate(self, timeout: Optional[float] = None):
        return self._out

    def terminate(self) -> None:
        pass

    def kill(self) -> None:
        pass

    def poll(self):
        return self.returncode

    def wait(self, timeout: Optional[float] = None):
        return self.returncode


class _BlockingProc:
    """A process that runs until the test releases it or the runner terminates it."""

    def __init__(self, fake: "FakeMoldina", cmd: List[str], out: str, best: float):
        self._fake = fake
        self._cmd = cmd
        self._out = out
        self._best = best
        self._terminated = threading.Event()
        self.returncode: Optional[int] = None

    def communicate(self, timeout: Optional[float] = None):
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            if self._terminated.is_set():
                self.returncode = -15
                return "", ""
            if self._fake.release.is_set():
                Path(self._out).write_text(output_pdbqt(self._best), encoding="utf-8")
                self.returncode = 0
                return mode_table(self._best), ""
            if deadline is not None and time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(self._cmd, timeout)
            time.sleep(0.02)

    def terminate(self) -> None:
        self._fake.terminated.append(self._cmd)
        self._terminated.set()

    def kill(self) -> None:
        self.terminate()

    def poll(self):
        return self.returncode

    def wait(self, timeout: Optional[float] = None):
        self.communicate(timeout)
        return self.returncode


class FakeMoldina:
    """``subprocess.Popen`` stand-in for the Moldina binary, one behaviour per ligand stem."""

    def __init__(self, behaviours: Optional[Dict[str, str]] = None, default: str = OK,
                 affinities: Optional[Dict[str, float]] = None):
        self.behaviours = dict(behaviours or {})
        self.default = default
        self.affinities = dict(affinities or {})
        self.calls: List[List[str]] = []
        self.terminated: List[List[str]] = []
        self.started = threading.Event()
        self.release = threading.Event()
        self._lock = threading.Lock()

    def __call__(self, cmd, *args: Any, **kwargs: Any):
        cmd = [str(part) for part in cmd]
        with self._lock:
            self.calls.append(cmd)
        stem = Path(_arg_after(cmd, "--ligand")).stem
        out = _arg_after(cmd, "--out")
        behaviour = self.behaviours.get(stem, self.default)
        best = self.affinities.get(stem, DEFAULT_AFFINITY)
        if behaviour == RAISE_OTHER:
            raise RuntimeError(BOOM)
        if behaviour == BLOCK:
            self.started.set()
            return _BlockingProc(self, cmd, out, best)
        if behaviour == EXIT_1:
            return _FinishedProc(1, "", f"{stem}: stand-in engine error")
        if behaviour == NO_TABLE:
            Path(out).write_text(output_pdbqt(best), encoding="utf-8")
            return _FinishedProc(0, "Moldina completed\n", "")
        if behaviour == NO_FILE:
            return _FinishedProc(0, mode_table(best), "")
        if behaviour == EMPTY_FILE:
            Path(out).write_text("", encoding="utf-8")
            return _FinishedProc(0, mode_table(best), "")
        Path(out).write_text(output_pdbqt(best), encoding="utf-8")
        return _FinishedProc(0, mode_table(best), "")


class _SubprocessWithFakePopen:
    """The real ``subprocess`` module, except ``Popen``."""

    def __init__(self, popen: Callable[..., Any]):
        self.Popen = popen

    def __getattr__(self, name: str) -> Any:
        return getattr(subprocess, name)


@contextlib.contextmanager
def fake_moldina(fake: FakeMoldina) -> Iterator[FakeMoldina]:
    with patch("services.moldina_runner.subprocess", _SubprocessWithFakePopen(fake)):
        yield fake


@contextlib.contextmanager
def parallel_capacity(cpus: int = 4) -> Iterator[None]:
    """Let parallel mode really run two or more workers on any host.

    The worker count is clamped to the container's CPU budget; on a one-CPU runner parallel
    mode would silently become sequential and the parallel checks would prove nothing."""
    with patch("services.moldina_runner._detect_effective_cpu_count", return_value=cpus):
        yield


def make_runner(tmp_path: Path, moldina_path: Optional[str] = None):
    """A ``MoldinaRunner`` that runs the engine directly (the Linux/Docker path), on any host."""
    from services.moldina_runner import MoldinaRunner

    with patch("services.moldina_runner.platform.system", return_value="Linux"):
        return MoldinaRunner(
            cache_dir=str(tmp_path / "runner-cache"),
            moldina_path=moldina_path or str(tmp_path / "bin" / "moldina"),
        )


def make_ligands(folder: Path, *stems: str) -> List[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for stem in stems:
        path = folder / f"{stem}.pdbqt"
        path.write_text("REMARK stand-in ligand\nROOT\nENDROOT\nTORSDOF 0\n", encoding="utf-8")
        paths.append(path)
    return paths


def dock(runner, ligands, output_dir: Path, **kwargs: Any) -> Dict[str, Any]:
    kwargs.setdefault("center", BOX_CENTRE)
    kwargs.setdefault("box_size", BOX_SIZE)
    return runner.run_moldina_docking(
        receptor_path=str(RECEPTOR),
        ligand_paths=[str(path) for path in ligands],
        output_dir=str(output_dir),
        **kwargs,
    )


def progress_path(output_dir: Path, run_id: str) -> Path:
    return Path(output_dir) / f"docking_progress_{run_id}.json"


def read_progress(output_dir: Path, run_id: str) -> Dict[str, Any]:
    path = progress_path(output_dir, run_id)
    assert path.exists(), f"no progress file {path.name}; folder holds {sorted(p.name for p in Path(output_dir).iterdir())}"
    return json.loads(path.read_text(encoding="utf-8"))


def wait_for(condition: Callable[[], bool], timeout: float = 15.0, what: str = "condition") -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.05)
    raise AssertionError(f"timed out after {timeout}s waiting for {what}")


def files_in(folder: Path) -> List[str]:
    """Every file name under *folder* (recursive, relative, sorted); [] when it does not exist."""
    folder = Path(folder)
    if not folder.exists():
        return []
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


# ---------------------------------------------------------------------------
# RCSB stand-in
# ---------------------------------------------------------------------------

#: Today's real RCSB bodies, committed in the repository.
GOOD_SDF = (REPO / "tests" / "golden" / "3" / "HEM_ideal.sdf").read_bytes()
GOOD_CIF = (REPO / "tests" / "golden" / "2" / "6LU7.cif").read_bytes()
GOOD_PDB = (FIXTURES / "mini_protein.pdb").read_bytes()
#: A small, complete SDF record (urea's ideal coordinates are not committed).
SMALL_SDF = (
    b"URE\n  stand-in\n\n"
    b"  1  0  0  0  0  0  0  0  0  0999 V2000\n"
    b"    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
    b"M  END\n$$$$\n"
)

#: The shape of the real 404 page (measured with curl on 2026-12-03: HTTP 404, text/html, ~1.2 kB).
HTML_404 = (
    b"<!DOCTYPE html>\n<html lang=\"en\">\n<head><meta charset=\"utf-8\"><title>404 Not Found</title>"
    b"</head>\n<body><h1>Not Found</h1><p>The requested URL was not found on this server.</p>"
    b"</body>\n</html>\n"
)


def truncated_sdf() -> bytes:
    """The real HEM SDF cut before its ``M  END``."""
    return GOOD_SDF[: GOOD_SDF.index(b"M  END")]


def truncated_pdb() -> bytes:
    """The PDB without its final ``END`` record."""
    lines = GOOD_PDB.rstrip(b"\r\n").splitlines(keepends=True)
    assert lines[-1].strip() == b"END"
    return b"".join(lines[:-1])


def truncated_cif() -> bytes:
    """The real 6LU7 mmCIF cut mid-file (its last line is an atom row, not ``#``)."""
    cut = GOOD_CIF[: len(GOOD_CIF) // 2]
    return cut[: cut.rindex(b"\n") + 1]


class FakeResponse:
    def __init__(self, status_code: int, content: bytes, content_type: str = "text/plain",
                 payload: Any = None, url: str = ""):
        self.status_code = status_code
        self.content = content
        self.headers = {"Content-Type": content_type, "Content-Length": str(len(content))}
        self._payload = payload
        self.url = url
        self.reason = "OK" if status_code < 400 else "Not Found"
        self.encoding = "utf-8"

    @property
    def ok(self) -> bool:
        return self.status_code < 400

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        if self._payload is not None:
            return self._payload
        return json.loads(self.content.decode("utf-8"))

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error: {self.reason} for url: {self.url}",
                                     response=self)

    def iter_content(self, chunk_size: int = 1, decode_unicode: bool = False):
        size = max(1, int(chunk_size or 1))
        for start in range(0, len(self.content), size):
            yield self.content[start:start + size]

    def close(self) -> None:
        pass

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: Any) -> None:
        pass


class FakeRCSB:
    """``files.rcsb.org`` and ``search.rcsb.org`` as the downloader sees them.

    ``files`` maps the last URL segment (``HEM_ideal.sdf``, ``1HSG.pdb``) to
    ``(status, body, content_type)``; anything unlisted is the real 404 page. ``hits`` is the
    ranked list of component ids the search returns for any query.
    """

    def __init__(self, files: Optional[Dict[str, Any]] = None, hits: Optional[List[str]] = None):
        self.files: Dict[str, Any] = dict(files or {})
        self.hits: List[str] = list(hits or [])
        self.gets: List[str] = []
        self.posts: List[Any] = []

    def get(self, url: str, *args: Any, **kwargs: Any) -> FakeResponse:
        self.gets.append(url)
        name = url.rstrip("/").rsplit("/", 1)[-1]
        status, body, content_type = self.files.get(name, (404, HTML_404, "text/html"))
        return FakeResponse(status, body, content_type, url=url)

    def post(self, url: str, *args: Any, json: Any = None, **kwargs: Any) -> FakeResponse:  # noqa: A002
        self.posts.append(json)
        if not self.hits:
            return FakeResponse(204, b"", "application/json", url=url)
        payload = {
            "result_set": [
                {"identifier": hit, "score": round(1.0 - 0.05 * rank, 3)} for rank, hit in enumerate(self.hits)
            ]
        }
        return FakeResponse(200, b"{}", "application/json", payload=payload, url=url)

    def gets_of(self, name: str) -> int:
        return sum(1 for url in self.gets if url.endswith("/" + name))


class _FakeSession:
    def __init__(self, fake: FakeRCSB):
        self._fake = fake
        self.headers: Dict[str, str] = {}

    def get(self, *args: Any, **kwargs: Any) -> FakeResponse:
        return self._fake.get(*args, **kwargs)

    def post(self, *args: Any, **kwargs: Any) -> FakeResponse:
        return self._fake.post(*args, **kwargs)

    def mount(self, *args: Any, **kwargs: Any) -> None:
        pass

    def close(self) -> None:
        pass

    def __enter__(self) -> "_FakeSession":
        return self

    def __exit__(self, *exc: Any) -> None:
        pass


#: The fakes of the ``fake_rcsb`` blocks now open, innermost last.
_ACTIVE_FAKES: List[FakeRCSB] = []


class _RequestsWithFakeNetwork:
    """The real ``requests`` module (exceptions included), except the network calls, which go
    to the innermost open ``fake_rcsb`` block's fake (outside every block: ``requests`` itself,
    as the downloader's default client would)."""

    @staticmethod
    def _network() -> Any:
        return _ACTIVE_FAKES[-1] if _ACTIVE_FAKES else requests

    def get(self, *args: Any, **kwargs: Any) -> FakeResponse:
        return self._network().get(*args, **kwargs)

    def post(self, *args: Any, **kwargs: Any) -> FakeResponse:
        return self._network().post(*args, **kwargs)

    def Session(self) -> Any:  # noqa: N802 (mirrors requests.Session)
        return _FakeSession(_ACTIVE_FAKES[-1]) if _ACTIVE_FAKES else requests.Session()

    def __getattr__(self, name: str) -> Any:
        return getattr(requests, name)


def rcsb_http() -> _RequestsWithFakeNetwork:
    """The client to hand to ``RCSBDownloader(http=...)`` so ``fake_rcsb`` blocks reach it."""
    return _RequestsWithFakeNetwork()


@contextlib.contextmanager
def fake_rcsb(fake: FakeRCSB) -> Iterator[FakeRCSB]:
    """Within the block, every downloader built with ``http=rcsb_http()`` talks to *fake*."""
    _ACTIVE_FAKES.append(fake)
    try:
        yield fake
    finally:
        _ACTIVE_FAKES.remove(fake)


def leftovers(folder: Path, ignore_suffix: str = "_download_meta.json") -> List[str]:
    """Files in *folder* other than the downloader's own metadata JSON."""
    return [name for name in files_in(folder) if not name.endswith(ignore_suffix)]


def read_doc(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")
