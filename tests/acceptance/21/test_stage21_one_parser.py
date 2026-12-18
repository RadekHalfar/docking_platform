"""Stage 21, EC1: `parse_mode_table` is the one place a mode line becomes an Affinity.

Host tier: the tracked Python sources outside the tests are searched for the row pattern and for
the table-header test, and the runner's two old parsers and its `<id>_out.log` fallback are
checked gone through `run_moldina_docking`.

    python3 -m pytest tests/acceptance/21 -p no:cacheprovider
"""

from __future__ import annotations

import re
import subprocess

import pytest
from stage21_support import REPO, dock, golden, ligand_file

from tests import harness

pytestmark = pytest.mark.acceptance

#: The one module allowed to hold the rule.
PARSER = "services/moldina_runner/pose_table.py"

#: The row pattern's number group, `([-\d.]+)`, as it is spelled in a regex literal.
ROW_GROUP = re.compile(r"\(\[-\\d\.\]\+\)")
#: The header test: `'affinity' in ...` / `"affinity" in ...`.
HEADER_TEST = re.compile(r"""['"]affinity['"]\s+in\b""")


def _product_sources():
    listed = subprocess.run(["git", "ls-files", "*.py"], cwd=REPO, capture_output=True, text=True,
                            check=True).stdout.split()
    return [path for path in listed
            if not path.startswith(("tests/", "evals/", ".playbook/")) and path != PARSER]


def test_no_source_outside_the_parser_applies_the_row_pattern_or_the_header_test():
    """EC1: "`parse_mode_table` is the only function in the repo that applies the row pattern.
    Asserted by searching the sources for the pattern and for `"affinity"` header matching
    outside the module." """
    sources = _product_sources()
    hits = []
    for path in sources:
        text = (REPO / path).read_text(encoding="utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), 1):
            if ROW_GROUP.search(line) or HEADER_TEST.search(line):
                hits.append(f"{path}:{number}: {line.strip()}")

    assert "services/moldina_runner/__init__.py" in sources, "the search must reach the runner"
    assert hits == [], "the Mode table rule outside pose_table.py:\n" + "\n".join(hits)


def test_the_runners_two_old_parsers_are_gone():
    """EC1: "the near-copies are gone" (design: `_parse_moldina_stdout` and `_parse_vina_log`
    are deleted)."""
    from services.moldina_runner import MoldinaRunner

    assert not hasattr(MoldinaRunner, "_parse_moldina_stdout")
    assert not hasattr(MoldinaRunner, "_parse_vina_log")


def test_a_stray_vina_style_out_log_is_not_read(tmp_path):
    """EC1 / design ("the `_out.log` fallback ... deleted"): when Moldina's stdout holds no
    table, a `<id>_out.log` lying in the output folder is not parsed as a second source of
    modes, so the ligand fails with "no poses produced (no mode table in Moldina's output)"
    (`docs/contracts/moldina-runner.md`). Before the stage the fallback read it and reported
    success."""
    from common.tool_errors import MCPToolError

    output_dir = tmp_path / "docking_results"
    output_dir.mkdir()
    (output_dir / "LIG_out.log").write_text(golden("pso_aea4fd5").stdout, encoding="utf-8")
    runner = harness.moldina_runner_printing(tmp_path / "runner", "", poses=2)

    with pytest.raises(MCPToolError, match=r"LIG: no poses produced \(no mode table"):
        dock(runner, ligand_file(tmp_path / "ligands"), output_dir)
