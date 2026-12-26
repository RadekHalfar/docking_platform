"""The suite's own pytest plugin: opt-in tier selection, the default-tier guards, --fail-on-skip.

Each test runs an inner pytest session through ``pytester`` with the repo's ``pytest.ini``
markers and ``tests.conftest`` loaded as a plugin, so the hooks are observed as a user sees them.
"""

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

PROBE = """
import pytest

def test_plain():
    assert True

@pytest.mark.slow
def test_slow():
    assert True

@pytest.mark.integration
def test_integration():
    assert True

@pytest.mark.validation
def test_validation():
    assert True

@pytest.mark.docker
def test_docker():
    assert True

@pytest.mark.image
def test_image():
    assert True
"""


@pytest.fixture
def inner(pytester, monkeypatch):
    """An inner project with the repo's ini and the suite plugin, every guard on (whatever the
    outer run set: tools/mutate.sh switches the repo-write guard off for its own copy)."""
    monkeypatch.setenv("DOCKING_REPO_WRITE_GUARD", "on")
    pytester.makeini((REPO / "pytest.ini").read_text(encoding="utf-8"))
    pytester.makeconftest("pytest_plugins = ['tests.conftest']")
    return pytester


def _passed(rec) -> set[str]:
    return {r.nodeid.split("::")[-1] for r in rec.getreports("pytest_runtest_logreport")
            if r.when == "call" and r.passed}


def _run(pytester, *args):
    return pytester.inline_run(*args)


class TestOptInSelection:
    @pytest.mark.parametrize(
        "args, expected",
        [
            ((), {"test_plain", "test_slow"}),
            (("-m", "not integration"), {"test_plain", "test_slow"}),
            (("-m", "not slow"), {"test_plain"}),
            (("-m", "integration"), {"test_integration"}),
            (("-m", "validation"), {"test_validation"}),
            (("-m", "docker"), {"test_docker"}),
            (("-m", "image"), {"test_image"}),
            (("-m", "docker or image"), {"test_docker", "test_image"}),
            (("-k", "test_docker or test_plain"), {"test_plain"}),
        ],
    )
    def test_an_opt_in_test_runs_only_when_its_tier_is_named_in_m(self, inner, args, expected):
        inner.makepyfile(test_probe=PROBE)
        result = _run(inner, *args)
        assert _passed(result) == expected

    def test_deselected_opt_in_tests_are_reported_as_deselected_not_skipped(self, inner):
        inner.makepyfile(test_probe=PROBE)
        result = _run(inner)
        assert len(result.getcalls("pytest_deselected")[0].items) == 4
        assert not result.listoutcomes()[1]  # nothing skipped


def _session_failed(rec) -> bool:
    return rec.ret != 0


class TestSocketGuard:
    def test_a_swallowed_connect_fails_the_session_and_names_test_and_address(self, inner):
        inner.makepyfile(test_probe="""
            import socket

            def test_swallows():
                s = socket.socket()
                try:
                    s.connect(("127.0.0.1", 9))
                except Exception:
                    pass
                finally:
                    s.close()
        """)
        result = inner.runpytest_inprocess()
        assert result.ret != 0
        result.stdout.fnmatch_lines(["*test_probe.py::test_swallows*127.0.0.1*"])

    def test_socketpair_and_an_event_loop_still_work(self, inner):
        inner.makepyfile(test_probe="""
            import asyncio
            import socket

            def test_pair():
                a, b = socket.socketpair()
                a.sendall(b"x")
                assert b.recv(1) == b"x"
                a.close(); b.close()

            def test_loop():
                async def f():
                    return 1
                assert asyncio.run(f()) == 1
        """)
        assert inner.runpytest_inprocess().ret == 0

    def test_the_guard_is_off_when_a_tier_is_selected(self, inner):
        inner.makepyfile(test_probe="""
            import socket
            import pytest

            @pytest.mark.integration
            def test_live():
                s = socket.socket()
                try:
                    s.connect(("127.0.0.1", 9))
                except OSError:
                    pass
                finally:
                    s.close()
        """)
        assert inner.runpytest_inprocess("-m", "integration").ret == 0

    @pytest.mark.parametrize(
        "markexpr", ["not integration", "not docker and not image", "not (validation or slow)"]
    )
    def test_a_tier_named_only_to_exclude_it_keeps_the_guard_on(self, inner, markexpr):
        inner.makepyfile(test_probe="""
            import socket

            def test_swallows():
                s = socket.socket()
                try:
                    s.connect(("127.0.0.1", 9))
                except Exception:
                    pass
                finally:
                    s.close()
        """)
        result = inner.runpytest_inprocess("-m", markexpr)
        assert result.ret != 0
        result.stdout.fnmatch_lines(["*test_probe.py::test_swallows*127.0.0.1*"])


