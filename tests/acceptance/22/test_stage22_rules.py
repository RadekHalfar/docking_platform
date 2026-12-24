"""Stage 22 acceptance: the rules the port brings, read from the source and the docs (exit criteria
2, 3, 5 and 6). Comments and docstrings do not count where the source is parsed.

    python3 -m pytest tests/acceptance/22 -p no:cacheprovider
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[3]
PACKAGE = REPO / "services" / "rcsb_downloader"
ADAPTER = PACKAGE / "structure_source.py"
CLI = REPO / "nlp_orchestrator.py"

#: Folders holding the product's Python (the tests and evals are not product code).
SOURCE_ROOTS = ("common", "services", "ui", "ui_nice", "installer", "tools")


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _rel(path: Path) -> str:
    return path.relative_to(REPO).as_posix()


def _product_sources() -> list:
    """Every product `.py`: the CLI, the repo-root modules and the source folders above."""
    sources = [CLI, *sorted(REPO.glob("*.py"))]
    for root in SOURCE_ROOTS:
        sources += sorted((REPO / root).rglob("*.py"))
    return sources


# ---------------------------------------------------------------------------
# EC2 — no test patches `requests` in the downloader or the adapter
# ---------------------------------------------------------------------------

_PATCH_TARGET = re.compile(r"services\.rcsb_downloader(?:\.structure_source)?\.requests\b")


def _patches_of_requests(path: Path) -> list:
    """The calls in *path* that patch `requests` inside the downloader or the adapter: any call
    given a dotted target such as `"services.rcsb_downloader.requests.get"` (`patch(...)`,
    `monkeypatch.setattr(...)`), and, in a file that names the downloader, any
    `setattr(<module>, "requests", ...)` or `patch.object(<module>, "requests", ...)`."""
    text = path.read_text(encoding="utf-8", errors="replace")
    found = []
    for node in ast.walk(ast.parse(text)):
        if not isinstance(node, ast.Call):
            continue
        strings = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        if any(_PATCH_TARGET.search(s) for s in strings):
            found.append(node.lineno)
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        if ("rcsb_downloader" in text and name in ("setattr", "object") and len(node.args) > 1
                and isinstance(node.args[1], ast.Constant) and node.args[1].value == "requests"):
            found.append(node.lineno)
    return found


def test_no_test_patches_requests_inside_the_downloader_or_the_adapter():
    """EC2: "No test patches `requests` in `services.rcsb_downloader` or in `structure_source`. A
    grep test checks this over `tests/`, frozen folders included." Calls are read from the parsed
    source, so a docstring that mentions such a target does not count."""
    offenders = [f"{_rel(path)}:{line}" for path in sorted((REPO / "tests").rglob("*.py"))
                 for line in _patches_of_requests(path)]

    assert offenders == [], "\n".join(offenders)


# ---------------------------------------------------------------------------
# EC3 — no `requests` exception type is named outside the adapter
# ---------------------------------------------------------------------------

REQUESTS_ERRORS = {"RequestException", "HTTPError", "Timeout", "SSLError", "JSONDecodeError", "InvalidJSONError"}


def _requests_names(path: Path) -> list:
    found = []
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Import):
            found += [f"import {a.name}" for a in node.names if a.name.split(".")[0] == "requests"]
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "requests":
            found.append(f"from {node.module} import ...")
        elif isinstance(node, ast.Attribute) and node.attr in REQUESTS_ERRORS:
            found.append(node.attr)
        elif isinstance(node, ast.Name) and node.id in REQUESTS_ERRORS:
            found.append(node.id)
    return found


def test_the_adapter_is_the_only_module_of_the_downloader_that_knows_requests():
    """EC3: "No `requests` exception type is named outside the adapter." The downloader, its server
    and the fake neither import `requests` nor name one of its exception types."""
    modules = sorted(p for p in PACKAGE.rglob("*.py") if p.resolve() != ADAPTER.resolve())
    assert PACKAGE / "__init__.py" in modules and PACKAGE / "structure_source_fake.py" in modules, modules

    named = {_rel(p): _requests_names(p) for p in modules}

    assert {name: found for name, found in named.items() if found} == {}


# ---------------------------------------------------------------------------
# EC5 — the port table
# ---------------------------------------------------------------------------

def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    rest = text[start + len(heading):]
    end = re.search(r"^#{1,2} ", rest, flags=re.MULTILINE)
    return rest[: end.start()] if end else rest


def _rows(section: str) -> list:
    return [[cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in section.splitlines() if line.strip().startswith("|")]


def test_the_port_table_lists_structure_source():
    """EC5: "`docs/architecture.md`'s port table lists `StructureSource`: category true-external,
    adapter `RcsbStructureSource`, fake `FakeStructureSource`, suite `tests/contract/22/`."""
    rows = _rows(_section((REPO / "docs" / "architecture.md").read_text(encoding="utf-8"), "## Ports"))
    found = [row for row in rows if re.fullmatch(r"`?StructureSource`?", row[0])]

    assert len(found) == 1, rows
    port, category, adapters, fake, suite = found[0][:5]
    assert re.sub(r"[-\s]+", " ", category).lower() == "true external", category
    assert "RcsbStructureSource" in adapters, adapters
    assert "FakeStructureSource" in fake, fake
    assert "tests/contract/22/" in suite, suite


def test_rcsb_no_longer_has_port_today_none():
    """EC5: "The "Port today: none" line is gone": RCSB's row in the dependency table names the
    port."""
    text = (REPO / "docs" / "architecture.md").read_text(encoding="utf-8")
    rows = [row for row in _rows(_section(text, "## External dependencies")) if "RCSB" in row[0]]

    assert len(rows) == 1, rows
    port_today = rows[0][-1]
    assert not port_today.lower().startswith("none"), port_today
    assert "StructureSource" in port_today, port_today


def test_r5_17_is_no_longer_future_work():
    """EC5: "R5-17 is closed": its Future Work row is gone from the plan."""
    future = _section((REPO / "docs" / "plan.md").read_text(encoding="utf-8"), "# Future Work")

    assert [row for row in _rows(future) if row[0].startswith("R5-17")] == []


# ---------------------------------------------------------------------------
# EC6 — one component-ID shape check
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("HEM", True), ("hem", True), ("A", True), ("ATP", True), ("A1II9", True), (" HEM ", True), ("HEM\n", True),
    ("HEME5", True), ("ABCDEF", False), ("", False), ("   ", False), (None, False), ("ATP!", False),
    ("adenosine triphosphate", False), ("A-1", False), ("HÉM", False), ("../HEM", False),
])
def test_is_probable_component_id_allows_one_to_five_ascii_letters_or_digits(value, expected):
    """EC6 and the public interface: `is_probable_component_id(value, *, max_length=5)`, the rule
    every caller now takes (1-5 ASCII letters or digits, surrounding space allowed), as GLOSSARY's
    **Structure source** entry has it."""
    from services.rcsb_downloader.structure_source import is_probable_component_id

    assert is_probable_component_id(value) is expected


@pytest.mark.parametrize("value, expected", [("HEM", True), ("HEME", True), ("HEME5", False), ("A1II9", False)])
def test_a_caller_can_ask_the_shared_check_for_a_shorter_cap(value, expected):
    """The public interface's `max_length` option still narrows the rule. No caller asks for a
    shorter cap any more (R10-17); the next check is what holds that."""
    from services.rcsb_downloader.structure_source import is_probable_component_id

    assert is_probable_component_id(value, max_length=4) is expected


def _narrowed_caps(path: Path) -> list:
    """The calls of the shared check in *path* that ask it for a cap other than its five
    characters (`max_length=` anything but the literal 5)."""
    found = []
    for node in ast.walk(_tree(path)):
        if not isinstance(node, ast.Call):
            continue
        if getattr(node.func, "attr", getattr(node.func, "id", "")) != "is_probable_component_id":
            continue
        for keyword in node.keywords:
            if keyword.arg == "max_length" and not (isinstance(keyword.value, ast.Constant)
                                                    and keyword.value.value == 5):
                found.append(f"{_rel(path)}:{node.lineno}")
    return found


def test_the_cli_takes_a_five_character_id_through_the_shared_check():
    """EC6 as Stage 23's EC6 settles it (R10-17, `.scratch/stage17-findings/issues/01`): a component
    id is 1-5 characters in the CLI as everywhere else. The promise Stage 22 keeps is that the CLI's
    answer comes from the shared check and not from a copy of its own, so the CLI's module global is
    that check, and no product module asks the check for a shorter cap."""
    import nlp_orchestrator as cli
    from services.rcsb_downloader.structure_source import is_probable_component_id

    assert cli.is_probable_component_id is is_probable_component_id
    answers = [is_probable_component_id(v) for v in ("HEM", "HEME5", "A1I98", "adenosine triphosphate")]
    assert answers == [True, True, True, False]

    narrowed = sorted({line for path in _product_sources() for line in _narrowed_caps(path)})
    assert narrowed == [], narrowed


def _imports_the_check(path: Path) -> bool:
    return any(isinstance(node, ast.ImportFrom) and (node.module or "").endswith("structure_source")
               and "is_probable_component_id" in [a.name for a in node.names]
               for node in ast.walk(_tree(path)))


@pytest.mark.parametrize("path", [CLI, PACKAGE / "__init__.py"], ids=["cli", "downloader"])
def test_the_cli_and_the_downloader_both_import_the_one_check(path):
    """EC6: "the CLI and the downloader both import it (R3-25)"."""
    assert _imports_the_check(path), f"{_rel(path)} does not import is_probable_component_id from structure_source"


_COMPONENT_ID_REGEX = re.compile(r"\[(?:A-Za-z0-9|0-9A-Za-z|A-Z0-9|0-9A-Z|a-zA-Z0-9|0-9a-zA-Z)\]\{1,\d\}")


def test_the_component_id_regex_lives_only_in_structure_source():
    """EC6: "`is_probable_component_id` is the only regex for component IDs." Product code outside
    `structure_source.py` holds no `[A-Za-z0-9]{1,N}`-style pattern."""
    sources = _product_sources()
    holders = sorted({_rel(p) for p in sources if _COMPONENT_ID_REGEX.search(p.read_text(encoding="utf-8"))})

    assert set(holders) <= {"services/rcsb_downloader/structure_source.py"}, holders
