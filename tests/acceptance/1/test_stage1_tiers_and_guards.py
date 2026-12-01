"""Stage 1 acceptance: tier selection, the default-tier guards and --fail-on-skip.

Exit criteria proved here (docs/stages/1/stage.md):
- EC1 the default run opens no socket, starts no docker process, leaves no new file in the repo
- EC2 each opt-in tier selects only itself; `-m "not integration"` selects none of them
- EC3 no assertion-free test; `--fail-on-skip` turns any skip into a failing session

Each check runs a separate inner pytest session that loads the suite's own pytest.ini and
tests/conftest.py, so the hooks are observed from outside, as a user invoking pytest sees them.
"""

from __future__ import annotations

import ast
import uuid
from pathlib import Path

import pytest
from stage1_support import (
    OPT_IN_TIERS,
    REPO,
    make_inner_project,
    output_of,
    run_inner,
    selected_ids,
)

pytestmark = pytest.mark.acceptance


SELECTION_PROBE = """
import pytest

def test_plain():
    assert True

@pytest.mark.slow
def test_slow():
    assert True

@pytest.mark.acceptance
def test_acceptance_label():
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

@pytest.mark.acceptance
@pytest.mark.docker
def test_acceptance_docker():
    assert True
"""

DEFAULT_SET = {"test_plain", "test_slow", "test_acceptance_label"}


def _names(ids: list[str]) -> set[str]:
    return {i.split("::")[-1] for i in ids}


# ---------------------------------------------------------------------------
# EC2 — tier selection
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "args, expected",
    [
        ((), DEFAULT_SET),
        (("-m", "not integration"), DEFAULT_SET),
        (("-m", "integration"), {"test_integration"}),
        (("-m", "validation"), {"test_validation"}),
        (("-m", "docker"), {"test_docker", "test_acceptance_docker"}),
        (("-m", "image"), {"test_image"}),
        (("-m", "integration or docker"), {"test_integration", "test_docker", "test_acceptance_docker"}),
        (("-m", "not slow"), {"test_plain", "test_acceptance_label"}),
        (("-m", "acceptance"), {"test_acceptance_label"}),
        (("-m", "acceptance and docker"), {"test_acceptance_docker"}),
        (("-k", "test_integration or test_docker"), set()),
    ],
    ids=[
        "no-args", "not-integration", "integration", "validation", "docker", "image",
        "integration-or-docker", "not-slow", "acceptance-label", "acceptance-and-docker",
        "k-does-not-opt-in",
    ],
)
def test_each_marker_expression_selects_exactly_its_tier(tmp_path, args, expected):
    """EC2: an opt-in item runs only when its tier is named in -m; -k never opts in."""
    inner = make_inner_project(tmp_path, {"test_probe.py": SELECTION_PROBE})
    assert _names(selected_ids(tmp_path, inner, "test_probe.py", *args)) == expected


def test_opt_in_and_label_markers_are_registered_for_strict_markers(tmp_path):
    """EC2: the four opt-in tiers and the acceptance label are known under --strict-markers."""
    inner = make_inner_project(tmp_path, {"test_probe.py": SELECTION_PROBE})
    proc = run_inner(tmp_path, inner, "--strict-markers", "--collect-only", "-q", "test_probe.py",
                     "-m", "integration or validation or docker or image or acceptance or slow")
    assert proc.returncode == 0, output_of(proc)


