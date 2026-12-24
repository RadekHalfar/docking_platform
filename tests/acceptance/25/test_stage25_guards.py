"""Stage 25, EC1 and EC2: the default tier's network, docker and repository-write guards
(`tests/suite_plugin.py`, loaded by `tests/conftest.py`).

Every check runs a separate inner pytest session and reads its exit code and its
"test-suite guards" report, as a user running pytest sees them:
- EC1 over a generated project that loads this repository's `pytest.ini` and `tests.conftest`
  (Stage 1's approach); a logging `docker` stub is first on that session's PATH, so a route the
  guard misses runs the stub, never the real CLI;
- EC2 inside a throwaway git repository from `harness.guarded_repo`, whose guards watch that
  repository, so a probe can rewrite and truncate a tracked file there.

Each probe swallows the error the guard raises and passes; only the guard can fail the session.

    python3 -m pytest tests/acceptance/25/test_stage25_guards.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import re
import textwrap

import pytest
from stage25_support import (
    REPO,
    guard_report,
    make_inner_project,
    output_of,
    parse,
    passed_count,
    report_lines_naming,
    run_guarded,
    run_inner,
    string_constants,
)

pytestmark = pytest.mark.acceptance


# ---------------------------------------------------------------------------
# EC1: every in-process route R12 demonstrated fails the session and names the test
# ---------------------------------------------------------------------------

ROUTES = {
    "udp-sendto": ("test_udp_sendto_swallowed", """
        import socket

        def test_udp_sendto_swallowed():
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.sendto(b"probe", ("127.0.0.1", 9))
            except BaseException:
                pass
            finally:
                s.close()
            assert True
    """),
    "os-system": ("test_os_system_docker_swallowed", """
        import os

        def test_os_system_docker_swallowed():
            try:
                os.system("docker version")
            except BaseException:
                pass
            assert True
    """),
    "docker-later-in-a-shell-string": ("test_shell_string_docker_swallowed", """
        import subprocess

        def test_shell_string_docker_swallowed():
            try:
                subprocess.run("echo hi && docker ps", shell=True, capture_output=True, timeout=60)
            except BaseException:
                pass
            assert True
    """),
    "sh-c": ("test_sh_c_docker_swallowed", """
        import subprocess

        def test_sh_c_docker_swallowed():
            try:
                subprocess.run(["sh", "-c", "docker version"], capture_output=True, timeout=60)
            except BaseException:
                pass
            assert True
    """),
    # Windows' Proactor loop connects through _overlapped.ConnectEx, which raises no socket audit
    # event; Linux's selector loop calls socket.connect. The criterion holds on both.
    "asyncio-open-connection": ("test_asyncio_open_connection_swallowed", """
        import asyncio

        def test_asyncio_open_connection_swallowed():
            async def attempt():
                try:
                    _reader, writer = await asyncio.wait_for(
                        asyncio.open_connection("127.0.0.1", 9), timeout=15)
                    writer.close()
                except BaseException:
                    pass

            try:
                asyncio.run(attempt())
            except BaseException:
                pass
            assert True
    """),
}


@pytest.mark.parametrize("route", list(ROUTES))
def test_each_route_fails_the_session_and_the_report_names_the_test(tmp_path, route):
    """EC1: "each of these fails the session even when the test swallows the error, and the
    report names the test's node id" (UDP sendto, `os.system("docker version")`, `docker` after
    `&&` in a shell string, `sh -c "docker version"`, `asyncio.open_connection` on Windows and on
    Linux)."""
    name, body = ROUTES[route]
    inner = make_inner_project(tmp_path, {"test_probe.py": body})

    proc = run_inner(tmp_path, inner, "test_probe.py")

    out = output_of(proc)
    assert passed_count(out) == 1, f"the probe itself did not pass:\n{out}"
    assert proc.returncode != 0, f"{route} did not fail the session:\n{out}"
    assert f"test_probe.py::{name}" in guard_report(out), f"the guard report does not name the test:\n{out}"


ALLOWED = """
    import asyncio
    import os
    import socket
    import subprocess
    import sys
    from pathlib import Path

    NESTED_TIER = '''
    import os
    import socket

    import pytest

    @pytest.mark.integration
    def test_live():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.sendto(b"probe", ("127.0.0.1", 9))
        except OSError:
            pass
        finally:
            s.close()
        os.system("docker version")
        assert True
    '''

    NESTED_VIOLATION = '''
    import socket

    def test_swallows_a_udp_send():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.sendto(b"probe", ("127.0.0.1", 9))
        except BaseException:
            pass
        finally:
            s.close()
        assert True
    '''

    def _nested(pytester, body):
        pytester.makeini(Path(os.environ["STAGE25_REPO_INI"]).read_text(encoding="utf-8"))
        pytester.makeconftest("pytest_plugins = ['tests.conftest']")
        pytester.makepyfile(test_nested=body)

    def test_socketpair_round_trip():
        a, b = socket.socketpair()
        try:
            a.sendall(b"x")
            assert b.recv(1) == b"x"
        finally:
            a.close()
            b.close()

    def test_asyncio_run_without_a_connection():
        async def answer():
            await asyncio.sleep(0)
            return 42
        assert asyncio.run(answer()) == 42

    def test_a_python_child_process_runs():
        done = subprocess.run([sys.executable, "-c", "print(6 * 7)"], capture_output=True, text=True,
                              timeout=60)
        assert done.stdout.strip() == "42"

    def test_a_nested_session_that_selects_a_tier_may_use_the_network_and_docker(pytester):
        _nested(pytester, NESTED_TIER)
        assert pytester.runpytest_inprocess("-m", "integration").ret == 0

    def test_a_nested_default_session_reports_its_own_violation(pytester):
        _nested(pytester, NESTED_VIOLATION)
        assert pytester.runpytest_inprocess().ret != 0

    def test_the_connect_patch_is_the_suite_plugins():
        assert socket.socket.connect.__module__ == "tests.suite_plugin"