class TestSelectedTiers:
    """Which opt-in tiers a ``-m`` expression really selects, not which names it mentions."""

    @pytest.mark.parametrize(
        "markexpr, expected",
        [
            ("", set()),
            ("not integration", set()),
            ("not docker and not image", set()),
            ("slow", set()),
            ("integration", {"integration"}),
            ("docker or image", {"docker", "image"}),
            ("docker and not slow", {"docker"}),
            ("docker and slow", {"docker"}),
            ("(integration or validation) and not docker", {"integration", "validation"}),
            ("slow or not validation", {"validation"}),
        ],
    )
    def test_selected_tiers_of_an_expression(self, markexpr, expected):
        from tests.suite_plugin import tiers_selected_by

        assert tiers_selected_by(markexpr) == expected


class TestDockerGuard:
    def test_a_docker_process_is_refused_and_fails_the_session(self, inner):
        inner.makepyfile(test_probe="""
            import subprocess

            def test_docker():
                try:
                    subprocess.run(["docker", "ps"], capture_output=True)
                except Exception:
                    pass
        """)
        result = inner.runpytest_inprocess()
        assert result.ret != 0
        result.stdout.fnmatch_lines(["*test_probe.py::test_docker*docker ps*"])

    def test_other_processes_run(self, inner):
        inner.makepyfile(test_probe="""
            import subprocess, sys

            def test_python():
                out = subprocess.run([sys.executable, "-c", "print(42)"], capture_output=True, text=True)
                assert out.stdout.strip() == "42"
        """)
        assert inner.runpytest_inprocess().ret == 0


class TestNetworkRoutesBeyondConnect:
    """Routes that reach the network or a `docker` CLI without `socket.socket.connect`."""

    def test_a_swallowed_udp_send_fails_the_session_and_names_test_and_address(self, inner):
        inner.makepyfile(test_probe="""
            import socket

            def test_swallows_a_udp_send():
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                try:
                    s.sendto(b"probe", ("127.0.0.1", 9))
                except BaseException:
                    pass
                finally:
                    s.close()
        """)
        result = inner.runpytest_inprocess()
        assert result.ret != 0
        result.stdout.fnmatch_lines(["*test_probe.py::test_swallows_a_udp_send*127.0.0.1*"])

    def test_a_swallowed_asyncio_connection_fails_the_session(self, inner):
        """asyncio reaches the network without `socket.socket.connect` on Windows: the Proactor
        loop connects through `_overlapped.ConnectEx`, which raises no socket audit event."""
        inner.makepyfile(test_probe="""
            import asyncio

            def test_swallows_an_asyncio_connection():
                async def attempt():
                    try:
                        _reader, writer = await asyncio.wait_for(
                            asyncio.open_connection("127.0.0.1", 9), timeout=15)
                        writer.close()
                    except BaseException:
                        pass

                asyncio.run(attempt())
        """)
        result = inner.runpytest_inprocess()
        assert result.ret != 0
        result.stdout.fnmatch_lines(["*test_probe.py::test_swallows_an_asyncio_connection*127.0.0.1*"])

    def test_an_event_loop_that_opens_no_connection_is_fine(self, inner):
        inner.makepyfile(test_probe="""
            import asyncio

            def test_loop():
                async def answer():
                    await asyncio.sleep(0)
                    return 42
                assert asyncio.run(answer()) == 42
        """)
        assert inner.runpytest_inprocess().ret == 0

    def test_a_datagram_socket_that_sends_nothing_is_fine(self, inner):
        inner.makepyfile(test_probe="""
            import socket

            def test_opens_a_datagram_socket():
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.close()
        """)
        assert inner.runpytest_inprocess().ret == 0


