"""Stage 21 real-data run (manual, opt-in; not collected by pytest): every
`*_moldina_output.log` under the owner's output folder, parsed by the pre-stage parser and by
`parse_mode_table`, compared result by result.

    python3 tests/acceptance/21/real_data_compare.py [--root orchestrator_output] [--base stage-21-start]

The pre-stage parser is `MoldinaRunner._parse_moldina_stdout` as it stands at *--base*: its source
is read with `git show` and only that function is executed, so the rest of the old module (and
whatever it imports) does not matter. The new side is
`services.moldina_runner.pose_table.parse_mode_table(stdout).as_result()`.

Each log's stdout is the part between `=== STDOUT ===\\n` and the first `\\n\\n=== STDERR ===\\n`
(`docs/contracts/job-folder.md`), which is exactly what the runner parsed. Results are compared as
`json.dumps(result, indent=2)`, so `-0.0` against `0.0` and `21` against `21.0` count as
differences. A parser that raises on a log counts as a difference too.

Prints the number of logs, of identical results and of differences, the number of logs the new
parser reports truncated, and the first difference in full. Exit code 0 only when every result
is identical. Writes nothing.
"""

from __future__ import annotations

import argparse
import ast
import json
import logging
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any, Callable, Dict, Optional

REPO = Path(__file__).resolve().parents[3]
STDOUT_HEAD = "=== STDOUT ===\n"
STDERR_HEAD = "\n\n=== STDERR ===\n"


def old_parser(base: str) -> Callable[[Optional[str]], Dict[str, Any]]:
    source = subprocess.run(["git", "show", f"{base}:services/moldina_runner/__init__.py"], cwd=REPO,
                            capture_output=True, text=True, encoding="utf-8", check=True).stdout
    tree = ast.parse(source)
    runner = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "MoldinaRunner")
    method = next(node for node in runner.body
                  if isinstance(node, ast.FunctionDef) and node.name == "_parse_moldina_stdout")
    namespace: Dict[str, Any] = {"re": re, "logger": logging.getLogger("pre_stage_21"),
                                 "Dict": Dict, "Any": Any, "Optional": Optional}
    exec(textwrap.dedent(ast.get_source_segment(source, method)), namespace)  # noqa: S102 - the repo's own code at a tag
    function = namespace["_parse_moldina_stdout"]
    return lambda text: function(None, text)


def stdout_of(path: Path) -> str:
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as handle:
        text = handle.read()
    if not text.startswith(STDOUT_HEAD) or STDERR_HEAD not in text:
        raise ValueError("not framed as docs/contracts/job-folder.md describes")
    return text[len(STDOUT_HEAD):text.index(STDERR_HEAD)]


def _run(parse: Callable[[Optional[str]], Any], text: str) -> str:
    try:
        return json.dumps(parse(text), indent=2)
    except Exception as exc:  # a raise is reported as that log's result
        return f"raised {type(exc).__name__}: {exc}"


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", default=str(REPO / "orchestrator_output"))
    parser.add_argument("--base", default="stage-21-start")
    args = parser.parse_args(argv)

    sys.path.insert(0, str(REPO))
    logging.disable(logging.CRITICAL)
    from services.moldina_runner.pose_table import parse_mode_table

    old = old_parser(args.base)
    logs = identical = truncated = unframed = 0
    first_difference = None
    for folder, _dirs, files in os.walk(args.root):
        for name in sorted(files):
            if not name.endswith("_moldina_output.log"):
                continue
            logs += 1
            path = Path(folder) / name
            try:
                text = stdout_of(path)
            except ValueError:
                unframed += 1
                first_difference = first_difference or (path, "unframed log", "")
                continue
            before = _run(old, text)
            after = _run(lambda t: parse_mode_table(t).as_result(), text)
            truncated += int(_run(lambda t: parse_mode_table(t).truncated, text) == "true")
            if before == after:
                identical += 1
            else:
                first_difference = first_difference or (path, before, after)

    print(f"logs: {logs}")
    print(f"identical: {identical}")
    print(f"differences: {logs - identical} (of which unframed logs: {unframed})")
    print(f"reported truncated by the new parser: {truncated}")
    if first_difference:
        path, before, after = first_difference
        print(f"\nfirst difference: {path}\n--- before ---\n{before}\n--- after ---\n{after}")
    return 0 if logs and identical == logs else 1


if __name__ == "__main__":
    sys.exit(main())
