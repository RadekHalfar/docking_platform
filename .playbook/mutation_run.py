"""Playbook mutation runner (rule P-3a.7, ADR 0017): mutmut 3 on a stage's changed files, within
a time limit, with survivors split into the functions the stage changed and the rest.

    python .playbook/mutation_run.py --since <ref> [--targets-only] [--functions NAME ...]
    python .playbook/mutation_run.py --files <path> ... [--since <ref>] [--functions NAME ...]

- --since <ref>: mutate the Python files under `mutation_src` changed in <ref>..HEAD (a stage
  close: stage-<id>-start; a review: the start tag of the first stage it covers). The functions
  those commits changed are the triage scope.
- --files: mutate these files instead; the triage scope is still <ref>..HEAD with --since,
  otherwise the --functions names, otherwise every survivor.
- --targets-only (reviews): only files under `mutation_targets`.
- --functions: names the stage design lists under Test seams (`func` or `Class.method`), added
  to the triage scope.

.playbook/config keys: mutation_budget_seconds (default 900), mutation_targets (space-separated
path prefixes, mutated first), mutation_src (default src). Environment: MUTATION_BUDGET_SECONDS
and MUTATION_JOBS override them; MUTATION_MUTMUT is the mutmut command (default `mutmut`), for
example a wrapper that runs it in a container.

mutmut reads `[tool.mutmut]` in pyproject.toml: point its test selection at the fast tests,
hermetic spec tests included. mutmut 3 needs fork(), so run this where mutmut runs (Linux, macOS,
WSL or a container).

Report: `setup seconds=<n>`; per finished file `<path>  mutants=<n> killed=<n> survived=<n>
timeout=<n> no_tests=<n> seconds=<n>`; `total ...`; `not covered (budget): <paths>|none`;
`triage:` with every surviving mutant in scope (each needs a test that kills it or a reason it
is equivalent); `elsewhere:` with `<path> survived=<n>` per file (counts only); with --functions,
`named, no survivors: <names>` for named functions with no survivor (killed or not reached).
Exit 0 when the run ended (a budget stop included), 1 when mutmut fails, 2 for usage errors.
Adapted from ai-knowledge-pipeline's scripts/mutation_run.py (IREN).
"""

from __future__ import annotations

import argparse
import ast
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUDGET_SECONDS = 900.0
# mutmut 3 stops with this message when a name filter matches no mutant; the setup run uses a
# filter that matches nothing on purpose, after mutmut has generated the mutants and run the tests.
NOTHING_MATCHES = "nothing matches"
SETUP_FILTER = "__playbook_mutation_setup_only__"
COUNTED = {"killed": "killed", "survived": "survived", "timeout": "timeout", "no tests": "no_tests"}
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


class BudgetExceeded(Exception):
    """The time limit ran out before the step finished."""


class MutmutFailed(Exception):
    """mutmut itself failed (for example its clean test run)."""


@dataclass(frozen=True)
class FileResult:
    mutants: int
    killed: int
    survived: int
    timeout: int
    no_tests: int
    survivors: list[str] = field(default_factory=list)


def read_config(root: Path = ROOT) -> dict[str, str]:
    """key=value lines of .playbook/config, read as the playbook hooks read them."""
    path = root / ".playbook" / "config"
    values: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, _, value = line.strip().partition("=")
            if value.strip() and not key.startswith("#"):
                values[key] = value.strip()
    return values


def git(*args: str, root: Path = ROOT) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, encoding="utf-8", check=True
    )
    return done.stdout


def module_of(path: str, src: str = "src") -> str:
    """`src/pkg/mod.py` -> `pkg.mod`; a package's `__init__.py` -> the package."""
    parts = list(Path(path).with_suffix("").parts)
    prefix = [p for p in Path(src).parts if p != "."]
    if prefix and parts[: len(prefix)] == prefix:
        parts = parts[len(prefix) :]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def under(path: str, prefixes: Sequence[str]) -> bool:
    return any(path == p.rstrip("/") or path.startswith(p.rstrip("/") + "/") for p in prefixes)


def order_files(files: Sequence[str], targets: Sequence[str]) -> list[str]:
    """Files under the mutation targets first, each group in its given order."""
    return [f for f in files if under(f, targets)] + [f for f in files if not under(f, targets)]


def touched_lines(diff: str) -> set[int]:
    """New-side line numbers a `git diff -U0` touches; a deletion counts the lines around it."""
    lines: set[int] = set()
    for line in diff.splitlines():
        match = HUNK.match(line)
        if match:
            start, count = int(match.group(1)), int(match.group(2) or "1")
            lines.update(range(start, start + count) if count else {max(start, 1), start + 1})
    return lines


