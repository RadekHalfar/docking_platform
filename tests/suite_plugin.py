"""The suite's own pytest hooks, imported by ``tests/conftest.py``.

Opt-in tiers: a test marked ``integration``, ``validation``, ``docker`` or ``image`` is
deselected unless the ``-m`` expression selects that tier (``tiers_selected_by``), so a plain
run, any ``-m`` that does not name a tier, and one that names a tier only to exclude it
(``-m "not integration"``) select only the hermetic host tier.

Guards, active only when no opt-in tier is selected: a socket connect, a ``docker`` process and a
new file anywhere in the repository (ignored folders included) are each recorded and fail the
session at the end, even when the code under test swallowed the error.
DOCKING_REPO_WRITE_GUARD=off switches off the repository check only; tools/mutate.sh sets it,
because mutmut runs the suite inside its own copy of the repository and writes into it.

``--fail-on-skip``: any skipped test or module fails the session (the image tiers use it, so a
missing package cannot turn a tier green).
"""

from __future__ import annotations

import itertools
import os
import re
import shlex
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from _pytest.mark.expression import Expression  # the parser pytest itself evaluates -m with

OPT_IN_TIERS = ("integration", "validation", "docker", "image")
REPO = Path(__file__).resolve().parents[1]
# Not leftovers: version control, caches, and coverage output (pytest --cov writes .coverage*
# and htmlcov/ into the repository by design; all git-ignored).
_WALK_SKIP = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "htmlcov"}


def _is_coverage_data(name: str) -> bool:
    return name == ".coverage" or name.startswith(".coverage.")


# ---------------------------------------------------------------------------
# Interpreter check: the project runs on Python 3.12 (tomllib, the hashed locks). An older
# interpreter would otherwise fail later with unrelated-looking import errors.
# ---------------------------------------------------------------------------

REQUIRED_PYTHON = (3, 12)


def _python_version() -> tuple[int, int, int]:
    return tuple(sys.version_info[:3])


def python_version_problem(version: tuple[int, ...]) -> str | None:
    """The message for an interpreter older than REQUIRED_PYTHON, else None."""
    if tuple(version[:2]) >= REQUIRED_PYTHON:
        return None
    found = ".".join(str(part) for part in version[:3])
    needed = ".".join(map(str, REQUIRED_PYTHON))
    return (
        f"This test suite needs Python {needed} or newer; this is Python {found}. "
        f"Use a {needed} environment with the locked packages: "
        f"`python{needed} -m venv .venv && . .venv/bin/activate && "
        f"pip install --require-hashes -r requirements.txt` (docs/install.md)."
    )


# ---------------------------------------------------------------------------
# Opt-in tier selection
# ---------------------------------------------------------------------------

def named_tiers(markexpr: str) -> set[str]:
    """The opt-in tiers whose names occur as identifiers in a ``-m`` expression."""
    return set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", markexpr or "")) & set(OPT_IN_TIERS)


def tiers_selected_by(markexpr: str) -> set[str]:
    """The opt-in tiers a ``-m`` expression can select: a tier counts when the expression names
    it and a test carrying that tier's marker (and no other tier's) matches for some choice of
    the expression's other markers. ``-m "not integration"`` names a tier but selects none."""
    named = named_tiers(markexpr)
    if not named:
        return set()
    expression = Expression.compile(markexpr)
    others = sorted(set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", markexpr))
                    - set(OPT_IN_TIERS) - {"and", "or", "not", "True", "False", "None"})
    def matches(present: frozenset[str]) -> bool:
        return expression.evaluate(lambda name, /, **_kwargs: name in present)

    return {
        tier
        for tier in named
        if any(
            matches(frozenset({tier} | {name for name, on in zip(others, values, strict=True)
                                        if on}))
            for values in itertools.product((False, True), repeat=len(others))
        )
    }


def selected_tiers(config: pytest.Config) -> set[str]:
    return tiers_selected_by(config.getoption("markexpr", ""))


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    named = selected_tiers(config)
    keep, drop = [], []
    for item in items:
        tiers = {m.name for m in item.iter_markers()} & set(OPT_IN_TIERS)
        (drop if tiers and not tiers & named else keep).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep


# ---------------------------------------------------------------------------
# Guards
# ---------------------------------------------------------------------------

class GuardViolation(OSError):
    """Raised at a call the default test tier may not make."""


# Depth of nested sessions (pytester in-process runs) that selected an opt-in tier: while it is
# above zero, outer guards let calls through, as the inner session asked for its tier.
_SUSPENDED = [0]


def repo_entries(root: Path = REPO) -> set[str]:
    """Every file and directory under ``root``, ignored folders included.

    Revisit (R1-12, docs/reviews/R1-2026-12-03.md): the guard diffs the whole tree once per
    session and names no writer, so another process writing into the tree (a second pytest
    session, or the live stack's bind-mounted output folders) fails an unrelated session.
    Fix: record new entries per test, and keep the guard's own probes out of folders a
    container mounts. Trigger: a live-stack write is seen to fail a run.
    """
    found: set[str] = set()
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _WALK_SKIP]
        rel = Path(base).relative_to(root)
        found.update((rel / name).as_posix() for name in dirs)
        found.update((rel / name).as_posix() for name in files
                     if not (rel == Path(".") and _is_coverage_data(name)))
    return found


def _program(args, executable) -> tuple[str, str]:
    argv = shlex.split(args) if isinstance(args, str) else [os.fspath(a) for a in args]
    return str(executable or (argv[0] if argv else "")), " ".join(map(str, argv))


