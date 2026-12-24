"""Stage 25, EC4 (the installer under WSL) and EC5 (one host seam): `installer/install.py` at its
public interface, `main(argv=None, *, host=None)`, `is_wsl(host)` and `docker_problem`, in the
test world `harness.installer_world(..., wsl=...)` builds (its host: processes to the test's
`run`, PATH lookups to its `which`, a fake clock, downloads from a table).

Host tier: nothing is downloaded, installed or started. Processes are answered by a small fake
system defined here (docker on PATH or not, its daemon answering or not), which records every
process the installer starts.

    python3 -m pytest tests/acceptance/25/test_stage25_installer.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import inspect
import os
import re
import shlex
import subprocess
from pathlib import Path, PureWindowsPath

import pytest
from stage25_support import parse, read

pytestmark = pytest.mark.acceptance

#: What `platform.machine()` says on each system's common hardware.
MACHINES = {"windows": "AMD64", "mac": "arm64", "linux": "x86_64"}


def _program(argv: list[str]) -> str:
    return PureWindowsPath(argv[0]).name.lower() if argv else ""


class Machine:
    """Processes and PATH lookups as the installer sees them: `docker` on PATH or not, its
    daemon answering or not; any other command succeeds. Records every process started."""

    def __init__(self, *, docker_on_path: bool, daemon_up: bool = True) -> None:
        self.docker_on_path = docker_on_path
        self.daemon_up = daemon_up
        self.calls: list[list[str]] = []

    def which(self, name, *args, **kwargs):
        if PureWindowsPath(os.fspath(name)).name.lower() in ("docker", "docker.exe") and self.docker_on_path:
            return "/usr/bin/docker"
        return None

    def run(self, args, **kwargs):
        argv = shlex.split(args) if isinstance(args, str) else [os.fspath(a) for a in args]
        self.calls.append(argv)
        out, err, code = "", "", 0
        if _program(argv) in ("docker", "docker.exe"):
            if not self.docker_on_path:
                raise FileNotFoundError(2, "No such file or directory", argv[0])
            if "info" in argv[1:] and not self.daemon_up:
                code, err = 1, "Cannot connect to the Docker daemon at unix:///var/run/docker.sock.\n"
            else:
                out = "Docker version 27.3.1, build ce12230\n"
        text = any(kwargs.get(k) for k in ("text", "universal_newlines", "encoding", "errors"))
        stdout, stderr = (out, err) if text else (out.encode(), err.encode())
        if kwargs.get("check") and code:
            raise subprocess.CalledProcessError(code, argv, stdout, stderr)
        return subprocess.CompletedProcess(argv, code, stdout, stderr)

    def non_docker_calls(self) -> list[list[str]]:
        return [argv for argv in self.calls if _program(argv) not in ("docker", "docker.exe")]


def _install():
    from installer import install

    return install


@pytest.fixture
def world(monkeypatch, tmp_path):
    """`world(os_name, machine, wsl=False)`: the installer's test world (undone at teardown)."""
    from tests import harness

    def make(os_name: str, system: Machine, *, wsl: bool = False, downloads=None):
        return harness.installer_world(monkeypatch, tmp_path / f"world-{os_name}-{wsl}", os_name=os_name,
                                       machine=MACHINES[os_name], run=system.run, which=system.which,
                                       downloads=downloads or {}, wsl=wsl)
    return make


