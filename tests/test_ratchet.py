"""tools/ratchet.py: the ruff baseline and the import-linter exceptions may only shrink."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "ratchet.py"

RUFF = """\
[lint]
select = ["F"]

[lint.per-file-ignores]
"a.py" = ["F401", "F841"]
"""

LINTER = """\
[importlinter:contract:x]
ignore_imports =
    # finding 1
    a.b -> c.d
"""


def _load():
    spec = importlib.util.spec_from_file_location("ratchet_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ratchet = _load()


def _git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / "ruff.toml").write_text(RUFF, encoding="utf-8")
    (tmp_path / ".importlinter").write_text(LINTER, encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def _run(repo, *args, stdin=None):
    return subprocess.run([sys.executable, str(TOOL), *args], cwd=repo, input=stdin,
                          capture_output=True, text=True)


class TestCounting:
    def test_ruff_pairs_are_file_rule_pairs(self):
        assert ratchet.count_ruff_pairs(RUFF) == 2

    def test_import_ignores_skip_comment_lines(self):
        assert ratchet.count_import_ignores(LINTER) == 1

    def test_a_missing_file_counts_zero(self):
        assert ratchet.count_ruff_pairs(None) == 0
        assert ratchet.count_import_ignores(None) == 0

    def test_count_prints_both(self, repo):
        out = _run(repo, "count")
        assert out.stdout.strip() == "ruff_baseline=2 importlinter_ignores=1"


class TestCheck:
    def test_growth_fails_and_names_the_count(self, repo):
        (repo / ".importlinter").write_text(LINTER + "    e.f -> g.h\n", encoding="utf-8")
        _git(repo, "commit", "-qam", "grow")
        out = _run(repo, "check", "--base", "HEAD~1")
        assert out.returncode == 1
        assert "importlinter_ignores grew from 1 to 2" in out.stdout + out.stderr

    def test_the_working_tree_is_not_what_is_checked(self, repo):
        """CI checks commits; an uncommitted edit does not count."""
        (repo / "ruff.toml").write_text(RUFF.replace('"F841"]', '"F841", "E711"]'), encoding="utf-8")
        assert _run(repo, "check", "--base", "HEAD").returncode == 0

    def test_a_base_without_the_file_has_no_baseline_to_grow(self, tmp_path):
        """The push that introduces ruff.toml compares against a base that has none."""
        _git(tmp_path, "init", "-q")
        (tmp_path / ".importlinter").write_text(LINTER, encoding="utf-8")
        _git(tmp_path, "add", "-A")
        _git(tmp_path, "commit", "-q", "-m", "before the baseline")
        (tmp_path / "ruff.toml").write_text(RUFF, encoding="utf-8")
        _git(tmp_path, "add", "-A")
        _git(tmp_path, "commit", "-q", "-m", "introduce the baseline")
        out = _run(tmp_path, "check", "--base", "HEAD~1")
        assert out.returncode == 0, out.stdout + out.stderr
        assert "ruff_baseline: no ruff.toml at the base -> 2" in out.stdout

    def test_an_unknown_base_is_an_error(self, repo):
        assert _run(repo, "check", "--base", "nope").returncode == 2


class TestBaseline:
    def _report(self, repo, pairs):
        return json.dumps([{"filename": str(repo / f), "code": c} for f, c in pairs])

    def test_shrinking_rewrites_only_the_table(self, repo):
        out = _run(repo, "baseline", stdin=self._report(repo, [("a.py", "F401")]))
        assert out.returncode == 0, out.stderr
        text = (repo / "ruff.toml").read_text(encoding="utf-8")
        assert '"a.py" = ["F401"]' in text
        assert 'select = ["F"]' in text

    def test_growth_is_refused_without_initial(self, repo):
        out = _run(repo, "baseline", stdin=self._report(repo, [("b.py", "F401")]))
        assert out.returncode == 1
        assert "b.py: F401" in out.stderr
        assert (repo / "ruff.toml").read_text(encoding="utf-8") == RUFF

    def test_an_empty_report_does_not_empty_a_table(self, repo):
        """ruff run with the table switched on reports nothing for the baselined pairs; taking
        that as "every violation is fixed" would empty the table and redden lint (R12-3)."""
        out = _run(repo, "baseline", stdin="[]")
        assert out.returncode == 1
        assert "per-file-ignores" in out.stderr
        assert (repo / "ruff.toml").read_text(encoding="utf-8") == RUFF

    def test_initial_may_write_an_empty_table(self, repo):
        out = _run(repo, "baseline", "--initial", stdin="[]")
        assert out.returncode == 0, out.stderr
        assert ratchet.count_ruff_pairs((repo / "ruff.toml").read_text(encoding="utf-8")) == 0

    def test_a_comment_naming_the_table_is_not_the_table(self):
        text = "# the baseline is [lint.per-file-ignores] below\n[lint]\nselect = []\n\n" + RUFF.split("\n\n", 1)[1]
        out = ratchet.replace_table(text, ratchet.render_table({"x.py": {"F401"}}))
        assert out.startswith("# the baseline is [lint.per-file-ignores] below\n[lint]")
        assert ratchet.count_ruff_pairs(out) == 1
