"""Shared pieces of Stage 19b's acceptance checks (not a test module).

The docs pass changes no product interface, so every check reads tracked files. This module is
the "Harness needed" list of the stage file, kept inside the spec folder because it builds
nothing but file listings:

- `tracked_files(globs)`: the files `git ls-files` lists for the globs (git pathspec globs, so
  `*.md` matches at any depth), that exist in the working tree;
- `doc_links()`: every relative Markdown link and every backticked `*.md` path in the tracked
  Markdown the stage covers (outside `.scratch/`, `docs/reviews/`, `docs/archive/`,
  `docs/stages/`), as `(file, target)`;
- `env_names_read()`: every environment variable name the product reads, found the way exit
  criterion 2 lists (`os.getenv`, `environ.get`, `environ[...]`, `*_ENV = "..."` constants, the
  `MCP_*_URL` table in `common/`), plus the values of `*_ENV_VARS = {...}` tables (the per-service
  port variables are read through one);
- `comment_lines(path)`: the comment text of one source file as `(line number, text)`.

Each finder is deliberately literal: it reads what is written, not what the code does, so a
check that fails names the file and line the owner can open.
"""

from __future__ import annotations

import ast
import io
import re
import subprocess
import tokenize
from pathlib import Path
from typing import Iterable, List, Set, Tuple

REPO = Path(__file__).resolve().parents[3]

#: History homes and spec folders: the docs-pass criteria do not read them (exit criterion 1;
#: the no-history rule allows history there).
LINK_EXCLUDED = (".scratch/", "docs/reviews/", "docs/archive/", "docs/stages/")

#: Spec folders (frozen; changed only through /amend-acceptance).
SPEC_FOLDERS = ("tests/acceptance/", "tests/characterization/", "tests/contract/", "evals/")

#: Where the product reads environment variables (exit criterion 2).
ENV_SCOPE = ("common/", "services/", "ui/", "ui_nice/", "installer/")
ENV_FILES = ("nlp_orchestrator.py",)


def relative(path: Path) -> str:
    return path.relative_to(REPO).as_posix()


def tracked_files(globs: Iterable[str]) -> List[Path]:
    """Files git tracks that match any of *globs* (git pathspecs) and exist on disk."""
    globs = list(globs)
    done = subprocess.run(["git", "ls-files", "-z", "--", *globs], cwd=str(REPO),
                          capture_output=True, check=True, timeout=120)
    names = [name for name in done.stdout.decode("utf-8").split("\0") if name]
    return sorted({REPO / name for name in names if (REPO / name).is_file()})


# ---------------------------------------------------------------------------
# Markdown links
# ---------------------------------------------------------------------------