def _compose(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "docker-compose.yml"
    path.write_text("services: {}\n", encoding="utf-8")
    return path


def _main(host, compose: Path, capsys, *extra: str):
    code = _install().main(["--compose-file", str(compose), *extra], host=host)
    printed = capsys.readouterr()
    return code, printed.out + printed.err


# ---------------------------------------------------------------------------
# EC4: WSL
# ---------------------------------------------------------------------------

def test_is_wsl_follows_the_world(world):
    """EC4: "The probe is a seam the installer test world can drive": `is_wsl(host)` is True in a
    world built with `wsl=True` (the kernel release names `microsoft`) and False without."""
    install = _install()
    on_wsl = world("linux", Machine(docker_on_path=True), wsl=True)
    plain = world("linux", Machine(docker_on_path=True), wsl=False)

    assert install.is_wsl(on_wsl) is True
    assert install.is_wsl(plain) is False


def test_wsl_without_docker_refuses_with_the_integration_advice_and_installs_nothing(world, tmp_path, capsys):
    """EC4: on a WSL host with no `docker` on PATH, `installer/install.py` exits non-zero, names
    Docker Desktop's WSL integration in its message, and runs no `sudo`, downloads nothing and
    starts no daemon."""
    system = Machine(docker_on_path=False)
    host = world("linux", system, wsl=True, downloads={"https://get.docker.com": b"#!/bin/sh\n" + b"#" * 4000})

    code, printed = _main(host, _compose(tmp_path / "clone"), capsys)

    assert code != 0, printed
    assert re.search(r"Docker Desktop", printed) and re.search(r"WSL integration", printed, re.IGNORECASE), printed
    assert host.fetched == [], f"downloaded {host.fetched}"
    assert not [argv for argv in system.calls if "sudo" in argv], system.calls
    assert system.non_docker_calls() == [], f"started {system.non_docker_calls()} (only docker probes may run)"


def test_wsl_with_docker_answering_carries_on_as_on_linux(world, tmp_path, capsys):
    """EC4: "On a WSL host where `docker` answers, it carries on as on Linux": the same exit and
    the same processes, in the same order, as on a plain Linux host (here the UI never answers,
    so both end at the health wait), and no WSL advice."""
    compose = _compose(tmp_path / "clone")
    runs = {}
    for wsl in (False, True):
        system = Machine(docker_on_path=True)
        host = world("linux", system, wsl=wsl)
        code, printed = _main(host, compose, capsys)
        runs[wsl] = (code, system.calls, printed)

    assert runs[True][0] == runs[False][0], (runs[True][2], runs[False][2])
    assert runs[True][1] == runs[False][1], (runs[True][1], runs[False][1])
    assert any(_program(argv) == "docker" and "build" in argv for argv in runs[True][1]), runs[True][1]
    assert not re.search(r"WSL integration", runs[True][2], re.IGNORECASE), runs[True][2]


def test_the_install_guide_has_a_wsl_line():
    """EC4: "`docs/install.md` has a WSL line" (about Docker Desktop's WSL integration)."""
    lines = [line for line in read("docs/install.md").splitlines()
             if "WSL" in line and re.search(r"integration", line, re.IGNORECASE)]

    assert lines, "docs/install.md has no line about Docker Desktop's WSL integration"


# ---------------------------------------------------------------------------
# EC5: one host seam
# ---------------------------------------------------------------------------

def test_main_takes_the_host_and_uses_the_one_it_is_given(world, tmp_path, capsys):
    """EC5 / public interface: `main(argv=None, *, host=None)`; the process, network and clock
    access goes through the host passed in. Two worlds exist; `main` is given the first, so what
    it fetches and runs shows up there and not in the second."""
    install = _install()
    parameters = inspect.signature(install.main).parameters
    assert "host" in parameters and parameters["host"].kind is inspect.Parameter.KEYWORD_ONLY, parameters
    assert parameters["host"].default is None

    given_system = Machine(docker_on_path=False)
    given = world("linux", given_system)
    other_system = Machine(docker_on_path=False)
    other = world("mac", other_system)

    code, printed = _main(given, _compose(tmp_path / "clone"), capsys)

    assert code == 1, printed  # get.docker.com is not in the table, so the install step fails
    assert any("get.docker.com" in url for url in given.fetched), given.fetched
    assert other.fetched == [] and other_system.calls == [], (other.fetched, other_system.calls)


#: Access that must go through the host (EC5: "Process, network, clock and platform access").
_HOST_ACCESS = {
    "subprocess": {"run", "Popen", "call", "check_call", "check_output"},
    "shutil": {"which"},
    "request": {"urlopen", "urlretrieve"},
    "time": {"sleep", "time", "monotonic"},
    "platform": {"system", "machine", "release"},
    "os": {"environ", "getenv"},
    "tempfile": {"mkdtemp", "gettempdir", "TemporaryDirectory"},
}


def _top_level_owner(tree: ast.Module) -> dict[int, str]:
    owners = {}
    for node in tree.body:
        name = getattr(node, "name", f"<module line {getattr(node, 'lineno', 0)}>")
        for inner in ast.walk(node):
            owners[id(inner)] = name
    return owners


def test_process_network_clock_and_platform_access_lives_in_one_host_object():
    """EC5: "Process, network, clock and platform access in `installer/install.py` goes through
    one host object": every use of `subprocess.run/Popen/...`, `shutil.which`,
    `urllib.request.urlopen/urlretrieve`, `time.sleep/time`, `platform.system/machine/release`,
    `os.environ`/`os.getenv` and `tempfile.mkdtemp` (the host's `temp_dir`) sits inside one top-level definition (the real host)."""
    tree = parse("installer/install.py")
    owners = _top_level_owner(tree)
    found: dict[str, list[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, (ast.Name, ast.Attribute)):
            base = node.value.id if isinstance(node.value, ast.Name) else node.value.attr
            if node.attr in _HOST_ACCESS.get(base, ()):
                found.setdefault(owners.get(id(node), "?"), []).append(f"{base}.{node.attr}:{node.lineno}")

    assert found, "no process, network, clock or platform access found at all"
    assert len(found) == 1, f"host access is spread over {sorted(found)}: {found}"


def test_installer_world_builds_a_host_instead_of_patching_the_installer():
    """EC5: "`tests/harness.installer_world` builds a fake host instead of patching module
    attributes: none of its `harness-ok` monkeypatch lines is left" — its body calls no
    `monkeypatch.<...>` and no `setattr`; its signature adds `wsl=False` to today's keywords."""
    from tests import harness

    tree = ast.parse(read("tests/harness/__init__.py"))
    functions = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "installer_world"]
    assert len(functions) == 1, "no single installer_world in tests/harness"
    patching = []
    for node in ast.walk(functions[0]):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "monkeypatch":
                patching.append(f"line {node.lineno}: monkeypatch.{func.attr}")
            if isinstance(func, ast.Name) and func.id in ("setattr", "delattr"):
                patching.append(f"line {node.lineno}: {func.id}")
    assert patching == [], patching

    parameters = inspect.signature(harness.installer_world).parameters
    for keyword in ("os_name", "machine", "run", "which", "downloads"):
        assert keyword in parameters, keyword
    assert parameters["wsl"].default is False


def test_docker_problem_keeps_its_frozen_signature_and_answers(world):
    """EC5: "`docker_problem(os_name, *, run=None, which=None)` keeps its frozen signature and
    answers": None when Docker answers, a message when the daemon refuses the user."""
    install = _install()
    parameters = inspect.signature(install.docker_problem).parameters

    assert list(parameters) == ["os_name", "run", "which"], list(parameters)
    assert parameters["run"].kind is inspect.Parameter.KEYWORD_ONLY and parameters["run"].default is None
    assert parameters["which"].kind is inspect.Parameter.KEYWORD_ONLY and parameters["which"].default is None
    system = Machine(docker_on_path=True)
    world("linux", system)
    assert install.docker_problem("linux", run=system.run, which=system.which) is None


def _docker_probe_owners(tree: ast.Module) -> set[str]:
    """Top-level definitions holding a `["docker", "info", ...]` or `["docker", "--version", ...]`."""
    owners = _top_level_owner(tree)
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) >= 2 and all(
                isinstance(e, ast.Constant) for e in node.elts[:2]):
            first, second = node.elts[0].value, node.elts[1].value
            if first == "docker" and second in ("info", "--version", "version"):
                found.add(owners.get(id(node), "?"))
    return found