class TestDockerRoutesBeyondTheFirstWord:
    """`docker` reached other than as the first word of an argument list."""

    @pytest.mark.parametrize("call, expected", [
        ('os.system("docker version")', "docker version"),
        ('subprocess.run("echo hi && docker ps", shell=True, capture_output=True)', "docker ps"),
        ('subprocess.run(["sh", "-c", "docker version"], capture_output=True)', "docker version"),
        # A path with spaces (Docker Desktop's own folder): Windows joins and quotes it.
        ('subprocess.run([r"C:\\No Such Folder\\docker.exe", "ps"], capture_output=True)', "docker.exe*ps"),
        # Windows starts a spawned program itself; POSIX's os.spawnv forks first and execs in the
        # child, out of reach, so there the in-process route is os.posix_spawn.
        ('os.spawnv(os.P_WAIT, "/no/such/docker", ["docker", "ps"])' if sys.platform == "win32"
         else 'os.posix_spawn("/no/such/docker", ["docker", "ps"], {})', "docker*ps"),
    ])
    def test_a_swallowed_docker_call_fails_the_session_and_names_the_command(self, inner, call, expected):
        inner.makepyfile(test_probe=f"""
            import os
            import subprocess

            def test_reaches_docker():
                try:
                    {call}
                except BaseException:
                    pass
        """)
        result = inner.runpytest_inprocess()
        assert result.ret != 0
        result.stdout.fnmatch_lines([f"*test_probe.py::test_reaches_docker*{expected}*"])

    @pytest.mark.parametrize("call", [
        'os.system("echo hi")',
        'subprocess.run("echo hi && echo ho", shell=True, capture_output=True)',
    ])
    def test_a_shell_command_that_does_not_reach_docker_runs(self, inner, call):
        inner.makepyfile(test_probe=f"""
            import os
            import subprocess

            def test_shell():
                {call}
        """)
        assert inner.runpytest_inprocess().ret == 0

    @pytest.mark.parametrize("command, expected", [
        ("docker ps", True),
        ("/usr/bin/docker info", True),
        (r"C:\Docker\docker.exe version", True),
        ("echo hi && docker ps", True),
        ("sh -c docker version", True),
        ("cmd.exe /c docker version", True),
        ("echo hi | docker load", True),
        # Windows hands the audit hook one joined string; a path with spaces arrives quoted.
        (r'"C:\Program Files\Docker\Docker\resources\bin\docker.exe" ps', True),
        # A wrapper runs the program after it, and a subshell starts one.
        ("env docker ps", True),
        ("env DOCKER_HOST=x docker ps", True),
        ("sudo docker ps", True),
        ("time docker ps", True),
        ("nohup docker ps", True),
        ("timeout 5 docker ps", True),
        ('bash -lc "docker ps"', True),
        ("(docker ps)", True),
        ("echo $(docker ps)", True),
        ("echo `docker ps`", True),
        # The compose v1 binary reaches the daemon too.
        ("docker-compose", True),
        ("docker-compose.exe ps", True),
        # A program position is not every word: an inner pytest session names the docker tier in
        # its -m expression, and the suite would have failed on its own test command.
        ('python -m pytest -m "integration or docker or image" tests', False),
        ("python -c import docker", False),
        ("dockerize up", False),
        ("echo dockerized docker-compose.yml", False),
        ("grep -rn docker tools", False),
        (r'"C:\Program Files\Python\python.exe" -m pytest -m docker', False),
        ("env PYTHONPATH=docker python -m pytest", False),
        ("sudo apt-get install docker.io", False),
        ("cat /etc/docker", False),
    ])
    def test_a_program_position_is_a_docker_call_and_a_mere_word_is_not(self, command, expected):
        from tests.suite_plugin import reaches_docker

        assert reaches_docker(command) is expected, command

    def test_a_word_that_merely_contains_docker_is_not_a_docker_call(self, inner):
        """`dockerize`, `my_docker_notes.txt` and the like are not the CLI."""
        inner.makepyfile(test_probe="""
            import subprocess

            def test_shell():
                subprocess.run("echo dockerized docker-compose.yml", shell=True, capture_output=True)
        """)
        assert inner.runpytest_inprocess().ret == 0


