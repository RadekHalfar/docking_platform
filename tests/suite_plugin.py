"""The suite's own pytest hooks, imported by ``tests/conftest.py``.

Opt-in tiers: a test marked ``integration``, ``validation``, ``docker`` or ``image`` is
deselected unless the ``-m`` expression selects that tier (``tiers_selected_by``), so a plain
run, any ``-m`` that does not name a tier, and one that names a tier only to exclude it
(``-m "not integration"``) select only the hermetic host tier.

Guards, active only when no opt-in tier is selected: a socket connect or send, a ``docker``
process (wherever in the command the word appears) and a new or rewritten file in the repository
(ignored folders included) are each recorded and fail the session at the end, even when the code
under test swallowed the error. A write this process made is reported with the test that made it;
a write by a **child process** is found by its effect at the end of the session and named without
a test, because no in-process guard reaches another interpreter. The folders a container mounts
(``orchestrator_output``, ``cache``, ``demo_output``) are watched for new entries only: the live
stack writes into them while a session runs.
DOCKING_REPO_WRITE_GUARD=off switches off the repository check only; tools/mutate.sh sets it,
because mutmut runs the suite inside its own copy of the repository and writes into it.

``--fail-on-skip``: any skipped test or module fails the session (the image tiers use it, so a
missing package cannot turn a tier green).
"""

from __future__ import annotations

import asyncio
import itertools
import os
import re
import socket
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

#: Windows' asyncio loop connects through `_overlapped.ConnectEx`, which raises no socket audit
#: event and never touches `socket.socket.connect` (measured on CPython 3.12.10): that route
#: needs its own guard. None where the class does not exist (every non-Windows platform).
_PROACTOR = getattr(getattr(asyncio, "windows_events", None), "IocpProactor", None)


class GuardViolation(OSError):
    """Raised at a call the default test tier may not make."""


# The sessions running in this process, innermost last: a `_Guards` for a default-tier session,
# None for one that selected an opt-in tier (pytester runs sessions inside a session). Only the
# innermost entry decides, so an inner tier session is free and an inner default session records
# its own violations rather than the session around it.
_SESSIONS: list["_Guards | None"] = []


def _innermost() -> "_Guards | None":
    return _SESSIONS[-1] if _SESSIONS else None


#: Folders a running container bind-mounts: another process writes into them while a session
#: runs, so their files' sizes and times say nothing about this session. A *new* entry there is
#: still a leftover and still named.
_MOUNTED = {"orchestrator_output", "cache", "demo_output"}


def repo_entries(root: Path = REPO) -> set[str]:
    """Every file and directory under ``root``, ignored folders included."""
    found: set[str] = set()
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _WALK_SKIP]
        rel = Path(base).relative_to(root)
        found.update((rel / name).as_posix() for name in dirs)
        found.update((rel / name).as_posix() for name in files
                     if not (rel == Path(".") and _is_coverage_data(name)))
    return found


