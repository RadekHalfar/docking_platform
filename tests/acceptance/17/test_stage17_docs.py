"""Stage 17, EC8 (docs and contracts): `docs/security.md` records the confinement rule and what
it does not do, and SEC-02, SEC-05, SEC-08, R0-56 and R0-57 move to closed; the four Tool
contracts' Security sections and changelogs and `mcp-envelope.md` (the body limit) describe the
rules; the documented relative defaults (`./data`, `./data/prepared`) are gone.

Host tier, files only. How well the pages say it is the reviewer's (`docs/stages/17/acceptance.md`).

    python3 -m pytest tests/acceptance/17/test_stage17_docs.py -p no:cacheprovider
"""

from __future__ import annotations

import re

import pytest
from stage17_support import REPO

pytestmark = pytest.mark.acceptance

#: Closed by this stage. R0-56 and R0-57 are the R0 ids of `sanitize_filename`/`validate_pdb_id`
#: and of `from_container_path`/the results viewer; `docs/security.md` files them as SEC rows
#: that name the R0 id.
CLOSED_SEC = ("SEC-02", "SEC-05", "SEC-08")
CLOSED_R0 = ("R0-56", "R0-57")
TOOL_CONTRACTS = ("rcsb-downloader", "ligand-preparer", "protein-preparer", "moldina-runner")

#: Pages a caller reads for Tool arguments.
ARGUMENT_PAGES = ("docs/API.md", "docs/DOCKING_PARAMETERS.md", "docs/DOCKER_DEPLOYMENT.md", "docs/INSTALLATION.md",
                  "README.md", *(f"docs/contracts/{name}.md" for name in (*TOOL_CONTRACTS, "mcp-envelope")))


def _text(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    match = re.search(rf"^## {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    assert match, f"no '## {heading}' section"
    return match.group(1)


def _open_rows() -> list:
    return [line for line in _section(_text("docs/security.md"), "Open findings").splitlines()
            if line.lstrip().startswith("|")]


@pytest.mark.parametrize("finding", CLOSED_SEC)
def test_the_finding_left_the_open_table(finding):
    assert [row for row in _open_rows() if row.lstrip().startswith(f"| {finding} ")] == []


@pytest.mark.parametrize("finding", CLOSED_R0)
def test_no_open_row_is_about_the_r0_finding(finding):
    assert [row for row in _open_rows() if finding in row] == []


@pytest.mark.parametrize("finding", CLOSED_SEC + CLOSED_R0)
def test_the_finding_is_listed_as_closed(finding):
    closed = _section(_text("docs/security.md"), "Closed")
    if finding in CLOSED_R0:
        sec = {"R0-56": "SEC-12", "R0-57": "SEC-06"}[finding]
        assert finding in closed or sec in closed, closed
    else:
        assert finding in closed, closed


def test_security_records_the_confinement_rule_and_its_settings():
    """EC8: "`docs/security.md` records the confinement rule and what it does not do"."""
    text = _text("docs/security.md")

    assert "MCP_PATH_ROOTS" in text
    assert re.search(r"work folder", text, re.IGNORECASE)
    assert "MCP_MAX_REQUEST_BODY_BYTES" in text
    assert "DOCKING_LIGAND_FOLDER_ROOTS" in text


def test_security_says_what_confinement_does_not_do():
    """EC8: "(a caller with the secret can still write inside any one work folder)"."""
    text = _text("docs/security.md")

    assert any(re.search(r"secret", s, re.I) and re.search(r"any (one )?work folder", s, re.I)
               for s in re.split(r"(?<=[.;])\s+", text)), "the residual risk is not stated"


@pytest.mark.parametrize("name", TOOL_CONTRACTS)
def test_each_tool_contracts_security_section_describes_the_refusal(name):
    """EC8: "The four Tool contracts' Security sections … describe the rules": the refusal code
    and the path roots."""
    security = _section(_text(f"docs/contracts/{name}.md"), "Security")

    assert "-32602" in security, security
    assert "MCP_PATH_ROOTS" in security or re.search(r"work folder", security, re.I), security
    assert "Stage 17" not in security, "the section still points at this stage instead of the rule"


@pytest.mark.parametrize("name", TOOL_CONTRACTS)
def test_each_tool_contracts_changelog_records_it_and_stays_v1(name):
    """Design, "Contract changes": "the contracts stay v1 with changelog entries"."""
    changelog = _section(_text(f"docs/contracts/{name}.md"), "Changelog")
    rows = [line for line in changelog.splitlines() if re.match(r"\|\s*\d+\.\d+\.\d+\s*\|", line)]

    assert rows and all(row.split("|")[1].strip().startswith("1.") for row in rows), rows
    assert any(re.search(r"confin|-32602|work folder", row, re.I) for row in rows), rows


def test_the_envelope_contract_describes_the_body_limit():
    """EC8: "`mcp-envelope.md` (the body limit)" — the 413, the variable and its default."""
    text = _text("docs/contracts/mcp-envelope.md")
    changelog = _section(text, "Changelog")

    assert "413" in text and "MCP_MAX_REQUEST_BODY_BYTES" in text
    assert re.search(r"8\s*MiB|8388608", text), "the default limit is not stated"
    assert re.search(r"413|body", changelog, re.I), changelog
    assert all(row.split("|")[1].strip().startswith("1.") for row in changelog.splitlines()
               if re.match(r"\|\s*\d+\.\d+\.\d+\s*\|", row))


@pytest.mark.parametrize("page", ARGUMENT_PAGES)
def test_the_relative_defaults_are_gone(page):
    """EC8: "the documented relative defaults (`./data`, `./data/prepared`) are gone" — no page a
    caller reads shows a Tool path argument as a relative path."""
    text = _text(page)

    assert not re.search(r"\./data\b", text), [line for line in text.splitlines() if "./data" in line]


@pytest.mark.parametrize("name", TOOL_CONTRACTS)
def test_no_schema_or_example_holds_a_relative_path_default(name):
    schema = (REPO / "contracts" / name / f"{name}.v1.schema.json").read_text(encoding="utf-8")

    assert "./data" not in schema
