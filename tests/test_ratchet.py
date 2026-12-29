"""tools/ratchet.py: the ruff baseline and the import-linter exceptions may only shrink."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tools import ratchet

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
        assert out.stdout.split()[:2] == ["ruff_baseline=2", "importlinter_ignores=1"]

    def test_count_reports_every_kind_check_compares(self, repo):
        """`count` is the quick local reading of what `check` enforces, so a kind only `check`
        knows is a counter nobody can see without a base ref."""
        out = _run(repo, "count")

        printed = {pair.split("=")[0] for pair in out.stdout.split()}
        assert printed == {*ratchet.GROWTH_KINDS, *ratchet.LOSS_KINDS}, out.stdout

    def test_count_sees_an_inline_suppression_of_the_working_tree(self, repo):
        """The counter that CI broke on: a `# noqa` added to a file, with no commit and no base
        ref to compare against."""
        (repo / "b.py").write_text("import os  # noqa: F401\n", encoding="utf-8")
        _git(repo, "add", "-A")

        out = _run(repo, "count")

        assert "noqa=1" in out.stdout.split(), out.stdout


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
        that as "every violation is fixed" would empty the table and redden lint."""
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
class TestSuppressionSets:
    def test_another_noqa_with_a_code_the_file_already_uses_is_a_new_suppression(self):
        before = ratchet.comment_suppressions({"pkg/a.py": "import json  # noqa: F401\n"})
        after = ratchet.comment_suppressions(
            {"pkg/a.py": "import json  # noqa: F401\nimport os  # noqa: F401\n"})

        assert after["noqa"] - before["noqa"] == {"pkg/a.py:F401 (2)"}

    @pytest.mark.parametrize("source, kind", [
        ("# ruff: noqa\nimport os\n", "noqa"),
        ("# flake8: noqa\nimport os\n", "noqa"),
        ("# ruff: noqa: F401\nimport os\n", "noqa"),
        ("# type: ignore\nimport os\n", "type_ignore"),
        ("# mypy: ignore-errors\nimport os\n", "type_ignore"),
    ])
    def test_a_file_level_suppression_on_its_own_line_counts_for_the_whole_file(self, source, kind):
        found = ratchet.comment_suppressions({"pkg/a.py": source})

        assert found[kind] == {"pkg/a.py:<file>"}

    def test_a_type_ignore_line_after_code_is_prose_not_a_file_suppression(self):
        found = ratchet.comment_suppressions({"pkg/a.py": "import os\n# type: ignore\n"})

        assert found["type_ignore"] == set()

    def test_the_other_ruff_tables_that_suppress_are_read(self):
        text = """\
[lint]
exclude = ["gen"]

[lint.extend-per-file-ignores]
"b.py" = ["E501"]
"""
        found = ratchet.ruff_suppressions(text)

        assert found["lint_exclude"] == {"gen"}
        assert found["extend_per_file_ignores"] == {"b.py:E501"}

    def test_a_missing_file_reads_as_no_suppressions(self):
        for reader in (ratchet.ruff_suppressions, ratchet.linter_suppressions):
            assert {kind: found for kind, found in reader(None).items() if found} == {}

    def test_a_ruff_toml_without_a_lint_table_still_reads(self):
        found = ratchet.ruff_suppressions('exclude = ["vendor"]\n')

        assert found["exclude"] == {"vendor"}
        assert found["select"] == set() and found["ruff_baseline"] == set()

    def test_a_contract_without_exceptions_holds_none_and_still_counts(self):
        found = ratchet.linter_suppressions("[importlinter:contract:layers]\nname = Layers\n")

        assert found["importlinter_ignores"] == set()
        assert found["contracts"] == {"importlinter:contract:layers"}

    def test_an_ignore_line_without_an_arrow_is_not_an_exception(self):
        found = ratchet.linter_suppressions(
            "[importlinter:contract:c]\nignore_imports =\n    a.b -> c.d\n    stray words\n")

        assert found["importlinter_ignores"] == {"importlinter:contract:c: a.b -> c.d"}

    def test_a_repeated_option_is_read_rather_than_refused(self):
        found = ratchet.linter_suppressions(
            "[importlinter:contract:c]\nname = One\nname = Two\nignore_imports = a -> b\n")

        assert found["importlinter_ignores"] == {"importlinter:contract:c: a -> b"}

    @pytest.mark.parametrize("flag", ["true", "True", "yes", "YES", "1"])
    def test_every_spelling_of_true_allows_indirect_imports(self, flag):
        found = ratchet.linter_suppressions(f"[importlinter:contract:c]\nallow_indirect_imports = {flag}\n")

        assert found["allow_indirect_imports"] == {"importlinter:contract:c"}

    """Every kind of suppression, read as a set: a swap keeps the totals and still grew."""

    def test_the_ruff_file_yields_each_kind_it_holds(self):
        text = """\
exclude = ["vendor"]
extend-exclude = ["build"]

[lint]
select = ["E", "F"]
ignore = ["E501"]
extend-ignore = ["E402"]

[lint.per-file-ignores]
"a.py" = ["F401", "F841"]
"""
        found = ratchet.ruff_suppressions(text)

        assert found["ruff_baseline"] == {"a.py:F401", "a.py:F841"}
        assert found["lint_ignore"] == {"E501"}
        assert found["lint_extend_ignore"] == {"E402"}
        assert found["exclude"] == {"vendor"}
        assert found["extend_exclude"] == {"build"}
        assert found["select"] == {"E", "F"}

    def test_an_absent_table_is_an_empty_set_not_a_missing_kind(self):
        found = ratchet.ruff_suppressions("[lint]\nselect = []\n")

        assert found["ruff_baseline"] == set() and found["exclude"] == set()

    def test_the_linter_file_yields_contracts_ignores_and_indirect_imports(self):
        text = """\
[importlinter]
root_packages =
    pkg

[importlinter:contract:layers]
name = Layers
ignore_imports =
    # a finding
    pkg.a -> pkg.b
    pkg.c -> pkg.d

[importlinter:contract:forbidden]
name = Forbidden
ignore_imports = pkg.e -> requests
allow_indirect_imports = True
"""
        found = ratchet.linter_suppressions(text)

        assert found["importlinter_ignores"] == {
            "importlinter:contract:layers: pkg.a -> pkg.b",
            "importlinter:contract:layers: pkg.c -> pkg.d",
            "importlinter:contract:forbidden: pkg.e -> requests",
        }
        assert found["allow_indirect_imports"] == {"importlinter:contract:forbidden"}
        assert found["contracts"] == {"importlinter:contract:layers", "importlinter:contract:forbidden"}

    def test_noqa_and_type_ignore_are_read_per_file_and_code(self):
        files = {
            "pkg/a.py": "import json  # noqa: F401\nimport os  # noqa: F401, E501\n",
            "pkg/b.py": "x = 1  # noqa\n",
            "pkg/c.py": "y = f()  # type: ignore[index]\nz = g()  # type: ignore\n",
        }

        found = ratchet.comment_suppressions(files)

        assert found["noqa"] == {"pkg/a.py:F401", "pkg/a.py:F401 (2)", "pkg/a.py:E501", "pkg/b.py:<all>"}
        assert found["type_ignore"] == {"pkg/c.py:index", "pkg/c.py:<all>"}

    def test_the_word_in_prose_or_in_a_fixture_is_not_a_suppression(self):
        """This repository writes about suppressions: a comment line of its own, a docstring and
        a fixture string all hold `# noqa` without suppressing anything."""
        files = {"pkg/d.py": '\'\'\'A fixture: "import os  # noqa: F401".\'\'\'\n'
                             "# A note about `# noqa` and `# type: ignore`.\n"
                             'FIXTURE = """import json  # noqa: F401\\n"""\n'}

        found = ratchet.comment_suppressions(files)

        assert found["noqa"] == set() and found["type_ignore"] == set()

    def test_unparsable_text_yields_no_suppressions(self):
        assert ratchet.suppression_comments("def broken(:\n") == []

    def test_a_noqa_that_moves_down_its_file_is_the_same_suppression(self):
        before = ratchet.comment_suppressions({"pkg/a.py": "import json  # noqa: F401\n"})
        after = ratchet.comment_suppressions({"pkg/a.py": "x = 1\ny = 2\nimport json  # noqa: F401\n"})

        assert before["noqa"] == after["noqa"]
