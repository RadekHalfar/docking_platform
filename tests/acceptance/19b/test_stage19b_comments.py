"""Stage 19b, EC3 (comment hygiene) and the R0-96 scope item behind it: an open item lives in
the tracker or the plan's Future Work, and a code comment at most points at it with a
`Revisit (<row>, ...)` pointer (CODING_STANDARDS.md).

Host tier, tracked files only. A comment is what `comment_lines` reads: Python's `#` comments
(docstrings are strings, see "Not covered" in `docs/stages/19b/acceptance.md`), `#` comments in
shell, YAML, Dockerfiles and `.importlinter`, and PowerShell's `#` and `<# ... #>`. Spec folders
(`tests/acceptance/`, `tests/characterization/`, `tests/contract/`, `evals/`) are frozen and are
not read; every other test file is.

    python3 -m pytest tests/acceptance/19b/test_stage19b_comments.py -p no:cacheprovider
"""

from __future__ import annotations

import re

import pytest
from stage19b_support import (
    REPO,
    comment_blocks,
    comment_lines,
    commented_sources,
    python_docstrings,
    relative,
    tracked_files,
)

pytestmark = pytest.mark.acceptance

OPEN_ITEM_WORDING = re.compile(r"known limitation|design debt|NOTE \(known", re.IGNORECASE)
PHASE = re.compile(r"\bPhases? \d")
POINTER = re.compile(r"\bStages? \d+[a-z]?\b|\bR\d+-\d+\b")
REVISIT = "Revisit ("

#: EC3's allow-list: a comment naming a spec or eval folder may carry that folder's stage id.
SPEC_FOLDER_POINTER = re.compile(r"tests/(acceptance|characterization|contract)/|evals/")
IMPORT_LINE = re.compile(r"^\s+\S+\s*->\s*\S+")


def _findings(pattern) -> list:
    found = []
    for path in commented_sources():
        for number, text in comment_lines(path):
            if pattern.search(text):
                found.append(f"{relative(path)}:{number}: {text}")
    return found


def test_no_comment_carries_an_open_item_as_known_limitation_or_design_debt():
    """EC3: no "known limitation", "design debt" or "NOTE (known" in source comments
    (`nlp_orchestrator.py`'s "known design debt", `workflow_llm_parser.py`'s geometry fallback
    and the "NOTE (known limitation)" comments whose rows exist)."""
    found = _findings(OPEN_ITEM_WORDING)

    assert found == [], "\n".join(found)


def test_no_comment_names_a_phase():
    """EC3: no `Phase <n>` in source comments."""
    found = _findings(PHASE)

    assert found == [], "\n".join(found)


def _importlinter_ratchet_pointer(path, number: int) -> bool:
    """`.importlinter`'s ratchet pointer: the comment line(s) directly above an `ignore_imports`
    entry, naming its baseline finding."""
    if path.name != ".importlinter":
        return False
    lines = path.read_text(encoding="utf-8").splitlines()
    for line in lines[number:]:
        if line.strip().startswith(("#", ";")):
            continue
        return IMPORT_LINE.match(line) is not None
    return False


def _ids_outside_pointers(path) -> list:
    """The comment lines of *path* naming a stage or review id outside a Revisit pointer and
    outside the allow-list."""
    found = []
    for block in comment_blocks(comment_lines(path)):
        in_pointer = False
        for number, text in block:
            in_pointer = in_pointer or REVISIT in text
            if not POINTER.search(text) or in_pointer:
                continue
            if SPEC_FOLDER_POINTER.search(text) or _importlinter_ratchet_pointer(path, number):
                continue
            found.append((number, text))
    return found


def test_stage_and_review_ids_only_on_revisit_pointers():
    """EC3: "`Stage <n>` or `R<n>-<n>` only on a `Revisit (` line or on the named allow-list
    (`.importlinter`'s ratchet pointer, eval and spec-folder pointers)". A Revisit pointer is
    one comment, which may run over several lines: every line of a comment block from its
    `Revisit (` on counts as the pointer (the trigger sits on its last line)."""
    found = [f"{relative(path)}:{number}: {text}"
             for path in commented_sources() for number, text in _ids_outside_pointers(path)]

    assert found == [], "\n".join(found)


