"""Shared helpers for the Stage 1 acceptance checks (not a test module).

Inner sessions: a throwaway pytest run in a temporary directory that loads the suite's own
`pytest.ini` and `tests/conftest.py` (the home of the opt-in selection, the three guards and
`--fail-on-skip`), so each check observes the real hooks from outside, in a separate process.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]

OPT_IN_TIERS = ("integration", "validation", "docker", "image")

# Dumps the node ids that survive selection (after every collection_modifyitems hook).
_COLLECT_DUMP_PLUGIN = '''
import json, os

def pytest_collection_finish(session):
    with open(os.environ["STAGE1_COLLECT_DUMP"], "w", encoding="utf-8") as fh:
        json.dump([item.nodeid for item in session.items], fh)
'''


def _inner_env(plugin_dir: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_CURRENT_TEST", None)
    parts = [str(plugin_dir), str(REPO)]
    if env.get("PYTHONPATH"):
        parts.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(parts)
    if extra:
        env.update(extra)
    return env


def make_inner_project(tmp_path: Path, files: dict[str, str]) -> Path:
    """A pytest project in tmp_path/inner using the suite's ini and conftest."""
    inner = tmp_path / "inner"
    inner.mkdir()
    shutil.copyfile(REPO / "pytest.ini", inner / "pytest.ini")
    (inner / "conftest.py").write_text(
        textwrap.dedent(
            f"""
            import sys
            _REPO = {str(REPO)!r}
            if _REPO not in sys.path:
                sys.path.insert(0, _REPO)
            pytest_plugins = ["tests.conftest"]
            """
        ),
        encoding="utf-8",
    )
    for name, body in files.items():
        (inner / name).write_text(textwrap.dedent(body), encoding="utf-8")
    plugins = tmp_path / "plugins"
    plugins.mkdir(exist_ok=True)
    (plugins / "stage1_collect_dump.py").write_text(_COLLECT_DUMP_PLUGIN, encoding="utf-8")
    return inner


def run_inner(
    tmp_path: Path,
    inner: Path,
    *args: str,
    env: dict[str, str] | None = None,
    timeout: float = 600,
) -> subprocess.CompletedProcess:
    cmd = [
        sys.executable, "-m", "pytest", "-p", "no:cacheprovider",
        "--basetemp", str(tmp_path / "basetemp"), *args,
    ]
    return subprocess.run(
        cmd,
        check=False,
        cwd=inner,
        env=_inner_env(tmp_path / "plugins", env),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def selected_ids(tmp_path: Path, cwd: Path, *args: str, ini_project: bool = True) -> list[str]:
    """Node ids pytest selects for `args` (collection only), read through a dump plugin."""
    plugins = tmp_path / "plugins"
    plugins.mkdir(exist_ok=True)
    (plugins / "stage1_collect_dump.py").write_text(_COLLECT_DUMP_PLUGIN, encoding="utf-8")
    dump = tmp_path / f"dump-{len(list(tmp_path.glob('dump-*.json')))}.json"
    cmd = [
        sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-p", "stage1_collect_dump",
        "--collect-only", "-q", *args,
    ]
    proc = subprocess.run(
        cmd,
        check=False,
        cwd=cwd,
        env=_inner_env(plugins, {"STAGE1_COLLECT_DUMP": str(dump)}),
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert proc.returncode in (0, 5), f"collection failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
    return json.loads(dump.read_text(encoding="utf-8"))


def output_of(proc: subprocess.CompletedProcess) -> str:
    return (proc.stdout or "") + "\n" + (proc.stderr or "")


def load_tool(name: str):
    """Import tools/<name>.py by path (tools/ is not a package)."""
    path = REPO / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"stage1_tool_{name}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def run_tool(script: str, *args: str, cwd: Path | None = None, stdin: str | None = None,
             timeout: float = 300) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(REPO / "tools" / script), *args],
        check=False,
        cwd=cwd or REPO,
        input=stdin,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


# ---------------------------------------------------------------------------
# Requirements lock files
# ---------------------------------------------------------------------------

def normalise(name: str) -> str:
    """PEP 503 project-name normalisation."""
    return re.sub(r"[-_.]+", "-", name).lower()


_LOCK_ENTRY = re.compile(
    r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==(?P<version>[^\s;\\]+)"
    r"(?:\s*;[^\\]*?)?(?P<hashes>(?:\s+--hash=sha256:[0-9a-f]{64})+)\s*$"
)


def lock_logical_lines(path: Path) -> list[str]:
    """Logical lines of a requirements file: continuations joined, comments dropped."""
    logical, current = [], ""
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split(" #", 1)[0] if not raw.lstrip().startswith("#") else ""
        line = line.rstrip()
        if line.endswith("\\"):
            current += line[:-1] + " "
            continue
        current += line
        if current.strip():
            logical.append(current.strip())
        current = ""
    if current.strip():
        logical.append(current.strip())
    return logical


def lock_pins(path: Path) -> dict[str, str]:
    """{normalised name: version} of a hashed lock file; asserts every entry is pinned+hashed."""
    pins = {}
    for entry in lock_logical_lines(path):
        m = _LOCK_ENTRY.match(entry)
        assert m, f"{path.name}: not `name==version --hash=sha256:...`: {entry[:120]}"
        pins[normalise(m.group("name"))] = m.group("version")
    return pins


CHEMISTRY = {"rdkit", "rdkit-pypi", "meeko", "gemmi", "pdb2pqr", "propka", "dimorphite-dl",
             "openbabel-wheel", "openbabel"}


# ---------------------------------------------------------------------------
# Docker (docker tier only)
# ---------------------------------------------------------------------------

def docker(*args: str, timeout: float = 600, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(["docker", *args], check=False, capture_output=True, text=True, timeout=timeout)
    if check:
        assert proc.returncode == 0, f"docker {' '.join(args)} failed:\n{proc.stdout}\n{proc.stderr}"
    return proc


def project_label(project: str) -> str:
    return f"label=com.docker.compose.project={project}"


def project_leftovers(project: str) -> dict[str, list[str]]:
    flt = project_label(project)
    return {
        "containers": docker("ps", "-aq", "--filter", flt).stdout.split(),
        "networks": docker("network", "ls", "-q", "--filter", flt).stdout.split(),
        "volumes": docker("volume", "ls", "-q", "--filter", flt).stdout.split(),
    }


def force_cleanup(project: str) -> None:
    """Last-resort removal of anything labelled with this test's own project (never another)."""
    assert project.startswith("dockingtest-")
    left = project_leftovers(project)
    if left["containers"]:
        docker("rm", "-f", *left["containers"], check=False)
    if left["networks"]:
        docker("network", "rm", *left["networks"], check=False)
    if left["volumes"]:
        docker("volume", "rm", "-f", *left["volumes"], check=False)


def running_containers_started_at() -> dict[str, str]:
    """{container id: State.StartedAt} for every running container on this engine."""
    ids = docker("ps", "-q", "--no-trunc").stdout.split()
    if not ids:
        return {}
    out = docker("inspect", "--format", "{{.Id}} {{.State.StartedAt}}", *ids).stdout
    return dict(line.split(" ", 1) for line in out.splitlines() if line.strip())


def names_own_project(argv: list[str], project: str) -> bool:
    for i, arg in enumerate(argv):
        if arg in ("-p", "--project-name") and i + 1 < len(argv) and argv[i + 1] == project:
            return True
        if arg == f"--project-name={project}":
            return True
    return False


def is_docker_program(argv: list[str]) -> bool:
    return Path(str(argv[0])).name.lower() in ("docker", "docker.exe")