def function_keys(source: str, lines: set[int] | None = None) -> set[str]:
    """mutmut's mangled names (`x_func`, `xǁClassǁmethod`) of the top-level functions and methods
    holding any of `lines` (all of them when `lines` is None). Nested functions count as the
    function around them."""

    def hit(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
        first = min([d.lineno for d in node.decorator_list] + [node.lineno])
        last = node.end_lineno or node.lineno
        return lines is None or any(first <= n <= last for n in lines)

    keys: set[str] = set()
    for node in ast.parse(source).body:
        if isinstance(node, FUNCTIONS) and hit(node):
            keys.add(f"x_{node.name}")
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, FUNCTIONS) and hit(item):
                    keys.add(f"xǁ{node.name}ǁ{item.name}")
    return keys


def named_key(name: str) -> str:
    """`func` -> `x_func`, `Class.method` -> `xǁClassǁmethod` (in any mutated file)."""
    cls, _, func = name.rpartition(".")
    return f"xǁ{cls}ǁ{func}" if cls else f"x_{func}"


def mutant_key(name: str) -> tuple[str, str]:
    """`pkg.mod.x_func__mutmut_3` -> (`pkg.mod`, `x_func`)."""
    module, _, rest = name.rpartition(".")
    return module, rest.split("__mutmut_")[0]


def changed_scope(files: Sequence[str], since: str, src: str) -> dict[str, set[str]]:
    """Per module: the functions and methods <since>..HEAD changed in these files."""
    scope: dict[str, set[str]] = {}
    for path in files:
        diff = git("diff", "-U0", f"{since}..HEAD", "--", path)
        lines = touched_lines(diff)
        keys = function_keys(git("show", f"HEAD:{path}"), lines) if lines else set()
        scope[module_of(path, src)] = keys
    return scope


def count_results(results: dict[str, str], module: str) -> FileResult:
    """Counts for the mutants of exactly `module` (mutant names are `<module>.<function>`)."""
    mine = {name: status for name, status in results.items() if mutant_key(name)[0] == module}
    counts = dict.fromkeys(COUNTED.values(), 0)
    for status in mine.values():
        if status in COUNTED:
            counts[COUNTED[status]] += 1
    survivors = sorted(name for name, status in mine.items() if status == "survived")
    return FileResult(mutants=len(mine), survivors=survivors, **counts)


def mutate_files(
    files: Sequence[str],
    budget: float,
    prepare: Callable[[float], None],
    run_file: Callable[[str, float], FileResult],
    clock: Callable[[], float] = time.monotonic,
) -> tuple[list[str], int, dict[str, FileResult]]:
    """Report lines, exit code and per-file results for mutating `files` within `budget` s."""
    start = clock()
    lines: list[str] = []
    finished: dict[str, FileResult] = {}
    uncovered = list(files)
    code = 0

    def left() -> float:
        return budget - (clock() - start)

    try:
        prepare(left())
        lines.append(f"setup seconds={clock() - start:.1f}")
        for path in files:
            remaining = left()
            if remaining <= 0:
                break
            file_start = clock()
            result = run_file(path, remaining)
            finished[path] = result
            uncovered.remove(path)
            lines.append(
                f"{path}  mutants={result.mutants} killed={result.killed} "
                f"survived={result.survived} timeout={result.timeout} "
                f"no_tests={result.no_tests} seconds={clock() - file_start:.1f}"
            )
    except BudgetExceeded:
        pass
    except MutmutFailed as exc:
        lines.append(f"mutmut failed: {exc}")
        code = 1
    lines.append(
        f"total mutants={sum(r.mutants for r in finished.values())} "
        f"killed={sum(r.killed for r in finished.values())} "
        f"survived={sum(r.survived for r in finished.values())} "
        f"seconds={clock() - start:.1f} budget={budget:g}"
    )
    lines.append(f"not covered (budget): {' '.join(uncovered) if uncovered else 'none'}")
    return lines, code, finished


def survivor_report(
    finished: dict[str, FileResult], scope: dict[str, set[str]] | None, named: dict[str, str]
) -> list[str]:
    """`triage:` survivors in scope (all of them when `scope` is None and nothing is named),
    `elsewhere:` counts per file, then the named functions (key -> name) with no survivor."""
    triage: list[str] = []
    elsewhere: list[str] = []
    matched: set[str] = set()
    for path, result in finished.items():
        outside = 0
        for name in result.survivors:
            module, key = mutant_key(name)
            if key in named:
                in_scope = True
                matched.add(key)
            elif scope is None:
                in_scope = not named
            else:
                in_scope = key in scope.get(module, set())
            if in_scope:
                triage.append(name)
            else:
                outside += 1
        if outside:
            elsewhere.append(f"  {path} survived={outside}")
    lines = ["triage:" if triage else "triage: none", *(f"  {name}" for name in triage)]
    lines.append("elsewhere:" if elsewhere else "elsewhere: none")
    lines += elsewhere
    unmatched = [name for key, name in named.items() if key not in matched]
    if unmatched:
        lines.append(f"named, no survivors: {' '.join(unmatched)}")
    return lines


