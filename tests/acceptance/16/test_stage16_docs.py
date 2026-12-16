"""Stage 16, EC10: `docs/security.md` describes the posture these changes leave, and SEC-01, SEC-03,
SEC-07, SEC-09 and SEC-10 move to closed; `docs/contracts/mcp-envelope.md` and `docs/API.md`
describe the Host rule and the internal-error message.

Host tier, files only. What the pages say beyond the facts checked here (that the posture is
described well) is the reviewer's to judge (`docs/stages/16/acceptance.md`, A-rows for EC10).

    python3 -m pytest tests/acceptance/16/test_stage16_docs.py -p no:cacheprovider
"""

from __future__ import annotations

import re

import pytest
from stage16_support import ALLOWED_HOSTS_ENV, REPO

pytestmark = pytest.mark.acceptance

CLOSED_HERE = ("SEC-01", "SEC-03", "SEC-07", "SEC-09", "SEC-10")


def _text(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """The body of the `## <heading>` section, up to the next `## `."""
    match = re.search(rf"^## {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    assert match, f"no '## {heading}' section"
    return match.group(1)


def _rows(section: str) -> list:
    return [line for line in section.splitlines() if line.lstrip().startswith("| SEC-")]


@pytest.mark.parametrize("finding", CLOSED_HERE)
def test_the_finding_left_the_open_table(finding):
    """EC10: "SEC-01, SEC-03, SEC-07, SEC-09 and SEC-10 move to closed"."""
    open_rows = _rows(_section(_text("docs/security.md"), "Open findings"))

    assert [row for row in open_rows if row.lstrip().startswith(f"| {finding} ")] == [], open_rows


@pytest.mark.parametrize("finding", CLOSED_HERE)
def test_the_finding_is_listed_as_closed(finding):
    closed = _section(_text("docs/security.md"), "Closed")

    assert finding in closed, closed


def test_security_describes_the_host_rule_and_the_settings_folder():
    """EC10: "describes the posture these changes leave": the Host check (and how to widen it), the
    settings file's new folder, and the generic internal-error message."""
    text = _text("docs/security.md")

    assert "no Host check exists" not in text and "No Host-header check" not in _section(text, "Threat model")
    assert ALLOWED_HOSTS_ENV in text
    assert "ui_settings" in text
    assert re.search(r"internal error \(ref", text, re.IGNORECASE), "the internal-error message is not described"


@pytest.mark.parametrize("page", ["docs/contracts/mcp-envelope.md", "docs/API.md"])
def test_the_envelope_pages_describe_the_host_rule(page):
    """EC10: the Host rule — 400, -32600, `Host not allowed`, and the variable that widens it."""
    text = _text(page)

    assert "Host not allowed" in text, page
    assert ALLOWED_HOSTS_ENV in text, page


@pytest.mark.parametrize("page", ["docs/contracts/mcp-envelope.md", "docs/API.md"])
def test_the_envelope_pages_describe_the_internal_error_message(page):
    """EC10: "… and the internal-error message"."""
    text = _text(page)

    assert re.search(r"internal error \(ref", text, re.IGNORECASE), page
    assert "MCPToolError" in text or "ValueError" in text, f"{page} does not say which failures keep their message"


def test_the_envelope_changelog_records_the_change_and_stays_v1():
    """Design, "Contract changes": the envelope stays v1 with a changelog entry for the Host rule."""
    text = _text("docs/contracts/mcp-envelope.md")
    changelog = _section(text, "Changelog")

    assert "Host" in changelog, changelog
    assert not re.search(r"\bv2\b", text), "the envelope must stay v1"