def test_real_suite_default_and_not_integration_runs_select_no_opt_in_test(tmp_path):
    """EC2 on the real suite: neither plain `pytest` nor `-m "not integration"` selects any
    item of an opt-in tier; the tests that drive Docker or run in an image sit in their tiers."""
    opt_in = set(selected_ids(tmp_path, REPO, "-m", " or ".join(OPT_IN_TIERS)))
    default = set(selected_ids(tmp_path, REPO))
    not_integration = set(selected_ids(tmp_path, REPO, "-m", "not integration"))
    docker_tier = selected_ids(tmp_path, REPO, "-m", "docker")
    image_tier = selected_ids(tmp_path, REPO, "-m", "image")

    assert opt_in, "the suite has opt-in tests, so the union of the opt-in tiers is not empty"
    assert default, "the default run selects the host tier"
    assert not (default & opt_in)
    assert not (not_integration & opt_in)
    for moved in ("tests/test_docker_integration.py", "tests/test_docking_stop_integration.py"):
        assert any(i.startswith(moved + "::") for i in docker_tier), f"{moved} not in the docker tier"
        assert not any(i.startswith(moved + "::") for i in default)
    assert any(i.startswith("tests/test_real_docking.py::") for i in image_tier)
    assert not any(i.startswith("tests/test_real_docking.py::") for i in default)


# ---------------------------------------------------------------------------
# EC1 — socket guard
# ---------------------------------------------------------------------------

SOCKET_PROBE = """
import socket
import urllib.request

# Port 9 (discard) on loopback: nothing listens there, so without a guard every call
# below fails quietly and every test passes; only the guard can make the session fail.

def test_connect_swallowed():
    s = socket.socket()
    try:
        s.connect(("127.0.0.1", 9))
    except BaseException:
        pass
    finally:
        s.close()
    assert True

def test_connect_ex_swallowed():
    s = socket.socket()
    try:
        s.connect_ex(("127.0.0.1", 9))
    except BaseException:
        pass
    finally:
        s.close()
    assert True

def test_http_client_swallowed():
    try:
        urllib.request.urlopen("http://127.0.0.1:9/health", timeout=2)
    except BaseException:
        pass
    assert True
"""


def test_socket_guard_fails_the_session_even_when_the_error_is_swallowed(tmp_path):
    """EC1: a connect in the default tier fails the session; the summary names each test and
    the address, although every test caught the error and passed."""
    inner = make_inner_project(tmp_path, {"test_probe.py": SOCKET_PROBE})
    proc = run_inner(tmp_path, inner, "test_probe.py")
    out = output_of(proc)
    assert proc.returncode != 0, out
    for name in ("test_connect_swallowed", "test_connect_ex_swallowed", "test_http_client_swallowed"):
        assert f"test_probe.py::{name}" in out, f"{name} not named in the guard report:\n{out}"
    assert "127.0.0.1" in out


def test_socket_guard_allows_socketpair_and_the_asyncio_event_loop(tmp_path):
    """EC1 edge: the guard blocks connects only; a loopback socketpair and an event loop work."""
    inner = make_inner_project(tmp_path, {"test_probe.py": """
        import asyncio
        import socket

        def test_socketpair_round_trip():
            a, b = socket.socketpair()
            try:
                a.sendall(b"x")
                assert b.recv(1) == b"x"
            finally:
                a.close()
                b.close()

        def test_event_loop_runs():
            async def answer():
                await asyncio.sleep(0)
                return 42
            assert asyncio.run(answer()) == 42
    """})
    proc = run_inner(tmp_path, inner, "test_probe.py")
    assert proc.returncode == 0, output_of(proc)


def test_socket_guard_is_off_when_an_opt_in_tier_is_selected(tmp_path):
    """EC1/EC2 edge: the live tier must be able to connect, so the guard is inactive there."""
    inner = make_inner_project(tmp_path, {"test_probe.py": """
        import socket
        import pytest

        @pytest.mark.integration
        def test_live_connect_attempt():
            s = socket.socket()
            try:
                s.connect(("127.0.0.1", 9))
            except ConnectionError:
                pass
            except OSError:
                pass
            finally:
                s.close()
            assert True
    """})
    proc = run_inner(tmp_path, inner, "test_probe.py", "-m", "integration")
    assert proc.returncode == 0, output_of(proc)


# ---------------------------------------------------------------------------
# EC1 — docker guard
# ---------------------------------------------------------------------------

