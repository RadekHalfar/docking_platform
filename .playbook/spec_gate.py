"""Playbook spec gate: a pytest plugin, loaded by the root conftest.py.

Spec tests of a stage that has not started are skipped: a test under <independent dir>/<id>/
(dirs from `independent_dirs` in .playbook/config) runs only once the tag stage-<id>-start
exists. Planned-ahead and batched stages commit their spec tests before they are built; without
this gate they would turn the suite red early (ADR 0016).

- PLAYBOOK_RUN_ALL_SPECS=1 runs every spec test (e.g. to see a new stage's tests fail first).
- Missing tags would skip a running stage's spec tests silently, so they are an error instead:
  a shallow clone, and a stage whose commits carry the footer `Stage: <id>` (code commits get it
  only after approval) without a stage-<id>-start tag (a clone without tags). In CI, check out
  with full history and tags (actions/checkout: fetch-depth: 0).
- Outside a git work tree (an exported copy) nothing is skipped.

It also lints the spec-test harness (`harness_dir` in .playbook/config, default tests/harness):
the harness holds construction and fixtures only (rule P-1.10), so a run is refused while it
contains an assertion, a branch (if, conditional expression, match, while, except handler,
comprehension filter) or patching (monkeypatch, setattr, delattr, mock.patch). A line that
needs one keeps it with a trailing `# harness-ok: <reason>`; the close report lists those lines
and the reviewer judges each reason. PLAYBOOK_RUN_ALL_SPECS does not turn the lint off.

This file belongs to the playbook template; change it there, not per project.
"""

import ast
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DIRS = ["tests/acceptance", "tests/characterization", "tests/contract", "evals"]


DEFAULT_HARNESS = "tests/harness"


def _config():
    """key=value lines of .playbook/config, read as the playbook hooks read them."""
    config = ROOT / ".playbook" / "config"
    values = {}
    if config.is_file():
        for line in config.read_text(encoding="utf-8").splitlines():
            key, _, value = line.strip().partition("=")
            if value.strip():
                values[key] = value.strip()
    return values


def _spec_dirs():
    """The spec folders (independent_dirs, plus the v2.3 key acceptance_dir)."""
    values = _config()
    dirs = values["independent_dirs"].split() if "independent_dirs" in values else DEFAULT_DIRS
    legacy = [values["acceptance_dir"]] if "acceptance_dir" in values else []
    return [Path(d.strip("/")).parts for d in legacy + dirs]


_PATCHERS = {"monkeypatch": "monkeypatch", "setattr": "setattr", "delattr": "delattr"}


def _harness_findings(path, rel):
    """'<rel>:<line>: <construct>' for each construct the harness may not hold (P-1.10)."""
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as e:
        return [f"{rel}:{e.lineno}: does not parse ({e.msg})"]
    found = []

    def flag(node, what):
        line = lines[node.lineno - 1] if node.lineno <= len(lines) else ""
        _, marked, reason = line.partition("# harness-ok:")
        if marked and reason.strip():
            return
        found.append(
            f"{rel}:{node.lineno}: {what}" + (" (harness-ok needs a reason)" if marked else "")
        )

    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            flag(node, "assert")
        elif isinstance(node, ast.If):
            flag(node, "if")
        elif isinstance(node, ast.IfExp):
            flag(node, "conditional expression")
        elif isinstance(node, ast.Match):
            flag(node, "match")
        elif isinstance(node, ast.While):
            flag(node, "while")
        elif isinstance(node, ast.ExceptHandler):
            flag(node, "except")
        elif isinstance(node, ast.comprehension) and node.ifs:
            flag(node.ifs[0], "comprehension filter")
        elif isinstance(node, ast.Name) and node.id in _PATCHERS:
            flag(node, _PATCHERS[node.id])
        elif isinstance(node, ast.arg) and node.arg in _PATCHERS:
            flag(node, _PATCHERS[node.arg])
        elif (
            isinstance(node, ast.Attribute)
            and node.attr == "patch"
            and isinstance(node.value, ast.Name)
            and node.value.id == "mock"
        ) or (
            isinstance(node, ast.ImportFrom)
            and (node.module or "").endswith("mock")
            and any(a.name == "patch" for a in node.names)
        ):
            flag(node, "mock.patch")
    return sorted(set(found), key=lambda f: (f.split(":")[0], int(f.split(":")[1])))


