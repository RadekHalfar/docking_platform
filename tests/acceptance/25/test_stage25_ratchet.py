"""Stage 25, EC3: `tools/ratchet.py check --base <ref>` sees every suppression kind and compares
sets, not totals; `count` keeps its first two keys.

Each check runs the ratchet's documented command line (`python3 tools/ratchet.py ...`) inside a
throwaway git repository whose `ruff.toml`, `.importlinter` and Python files hold known
suppressions. "Names the kind" is read from the lines the failing run prints that a run with no
change against the same base does not print (so a summary line every run prints cannot satisfy
it), with `-`, `_`, `:`, `.` and quotes read as spaces (`stage25_support.normalised`).

    python3 -m pytest tests/acceptance/25/test_stage25_ratchet.py -p no:cacheprovider
"""

from __future__ import annotations

import re

import pytest
from stage25_support import commit, git, new_lines, normalised, output_of, ratchet

pytestmark = pytest.mark.acceptance

RUFF_TOML = """\
[lint]
select = ["E4", "E7", "E9", "F", "B", "I"]

[lint.per-file-ignores]
"pkg/a.py" = ["F401", "E711"]
"pkg/b.py" = ["B006"]
"""

FORBIDDEN_CONTRACT = """
[importlinter:contract:forbidden]
name = No requests in the core
type = forbidden
source_modules =
    pkg.core
forbidden_modules =
    requests
"""

IMPORTLINTER = """\
[importlinter]
root_packages =
    pkg

[importlinter:contract:layers]
name = Layers
type = layers
layers =
    pkg.top
    pkg.bottom
ignore_imports =
    pkg.bottom.a -> pkg.top.b
    pkg.bottom.c -> pkg.top.d
""" + FORBIDDEN_CONTRACT

A_PY = '''\
"""Module a."""
import json  # noqa: F401

VALUE = 1
'''

B_PY = '''\
"""Module b."""


def double(x):
    return x * 2
'''

C_PY = '''\
"""Module c."""
from typing import Any


def first(items: Any) -> Any:
    return items[0]
'''

BASE_FILES = {
    "ruff.toml": RUFF_TOML,
    ".importlinter": IMPORTLINTER,
    "pkg/__init__.py": "",
    "pkg/a.py": A_PY,
    "pkg/b.py": B_PY,
    "pkg/c.py": C_PY,
    "README.md": "ratchet fixture\n",
}


@pytest.fixture
def repo(tmp_path):
    """`(repository, base commit, what `check` prints at the base with no change)`."""
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    base = commit(root, BASE_FILES, "base")
    unchanged = ratchet(root, "check", "--base", base)
    assert unchanged.returncode == 0, output_of(unchanged)
    return root, base, output_of(unchanged)


# change id -> (files rewritten, files deleted, words one of which names the kind)
GROWTHS = {
    "new-noqa-in-a-file": (
        {"pkg/b.py": B_PY.replace('"""Module b."""\n', '"""Module b."""\nimport os  # noqa: F401\n')},
        (), ("noqa",)),
    "new-code-on-an-existing-noqa": (
        {"pkg/a.py": A_PY.replace("# noqa: F401", "# noqa: F401, E501")}, (), ("noqa",)),
    "new-type-ignore": (
        {"pkg/c.py": C_PY.replace("return items[0]", "return items[0]  # type: ignore[index]")},
        (), ("type ignore",)),
    "new-lint-ignore": (
        {"ruff.toml": RUFF_TOML.replace("[lint]\n", '[lint]\nignore = ["E501"]\n', 1)}, (), ("ignore",)),
    "new-lint-extend-ignore": (
        {"ruff.toml": RUFF_TOML.replace("[lint]\n", '[lint]\nextend-ignore = ["E501"]\n', 1)},
        (), ("extend ignore",)),
    "new-exclude": (
        {"ruff.toml": 'exclude = ["pkg/c.py"]\n\n' + RUFF_TOML}, (), ("exclude",)),
    "new-extend-exclude": (
        {"ruff.toml": 'extend-exclude = ["pkg/c.py"]\n\n' + RUFF_TOML}, (), ("extend exclude",)),
    "rule-family-removed-from-select": (
        {"ruff.toml": RUFF_TOML.replace('"F", "B", "I"', '"F", "I"')}, (), ("select",)),
    "ruff-toml-deleted": ({}, ("ruff.toml",), ("ruff toml", "ruff baseline")),
    "importlinter-deleted": ({}, (".importlinter",), ("importlinter",)),
    "one-line-ignore-imports": (
        {".importlinter": IMPORTLINTER.replace(
            "forbidden_modules =\n    requests\n",
            "forbidden_modules =\n    requests\nignore_imports = pkg.core.client -> requests\n")},
        (), ("ignore imports", "importlinter ignores")),
    "allow-indirect-imports-turned-on": (
        {".importlinter": IMPORTLINTER.replace(
            "forbidden_modules =\n    requests\n",
            "forbidden_modules =\n    requests\nallow_indirect_imports = True\n")},
        (), ("allow indirect imports",)),
    "contract-removed": (
        {".importlinter": IMPORTLINTER.replace(FORBIDDEN_CONTRACT, "")}, (), ("contract",)),
    "file-rule-pair-swapped": (
        {"ruff.toml": RUFF_TOML.replace('"pkg/b.py" = ["B006"]', '"pkg/b.py" = ["F841"]')},
        (), ("ruff baseline", "per file ignores")),
}


