"""The lint ratchet: the lint suppressions may only shrink.

    python3 tools/ratchet.py count
        print `<kind>=<n>` for every suppression kind in the working tree, the two the baseline
        started with first: the reading `check` makes without a base ref to compare against
    python3 tools/ratchet.py check --base <ref>
        compare every suppression kind at HEAD with <ref>, as sets: exit 1 naming each
        suppression that appeared (or, for `select` and the import-linter contracts, each one
        that went), and when ruff.toml or .importlinter is gone from HEAD; 2 on an unknown ref.
        A kind whose file does not exist at <ref> has no baseline there and is not compared
    ruff check --output-format json --exit-zero --config 'lint.per-file-ignores = {}' . \
        | python3 tools/ratchet.py baseline [--initial]
        rewrite ruff.toml's [lint.per-file-ignores] from the report (taken with the table switched
        off); without --initial it refuses (exit 1) to add a (file, rule) pair the table does not
        already hold, or to empty a table from a report with no violations

The kinds (`GROWTH_KINDS`, `LOSS_KINDS`): ruff.toml's per-file pairs, extend-per-file pairs,
ignore, extend-ignore, exclude and select entries; inline `# noqa` and `# type: ignore` per file
and code, a repeated code counted again, and whole-file switches; the import-linter exceptions,
`allow_indirect_imports` and contracts. `count` prints every one of them for the working
tree, `ruff_baseline` (the (file, rule) pairs in ruff.toml's per-file-ignores) and
`importlinter_ignores` (the entries under `ignore_imports`) first, so a kind CI compares cannot
grow unseen between two pushes. `count` reads the tree, `check` reads commits.
Works on the git repository of the current directory.
"""

from __future__ import annotations

import argparse
import configparser
import io
import json
import re
import subprocess
import sys
import tokenize
import tomllib
from collections.abc import Mapping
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


# ---------------------------------------------------------------------------
# Suppressions, read as sets
# ---------------------------------------------------------------------------
# A count cannot tell a swap from no change at all, and it sees only the two files it counts.
# Each kind below is a set of the suppressions themselves, so `check` can say which one
# appeared. A suppression's key leaves the line number out: moving a `# noqa` down its file
# is the same suppression, while a new code on it is another.

#: Kinds a *new* member of which is a growth.
GROWTH_KINDS = ("ruff_baseline", "extend_per_file_ignores", "noqa", "type_ignore", "lint_ignore",
                "lint_extend_ignore", "exclude", "extend_exclude", "lint_exclude",
                "importlinter_ignores", "allow_indirect_imports")
#: Kinds a *lost* member of which is a growth: dropping a rule family or a contract suppresses
#: everything it used to catch.
LOSS_KINDS = ("select", "contracts")

ALL_CODES = "<all>"
#: The key of a suppression that covers a whole file (`# ruff: noqa`, a leading `# type: ignore`).
WHOLE_FILE = "<file>"
#: Own-line comments that switch a checker off for the whole file. A leading `# type: ignore`
#: does so only before the first line of code.
_FILE_NOQA = re.compile(r"#\s*(?:ruff|flake8)\s*:\s*noqa\b", re.IGNORECASE)
_FILE_MYPY = re.compile(r"#\s*mypy\s*:\s*ignore-errors\b")
_LEADING_TYPE_IGNORE = re.compile(r"#\s*type:\s*ignore\s*$")
_NOQA = re.compile(r"#\s*noqa(?::\s*(?P<codes>[A-Z]+[0-9]+(?:\s*,\s*[A-Z]+[0-9]+)*))?",
                   re.IGNORECASE)
_TYPE_IGNORE = re.compile(r"#\s*type:\s*ignore(?:\[(?P<codes>[^\]]*)\])?")
#: `git grep -ln <pattern> <ref>` prints `<ref>:<path>`.
_GREP_PATH = re.compile(r"^(?:[^:]*:)?(?P<path>.+)$")


def _as_set(value) -> set[str]:
    if isinstance(value, str):
        return {value}
    return {str(item) for item in (value or [])}


def ruff_suppressions(text: str | None) -> dict[str, set[str]]:
    """Every suppression `ruff.toml` holds: the per-file pairs, the ignored and excluded entries,
    and the rule families it selects."""
    data = tomllib.loads(text or "")
    lint = data.get("lint", {})
    table = lint.get("per-file-ignores", {})
    extended = lint.get("extend-per-file-ignores", {})
    return {
        "ruff_baseline": {f"{path}:{rule}" for path, rules in table.items() for rule in rules},
        "extend_per_file_ignores": {f"{path}:{rule}" for path, rules in extended.items()
                                    for rule in rules},
        "lint_exclude": _as_set(lint.get("exclude")),
        "lint_ignore": _as_set(lint.get("ignore")),
        "lint_extend_ignore": _as_set(lint.get("extend-ignore")),
        "exclude": _as_set(data.get("exclude")),
        "extend_exclude": _as_set(data.get("extend-exclude")),
        "select": _as_set(lint.get("select")),
    }