def failure_summary(code: int, output: str) -> str:
    """One line for a failed mutmut run: pytest's `ERROR:` lines (the cause, printed far above
    mutmut's traceback) plus the last five lines."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    errors = [line for line in lines if line.startswith("ERROR:")]
    return f"exit {code}: " + " | ".join([*errors, *lines[-5:]])


class Mutmut:
    """mutmut 3, run in ROOT; one process group per run, killed when the time limit runs out."""

    def __init__(self, command: Sequence[str], jobs: int, src: str) -> None:
        self.command = list(command)
        self.jobs = jobs
        self.src = src

    def _run(self, args: list[str], timeout: float) -> tuple[int, str]:
        process = subprocess.Popen(
            [*self.command, *args],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
        try:
            output, _ = process.communicate(timeout=max(timeout, 0.1))
        except subprocess.TimeoutExpired:
            killpg = getattr(os, "killpg", None)
            if killpg is not None:
                killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            process.communicate()
            raise BudgetExceeded() from None
        return process.returncode, output

    def _mutate(self, name_filter: str, timeout: float) -> bool:
        """Run mutmut on the mutants matching `name_filter`; False when none match."""
        code, output = self._run(["run", "--max-children", str(self.jobs), name_filter], timeout)
        if code == 0:
            return True
        if NOTHING_MATCHES in output:
            return False
        raise MutmutFailed(failure_summary(code, output))

    def prepare(self, timeout: float) -> None:
        self._mutate(SETUP_FILTER, timeout)

    def run_file(self, path: str, timeout: float) -> FileResult:
        module = module_of(path, self.src)
        # Mangled names start with `x_` (functions) or `xǁ` (methods); the dot after the module
        # keeps a package's mutants apart from its submodules' (count_results checks).
        if not self._mutate(f"{module}.x[_ǁ]*", timeout):
            return FileResult(mutants=0, killed=0, survived=0, timeout=0, no_tests=0)
        code, output = self._run(["results", "--all", "true"], 60)
        if code != 0:
            raise MutmutFailed(f"mutmut results exit {code}")
        results = {}
        for line in output.splitlines():
            name, sep, status = line.strip().rpartition(": ")
            if sep:
                results[name] = status
        return count_results(results, module)


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # mutant names hold `ǁ`
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--since", help="git ref: mutate and triage what <ref>..HEAD changed")
    parser.add_argument("--files", nargs="+", default=[], help="mutate these files instead")
    parser.add_argument("--targets-only", action="store_true", help="only mutation_targets")
    parser.add_argument("--functions", nargs="+", default=[], help="func or Class.method")
    args = parser.parse_args(argv)
    if not args.since and not args.files:
        parser.error("give --since <ref> or --files <path> ...")
    dotted = [name for name in args.functions if name.count(".") > 1]
    if dotted:
        parser.error(f"--functions takes func or Class.method, not {' '.join(dotted)}")
    config = read_config()
    src = config.get("mutation_src", "src")
    targets = config.get("mutation_targets", "").split()
    try:
        budget = float(
            os.environ.get("MUTATION_BUDGET_SECONDS")
            or config.get("mutation_budget_seconds", DEFAULT_BUDGET_SECONDS)
        )
        jobs = int(os.environ.get("MUTATION_JOBS") or os.cpu_count() or 1)
    except ValueError as exc:
        print(f"the time limit and MUTATION_JOBS must be numbers: {exc}", file=sys.stderr)
        return 2
    try:
        if args.files:
            files = [f.replace("\\", "/").removeprefix("./") for f in args.files]
        else:
            pattern = "*.py" if src in ("", ".") else f"{src.rstrip('/')}/*.py"
            diff = git(
                "diff", "--name-only", "--diff-filter=d", f"{args.since}..HEAD", "--", pattern
            )
            files = [line for line in diff.splitlines() if line.strip()]
        bad = [f for f in files if not f.endswith(".py") or not (ROOT / f).is_file()]
        if bad:
            print(f"not a Python file in this repo: {' '.join(bad)}", file=sys.stderr)
            return 2
        if args.targets_only:
            if not targets:
                print(
                    "--targets-only: mutation_targets is empty in .playbook/config", file=sys.stderr
                )
                return 2
            files = [f for f in files if under(f, targets)]
        files = order_files(files, targets)
        if not files:
            print("no changed source files")
            return 0
        scope = changed_scope(files, args.since, src) if args.since else None
    except subprocess.CalledProcessError as exc:
        print(f"git failed: {exc.stderr.strip()}", file=sys.stderr)
        return 2
    command = shlex.split(os.environ.get("MUTATION_MUTMUT") or "mutmut")
    mutmut = Mutmut(command, jobs, src)
    lines, code, finished = mutate_files(files, budget, mutmut.prepare, mutmut.run_file)
    lines += survivor_report(finished, scope, {named_key(name): name for name in args.functions})
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
