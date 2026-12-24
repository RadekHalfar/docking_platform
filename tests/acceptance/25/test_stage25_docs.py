"""Stage 25, EC10 (R10-19): history tags leave the pages R10 named, `DOCKING_PARAMETERS.md`'s
"Stage 1…5" headings become **Steps**, and every `#anchor` link between the repository's Markdown
pages resolves.

Host tier, files only. A history tag is a stage id (`Stage 12`, `stage 12b`, `Stages 3`), a review
id (`R10`, `R12-19`, also inside a link such as `reviews/R0-baseline-...`) or a `.scratch/`
pointer. Anchors are GitHub's: a heading's rendered text in lower case, punctuation dropped,
spaces turned into `-`, `-1`, `-2` ... for repeats, plus explicit `<a id>` / `<a name>`; headings
and links inside fenced code do not count.

    python3 -m pytest tests/acceptance/25/test_stage25_docs.py -p no:cacheprovider
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote

import pytest
from stage25_support import REPO, anchor_links, anchors_of, headings_of, read, section, tracked

pytestmark = pytest.mark.acceptance

STAGE_ID = re.compile(r"\b[Ss]tages?\s+\d+[a-z]?\b")
REVIEW_ID = re.compile(r"\bR\d{1,2}(?:-\d+)?\b")
SCRATCH = re.compile(r"\.scratch/")

#: R10's pages, whole (EC10: "the contract changelogs" are checked as sections, below).
WHOLE_PAGES = ("docs/LIGAND_PREPARATION.md", "docs/PROTEIN_PREPARATION.md", "docs/benchmarks/redocking.md",
               "docs/DOCKING_PARAMETERS.md")


def _history_tags(text: str) -> list[str]:
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        for pattern in (STAGE_ID, REVIEW_ID, SCRATCH):
            for match in pattern.finditer(line):
                found.append(f"{number}: {match.group(0)!r} in {line.strip()[:120]}")
    return found


@pytest.mark.parametrize("page", WHOLE_PAGES)
def test_the_page_carries_no_stage_id_review_id_or_scratch_pointer(page):
    """EC10: "None of these pages carries a stage id, review id or `.scratch/` pointer:
    ... `LIGAND_PREPARATION.md`, `PROTEIN_PREPARATION.md`, `docs/benchmarks/redocking.md` and
    `DOCKING_PARAMETERS.md`"."""
    assert _history_tags(read(page)) == []


def _contract_pages() -> list[str]:
    return sorted(p.relative_to(REPO).as_posix() for p in (REPO / "docs" / "contracts").glob("*.md")
                  if not p.name.startswith("_"))


@pytest.mark.parametrize("page", _contract_pages())
def test_the_contract_changelog_carries_no_history_tag(page):
    """EC10: "... the contract changelogs" (each contract page's `## Changelog` section)."""
    changelog = section(read(page), "Changelog")

    assert changelog.strip(), f"{page} has no Changelog section"
    assert _history_tags(changelog) == []


def test_security_keeps_only_its_sec_rows_stage_numbers():
    """EC10: "`docs/security.md` keeps its SEC rows' "Stage N", which Stages 1, 16 and 17's frozen
    checks pin; it loses the rest": no line other than a `SEC-NN` row carries a stage id, a review
    id or a `.scratch/` pointer (the R0 report pointer in the intro and the `R7 S-1` row today), and
    the SEC rows still name their stages."""
    lines = read("docs/security.md").splitlines()
    other = "\n".join(line for line in lines if not re.search(r"\bSEC-\d{2}\b", line))

    assert _history_tags(other) == []
    sec_rows = [line for line in lines if re.match(r"^\|\s*SEC-\d{2}\b", line)]
    assert sec_rows and any(STAGE_ID.search(row) for row in sec_rows), "the SEC rows lost their stages"


def test_docking_parameters_headings_are_steps_1_to_5():
    """EC10: "`DOCKING_PARAMETERS.md`'s headings read "Step 1: …" to "Step 5: …"" (GLOSSARY's
    **Steps**), in order, and no heading reads "Stage N"."""
    headings = headings_of(REPO / "docs" / "DOCKING_PARAMETERS.md")
    steps = [int(m.group(1)) for h in headings if (m := re.match(r"^#{1,6}\s+Step (\d+):\s+\S", h))]

    assert steps == [1, 2, 3, 4, 5], headings
    assert [h for h in headings if re.match(r"^#{1,6}\s+Stage \d", h)] == []


def _markdown_pages() -> list[Path]:
    return tracked("*.md")


def test_every_anchor_link_between_the_markdown_pages_resolves():
    """EC10: "A host-tier check resolves every `#anchor` link between the repo's Markdown pages:
    the ten links into those headings, and the three that are already broken today"."""
    cache: dict[Path, set[str]] = {}
    broken = []
    for page in _markdown_pages():
        for target, anchor in anchor_links(page):
            if re.match(r"^[a-z][a-z0-9+.-]*:", target):
                continue  # http:, https:, mailto: ...
            resolved = (page.parent / unquote(target)).resolve() if target else page.resolve()
            if resolved.suffix.lower() != ".md":
                continue
            if not resolved.is_file():
                broken.append(f"{page.relative_to(REPO).as_posix()}: {target}#{anchor} (no such page)")
                continue
            if resolved not in cache:
                cache[resolved] = {a.lower() for a in anchors_of(resolved)}
            if unquote(anchor).lower() not in cache[resolved]:
                broken.append(f"{page.relative_to(REPO).as_posix()}: {target or '(this page)'}#{anchor}")

    assert broken == [], "\n".join(broken)


#: The links EC10 names: into the renamed headings, and into the box-parameters section.
NAMED_LINKS = (
    ("docs/API.md", "DOCKING_PARAMETERS.md"),
    ("docs/MOLDINA_DOCKING.md", "DOCKING_PARAMETERS.md"),
    ("docs/PROTEIN_PREPARATION.md", "DOCKING_PARAMETERS.md"),
    ("docs/GETTING_STARTED.md", "DOCKING_PARAMETERS.md"),
    ("docs/GUI_GUIDE.md", "DOCKING_PARAMETERS.md"),
    ("docs/DOCKING_PARAMETERS.md", ""),
)


@pytest.mark.parametrize("page, target", NAMED_LINKS)
def test_the_pages_linking_into_docking_parameters_still_do(page, target):
    """EC10's named links: the pages that link into `DOCKING_PARAMETERS.md`'s sections keep a link
    there (the rename moves the anchors, it does not drop the links), and each resolves."""
    links = [anchor for link_target, anchor in anchor_links(REPO / page) if link_target == target]
    anchors = {a.lower() for a in anchors_of(REPO / "docs" / "DOCKING_PARAMETERS.md")}

    assert links, f"{page} no longer links into DOCKING_PARAMETERS.md"
    assert [a for a in links if a.lower() not in anchors] == [], links
