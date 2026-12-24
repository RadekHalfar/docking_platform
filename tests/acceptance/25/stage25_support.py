"""Shared helpers for the Stage 25 acceptance checks (not a test module).

- Inner sessions (EC1): a throwaway pytest run in a temporary folder that loads the suite's own
  `pytest.ini` and `tests/conftest.py` from this repository, in a separate process, so the guards
  are observed from outside, as Stage 1's checks observe them. A logging `docker` stub
  (`harness.stub_docker`) comes first on that session's `PATH`, so a `docker` the guard fails to
  stop runs the stub, never the real CLI.
- Guarded repositories (EC2): `harness.guarded_repo` builds a throwaway git repository whose
  default-tier guards watch that repository itself, so a probe can rewrite or truncate a tracked
  file without touching this working tree (and without reddening the outer session).
- Ratchet repositories (EC3): a throwaway git repository with hand-built `ruff.toml`,
  `.importlinter` and Python files whose suppressions are known.
- Text helpers for CI workflows, shell scripts and Markdown pages.

Tools are imported as `tools.<name>` (EC8: `tools/` is a regular package), inside the checks, so
this folder collects before the builder adds `tools/tiers.py`.
"""

from __future__ import annotations

import ast
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Iterable

REPO = Path(__file__).resolve().parents[3]

#: The image tiers and their test images, as CLAUDE.md's tier bullets and the CI jobs name them.
TIER_IMAGES = {
    "gui": "mcp-docking-ui-test",
    "chemistry": "mcp-ligand-preparer-test",
    "receptor": "mcp-protein-preparer-test",
    "real-dock": "mcp-ligand-preparer-test",
}
#: CI `tests.yml` job id of each tier.
TIER_JOBS = {"gui": "gui-tier", "chemistry": "chemistry", "receptor": "receptor-chemistry",
             "real-dock": "real-docking"}
#: The words CLAUDE.md's bullet of each tier starts with.
TIER_BULLETS = {"gui": "GUI tier", "chemistry": "Chemistry tier", "receptor": "Receptor tier",
                "real-dock": "Real dock"}
#: `tools/mutate.sh --tier` values (the real-dock tier is not a mutation tier).
MUTATION_TIERS = ("gui", "chemistry", "receptor")
BASE_TEST_IMAGE = "mcp-docking-base-test"


def tool(name: str):
    """`tools.<name>`, imported as a package module (EC8)."""
    return importlib.import_module(f"tools.{name}")


def output_of(proc: subprocess.CompletedProcess) -> str:
    return (proc.stdout or "") + "\n" + (proc.stderr or "")


# ---------------------------------------------------------------------------
# EC1: inner sessions over this repository's suite plugin
# ---------------------------------------------------------------------------

def _clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    for name in ("PYTEST_ADDOPTS", "PYTEST_CURRENT_TEST", "PLAYBOOK_RUN_ALL_SPECS"):
        env.pop(name, None)
    if extra:
        env.update(extra)
    return env


def make_inner_project(tmp_path: Path, files: dict[str, str]) -> Path:
    """A pytest project in tmp_path/inner using this repository's pytest.ini and tests.conftest."""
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
    return inner