def test_one_function_answers_whether_docker_is_usable():
    """EC5: "One function answers 'is Docker usable, and if not why'": the `docker info` /
    `docker --version` probes are made in one top-level function (today three overlap)."""
    owners = _docker_probe_owners(parse("installer/install.py"))

    assert len(owners) == 1, f"Docker is probed in {sorted(owners)}"


def test_the_docker_desktop_path_is_built_in_one_place():
    """EC5: "The Docker Desktop path is built in one place": `ProgramFiles` is read once."""
    constants = [s for s in ast.walk(parse("installer/install.py"))
                 if isinstance(s, ast.Constant) and s.value == "ProgramFiles"]

    assert len(constants) == 1, f"ProgramFiles is read at lines {[c.lineno for c in constants]}"


_STEP = re.compile(r"^\s*\[(\d+)/(\d+)\]\s*(.+?)\s*$")


def _title(text: str) -> str:
    text = re.sub(r"\([^)]*\)", "", text)
    return re.sub(r"[.\s]+$", "", re.sub(r"\s+", " ", text)).strip().lower()


def test_dry_run_prints_mains_steps_in_mains_order_and_does_nothing(world, tmp_path, capsys):
    """EC5: "`--dry-run` prints the steps in the order `main` runs them, derived from the same
    step list": every `[i/N] <step>` a real run prints appears in the dry run's output, in the
    same order; the dry run starts no process, fetches nothing and writes no `.env`."""
    real_system = Machine(docker_on_path=True)
    real_host = world("linux", real_system)
    code, real_out = _main(real_host, _compose(tmp_path / "real"), capsys)
    steps = [(int(m.group(1)), _title(m.group(3))) for line in real_out.splitlines()
             if (m := _STEP.match(line))]
    assert len(steps) >= 5 and code == 1, real_out  # the UI never answers: every step is reached

    dry_system = Machine(docker_on_path=True)
    dry_host = world("mac", dry_system)
    dry_folder = tmp_path / "dry"
    dry_code, dry_out = _main(dry_host, _compose(dry_folder), capsys, "--dry-run")

    assert dry_code == 0, dry_out
    lowered = re.sub(r"\s+", " ", dry_out.lower())
    position = -1
    for number, title in steps:
        found = lowered.find(title, position + 1)
        assert found > position, f"step {number} ({title!r}) is missing or out of order in:\n{dry_out}"
        position = found
    assert dry_system.calls == [] and dry_host.fetched == [], (dry_system.calls, dry_host.fetched)
    assert not (dry_folder / ".env").exists(), "the dry run wrote .env"