def _lint_harness():
    """Refuse the run while the harness holds assertions, branches or patching (P-1.10)."""
    harness = ROOT / _config().get("harness_dir", DEFAULT_HARNESS).strip("/")
    if not harness.is_dir():
        return
    found = []
    for path in sorted(harness.rglob("*.py")):
        found += _harness_findings(path, path.relative_to(ROOT).as_posix())
    if found:
        raise pytest.UsageError(
            "playbook harness lint: the spec-test harness holds construction and fixtures only "
            "(rule P-1.10): no assertions, no branching, no patching. Move the logic into the code "
            "or into the test, or keep a line with a trailing '# harness-ok: <reason>' (listed in "
            "the close report):\n  " + "\n  ".join(found)
        )


def _git(*args):
    try:
        done = subprocess.run(
            ["git", "-C", str(ROOT), *args], check=False, capture_output=True, text=True
        )
    except OSError:
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _started_stages():
    """Ids with a stage-<id>-start tag, or None when this is not a git work tree."""
    shallow = _git("rev-parse", "--is-shallow-repository")
    if shallow is None:
        return None
    if shallow == "true":
        raise pytest.UsageError(
            "playbook spec gate: shallow clone, so the stage-<id>-start tags are missing and every "
            "spec test would be skipped. Fetch full history (actions/checkout: fetch-depth: 0; "
            "locally: git fetch --unshallow --tags), or set PLAYBOOK_RUN_ALL_SPECS=1."
        )
    tags = _git("tag", "-l", "stage-*-start")
    if tags is None:
        raise pytest.UsageError(
            "playbook spec gate: `git tag` failed, so it cannot tell which stages "
            "have started. Set PLAYBOOK_RUN_ALL_SPECS=1 to run every spec test."
        )
    return {t[len("stage-") : -len("-start")] for t in tags.split()}


def _built_stages():
    """Ids named by a `Stage: <id>` footer in history: stages whose code has been committed."""
    out = _git("log", "--format=%(trailers:key=Stage,valueonly)") or ""
    return {line.strip() for line in out.splitlines() if line.strip()}


def _stage_of(path, spec_dirs):
    try:
        parts = Path(path).resolve().relative_to(ROOT).parts
    except ValueError:
        return None
    for d in spec_dirs:
        if len(parts) > len(d) + 1 and parts[: len(d)] == d:
            return parts[len(d)]
    return None


def pytest_collection_modifyitems(config, items):
    _lint_harness()
    if os.environ.get("PLAYBOOK_RUN_ALL_SPECS") == "1":
        return
    spec_dirs = _spec_dirs()
    gated = [(item, _stage_of(item.path, spec_dirs)) for item in items]
    gated = [(item, stage) for item, stage in gated if stage]
    if not gated:
        return
    started = _started_stages()
    if started is None:
        return
    untagged = sorted({stage for _, stage in gated if stage not in started} & _built_stages())
    if untagged:
        raise pytest.UsageError(
            "playbook spec gate: stage tags missing: commits carry `Stage: "
            + "`, `Stage: ".join(untagged)
            + "` but there is no "
            + ", ".join(f"stage-{s}-start" for s in untagged)
            + " tag, so those stages' spec tests "
            "would be skipped silently. Fetch the tags (git fetch --tags; in CI, actions/checkout "
            "with fetch-depth: 0), or set PLAYBOOK_RUN_ALL_SPECS=1."
        )
    for item, stage in gated:
        if stage not in started:
            item.add_marker(
                pytest.mark.skip(
                    reason=f"stage {stage} has not started (no stage-{stage}-start tag); "
                    "PLAYBOOK_RUN_ALL_SPECS=1 runs it"
                )
            )