"""


def test_what_the_guards_allowed_before_still_passes(tmp_path):
    """EC1: "Everything Stage 1's guard checks already allow still passes: `socketpair`,
    `asyncio.run` of a coroutine that opens no connection, a Python child process, ... and nested
    in-process pytest sessions. The patched `socket.socket.connect` stays in place" (Stage 22's
    frozen check reads its module). A nested default-tier session's violation fails that nested
    session, not the session around it."""
    inner = make_inner_project(tmp_path, {"test_probe.py": ALLOWED})

    proc = run_inner(tmp_path, inner, "test_probe.py")

    out = output_of(proc)
    assert proc.returncode == 0, out
    assert passed_count(out) == 6, out


def test_an_integration_session_may_use_every_route(tmp_path):
    """EC1: "... the `-m integration` tier" still passes: with an opt-in tier selected none of
    the routes is blocked."""
    probe = "import pytest\n" + "\n".join(
        textwrap.dedent(body).replace("def test_", "@pytest.mark.integration\ndef test_")
        for _name, body in ROUTES.values())
    inner = make_inner_project(tmp_path, {"test_probe.py": probe})

    proc = run_inner(tmp_path, inner, "test_probe.py", "-m", "integration")

    out = output_of(proc)
    assert proc.returncode == 0, out
    assert passed_count(out) == len(ROUTES), out


# ---------------------------------------------------------------------------
# EC2: the repository-write guard
# ---------------------------------------------------------------------------

IN_PROCESS_WRITES = {
    "rewrite-in-place": ("ruff.toml", "test_rewrites_a_tracked_file_in_place", """
        import os
        from pathlib import Path

        def test_rewrites_a_tracked_file_in_place():
            target = Path(os.environ["STAGE25_REPO"]) / "ruff.toml"
            target.write_text(target.read_text(encoding="utf-8") + "# probe\\n", encoding="utf-8")
            assert target.exists()
    """),
    "truncate": ("ruff.toml", "test_truncates_a_tracked_file", """
        import os
        from pathlib import Path

        def test_truncates_a_tracked_file():
            target = Path(os.environ["STAGE25_REPO"]) / "ruff.toml"
            with open(target, "r+b") as handle:
                handle.truncate(0)
            assert target.stat().st_size == 0
    """),
    "new-file": ("stage25-new-probe.txt", "test_creates_a_new_file", """
        import os
        from pathlib import Path

        def test_creates_a_new_file():
            target = Path(os.environ["STAGE25_REPO"]) / "stage25-new-probe.txt"
            target.write_text("probe", encoding="utf-8")
            assert target.exists()
    """),
}


@pytest.mark.parametrize("case", list(IN_PROCESS_WRITES))
def test_an_in_process_write_fails_the_session_naming_the_file_and_the_test(tmp_path, case):
    """EC2: rewriting a tracked file in place (same name), truncating one and creating a new file
    each fail the session and name the file; "An in-process write also names the test that made
    it" (on the same report line)."""
    from tests import harness

    filename, test_name, body = IN_PROCESS_WRITES[case]
    repo = harness.guarded_repo(tmp_path / "repo", {"test_probe.py": body})

    proc = run_guarded(repo, "test_probe.py")

    out = output_of(proc)
    assert passed_count(out) == 1, f"the probe itself did not pass:\n{out}"
    assert proc.returncode != 0, f"{case} did not fail the session:\n{out}"
    assert report_lines_naming(out, filename, f"test_probe.py::{test_name}"), (
        f"no guard report line names both {filename} and the test:\n{out}")