class TestRepoWriteGuard:
    # An ignored folder counts too, but not `orchestrator_output/`: the live stack bind-mounts
    # that one, and a probe there is a write into a running system's working folder.
    @pytest.mark.parametrize("relative", ["guard-probe-{n}.txt", "test_output/guard_probe_{n}/x.json"])
    def test_a_new_repo_entry_fails_the_session_and_is_named(self, inner, relative, request):
        target = REPO / relative.format(n=abs(hash(request.node.nodeid)) % 10**8)
        made = [p for p in target.parents if REPO in p.parents and not p.exists()]
        inner.makepyfile(test_probe=f"""
            from pathlib import Path

            def test_writes():
                p = Path({str(target)!r})
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("x")
        """)
        try:
            result = inner.runpytest_inprocess()
            assert result.ret != 0
            result.stdout.fnmatch_lines([f"*{target.name}*"])
        finally:
            # Every folder the probe created goes too, innermost first: a folder left behind is
            # itself a new repository entry, which would fail the session that ran this test.
            target.unlink(missing_ok=True)
            for folder in made:
                folder.rmdir()

    def test_coverage_output_is_not_a_leftover(self, inner):
        """pytest --cov writes .coverage and htmlcov/ into the repo by design (git-ignored)."""
        data, html = REPO / ".coverage.guard-probe", REPO / "htmlcov" / "guard-probe.html"
        existed = html.parent.exists()
        inner.makepyfile(test_probe=f"""
            from pathlib import Path

            def test_writes_coverage_output():
                Path({str(data)!r}).write_text("x")
                Path({str(html)!r}).parent.mkdir(exist_ok=True)
                Path({str(html)!r}).write_text("x")
        """)
        try:
            assert inner.runpytest_inprocess().ret == 0
        finally:
            data.unlink(missing_ok=True)
            html.unlink(missing_ok=True)
            if not existed and html.parent.exists():
                html.parent.rmdir()

    def test_the_mutation_copy_can_switch_it_off(self, inner, monkeypatch):
        """tools/mutate.sh runs the suite inside mutmut's own copy, which mutmut writes into."""
        target = REPO / "guard-probe-switched-off.txt"
        monkeypatch.setenv("DOCKING_REPO_WRITE_GUARD", "off")
        inner.makepyfile(test_probe=f"""
            from pathlib import Path

            def test_writes():
                Path({str(target)!r}).write_text("x")
        """)
        try:
            assert inner.runpytest_inprocess().ret == 0
        finally:
            target.unlink(missing_ok=True)

    def test_writing_to_tmp_path_is_fine(self, inner):
        inner.makepyfile(test_probe="""
            def test_tmp(tmp_path):
                (tmp_path / "a").write_text("x")
                assert (tmp_path / "a").exists()
        """)
        assert inner.runpytest_inprocess().ret == 0