_FENCE = re.compile(r"^\s*(```|~~~)")
_INLINE_LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_REFERENCE_LINK = re.compile(r"^\s*\[[^\]]+\]:\s*<?(\S+?)>?(?:\s+.*)?$")
_BACKTICKED_MD = re.compile(r"`([^`\s]+\.md)(?:#[^`\s]*)?`")
_EXTERNAL = re.compile(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|//|#)")


def linked_markdown() -> List[Path]:
    """The tracked Markdown exit criterion 1 covers."""
    return [path for path in tracked_files(["*.md"])
            if not relative(path).startswith(LINK_EXCLUDED)]


def _links_in(text: str) -> List[str]:
    targets: List[str] = []
    fenced = False
    for line in text.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced:
            targets += [m.group(1) for m in _INLINE_LINK.finditer(line)]
            reference = _REFERENCE_LINK.match(line)
            if reference:
                targets.append(reference.group(1))
        targets += [m.group(1) for m in _BACKTICKED_MD.finditer(line)]
    return [target for target in targets if not _EXTERNAL.match(target)]


def backticked_md_paths(path: Path) -> Set[str]:
    """The backticked `*.md` paths of one page (these resolve from the repository root too)."""
    return {m.group(1) for m in _BACKTICKED_MD.finditer(path.read_text(encoding="utf-8"))}


def doc_links() -> List[Tuple[Path, str]]:
    """`(file, target)` for every relative link and backticked `*.md` path (fenced code
    included for the backticked paths, which is where commands name files)."""
    found: List[Tuple[Path, str]] = []
    for path in linked_markdown():
        for target in _links_in(path.read_text(encoding="utf-8")):
            found.append((path, target))
    return found


# ---------------------------------------------------------------------------
# Environment variables
# ---------------------------------------------------------------------------

def _is_environ(node: ast.AST) -> bool:
    return (isinstance(node, ast.Name) and node.id == "environ") or (
        isinstance(node, ast.Attribute) and node.attr == "environ")


def _string(node) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _names_in_tree(tree: ast.AST, with_url_table: bool) -> Set[str]:
    names: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.args:
            func = node.func
            reads = (isinstance(func, ast.Attribute) and func.attr == "getenv") or (
                isinstance(func, ast.Name) and func.id == "getenv") or (
                isinstance(func, ast.Attribute) and func.attr in ("get", "setdefault", "pop")
                and _is_environ(func.value))
            if reads and _string(node.args[0]):
                names.add(_string(node.args[0]))
        elif isinstance(node, ast.Subscript) and _is_environ(node.value) and _string(node.slice):
            names.add(_string(node.slice))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            value = _string(node.value) if node.value is not None else None
            if value and any(isinstance(t, ast.Name) and t.id.endswith("_ENV") for t in targets):
                names.add(value)
            # The tables of per-service variables (`MCP_SERVICE_URL_ENV_VARS`,
            # `SERVICE_PORT_ENV_VARS`): their values are variable names.
            if (isinstance(node.value, ast.Dict)
                    and any(isinstance(t, ast.Name) and t.id.endswith("_ENV_VARS") for t in targets)):
                names |= {_string(v) for v in node.value.values if _string(v)}
        if with_url_table:
            value = _string(node)
            if value and re.fullmatch(r"MCP_[A-Z0-9_]+_URL", value):
                names.add(value)
    return names


def env_files() -> List[Path]:
    return [path for path in tracked_files(["*.py"])
            if relative(path).startswith(ENV_SCOPE) or relative(path) in ENV_FILES]


def env_names_read() -> Set[str]:
    """Every environment variable name the product reads, by exit criterion 2's patterns."""
    names: Set[str] = set()
    for path in env_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        names |= _names_in_tree(tree, with_url_table=relative(path).startswith("common/"))
    return names


# ---------------------------------------------------------------------------
# Source comments
# ---------------------------------------------------------------------------

#: The source files exit criterion 3 reads: Python, shell, PowerShell, YAML, Dockerfiles and
#: `.importlinter`, tests outside the spec folders included.
COMMENT_GLOBS = ("*.py", "*.sh", "*.ps1", "*.yml", "*.yaml", "*Dockerfile*", ".importlinter")


def commented_sources() -> List[Path]:
    return [path for path in tracked_files(COMMENT_GLOBS)
            if not relative(path).startswith(SPEC_FOLDERS + (".scratch/",))]


def _python_comments(text: str) -> List[Tuple[int, str]]:
    tokens = tokenize.generate_tokens(io.StringIO(text).readline)
    return [(tok.start[0], tok.string) for tok in tokens if tok.type == tokenize.COMMENT]


def _trailing_hash(line: str) -> int:
    """Index of the `#` that starts a trailing comment (outside quotes, after whitespace), or -1."""
    quote = ""
    for index, char in enumerate(line):
        if quote:
            if char == quote:
                quote = ""
        elif char in "'\"":
            quote = char
        elif char == "#" and (index == 0 or line[index - 1] in " \t"):
            return index
    return -1


def _hash_comments(text: str, block_comments: bool, semicolons: bool) -> List[Tuple[int, str]]:
    found: List[Tuple[int, str]] = []
    in_block = False
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if block_comments and in_block:
            found.append((number, stripped))
            in_block = "#>" not in stripped
            continue
        if block_comments and stripped.startswith("<#"):
            found.append((number, stripped))
            in_block = "#>" not in stripped
            continue
        if stripped.startswith("#") or (semicolons and stripped.startswith(";")):
            found.append((number, stripped))
            continue
        index = _trailing_hash(line)
        if index > 0:
            found.append((number, line[index:].strip()))
    return found


def python_docstrings(path: Path) -> List[Tuple[int, str]]:
    """`(line number of the owner, docstring)` of the module, each class and each function."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: List[Tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            docstring = ast.get_docstring(node, clean=False)
            if docstring:
                found.append((getattr(node, "lineno", 1), docstring))
    return found


def comment_lines(path: Path) -> List[Tuple[int, str]]:
    """`(line number, comment text)` for every comment in *path*.

    Python: the tokenizer's COMMENT tokens (docstrings are strings, not comments). PowerShell:
    `#` comments and `<# ... #>` blocks. Shell, YAML, Dockerfiles, `.importlinter`: `#` lines and
    trailing `#` comments outside quotes (`;` lines too in `.importlinter`, an INI file).
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    name = path.name
    if name.endswith(".py"):
        return _python_comments(text)
    return _hash_comments(text, block_comments=name.endswith(".ps1"),
                          semicolons=name == ".importlinter")


def comment_blocks(comments: List[Tuple[int, str]]) -> List[List[Tuple[int, str]]]:
    """*comments* split into runs on consecutive lines (one multi-line comment each)."""
    blocks: List[List[Tuple[int, str]]] = []
    for number, text in comments:
        if blocks and blocks[-1][-1][0] in (number, number - 1):
            blocks[-1].append((number, text))
        else:
            blocks.append([(number, text)])
    return blocks


# ---------------------------------------------------------------------------
# Text the literal checks read (exit criterion 4)
# ---------------------------------------------------------------------------

#: Where history may stay (the no-history rule), the frozen spec folders, the playbook's own
#: template files (changed upstream, not per project) and vendored code.
TEXT_EXCLUDED = LINK_EXCLUDED + SPEC_FOLDERS + (".playbook/", ".claude/", "ui/components/mol_viewer/vendor/")
TEXT_EXCLUDED_FILES = ("docs/plan.md", "docs/devlog.md")


def text_files() -> List[Tuple[Path, str]]:
    """`(path, text)` of every tracked text file the literal checks read."""
    found: List[Tuple[Path, str]] = []
    for path in tracked_files(["*"]):
        name = relative(path)
        if name.startswith(TEXT_EXCLUDED) or name in TEXT_EXCLUDED_FILES:
            continue
        try:
            found.append((path, path.read_text(encoding="utf-8")))
        except (UnicodeDecodeError, ValueError):
            continue
    return found


def tracker_statuses() -> dict:
    """`{issue file: Status value}` of every tracked tracker issue: the first `Status:` line's
    leading term ("open", "fixed", "partly fixed", "ready-for-human" ...), without the note
    that follows it (a parenthesis, a colon, "in <where>", "by <whom>", a date)."""
    statuses = {}
    for path in tracked_files([".scratch/*/issues/*.md"]):
        for line in path.read_text(encoding="utf-8").splitlines():
            match = re.match(r"\s*Status:\s*(.*)", line)
            if match:
                value = re.match(r"[a-z][a-z-]*(?: (?!in\b|by\b)[a-z][a-z-]*)*", match.group(1))
                statuses[path] = value.group(0) if value else match.group(1).strip()
                break
    return statuses
