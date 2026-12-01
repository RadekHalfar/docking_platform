"""Stage 1 acceptance: the "Smaller fixes" exit criterion (EC12).

R0-42 (retry behaviour), R0-84 (installer dry-run, .coveragerc, warnings), and the README,
CLAUDE.md and GLOSSARY updates.
"""

from __future__ import annotations

import ast
import configparser
import io
import re
from unittest import mock

import pytest
import urllib3
import yaml
from stage1_support import REPO
from urllib3.connectionpool import HTTPConnectionPool
from urllib3.exceptions import NewConnectionError

pytestmark = pytest.mark.acceptance


# ---------------------------------------------------------------------------
# R0-84 — installer dry-run, .coveragerc, warnings
# ---------------------------------------------------------------------------

def test_installer_build_runs_each_binary_with_dry_run_before_upload():
    """EC12: in every OS leg the built binary runs with --dry-run before the artifact upload."""
    workflow = yaml.safe_load((REPO / ".github/workflows/build-installer.yml").read_text(encoding="utf-8"))
    job = workflow["jobs"]["build"]
    oses = set(job["strategy"]["matrix"]["os"])
    assert {"ubuntu-latest", "windows-latest", "macos-latest"} <= oses
    steps = job["steps"]
    dry = [i for i, s in enumerate(steps)
           if "--dry-run" in str(s.get("run", "")) and "docking-platform-installer" in str(s.get("run", ""))]
    upload = [i for i, s in enumerate(steps) if "upload-artifact" in str(s.get("uses", ""))]
    assert dry and upload, steps
    assert max(dry) < min(upload)
    # Unconditional, or one conditional step per OS: together they cover every leg.
    conditions = [str(steps[i].get("if", "")) for i in dry]
    if all(conditions):
        for os_name in ("ubuntu", "windows", "macos"):
            assert any(os_name in c for c in conditions), (os_name, conditions)


def test_coveragerc_exists_and_pytest_ini_has_no_disable_warnings():
    """EC12: coverage settings live where coverage.py reads them; warnings are shown."""
    coverage = configparser.ConfigParser()
    assert coverage.read(REPO / ".coveragerc", encoding="utf-8")
    assert {"run", "report"} & set(coverage.sections())
    ini = configparser.ConfigParser()
    ini.read(REPO / "pytest.ini", encoding="utf-8")
    assert "--disable-warnings" not in ini.get("pytest", "addopts", fallback="")
    assert not [s for s in ini.sections() if s.startswith("coverage:")]


# ---------------------------------------------------------------------------
# R0-42 — retry behaviour of the two sessions (no socket: _make_request is replaced)
# ---------------------------------------------------------------------------

def _drive(session, script):
    """Send one POST through urllib3's real retry loop; each attempt takes the next step of
    `script` ("refused" = connection refused, an int = that HTTP status)."""
    attempts = []

    def fake_make_request(self, conn, method, url, *args, **kwargs):
        attempts.append(method)
        step = script[len(attempts) - 1]
        if step == "refused":
            raise NewConnectionError(conn, "connection refused")
        return urllib3.HTTPResponse(
            body=io.BytesIO(b"{}"), status=step, preload_content=False,
            request_method=method, headers={"Content-Type": "application/json"},
        )

    with mock.patch.object(HTTPConnectionPool, "_make_request", fake_make_request):
        response = session.post("http://127.0.0.1:9/api", json={}, timeout=5)
    return response.status_code, len(attempts)


@pytest.fixture
def sessions():
    from common.http_retry import build_llm_retry_session, build_mcp_retry_session

    return build_llm_retry_session, build_mcp_retry_session


def test_llm_session_allowed_methods_contain_post(sessions):
    build_llm, _ = sessions
    retry = build_llm().get_adapter("http://example.invalid").max_retries
    assert "POST" in retry.allowed_methods


@pytest.mark.parametrize(
    "script, expected",
    [(["refused", 200], (200, 2)), ([503, 200], (200, 2)), ([400, 200], (400, 1))],
    ids=["connect-error-retried", "503-retried", "400-not-retried"],
)
def test_llm_session_retries_a_post_on_transient_failures_only(sessions, script, expected):
    """EC12 (R0-42): the LLM session retries a POST after a refused connection or a 503."""
    build_llm, _ = sessions
    assert _drive(build_llm(backoff_factor=0), script) == expected


@pytest.mark.parametrize(
    "script, expected",
    [(["refused", 200], (200, 2)), ([503, 200], (503, 1))],
    ids=["connect-error-retried", "503-not-retried"],
)
def test_mcp_session_retries_only_requests_that_never_reached_the_server(sessions, script, expected):
    """EC12 (R0-42): a tool call is retried after a refused connection, never after a response."""
    _, build_mcp = sessions
    assert _drive(build_mcp(backoff_factor=0), script) == expected


def test_http_retry_tests_drive_the_retry_loop_for_each_session():
    """EC12: tests/test_http_retry.py has, for each session builder, a test that goes through
    urllib3's retry loop by replacing `HTTPConnectionPool._make_request` (directly or through a
    helper in that file)."""
    tree = ast.parse((REPO / "tests/test_http_retry.py").read_text(encoding="utf-8"))
    functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    drivers = {f.name for f in functions if "_make_request" in ast.unparse(f)}
    for _ in range(3):
        drivers |= {f.name for f in functions
                    if any(isinstance(c, ast.Call) and getattr(c.func, "id", getattr(c.func, "attr", "")) in drivers
                           for c in ast.walk(f))}
    tests = [f for f in functions if f.name.startswith("test") and f.name in drivers]
    for builder in ("build_llm_retry_session", "build_mcp_retry_session"):
        assert any(builder in ast.unparse(t) for t in tests), f"no retry-loop test for {builder}"


# ---------------------------------------------------------------------------
# README, CLAUDE.md, GLOSSARY
# ---------------------------------------------------------------------------

def _top_level_packages() -> list[str]:
    return sorted(p.parent.name for p in REPO.glob("*/__init__.py") if p.parent.name != "tests")


def test_readme_module_tree_lists_every_top_level_package_and_tools_and_no_test_count():
    text = (REPO / "README.md").read_text(encoding="utf-8")
    for name in [*_top_level_packages(), "tools", "tests"]:
        assert re.search(rf"(^|[\s│├└─`|]){re.escape(name)}/", text, re.MULTILINE), f"{name}/ missing from the tree"
    counts = re.findall(r"\b\d[\d,]*\s+(?:tests?|passed|test cases)\b", text, re.IGNORECASE)
    assert not counts, counts


def _section(text: str, heading: str) -> str:
    m = re.search(rf"^##\s+{heading}\s*$(.*?)(?=^##\s|\Z)", text, re.MULTILINE | re.DOTALL)
    assert m, f"no `## {heading}` section"
    return m.group(1)


def test_claude_md_commands_name_the_opt_in_tiers_and_the_harness_cli():
    commands = _section((REPO / "CLAUDE.md").read_text(encoding="utf-8"), "Commands")
    for tier in ("integration", "validation", "docker", "image"):
        assert re.search(rf"-m\s+[\"']?{tier}\b", commands), tier
    assert "tools/stack_harness.py" in commands


def test_glossary_defines_throwaway_stack():
    text = (REPO / "GLOSSARY.md").read_text(encoding="utf-8")
    m = re.search(r"^\*\*Throwaway stack\*\*:\s*\n(.+)", text, re.MULTILINE)
    assert m and m.group(1).strip(), "GLOSSARY.md has no `**Throwaway stack**:` entry"