def linter_suppressions(text: str | None) -> dict[str, set[str]]:
    """Every exception `.importlinter` holds, and the contracts themselves."""
    parser = configparser.ConfigParser(strict=False)
    parser.read_string(text or "")
    contracts = [name for name in parser.sections() if name.startswith("importlinter:contract:")]
    ignores: set[str] = set()
    indirect: set[str] = set()
    for name in contracts:
        for line in parser[name].get("ignore_imports", "").splitlines():
            entry = line.strip()
            if entry and not entry.startswith(("#", ";")) and "->" in entry:
                ignores.add(f"{name}: {entry}")
        if parser[name].get("allow_indirect_imports", "").strip().lower() in ("true", "yes", "1"):
            indirect.add(name)
    return {"importlinter_ignores": ignores, "allow_indirect_imports": indirect,
            "contracts": set(contracts)}


def _comments(text: str) -> tuple[list[tuple[int, str]], set[int]]:
    """Each comment of *text* with its line, and the lines that hold code; nothing for
    unparsable text."""
    comments: list[tuple[int, str]] = []
    code_lines: set[int] = set()
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type == tokenize.COMMENT:
                comments.append((token.start[0], token.string))
            elif token.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.INDENT,
                                    tokenize.DEDENT, tokenize.ENDMARKER, tokenize.ENCODING):
                code_lines.add(token.start[0])
    except (SyntaxError, tokenize.TokenError, IndentationError, UnicodeDecodeError):
        return [], set()
    return comments, code_lines


def suppression_comments(text: str) -> list[str]:
    """The comments of *text* that sit after code on their line.

    A comment on a line of its own is prose: this repository's own notes and fixtures hold
    ``# noqa`` and ``# type: ignore`` as the subject they write about, and counting those would
    make a sentence about a suppression into one. Unparsable text yields nothing.
    """
    comments, code_lines = _comments(text)
    return [string for line, string in comments if line in code_lines]


def file_suppressions(text: str) -> dict[str, bool]:
    """Whether *text* switches ruff (`# ruff: noqa`, `# flake8: noqa`) or mypy (`# mypy:
    ignore-errors`, a `# type: ignore` before the first line of code) off for the whole file,
    each from a comment on a line of its own."""
    comments, code_lines = _comments(text)
    first_code = min(code_lines, default=None)
    own_line = [(line, string) for line, string in comments if line not in code_lines]
    return {
        "noqa": any(_FILE_NOQA.match(string) for _, string in own_line),
        "type_ignore": any(_FILE_MYPY.match(string)
                           or (_LEADING_TYPE_IGNORE.match(string)
                               and (first_code is None or line < first_code))
                           for line, string in own_line),
    }


def comment_suppressions(files: Mapping[str, str]) -> dict[str, set[str]]:
    """`# noqa` and `# type: ignore` per file and code, over *files* (path -> source).

    The second and later uses of one code in one file are suppressions of their own
    (`a.py:F401 (2)`), so another one is seen; a whole-file switch is `a.py:<file>`.
    """
    found: dict[str, set[str]] = {"noqa": set(), "type_ignore": set()}
    for path, text in files.items():
        seen: dict[str, int] = {}
        for comment in suppression_comments(text):
            for kind, pattern in (("noqa", _NOQA), ("type_ignore", _TYPE_IGNORE)):
                for hit in pattern.finditer(comment):
                    codes = [c.strip() for c in (hit.group("codes") or "").split(",") if c.strip()]
                    for code in codes or [ALL_CODES]:
                        key = f"{kind} {path}:{code}"
                        seen[key] = seen.get(key, 0) + 1
                        found[kind].add(f"{path}:{code}" + (f" ({seen[key]})" if seen[key] > 1 else ""))
        for kind, whole in file_suppressions(text).items():
            if whole:
                found[kind].add(f"{path}:{WHOLE_FILE}")
    return found


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8")


def _show(ref: str, path: str) -> str | None:
    proc = _git("show", f"{ref}:{path}")
    return proc.stdout if proc.returncode == 0 else None


def _read(path: str) -> str | None:
    p = Path(path)
    return p.read_text(encoding="utf-8") if p.exists() else None