class TestRepoContentWatch:
    """The pieces that see a file rewritten in place: a name diff cannot."""

    def test_the_stats_cover_the_tree_but_not_what_another_process_writes(self, tmp_path):
        from tests import suite_plugin

        (tmp_path / "ruff.toml").write_text("[lint]\n", encoding="utf-8")
        (tmp_path / ".coverage.probe").write_text("x", encoding="utf-8")
        for folder in ("orchestrator_output", "cache", "__pycache__"):
            (tmp_path / folder).mkdir()
            (tmp_path / folder / "written.txt").write_text("x", encoding="utf-8")

        stats = suite_plugin.repo_stats(tmp_path)

        assert set(stats) == {"ruff.toml"}, stats

    def test_a_rewritten_file_is_reported_and_an_untouched_one_is_not(self, tmp_path):
        from tests import suite_plugin

        target = tmp_path / "ruff.toml"
        target.write_text("[lint]\n", encoding="utf-8")
        (tmp_path / "left.toml").write_text("x", encoding="utf-8")
        before = suite_plugin.repo_stats(tmp_path)
        target.write_text("[lint]\nselect = []\n", encoding="utf-8")

        assert suite_plugin.content_changes(before, suite_plugin.repo_stats(tmp_path)) == ["ruff.toml"]

    def test_a_file_that_appears_or_goes_is_not_a_content_change(self, tmp_path):
        """A new file is the name diff's business, and a removed one is `removed_files`' business."""
        from tests import suite_plugin

        (tmp_path / "gone.txt").write_text("x", encoding="utf-8")
        before = suite_plugin.repo_stats(tmp_path)
        (tmp_path / "gone.txt").unlink()
        (tmp_path / "new.txt").write_text("x", encoding="utf-8")

        assert suite_plugin.content_changes(before, suite_plugin.repo_stats(tmp_path)) == []


    def test_a_file_removed_during_the_session_is_reported(self, tmp_path):
        from tests import suite_plugin

        for name in ("ruff.toml", "kept.txt"):
            (tmp_path / name).write_text("x", encoding="utf-8")
        before = suite_plugin.repo_stats(tmp_path)
        (tmp_path / "ruff.toml").unlink()
        (tmp_path / "new.txt").write_text("x", encoding="utf-8")

        assert suite_plugin.removed_files(before, suite_plugin.repo_stats(tmp_path)) == ["ruff.toml"]


class TestFailOnSkip:
    def test_a_skip_fails_the_session_only_with_the_flag(self, inner):
        inner.makepyfile(test_probe="""
            import pytest

            def test_skips():
                pytest.skip("why")

            @pytest.mark.docker
            def test_deselected():
                assert True
        """)
        assert inner.runpytest_inprocess().ret == 0
        flagged = inner.runpytest_inprocess("--fail-on-skip")
        assert flagged.ret != 0
        flagged.stdout.fnmatch_lines(["*test_skips*"])


class TestPythonVersion:
    """Acceptance finding F1: an interpreter older than 3.12 stops the run with one clear line."""

    def test_an_old_interpreter_is_named_with_the_fix(self):
        from tests import suite_plugin

        message = suite_plugin.python_version_problem((3, 10, 12))
        assert "3.10.12" in message and "3.12" in message
        assert "requirements.txt" in message

    def test_the_project_interpreter_passes(self):
        from tests import suite_plugin

        assert suite_plugin.python_version_problem((3, 12, 0)) is None
        assert suite_plugin.python_version_problem((3, 13, 1)) is None

    def test_a_session_on_an_old_interpreter_stops_before_collecting(self, inner, monkeypatch):
        from tests import suite_plugin

        monkeypatch.setattr(suite_plugin, "_python_version", lambda: (3, 10, 12))
        inner.makepyfile(test_probe="import tomllib\n\ndef test_x():\n    assert True\n")
        result = inner.runpytest_inprocess()
        assert result.ret == pytest.ExitCode.USAGE_ERROR
        result.stderr.fnmatch_lines(["*needs Python 3.12 or newer*3.10.12*"])