def repo_stats(root: Path = REPO) -> dict[str, tuple[int, int]]:
    """Size and modification time of each file under ``root`` whose content a session owns.

    The folders a container mounts are left out: the live stack writes into them throughout a
    run, and a session is not answerable for that.
    """
    found: dict[str, tuple[int, int]] = {}
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _WALK_SKIP and d not in _MOUNTED]
        rel = Path(base).relative_to(root)
        for name in files:
            if rel == Path(".") and _is_coverage_data(name):
                continue
            try:
                stat = (root / rel / name).stat()
            except OSError:          # removed between the walk and the stat
                continue
            found[(rel / name).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return found


def content_changes(before: dict[str, tuple[int, int]],
                    after: dict[str, tuple[int, int]]) -> list[str]:
    """Files both snapshots hold whose size or modification time moved: a file rewritten or
    truncated in place, which a diff of names cannot see."""
    return sorted(path for path, stat in after.items()
                  if path in before and before[path] != stat)


def removed_files(before: dict[str, tuple[int, int]],
                  after: dict[str, tuple[int, int]]) -> list[str]:
    """Files the first snapshot holds and the second does not: a repo file a test deleted."""
    return sorted(set(before) - set(after))


#: Where one command ends and the next program begins: a shell operator, a subshell or command
#: substitution (`(`, `$(`, a backtick), or the flag of a shell that takes its command as text
#: (`sh -c "docker version"`, `bash -lc ...`, `cmd.exe /c ...`).
_NEXT_PROGRAM = re.compile(r"&&|\|\||\$\(|[;|&\n()`]|(?<=\s)(?:-[A-Za-z]*c|/c)(?=\s)")
#: The docker CLI, and the compose v1 binary, which talks to the same daemon.
_DOCKER_NAMES = ("docker", "docker.exe", "docker-compose", "docker-compose.exe")
#: Programs that run the program named after them (with their own options, `NAME=value`
#: assignments or a duration in between).
_WRAPPERS = ("env", "sudo", "doas", "time", "nohup", "exec", "command", "nice", "timeout", "stdbuf",
             "xargs")
#: One word of a command: a quoted string (a Windows path with spaces arrives quoted) or a run of
#: non-blank characters.
_WORD = re.compile(r'"([^"]*)"|\'([^\']*)\'|(\S+)')
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*")
_DURATION = re.compile(r"\d+(?:\.\d+)?[smhd]?")


def program_name(word: str) -> str:
    """The program a path names, read with both separators whatever this platform's is: a
    Windows command line can be read on Linux (the mutation container runs this suite)."""
    return word.replace("\\", "/").rsplit("/", 1)[-1].lower()


def command_text(args, executable=None) -> str:
    """One string for a process launch, whatever shape its arguments arrive in."""
    if isinstance(args, (str, bytes, os.PathLike)):
        parts = [os.fsdecode(args)]
    else:
        parts = [os.fsdecode(a) if isinstance(a, (str, bytes, os.PathLike)) else str(a) for a in args]
    if executable:
        parts.insert(0, os.fsdecode(executable))
    return " ".join(parts)


def reaches_docker(command: str) -> bool:
    """Whether *command* runs the docker CLI, as its program or behind a shell.

    The first word of the whole command is not enough: `sh -c "docker version"` and
    `echo hi && docker ps` both reach the CLI with another program in front, and so do
    wrappers (`env`, `sudo`, `timeout 5`) and subshells. Each program position is read, rather
    than every word: `docker` inside a `-m` marker expression or a file name is not a call.
    """
    # Each segment is read twice: with its quotes, where a quoted path with spaces is one word,
    # and without, where a quoted command (`bash -lc "docker ps"`) starts with its own program.
    return any(_program(reading) in _DOCKER_NAMES
               for segment in _NEXT_PROGRAM.split(command)
               for reading in (segment, segment.replace('"', " ").replace("'", " ")))


def _program(segment: str) -> str:
    """The program a command segment runs: its first word, past any wrapper and what the
    wrapper takes before the program it runs; "" for an empty segment."""
    wrapped = False
    for match in _WORD.finditer(segment):
        word = next(group for group in match.groups() if group is not None)
        name = program_name(word)
        if name in _WRAPPERS or _ASSIGNMENT.fullmatch(word):
            wrapped = True
        elif not (wrapped and (word.startswith("-") or _DURATION.fullmatch(word))):
            return name
    return ""


def runs_docker(args, executable=None) -> bool:
    """Whether a process launch reaches the docker CLI.

    The program is read from the launch itself, where it arrives whole (a path with spaces in it
    included); the command text is read for the program positions behind a shell.
    """
    programs = [part for part in (executable, args if isinstance(args, (str, bytes, os.PathLike))
                                 else next(iter(args), None)) if part]
    if any(program_name(os.fsdecode(part)) in _DOCKER_NAMES for part in programs):
        return True
    return reaches_docker(command_text(args, executable))


class _Guards:
    def __init__(self) -> None:
        self.current = "<collection>"
        self.violations: list[str] = []
        self.watch_repo = False
        self.repo_before: set[str] = set()
        self.stats_before: dict[str, tuple[int, int]] = {}
        #: Repository file -> the test that opened it for writing in this process.
        self.writers: dict[str, str] = {}
        self._local = threading.local()
        self._saved: list[tuple[object, str, object]] = []

    def _record(self, what: str) -> GuardViolation:
        self.violations.append(f"{self.current}: {what}")
        return GuardViolation(f"{what} is blocked in the default test tier")

    def _patch(self, owner: object, name: str, new: object) -> None:
        self._saved.append((owner, name, getattr(owner, name)))
        setattr(owner, name, new)

    def allowed(self) -> bool:
        """Whether a call this guard set watches goes through anyway: another session is nearer
        the call, or the call is `socket.socketpair`'s own (on Windows it connects two loopback
        sockets, which is how an asyncio event loop builds its self-pipe)."""
        return _innermost() is not self or getattr(self._local, "in_socketpair", False)

    def install(self) -> None:
        guards = self
        real_connect = socket.socket.connect
        real_connect_ex = socket.socket.connect_ex
        real_socketpair = socket.socketpair
        real_proactor_connect = _PROACTOR.connect if _PROACTOR is not None else None

        def allowed() -> bool:
            return guards.allowed()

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

        def proactor_connect(proactor, conn, address):
            if not allowed():
                raise guards._record(f"socket connect to {address!r}")
            return real_proactor_connect(proactor, conn, address)

        self.watch_repo = os.environ.get("DOCKING_REPO_WRITE_GUARD", "on") != "off"
        self.repo_before = repo_entries() if self.watch_repo else set()
        self.stats_before = repo_stats() if self.watch_repo else {}
        self._patch(socket.socket, "connect", connect)
        self._patch(socket.socket, "connect_ex", connect_ex)
        self._patch(socket, "socketpair", socketpair)
        if _PROACTOR is not None:
            self._patch(_PROACTOR, "connect", proactor_connect)
        _install_audit_hook()

    def restore(self) -> None:
        while self._saved:
            owner, name, old = self._saved.pop()
            setattr(owner, name, old)

    def note_write(self, path: object, mode: object) -> None:
        """Remember which test opened a repository file for writing, so the report can name it.

        A child process opens its files in its own interpreter, where no hook of ours runs: its
        writes are found at the end of the session by their effect, and named without a test.
        """
        if not self.watch_repo or not isinstance(mode, str) or not set(mode) & set("wax+"):
            return
        try:
            relative = Path(os.fsdecode(path)).resolve().relative_to(REPO)
        except (OSError, TypeError, ValueError):
            return
        if relative.parts and relative.parts[0] not in _WALK_SKIP:
            self.writers.setdefault(relative.as_posix(), self.current)

    def _by(self, path: str) -> str:
        writer = self.writers.get(path)
        return f" (written by {writer})" if writer else ""

    def problems(self) -> list[str]:
        if not self.watch_repo:
            return list(self.violations)
        new = sorted(repo_entries() - self.repo_before)
        stats_after = repo_stats()
        changed = content_changes(self.stats_before, stats_after)
        removed = removed_files(self.stats_before, stats_after)
        return (self.violations
                + [f"new file left in the repo: {path}{self._by(path)}" for path in new]
                + [f"repo file rewritten: {path}{self._by(path)}" for path in changed]
                + [f"repo file removed: {path}" for path in removed])


# ---------------------------------------------------------------------------
# The audit hook: the routes no patch of ours sits on
# ---------------------------------------------------------------------------
# A patched `socket.socket.connect` is the guard a test can see (a check reads its module), but
# it is only one door: a UDP `sendto` never connects, `os.system` starts a shell without
# `subprocess`, and a C extension may call the socket methods directly. The interpreter raises an
# audit event for each of those, so one hook catches what the patches cannot. An audit hook cannot
# be removed once installed, so it is installed once per process and asks the innermost session;
# with no default-tier session active it does nothing.

_HOOK_INSTALLED = [False]


def _audit(event: str, args: tuple) -> None:
    guards = _innermost()
    if guards is None or guards.allowed():
        return
    if event == "open":
        guards.note_write(args[0], args[1])
        return
    if event in ("socket.sendto", "socket.sendmsg"):
        raise guards._record(f"socket send to {args[1]!r}")
    if event == "socket.connect":
        raise guards._record(f"socket connect to {args[1]!r}")
    launch = _LAUNCHES.get(event)
    if launch is not None:
        launched, executable = launch(args)
        if runs_docker(launched, executable):
            raise guards._record(f"docker process `{command_text(launched, executable).strip()}`")


#: The audit events that start a program, each with how to read (arguments, executable) from it.
_LAUNCHES = {
    "os.system": lambda args: (args[0], None),
    "subprocess.Popen": lambda args: (args[1], args[0]),
    "os.exec": lambda args: (args[1], args[0]),
    "os.spawn": lambda args: (args[2], args[1]),
    "os.posix_spawn": lambda args: (args[1], args[0]),
}


def _install_audit_hook() -> None:
    if not _HOOK_INSTALLED[0]:
        sys.addaudithook(_audit)
        _HOOK_INSTALLED[0] = True


class _SessionChecks:
    """Per-config plugin: guards (default tier only) and --fail-on-skip."""

    def __init__(self, config: pytest.Config) -> None:
        self.config = config
        self.guards = None if selected_tiers(config) else _Guards()
        self.skipped: list[str] = []
        self.problems: list[str] = []
        _SESSIONS.append(self.guards)
        if self.guards is not None:
            self.guards.install()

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
        # Sessions close innermost first, so this session's entry is the last of its own kind.
        for index in range(len(_SESSIONS) - 1, -1, -1):
            if _SESSIONS[index] is self.guards:
                del _SESSIONS[index]
                break
        if self.guards is not None:
            self.guards.restore()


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

@pytest.fixture(scope="session")
def throwaway_stack():
    """A started stack of the four tool services under its own compose project, torn down
    (containers, network, volumes) when the session ends, whether its tests pass or fail. The
    MCP_*_URL variables point at it for the session. Image tag: DOCKING_IMAGE_TAG (default latest)."""
    from tools import stack_harness as harness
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