def run_inner(tmp_path: Path, inner: Path, *args: str, timeout: float = 600) -> subprocess.CompletedProcess:
    """pytest over *inner* in its own process, a logging `docker` stub first on PATH.

    The repository-write guard is switched off here: EC1 is about sockets and processes, and
    another session writing into this working tree (the guard's documented limit) must not decide
    these checks. EC2's checks run in their own repository with that guard on."""
    from tests import harness

    stub_bin = tmp_path / "stub-bin"
    harness.stub_docker(stub_bin)
    env = _clean_env({
        "DOCKING_REPO_WRITE_GUARD": "off",
        "STAGE25_REPO_INI": str(REPO / "pytest.ini"),
        "PATH": f"{stub_bin}{os.pathsep}{os.environ.get('PATH', '')}",
    })
    env["PYTHONPATH"] = os.pathsep.join([str(REPO), *filter(None, [os.environ.get("PYTHONPATH")])])
    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider",
           "--basetemp", str(tmp_path / "basetemp"), *args]
    return subprocess.run(cmd, check=False, cwd=inner, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def guard_report(out: str) -> str:
    """The text after the "test-suite guards" section header ("" when there is none)."""
    index = out.find("test-suite guards")
    return out[index:] if index >= 0 else ""


def passed_count(out: str) -> int:
    match = re.search(r"\b(\d+) passed\b", out)
    return int(match.group(1)) if match else 0


# ---------------------------------------------------------------------------
# EC2: guarded throwaway repositories
# ---------------------------------------------------------------------------

def run_guarded(repo: Path, *args: str, timeout: float = 600) -> subprocess.CompletedProcess:
    """pytest in the repository `harness.guarded_repo` built, every guard on, with that
    repository (not this one) first on the import path, so its guards watch it."""
    env = _clean_env({"DOCKING_REPO_WRITE_GUARD": "on", "STAGE25_REPO": str(repo)})
    env["PYTHONPATH"] = str(repo)
    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider",
           "--basetemp", str(Path(repo).parent / f"{Path(repo).name}-basetemp"), *args]
    return subprocess.run(cmd, check=False, cwd=repo, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def report_lines_naming(out: str, *needles: str) -> list[str]:
    """Lines of the guard report that contain every one of *needles*."""
    return [line for line in guard_report(out).splitlines() if all(n in line for n in needles)]


# ---------------------------------------------------------------------------
# EC3: ratchet repositories
# ---------------------------------------------------------------------------

def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-c", "user.name=acceptance", "-c", "user.email=acceptance@example.invalid",
         "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
        check=False, cwd=repo, capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout.strip()


def commit(repo: Path, files: dict[str, str], message: str, delete: Iterable[str] = ()) -> str:
    for name, body in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8", newline="\n")
    for name in delete:
        (repo / name).unlink()
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def ratchet(repo: Path, *args: str) -> subprocess.CompletedProcess:
    """`python3 tools/ratchet.py <args>` (its documented command line) in *repo*."""
    return subprocess.run([sys.executable, str(REPO / "tools" / "ratchet.py"), *args], check=False,
                          cwd=repo, capture_output=True, text=True, encoding="utf-8", timeout=300)


def normalised(text: str) -> str:
    """Lower case, with `-`, `_`, `:`, `.`, `[`, `]`, `=` and quotes read as spaces, so
    `type: ignore`, `type_ignore` and `type-ignore` all read `type ignore`."""
    return re.sub(r"\s+", " ", re.sub(r"[-_:.\[\]=\"'`]", " ", text.lower()))


def new_lines(after: str, before: str) -> list[str]:
    """Lines of *after* that *before* does not print."""
    seen = set(before.splitlines())
    return [line for line in after.splitlines() if line not in seen]


# ---------------------------------------------------------------------------
# Text: workflows, shell scripts, Markdown
# ---------------------------------------------------------------------------

def read(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")


def workflow_jobs(name: str) -> dict[str, dict]:
    import yaml

    workflow = yaml.safe_load(read(f".github/workflows/{name}"))
    return workflow.get("jobs") or {}


def job_runs(job: dict) -> list[str]:
    return [str(step.get("run", "")) for step in job.get("steps", []) or []]


def logical_lines(text: str) -> list[str]:
    """Non-comment lines with `\\` continuations joined."""
    text = re.sub(r"\\\r?\n", " ", text)
    return [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]


def pip_install_commands(text: str) -> list[str]:
    """Every `pip install ...` command in a shell script or a `run:` block."""
    commands = []
    for line in logical_lines(text):
        for command in re.split(r"&&|;|\|\|", line):
            if re.search(r"\bpip3?\s+install\b", command):
                commands.append(command.strip())
    return commands


def path_tokens(text: str) -> list[str]:
    """The `tests/...` path tokens of a command, quotes and backticks stripped."""
    return [t.rstrip("/") for t in re.findall(r"(?<![\w/.-])tests/[\w./*-]+", text)]


def expanded(paths: Iterable[str]) -> set[str]:
    """*paths* with globs expanded against the repository (POSIX, no trailing slash)."""
    found: set[str] = set()
    for raw in paths:
        path = str(raw).replace("\\", "/").rstrip("/")
        if path.startswith("./"):
            path = path[2:]
        if any(ch in path for ch in "*?["):
            matches = sorted(p.relative_to(REPO).as_posix() for p in REPO.glob(path))
            found.update(matches or [path])
        else:
            found.add(path)
    return found


def docker_calls(log: Path) -> list[dict]:
    """The stub's log: one `{"argv": [...], "cwd": "..."}` per `docker` invocation."""
    if not Path(log).exists():
        return []
    return [json.loads(line) for line in Path(log).read_text(encoding="utf-8").splitlines() if line.strip()]


def without_excludes(argv: list[str]) -> str:
    """The call's arguments as one text, every `--exclude=...` / `--exclude ...` operand removed."""
    text = " ".join(argv)
    return re.sub(r"--exclude(?:=|\s+)\S+", " ", text)


# --- Markdown anchors --------------------------------------------------------

_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")


def outside_fences(text: str) -> list[str]:
    lines, fence = [], None
    for line in text.splitlines():
        match = _FENCE.match(line)
        if match:
            marker = match.group(1)[0] * 3
            if fence is None:
                fence = marker
                continue
            if line.strip().startswith(fence):
                fence = None
                continue
        if fence is None:
            lines.append(line)
    return lines


def slug(heading: str) -> str:
    """GitHub's heading anchor: rendered text, lower case, punctuation dropped, spaces to `-`."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    text = text.replace("`", "").replace("*", "").strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors_of(path: Path) -> set[str]:
    seen: dict[str, int] = {}
    found: set[str] = set()
    for line in outside_fences(path.read_text(encoding="utf-8")):
        match = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if match:
            base = slug(match.group(2))
            count = seen.get(base, 0)
            seen[base] = count + 1
            found.add(base if count == 0 else f"{base}-{count}")
        found.update(re.findall(r"<a\s+(?:id|name)=[\"']([^\"']+)[\"']", line))
    return found


def headings_of(path: Path) -> list[str]:
    return [line for line in outside_fences(path.read_text(encoding="utf-8")) if re.match(r"^#{1,6}\s", line)]


def anchor_links(path: Path) -> list[tuple[str, str]]:
    """`(target file or "", anchor)` of every `](target#anchor)` link outside code."""
    links = []
    for line in outside_fences(path.read_text(encoding="utf-8")):
        line = re.sub(r"`[^`]*`", "", line)
        for target, anchor in re.findall(r"\]\(<?([^)\s#>]*)#([^)\s>]+)>?(?:\s+\"[^\"]*\")?\)", line):
            links.append((target, anchor))
    return links


def tracked(pattern: str) -> list[Path]:
    proc = subprocess.run(["git", "ls-files", "--", pattern], cwd=REPO, capture_output=True, text=True,
                          check=False, timeout=120)
    assert proc.returncode == 0, proc.stderr
    return [REPO / name for name in proc.stdout.split() if (REPO / name).is_file()]


def section(text: str, heading: str) -> str:
    """The body of the `## <heading>` section, up to the next `## ` ("" when missing)."""
    match = re.search(rf"^## {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return match.group(1) if match else ""


# --- Python source -----------------------------------------------------------

def parse(relative: str) -> ast.Module:
    return ast.parse(read(relative), filename=relative)


def string_constants(tree: ast.AST) -> list[str]:
    """String constants of *tree* other than docstrings (bare expression statements)."""
    docstrings = {id(node.value) for node in ast.walk(tree)
                  if isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None), ast.Constant)}
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings]