class _Guards:
    def __init__(self) -> None:
        self.current = "<collection>"
        self.violations: list[str] = []
        self.repo_before: set[str] = set()
        self._local = threading.local()
        self._saved: list[tuple[object, str, object]] = []

    def _record(self, what: str) -> GuardViolation:
        self.violations.append(f"{self.current}: {what}")
        return GuardViolation(f"{what} is blocked in the default test tier")

    def _patch(self, owner: object, name: str, new: object) -> None:
        self._saved.append((owner, name, getattr(owner, name)))
        setattr(owner, name, new)

    def install(self) -> None:
        guards = self
        real_connect = socket.socket.connect
        real_connect_ex = socket.socket.connect_ex
        real_socketpair = socket.socketpair
        real_execute = subprocess.Popen._execute_child

        def allowed() -> bool:
            # socket.socketpair() on Windows connects two loopback sockets (asyncio's self-pipe).
            return _SUSPENDED[0] > 0 or getattr(guards._local, "in_socketpair", False)

        def connect(sock, address):
            if not allowed():
                raise guards._record(f"socket connect to {address!r}")
            return real_connect(sock, address)

        def connect_ex(sock, address):
            if not allowed():
                raise guards._record(f"socket connect to {address!r}")
            return real_connect_ex(sock, address)

        def socketpair(*args, **kwargs):
            guards._local.in_socketpair = True
            try:
                return real_socketpair(*args, **kwargs)
            finally:
                guards._local.in_socketpair = False

        def execute_child(popen, args, executable, *rest, **kwargs):
            program, command = _program(args, executable)
            if _SUSPENDED[0] == 0 and Path(program).name.lower() in ("docker", "docker.exe"):
                raise guards._record(f"docker process `{command}`")
            return real_execute(popen, args, executable, *rest, **kwargs)

        self.watch_repo = os.environ.get("DOCKING_REPO_WRITE_GUARD", "on") != "off"
        self.repo_before = repo_entries() if self.watch_repo else set()
        self._patch(socket.socket, "connect", connect)
        self._patch(socket.socket, "connect_ex", connect_ex)
        self._patch(socket, "socketpair", socketpair)
        self._patch(subprocess.Popen, "_execute_child", execute_child)

    def restore(self) -> None:
        while self._saved:
            owner, name, old = self._saved.pop()
            setattr(owner, name, old)

    def problems(self) -> list[str]:
        new = sorted(repo_entries() - self.repo_before) if self.watch_repo else []
        return self.violations + [f"new file left in the repo: {path}" for path in new]


class _SessionChecks:
    """Per-config plugin: guards (default tier only) and --fail-on-skip."""

    def __init__(self, config: pytest.Config) -> None:
        self.config = config
        self.guards = None if selected_tiers(config) else _Guards()
        self.skipped: list[str] = []
        self.problems: list[str] = []
        if self.guards is not None:
            self.guards.install()
        else:
            _SUSPENDED[0] += 1

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(self, item, nextitem):
        if self.guards is not None:
            self.guards.current = item.nodeid
        yield
        if self.guards is not None:
            self.guards.current = "<between tests>"

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.skipped:
            self.skipped.append(report.nodeid)

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.skipped:
            self.skipped.append(report.nodeid)

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        if self.guards is not None:
            self.problems += self.guards.problems()
        if self.config.getoption("fail_on_skip"):
            self.problems += [f"skipped under --fail-on-skip: {n}" for n in self.skipped]
        if self.problems:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED

    def pytest_terminal_summary(self, terminalreporter) -> None:
        if self.problems:
            terminalreporter.section("test-suite guards", sep="=", red=True)
            for line in self.problems:
                terminalreporter.line(line)

    def close(self) -> None:
        if self.guards is not None:
            self.guards.restore()
        else:
            _SUSPENDED[0] -= 1


_CHECKS = pytest.StashKey[_SessionChecks]()


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--fail-on-skip", action="store_true", default=False,
                     help="fail the session when any test or module is skipped")


def pytest_configure(config: pytest.Config) -> None:
    problem = python_version_problem(_python_version())
    if problem:
        raise pytest.UsageError(problem)
    checks = _SessionChecks(config)
    config.stash[_CHECKS] = checks
    config.pluginmanager.register(checks, "suite-session-checks")


def pytest_unconfigure(config: pytest.Config) -> None:
    checks = config.stash.get(_CHECKS, None)
    if checks is not None:
        checks.close()


# ---------------------------------------------------------------------------
# The throwaway stack (docker tier)
# ---------------------------------------------------------------------------

def _load_harness():
    import importlib.util

    spec = importlib.util.spec_from_file_location("stack_harness", REPO / "tools" / "stack_harness.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def throwaway_stack():
    """A started stack of the four tool services under its own compose project, torn down
    (containers, network, volumes) when the session ends, whether its tests pass or fail. The
    MCP_*_URL variables point at it for the session. Image tag: DOCKING_IMAGE_TAG (default latest)."""
    harness = _load_harness()
    stack = harness.ThrowawayStack(tag=os.environ.get("DOCKING_IMAGE_TAG", "latest"))
    saved = {var: os.environ.get(var) for var in harness.URL_ENV.values()}
    with stack:
        for service, var in harness.URL_ENV.items():
            os.environ[var] = stack.url(service)
        try:
            yield stack
        finally:
            for var, value in saved.items():
                if value is None:
                    os.environ.pop(var, None)
                else:
                    os.environ[var] = value
