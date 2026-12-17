"""Stage 19b, EC1 (every relative link and backticked `*.md` path resolves) and EC2 (every
environment variable the product reads appears in `docs/install.md`).

Host tier, tracked files only.

    python3 -m pytest tests/acceptance/19b/test_stage19b_links_and_env.py -p no:cacheprovider
"""

from __future__ import annotations

import re
from urllib.parse import unquote

import pytest
from stage19b_support import REPO, backticked_md_paths, doc_links, env_names_read, linked_markdown, relative

pytestmark = pytest.mark.acceptance

#: EC1's allow-list: names that are explicitly conditional or relative to a folder the text
#: names rather than to the page. Keyed by the target, so a page may move the sentence.
CONDITIONAL_OR_FOLDER_RELATIVE = {
    "GLOSSARY-MAP.md": "conditional: read 'if it exists' (docs/agents/domain.md)",
    "map.md": "relative to a wayfinding effort's `.scratch/<effort>/` folder",
    "spec.md": "relative to a tracker feature's `.scratch/<feature>/` folder",
    "stage.md": "relative to a stage folder",
    "acceptance.md": "relative to a stage folder",
}

#: EC2's allow-list: names the code reads that are not settings of the product.
NOT_SETTINGS = {"HTTP_HOST", "USER", "ProgramFiles"}


# ---------------------------------------------------------------------------
# EC1: links
# ---------------------------------------------------------------------------

def _is_pattern(target: str) -> bool:
    """A placeholder or glob (`docs/stages/<id>/stage.md`, `{4,6}`), not a path."""
    return any(char in target for char in "<>*{}")


def _resolves(page, target: str, backticked: bool) -> bool:
    path = unquote(target.split("#", 1)[0])
    if not path:
        return True
    if (page.parent / path).exists():
        return True
    # A backticked path names a file the way commands do: from the repository root.
    return backticked and (REPO / path).exists()


def test_every_relative_link_and_backticked_md_path_resolves():
    """EC1: "every relative link and every backticked `*.md` path in tracked Markdown outside
    `.scratch/`, `docs/reviews/`, `docs/archive/` and `docs/stages/` resolves". A Markdown link
    resolves from its page's folder, as a renderer reads it; a backticked path from its page's
    folder or from the repository root."""
    backticked_by_page = {}
    broken = []
    for page, target in doc_links():
        if _is_pattern(target) or target in CONDITIONAL_OR_FOLDER_RELATIVE:
            continue
        if page not in backticked_by_page:
            backticked_by_page[page] = backticked_md_paths(page)
        if not _resolves(page, target, target in backticked_by_page[page]):
            broken.append(f"{relative(page)}: {target}")

    assert broken == [], "\n".join(broken)


def test_the_link_finder_reads_the_pages_ec1_covers():
    """Guard for EC1: the finder is not vacuous. It reads README.md and docs/install.md, finds
    links in them, and reads nothing from the excluded history folders."""
    pages = {relative(page) for page in linked_markdown()}
    links = doc_links()

    assert {"README.md", "docs/install.md", "GLOSSARY.md"} <= pages, sorted(pages)
    assert not [p for p in pages if p.startswith((".scratch/", "docs/reviews/", "docs/archive/", "docs/stages/"))]
    assert any(relative(page) == "README.md" for page, _ in links)
    assert len(links) >= 50, len(links)


def test_a_broken_link_is_reported():
    """Negative case for EC1's rule: a link to a missing page does not resolve; a placeholder
    is a pattern, not a path."""
    readme = REPO / "README.md"

    assert not _resolves(readme, "docs/no-such-page-19b.md", backticked=True)
    assert _resolves(readme, "docs/install.md#native-run", backticked=False)
    assert _is_pattern("docs/stages/<id>/stage.md")


# ---------------------------------------------------------------------------
# EC2: environment variables
# ---------------------------------------------------------------------------

def _install_text() -> str:
    return (REPO / "docs" / "install.md").read_text(encoding="utf-8")


def _named(name: str, text: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])", text) is not None


def test_every_environment_variable_the_product_reads_is_in_install_md():
    """EC2: "every name the product reads (`os.getenv`, `environ.get`, `environ[…]`, `*_ENV =
    "…"` constants and the `MCP_*_URL` table in `common/`, `services/`, `ui/`, `ui_nice/`,
    `nlp_orchestrator.py`, `installer/`) appears in `docs/install.md` (allow-list: `HTTP_HOST`,
    `USER`, `ProgramFiles`)"."""
    text = _install_text()
    missing = sorted(name for name in env_names_read() - NOT_SETTINGS if not _named(name, text))

    assert missing == [], f"docs/install.md does not name: {missing}"


def test_the_env_finder_reaches_every_place_the_stage_names():
    """Guard for EC2: the finder sees the variables the stage file names as read today
    (a constant in `common/`, a `getenv` in `services/`, `ui/` and the CLI, the URL table), so
    the check above cannot pass by finding nothing."""
    names = env_names_read()
    expected = {"CACHE_DIR", "DOCKING_ALLOWED_HOSTS", "LLM_ENDPOINT", "LLM_PROVIDER", "LLM_MODEL",
                "LLM_API_KEY", "LLM_BASE_URL", "CLARIFICATION_MODE", "DOCKING_PLATFORM_SETTINGS_FILE",
                "RCSB_SEARCH_URL", "MCP_SHARED_SECRET", "MOLDINA_PATH", "MCP_RCSB_DOWNLOADER_URL",
                "MCP_LIGAND_PREPARER_URL", "MCP_PROTEIN_PREPARER_URL", "MCP_MOLDINA_RUNNER_URL"}

    assert expected <= names, sorted(expected - names)


def test_install_md_says_what_moldina_runner_does_with_cache_dir():
    """Scope, R0-52: the table documents that moldina-runner does not read `CACHE_DIR` (fork 2;
    either way the fork goes, the line naming `CACHE_DIR` says what moldina-runner does)."""
    lines = [line for line in _install_text().splitlines() if _named("CACHE_DIR", line)]

    assert lines, "docs/install.md does not name CACHE_DIR"
    assert any(re.search(r"moldina", line, re.IGNORECASE) for line in lines), "\n".join(lines)