def test_docker_guard_refuses_a_docker_process_and_fails_the_session(tmp_path):
    """EC1: starting `docker` from the default tier fails the session and names the argv."""
    inner = make_inner_project(tmp_path, {"test_probe.py": """
        import subprocess

        def test_docker_swallowed():
            try:
                subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"],
                               capture_output=True, timeout=30)
            except BaseException:
                pass
            assert True
    """})
    proc = run_inner(tmp_path, inner, "test_probe.py")
    out = output_of(proc)
    assert proc.returncode != 0, out
    assert "test_probe.py::test_docker_swallowed" in out
    assert "docker" in out and "version" in out


def test_docker_guard_leaves_other_processes_alone(tmp_path):
    """EC1 edge: the guard is specific to docker; other subprocesses run normally."""
    inner = make_inner_project(tmp_path, {"test_probe.py": """
        import subprocess
        import sys

        def test_python_subprocess_runs():
            done = subprocess.run([sys.executable, "-c", "print(6 * 7)"],
                                  capture_output=True, text=True, timeout=60)
            assert done.stdout.strip() == "42"
    """})
    proc = run_inner(tmp_path, inner, "test_probe.py")
    assert proc.returncode == 0, output_of(proc)


# ---------------------------------------------------------------------------
# EC1 — repo-write guard
# ---------------------------------------------------------------------------

REPO_WRITE_PROBE = """
import os
from pathlib import Path

def test_leaves_a_file_behind():
    target = Path(os.environ["STAGE1_PROBE_TARGET"])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("probe", encoding="utf-8")
    assert target.exists()
"""


def _remove(path: Path, stop_at: Path) -> None:
    if path.exists():
        path.unlink()
    parent = path.parent
    while parent != stop_at and parent.exists() and not any(parent.iterdir()):
        parent.rmdir()
        parent = parent.parent


@pytest.mark.parametrize(
    "relative",
    [
        "stage1-accept-probe-{tag}.txt",
        "orchestrator_output/job_stage1_accept_probe_{tag}/workflow_manifest.json",
    ],
    ids=["untracked-file-at-repo-root", "new-job-folder-in-orchestrator_output"],
)
def test_repo_write_guard_fails_the_session_on_a_new_repo_entry(tmp_path, relative):
    """EC1: a default-tier test that leaves a new file in the repo, including a new job folder
    under the (ignored) ./orchestrator_output, fails the session and the path is named."""
    tag = uuid.uuid4().hex[:8]
    target = REPO / relative.format(tag=tag)
    stop_at = REPO / "orchestrator_output" if "orchestrator_output" in relative else REPO
    inner = make_inner_project(tmp_path, {"test_probe.py": REPO_WRITE_PROBE})
    try:
        proc = run_inner(tmp_path, inner, "test_probe.py",
                         env={"STAGE1_PROBE_TARGET": str(target)})
        out = output_of(proc)
        assert target.exists(), "the probe did not run"
        assert proc.returncode != 0, out
        reported = target.relative_to(REPO).parts
        assert any(part in out for part in reported if tag in part), (
            f"the new path is not named in the guard report:\n{out}"
        )
    finally:
        _remove(target, stop_at)


def test_repo_write_guard_ignores_files_outside_the_repo_and_removed_files(tmp_path):
    """EC1 edge: writing to tmp_path, or creating and removing a repo file, is not a leftover."""
    tag = uuid.uuid4().hex[:8]
    transient = REPO / f"stage1-accept-transient-{tag}.txt"
    inner = make_inner_project(tmp_path, {"test_probe.py": """
        import os
        from pathlib import Path

        def test_writes_to_tmp_path(tmp_path):
            (tmp_path / "out.json").write_text("{}", encoding="utf-8")
            assert (tmp_path / "out.json").exists()

        def test_cleans_up_after_itself():
            target = Path(os.environ["STAGE1_PROBE_TARGET"])
            target.write_text("probe", encoding="utf-8")
            target.unlink()
            assert not target.exists()
    """})
    try:
        proc = run_inner(tmp_path, inner, "test_probe.py",
                         env={"STAGE1_PROBE_TARGET": str(transient)})
        assert proc.returncode == 0, output_of(proc)
    finally:
        if transient.exists():
            transient.unlink()