#: Which file each kind is read from; the comment kinds are read from the tracked `.py` files.
KIND_SOURCE = {
    "ruff_baseline": RUFF_FILE, "lint_ignore": RUFF_FILE, "lint_extend_ignore": RUFF_FILE,
    "exclude": RUFF_FILE, "extend_exclude": RUFF_FILE, "select": RUFF_FILE,
    "extend_per_file_ignores": RUFF_FILE, "lint_exclude": RUFF_FILE,
    "importlinter_ignores": LINTER_FILE, "allow_indirect_imports": LINTER_FILE,
    "contracts": LINTER_FILE, "noqa": None, "type_ignore": None,
}
#: Both spellings of the inline suppressions, as fixed strings for `git grep -F`.
_GREP_PATTERNS = ("noqa", "type: ignore", "type:ignore", "ignore-errors")


def _suppression_files(ref: str) -> dict[str, str]:
    """The tracked `.py` files at *ref* whose text holds one of the suppression words, by path."""
    patterns: list[str] = []
    for pattern in _GREP_PATTERNS:
        patterns += ["-e", pattern]
    proc = _git("grep", "-lIF", "--no-color", *patterns, ref, "--", "*.py")
    files = {}
    for raw in proc.stdout.splitlines():
        match = _GREP_PATH.match(raw.strip())
        if match is None:
            continue
        path = match.group("path")
        text = _show(ref, path)
        files[path] = text or ""
    return files


def _suppression_files_now() -> dict[str, str]:
    """The tracked `.py` files of the working tree whose text holds one of the suppression words,
    by path. `git grep` without a ref reads the working tree, so an edit counts before it is
    committed: `count` answers for the tree as it is, where `check` answers for commits."""
    patterns: list[str] = []
    for pattern in _GREP_PATTERNS:
        patterns += ["-e", pattern]
    proc = _git("grep", "-lIF", "--no-color", *patterns, "--", "*.py")
    files = {}
    for raw in proc.stdout.splitlines():
        path = raw.strip()
        if path:
            files[path] = _read(path) or ""
    return files


def suppressions_now() -> dict[str, set[str]]:
    """Every suppression of the working tree, by kind, as `suppressions_at` reads a ref."""
    found: dict[str, set[str]] = {}
    found.update(ruff_suppressions(_read(RUFF_FILE)))
    found.update(linter_suppressions(_read(LINTER_FILE)))
    found.update(comment_suppressions(_suppression_files_now()))
    return found


#: `count`'s key order: the two the baseline started with first, adjacent and in that order, then
#: every other kind. A spec check reads the first two that way, and `count` is the only reading of
#: the rest that needs no base ref, so none of them is left out.
COUNT_ORDER = ("ruff_baseline", "importlinter_ignores",
               *(kind for kind in (*GROWTH_KINDS, *LOSS_KINDS)
                 if kind not in ("ruff_baseline", "importlinter_ignores")))


def cmd_count() -> int:
    found = suppressions_now()
    print(" ".join(f"{kind}={len(found[kind])}" for kind in COUNT_ORDER))
    return 0


def suppressions_at(ref: str) -> tuple[dict[str, set[str]], set[str]]:
    """Every suppression at *ref*, and the ratchet files missing there (nothing to compare)."""
    texts = {name: _show(ref, name) for name in (RUFF_FILE, LINTER_FILE)}
    found: dict[str, set[str]] = {}
    found.update(ruff_suppressions(texts[RUFF_FILE]))
    found.update(linter_suppressions(texts[LINTER_FILE]))
    found.update(comment_suppressions(_suppression_files(ref)))
    return found, {name for name, text in texts.items() if text is None}


def cmd_check(base: str) -> int:
    if _git("rev-parse", "--verify", "--quiet", f"{base}^{{commit}}").returncode != 0:
        print(f"ratchet: unknown base ref {base!r}", file=sys.stderr)
        return 2
    before, missing_before = suppressions_at(base)
    after, missing_after = suppressions_at("HEAD")
    grew: list[str] = []
    for name in sorted(missing_after - missing_before):
        grew.append(f"{name} is gone from HEAD, so every rule it held is suppressed")
    for kind in (*GROWTH_KINDS, *LOSS_KINDS):
        source = KIND_SOURCE[kind]
        old, new = before[kind], after[kind]
        if source in missing_before:
            print(f"{kind}: no {source} at the base -> {len(new)}")
            continue
        print(f"{kind}: {len(old)} -> {len(new)}")
        added = sorted(new - old) if kind in GROWTH_KINDS else sorted(old - new)
        verb = "grew" if kind in GROWTH_KINDS else "lost"
        if added:
            grew.append(f"{kind} {verb} from {len(old)} to {len(new)}: {', '.join(added)}")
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