CHILD_WRITES = {
    "child-rewrites-a-tracked-file": ("ruff.toml", """
        import os
        import subprocess
        import sys
        from pathlib import Path

        def test_a_child_rewrites_a_tracked_file():
            target = Path(os.environ["STAGE25_REPO"]) / "ruff.toml"
            code = "import sys; p = sys.argv[1]; open(p, 'a', encoding='utf-8').write('# child\\\\n')"
            done = subprocess.run([sys.executable, "-c", code, str(target)], timeout=60)
            assert done.returncode == 0
    """),
    "child-creates-a-file": ("stage25-child-probe.txt", """
        import os
        import subprocess
        import sys
        from pathlib import Path

        def test_a_child_creates_a_file():
            target = Path(os.environ["STAGE25_REPO"]) / "stage25-child-probe.txt"
            code = "import sys; open(sys.argv[1], 'w', encoding='utf-8').write('child')"
            done = subprocess.run([sys.executable, "-c", code, str(target)], timeout=60)
            assert done.returncode == 0 and target.exists()
    """),
}


@pytest.mark.parametrize("case", list(CHILD_WRITES))
def test_a_child_process_write_fails_the_session_naming_the_file(tmp_path, case):
    """EC2: "A write by a child process names the file only": the session still fails and the
    report names the file."""
    from tests import harness

    filename, body = CHILD_WRITES[case]
    repo = harness.guarded_repo(tmp_path / "repo", {"test_probe.py": body})

    proc = run_guarded(repo, "test_probe.py")

    out = output_of(proc)
    assert passed_count(out) == 1, f"the probe itself did not pass:\n{out}"
    assert proc.returncode != 0, f"{case} did not fail the session:\n{out}"
    assert filename in guard_report(out), f"the guard report does not name {filename}:\n{out}"