@pytest.mark.parametrize("change", list(GROWTHS))
def test_check_exits_1_and_names_the_kind_that_grew(repo, change):
    """EC3: "`tools/ratchet.py check --base <ref>` exits 1 and names the kind for each of these
    changes against the base" (the swapped pair keeps every total the same; the set grew)."""
    root, base, unchanged = repo
    files, deleted, kind_words = GROWTHS[change]
    commit(root, files, change, delete=deleted)

    proc = ratchet(root, "check", "--base", base)

    out = output_of(proc)
    assert proc.returncode == 1, out
    reported = [normalised(line) for line in new_lines(out, unchanged)]
    assert any(word in line for line in reported for word in kind_words), (
        f"no new line names {' or '.join(kind_words)!r}:\n{out}")


SHRINKS = {
    "noqa-removed": {"pkg/a.py": A_PY.replace("import json  # noqa: F401\n", "")},
    "per-file-pair-removed": {"ruff.toml": RUFF_TOML.replace('"pkg/b.py" = ["B006"]\n', "")},
    "ignore-imports-line-removed": {".importlinter": IMPORTLINTER.replace("    pkg.bottom.c -> pkg.top.d\n", "")},
    "rule-family-added-to-select": {"ruff.toml": RUFF_TOML.replace('"I"]', '"I", "UP"]')},
}

UNRELATED = {
    "readme-edited": {"README.md": "ratchet fixture, edited\n"},
    "code-added-above-an-existing-noqa": {"pkg/a.py": A_PY.replace('"""Module a."""\n',
                                                                   '"""Module a."""\nimport os\n\nPATH = os.sep\n')},
    "new-module-without-suppressions": {"pkg/d.py": '"""Module d."""\n\nLIMIT = 3\n'},
}


@pytest.mark.parametrize("change", [*SHRINKS, *UNRELATED])
def test_a_shrink_or_an_unrelated_change_exits_0(repo, change):
    """EC3: "A shrink or an unrelated change exits 0" (moving an existing `# noqa` down a file
    is not a new suppression)."""
    root, base, _unchanged = repo
    commit(root, {**SHRINKS, **UNRELATED}[change], change)

    proc = ratchet(root, "check", "--base", base)

    assert proc.returncode == 0, output_of(proc)


def test_an_unknown_base_ref_exits_2(repo):
    """Public interface: "2 for an unknown ref"."""
    root, _base, _unchanged = repo

    proc = ratchet(root, "check", "--base", "no-such-ref-stage25")

    assert proc.returncode == 2, output_of(proc)


def test_count_keeps_its_first_two_keys_adjacent_and_in_order(repo):
    """EC3: "`count`'s first two keys stay `ruff_baseline=N importlinter_ignores=N`, adjacent and
    in that order; new keys follow them" — with this fixture's 3 pairs and 2 ignore lines."""
    root, _base, _unchanged = repo

    proc = ratchet(root, "count")

    assert proc.returncode == 0, output_of(proc)
    pairs = re.findall(r"(\S+?)=(\d+)", proc.stdout)
    assert pairs[:2] == [("ruff_baseline", "3"), ("importlinter_ignores", "2")], proc.stdout
    assert re.search(r"ruff_baseline=3\s+importlinter_ignores=2", proc.stdout), proc.stdout
