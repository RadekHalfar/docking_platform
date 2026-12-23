"""The lint ratchet: the ruff baseline and the import-linter exceptions may only shrink.

    python3 tools/ratchet.py count
        print `ruff_baseline=<n> importlinter_ignores=<n>` for the working tree
    python3 tools/ratchet.py check --base <ref>
        compare HEAD with <ref>; exit 1 naming each count that grew, 2 on an unknown ref;
        a count whose file does not exist at <ref> has no baseline there and is not compared
    ruff check --output-format json --exit-zero --config 'lint.per-file-ignores = {}' . \
        | python3 tools/ratchet.py baseline [--initial]
        rewrite ruff.toml's [lint.per-file-ignores] from the report (taken with the table switched
        off); without --initial it refuses (exit 1) to add a (file, rule) pair the table does not
        already hold, or to empty a table from a report with no violations

The ruff baseline is the number of (file, rule) pairs in ruff.toml's per-file-ignores; the
import-linter count is the number of non-comment entries under `ignore_imports`.
Works on the git repository of the current directory.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

RUFF_FILE = "ruff.toml"
LINTER_FILE = ".importlinter"
TABLE = "[lint.per-file-ignores]"


def count_ruff_pairs(text: str | None) -> int:
    if not text:
        return 0
    table = tomllib.loads(text).get("lint", {}).get("per-file-ignores", {})
    return sum(len(set(rules)) for rules in table.values())


def count_import_ignores(text: str | None) -> int:
    if not text:
        return 0
    count, inside = 0, False
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"ignore_imports\s*=", stripped):
            inside = True
            continue
        if inside and line[:1] in (" ", "\t") and stripped:
            if not stripped.startswith(("#", ";")) and "->" in stripped:
                count += 1
        elif inside and stripped:
            inside = False
    return count


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8")


def _show(ref: str, path: str) -> str | None:
    proc = _git("show", f"{ref}:{path}")
    return proc.stdout if proc.returncode == 0 else None


COUNTS = {"ruff_baseline": (RUFF_FILE, count_ruff_pairs),
          "importlinter_ignores": (LINTER_FILE, count_import_ignores)}


def _counts_at(ref: str) -> dict[str, int | None]:
    """Each count at `ref`; None when its file does not exist there (no ratchet yet)."""
    counts: dict[str, int | None] = {}
    for name, (path, count) in COUNTS.items():
        text = _show(ref, path)
        counts[name] = None if text is None else count(text)
    return counts


def _read(path: str) -> str | None:
    p = Path(path)
    return p.read_text(encoding="utf-8") if p.exists() else None


def cmd_count() -> int:
    print(f"ruff_baseline={count_ruff_pairs(_read(RUFF_FILE))} "
          f"importlinter_ignores={count_import_ignores(_read(LINTER_FILE))}")
    return 0


def cmd_check(base: str) -> int:
    if _git("rev-parse", "--verify", "--quiet", f"{base}^{{commit}}").returncode != 0:
        print(f"ratchet: unknown base ref {base!r}", file=sys.stderr)
        return 2
    before, after = _counts_at(base), _counts_at("HEAD")
    # Revisit (R1-19, docs/reviews/R1-2026-12-03.md): this compares counts, so swapping one
    # suppression for another passes, and a file deleted at HEAD counts as 0. Fix: compare
    # the sets of (file, rule) pairs and ignore lines, and treat a missing file at HEAD as
    # an error. Trigger: the next change to the ratchet, or before Stage 20 takes it to 0.
    grew = []
    for name, old in before.items():
        new = after[name] or 0
        if old is None:
            print(f"{name}: no {COUNTS[name][0]} at the base -> {new}")
            continue
        print(f"{name}: {old} -> {new}")
        if new > old:
            grew.append(f"{name} grew from {old} to {new}")
    for line in grew:
        print(f"ratchet: {line}; fix the new violations instead of growing the baseline")
    return 1 if grew else 0


def _repo_root() -> Path:
    proc = _git("rev-parse", "--show-toplevel")
    return Path(proc.stdout.strip()) if proc.returncode == 0 else Path.cwd()


def _pairs_from_report(report: list[dict], root: Path) -> dict[str, set[str]]:
    pairs: dict[str, set[str]] = {}
    for entry in report:
        path = Path(entry["filename"])
        rel = (path.resolve().relative_to(root.resolve()) if path.is_absolute() else path).as_posix()
        pairs.setdefault(rel, set()).add(entry["code"])
    return pairs


def render_table(pairs: dict[str, set[str]]) -> str:
    lines = [TABLE]
    for path in sorted(pairs):
        rules = ", ".join(f'"{r}"' for r in sorted(pairs[path]))
        lines.append(f'"{path}" = [{rules}]')
    return "\n".join(lines) + "\n"


def replace_table(text: str, table: str) -> str:
    header = re.search(r"^" + re.escape(TABLE) + r"[ \t]*$", text, flags=re.MULTILINE)
    if header is None:
        return text.rstrip("\n") + "\n\n" + table
    start = header.start()
    nxt = re.search(r"^\[", text[header.end():], flags=re.MULTILINE)
    end = header.end() + nxt.start() if nxt else len(text)
    rest = text[end:]
    return text[:start] + table + ("\n" + rest if rest else "")


def cmd_baseline(initial: bool) -> int:
    root = _repo_root()
    ruff_path = root / RUFF_FILE
    text = ruff_path.read_text(encoding="utf-8") if ruff_path.exists() else "[lint]\n"
    current = {p: set(r) for p, r in tomllib.loads(text).get("lint", {}).get("per-file-ignores", {}).items()}
    wanted = _pairs_from_report(json.load(sys.stdin), root)
    if current and not wanted and not initial:
        # ruff honours the table it is asked to regenerate, so a report taken with the table
        # switched on is empty; writing it would drop every pair and fail lint everywhere.
        print("ratchet: the report has no violations, so it would empty the whole table; run ruff "
              "with the table switched off (--config 'lint.per-file-ignores = {}'), or pass "
              "--initial if every violation really is fixed", file=sys.stderr)
        return 1
    added = sorted(f"{p}: {r}" for p, rules in wanted.items() for r in rules - current.get(p, set()))
    if added and not initial:
        print("ratchet: the baseline may only shrink; new violations to fix:", file=sys.stderr)
        for line in added:
            print(f"  {line}", file=sys.stderr)
        return 1
    ruff_path.write_text(replace_table(text, render_table(wanted)), encoding="utf-8", newline="\n")
    print(f"ruff_baseline={sum(len(r) for r in wanted.values())}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("count")
    check = sub.add_parser("check")
    check.add_argument("--base", required=True)
    baseline = sub.add_parser("baseline")
    baseline.add_argument("--initial", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "count":
        return cmd_count()
    if args.command == "check":
        return cmd_check(args.base)
    return cmd_baseline(args.initial)


if __name__ == "__main__":
    sys.exit(main())