# ---------------------------------------------------------------------------
# EC3 — --fail-on-skip and no assertion-free test
# ---------------------------------------------------------------------------

SKIP_PROBE = """
import pytest

def test_runs():
    assert True

def test_skips():
    pytest.skip("deliberate skip")

@pytest.mark.docker
def test_deselected_opt_in():
    assert True
"""


def test_fail_on_skip_turns_a_skip_into_a_failing_session_and_lists_it(tmp_path):
    """EC3: with --fail-on-skip a session with any skip exits non-zero and names the skip."""
    inner = make_inner_project(tmp_path, {"test_probe.py": SKIP_PROBE})
    with_flag = run_inner(tmp_path, inner, "test_probe.py", "--fail-on-skip")
    without_flag = run_inner(tmp_path, inner, "test_probe.py")
    assert with_flag.returncode != 0, output_of(with_flag)
    assert "test_skips" in output_of(with_flag)
    assert without_flag.returncode == 0, output_of(without_flag)


def test_fail_on_skip_catches_a_module_level_importorskip(tmp_path):
    """EC3 (R0-82): a missing package in a tier image cannot turn the tier green."""
    inner = make_inner_project(tmp_path, {"test_probe.py": """
        import pytest

        pytest.importorskip("stage1_package_that_is_not_installed")

        def test_never_reached():
            assert True
    """})
    proc = run_inner(tmp_path, inner, "test_probe.py", "--fail-on-skip")
    assert proc.returncode != 0, output_of(proc)


def test_fail_on_skip_does_not_count_deselected_opt_in_tests(tmp_path):
    """EC3 edge: deselection is not a skip, so a clean tier run with --fail-on-skip passes."""
    inner = make_inner_project(tmp_path, {"test_probe.py": """
        import pytest

        def test_runs():
            assert True

        @pytest.mark.docker
        def test_deselected_opt_in():
            assert True
    """})
    proc = run_inner(tmp_path, inner, "test_probe.py", "--fail-on-skip")
    assert proc.returncode == 0, output_of(proc)


# Calls that count as a check, besides a bare `assert`. `should_see`/`should_not_see` are the
# NiceGUI test User's assertions; any helper defined under tests/ whose body checks counts too.
_CHECK_CALLS = {"raises", "warns", "deprecated_call", "fail", "should_see", "should_not_see"}


def _call_name(node: ast.AST) -> str:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _has_check(fn: ast.AST, helpers: set[str]) -> bool:
    for node in ast.walk(fn):
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if name in _CHECK_CALLS or "assert" in name.lower() or name in helpers:
                return True
    return False


def _is_fixture(fn: ast.AST) -> bool:
    for dec in fn.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        if (isinstance(target, ast.Attribute) and target.attr == "fixture") or (
            isinstance(target, ast.Name) and target.id == "fixture"
        ):
            return True
    return False


def test_no_test_in_the_suite_is_assertion_free():
    """EC3 (R0-81): every test function under tests/ checks something — an assert, a
    pytest.raises/warns/fail, a mock or User assertion, or a tests/ helper that does."""
    trees = {}
    for path in sorted((REPO / "tests").rglob("*.py")):
        trees[path] = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    functions = [
        node
        for tree in trees.values()
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    helpers: set[str] = set()
    for _ in range(4):  # helpers that call helpers
        helpers |= {f.name for f in functions if not f.name.startswith("test") and _has_check(f, helpers)}

    offenders = []
    for path, tree in trees.items():
        if not path.name.startswith("test_"):
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name.startswith("test")
                and not _is_fixture(node)
                and not _has_check(node, helpers)
            ):
                offenders.append(f"{path.relative_to(REPO).as_posix()}:{node.lineno}::{node.name}")
    assert offenders == [], "assertion-free tests:\n" + "\n".join(offenders)
