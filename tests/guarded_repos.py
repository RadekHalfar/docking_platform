"""A throwaway git repository whose own default-tier guards watch it (`harness.guarded_repo`).

The suite's guards watch the repository the plugin lives in: `REPO` is two folders up from
`tests/suite_plugin.py`. A probe that must rewrite or truncate a tracked file therefore cannot run
against this working tree — it would redden the session that started it, and leave the owner's
checkout changed. Copying the few files a session needs into a temporary repository moves the
guards with them.

Not a test module. The logic lives here so the harness (which may not branch) only wires it.
"""

from __future__ import annotations

import shutil
import subprocess
import textwrap
from pathlib import Path
from typing import Mapping

REPO = Path(__file__).resolve().parents[1]

#: What a guarded session loads: the suite's hooks, the package they live in, and the ini that
#: names the markers. `tests/conftest.py` imports nothing else of the suite.
COPIED = ("pytest.ini", "tests/__init__.py", "tests/conftest.py", "tests/suite_plugin.py")

#: A tracked file for the probes to rewrite and truncate: the same name the ratchet reads, so a
#: probe in the guarded repository looks like the real thing.
TRACKED = {"ruff.toml": '[lint]\nselect = ["E"]\n'}

ROOT_CONFTEST = 'pytest_plugins = ["tests.conftest"]\n'


def _git(repo: Path, *args: str) -> None:
    done = subprocess.run(
        ["git", "-c", "user.name=guarded", "-c", "user.email=guarded@example.invalid",
         "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
        check=False, cwd=repo, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, (done.stdout or "") + (done.stderr or "")


def build(root: Path, files: Mapping[str, str]) -> Path:
    """Build the repository at *root* (created) and return it.

    It holds this suite's `pytest.ini`, a tracked `ruff.toml`, the `tests` package files the
    plugin needs, a root `conftest.py` that loads them, and *files* as written, all in one commit.
    """
    root = Path(root)
    (root / "tests").mkdir(parents=True, exist_ok=True)
    for relative in COPIED:
        shutil.copyfile(REPO / relative, root / relative)
    (root / "conftest.py").write_text(ROOT_CONFTEST, encoding="utf-8", newline="\n")
    for name, body in {**TRACKED, **files}.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written as given, with the indentation of the triple-quoted string it came from taken
        # off, so a probe reads in a check as it does in a module.
        path.write_text(textwrap.dedent(body), encoding="utf-8", newline="\n")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "the guarded repository")
    return root