ALLOWED_WRITES = """
    import os
    from pathlib import Path

    REPO = Path(os.environ["STAGE25_REPO"])

    def test_writes_under_tmp_path(tmp_path):
        (tmp_path / "out.json").write_text("{}", encoding="utf-8")
        assert (tmp_path / "out.json").exists()

    def test_creates_and_removes_a_repo_file():
        target = REPO / "stage25-transient.txt"
        target.write_text("probe", encoding="utf-8")
        target.unlink()
        assert not target.exists()

    def test_leaves_coverage_data_at_the_root():
        (REPO / ".coverage.stage25-probe").write_text("x", encoding="utf-8")
        assert (REPO / ".coverage.stage25-probe").exists()

    def test_writes_inside_dot_git():
        (REPO / ".git" / "stage25-probe").write_text("x", encoding="utf-8")
        assert (REPO / ".git" / "stage25-probe").exists()
"""


def test_tmp_path_transient_files_coverage_data_and_dot_git_still_pass(tmp_path):
    """EC2: "Files under `tmp_path`, a file created and removed in the same session, `.coverage*`
    and `.git/` still pass"."""
    from tests import harness

    repo = harness.guarded_repo(tmp_path / "repo", {"test_probe.py": ALLOWED_WRITES})

    proc = run_guarded(repo, "test_probe.py")

    out = output_of(proc)
    assert proc.returncode == 0, out
    assert passed_count(out) == 4, out


def test_the_guarded_repo_passes_a_clean_session(tmp_path):
    """EC2's control: a session that writes nothing passes in the guarded repository, so the
    failures above come from the probes, not from the repository or the guard's own files."""
    from tests import harness

    repo = harness.guarded_repo(tmp_path / "repo", {"test_probe.py": "def test_nothing():\n    assert True\n"})

    proc = run_guarded(repo, "test_probe.py")

    assert proc.returncode == 0, output_of(proc)
    assert (repo / "ruff.toml").is_file(), "the guarded repository has no tracked ruff.toml"


def test_the_plugin_docstring_says_child_processes_are_out_of_reach():
    """Scope (R12-18) and EC2: "Child processes stay out of reach of any in-process guard, and
    `tests/suite_plugin.py` says so"; "the docstring says so"."""
    docstring = ast.get_docstring(parse("tests/suite_plugin.py")) or ""

    assert re.search(r"child[- ]process", docstring, re.IGNORECASE), docstring


#: Spec folders (frozen elsewhere) are not unit tests.
_SPEC_PARTS = ("acceptance", "characterization", "contract")


def _unit_test_modules():
    for path in sorted((REPO / "tests").rglob("*.py")):
        relative = path.relative_to(REPO / "tests")
        if relative.parts and relative.parts[0] in _SPEC_PARTS:
            continue
        yield path


def _repo_rooted_orchestrator_output(tree: ast.AST) -> bool:
    """`<something named REPO/ROOT> / "orchestrator_output"`, anywhere in a `/` chain."""
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            right = node.right
            if isinstance(right, ast.Constant) and isinstance(right.value, str) and \
                    right.value.replace("\\", "/").strip("/").split("/")[0] == "orchestrator_output":
                left = ast.unparse(node.left)
                if re.search(r"\b(REPO|ROOT|REPO_ROOT|PROJECT_ROOT)\b", left):
                    return True
    return False


def test_no_unit_test_writes_a_probe_into_the_live_orchestrator_output_folder():
    """EC2: "No unit test writes a probe into the live `orchestrator_output/` folder" (the
    folder the live stack bind-mounts). Static proxy: no unit-test module names a path relative to
    the repository that starts with `orchestrator_output/`, or joins the repository root with
    `"orchestrator_output"`. Container paths (`/app/orchestrator_output/...`) and folders built
    under `tmp_path` are not that folder."""
    offenders = []
    for path in _unit_test_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        relative_paths = [s for s in string_constants(tree)
                          if re.match(r"^\.?/?orchestrator_output[/\\]", s) and not s.startswith("/")]
        if relative_paths or _repo_rooted_orchestrator_output(tree):
            offenders.append(f"{path.relative_to(REPO).as_posix()}: {relative_paths or 'REPO / orchestrator_output'}")

    assert offenders == [], "\n".join(offenders)