def test_the_comment_reader_sees_every_kind_of_source_the_criterion_names():
    """Guard for EC3: each file kind EC3 lists yields comments, so the checks above cannot pass
    by reading nothing; spec folders are not read."""
    kinds = {".py": 0, ".sh": 0, ".ps1": 0, ".yml": 0, "Dockerfile": 0}
    sources = commented_sources()
    for path in sources:
        for kind in kinds:
            if path.name.endswith(kind) or (kind == "Dockerfile" and "Dockerfile" in path.name):
                kinds[kind] += len(comment_lines(path))

    assert all(kinds.values()), kinds
    assert not [p for p in sources if relative(p).startswith(("tests/acceptance/", "evals/"))]
    assert any(relative(p).startswith("tests/") for p in sources), "tests outside the spec folders are read"


def test_a_pointer_outside_a_revisit_comment_is_reported(tmp_path):
    """Negative case for EC3's rule: a stage id in a plain comment is found; the same id inside
    a multi-line `Revisit (` comment, or beside a spec-folder path, is not."""
    probe = tmp_path / "probe.py"
    probe.write_text("x = 1  # added in Stage 4\n"
                     "# Revisit (R1-19, docs/reviews/R1-2026-12-03.md): symptom.\n"
                     "# Trigger: before Stage 20.\n"
                     "\n"
                     "# The Stage 5 acceptance checks (tests/acceptance/5/) read this.\n", encoding="utf-8")
    flagged = [number for number, _ in _ids_outside_pointers(probe)]

    assert flagged == [1], flagged


# ---------------------------------------------------------------------------
# R0-96: a pointer names its home
# ---------------------------------------------------------------------------

def _homes_text() -> str:
    """The proper homes of an open item: the plan (its Future Work), the tracker, the reviews."""
    pages = tracked_files(["docs/plan.md", ".scratch/*.md", "docs/reviews/*.md"])
    return "\n".join(page.read_text(encoding="utf-8") for page in pages)


def _revisit_texts(path) -> list:
    texts = [(number, text) for number, text in
             ((block[0][0], " ".join(t.lstrip("#").strip() for _, t in block))
              for block in comment_blocks(comment_lines(path)))]
    if path.name.endswith(".py"):
        texts += python_docstrings(path)
    return texts


def _names_a_home(inside: str, homes: str) -> bool:
    items = [item.strip(" #\t") for item in re.split(r",|;|\bwith\b", " ".join(inside.split()))]
    for item in items:
        if not item:
            continue
        if "/" in item and (REPO / item.split("#", 1)[0].strip()).exists():
            return True
        if item in homes:
            return True
    return False


def test_every_revisit_pointer_names_a_row_that_exists():
    """Scope, R0-96: "each open item living only in a code comment gets a tracker issue or a
    Future Work row and the comment becomes a `Revisit (<row>, …)` pointer". Every `Revisit (`
    in a comment or docstring names, inside its parentheses, a file that exists or an id found in
    `docs/plan.md`, the tracker (`.scratch/`) or `docs/reviews/`."""
    homes = _homes_text()
    dangling = []
    for path in commented_sources():
        for number, text in _revisit_texts(path):
            for match in re.finditer(r"Revisit \(([^)]*)\)", text):
                if not _names_a_home(match.group(1), homes):
                    dangling.append(f"{relative(path)}:{number}: Revisit ({match.group(1)})")

    assert dangling == [], "\n".join(dangling)


def test_the_file_locks_remaining_gap_is_a_pointer_or_gone():
    """Scope, R0-96: `common/file_io.py`'s remaining lock gap (in `FileLock`'s docstring) gets
    its row, and the text becomes a `Revisit (` pointer or goes."""
    path = REPO / "common" / "file_io.py"
    paragraphs = [paragraph for _, docstring in python_docstrings(path)
                  for paragraph in re.split(r"\n\s*\n", docstring)]
    paragraphs += [" ".join(t for _, t in block) for block in comment_blocks(comment_lines(path))]
    gaps = [" ".join(p.split()) for p in paragraphs if re.search(r"\bgap\b", p, re.IGNORECASE)]

    assert [p for p in gaps if REVISIT not in p] == [], gaps
