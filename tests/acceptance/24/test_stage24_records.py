"""Stage 24, EC8 and the documentation rows of EC1-EC4: every tightened contract carries its
version and its changelog row, one empty-request rule is written down in one voice, the ADR for
"contract tightening as a minor version" exists, and the contract tooling stays green.

    python3 -m pytest tests/acceptance/24/test_stage24_records.py -p no:cacheprovider
"""

from __future__ import annotations

import re
import subprocess
import sys

import pytest
from stage24_support import REPO

pytestmark = pytest.mark.acceptance

#: Contract page -> the version this stage published it at (EC8).
#:
#: A page's version may only grow: a later additive change publishes a higher minor version on
#: the same page without touching what this stage tightened. So each row below is read as "at
#: least this version", and the changelog row that is pinned is the one of *this* stage's
#: version, not the one at the top of the page.
VERSIONS = {"mcp-envelope": "1.3.0", "moldina-runner": "1.4.0", "ligand-preparer": "1.3.0"}
#: What this stage's own changelog row on each of those pages has to describe.
ROW_STATES = {"mcp-envelope": r"declared type", "moldina-runner": r"applied",
              "ligand-preparer": r"molecule_index"}
#: The two pages whose only change is the empty-request rule -> the version that introduced it.
#: Read the same way: the page stands at least there, and that version's own row states the rule.
MINOR_ROWS = {"protein-preparer": "1.3.0", "rcsb-downloader": "1.3.0"}
#: Every page the empty-request rule has to state (EC3).
EMPTY_REQUEST_PAGES = ("ligand-preparer", "protein-preparer", "rcsb-downloader", "moldina-runner")


def _page(name: str) -> str:
    return (REPO / "docs" / "contracts" / f"{name}.md").read_text(encoding="utf-8")


def _version(text: str) -> str:
    [version] = re.findall(r"^\|\s*Version\s*\|\s*([0-9]+\.[0-9]+\.[0-9]+)\s*\|", text, re.MULTILINE)
    return version


def _as_numbers(version: str) -> tuple:
    return tuple(int(part) for part in version.split("."))


def _changelog_versions(text: str) -> list:
    changelog = text[text.index("## Changelog"):]
    return re.findall(r"^\|\s*([0-9]+\.[0-9]+\.[0-9]+)\s*\|", changelog, re.MULTILINE)


def _changelog_row(text: str, version: str) -> str:
    changelog = text[text.index("## Changelog"):]
    [row] = [line for line in changelog.splitlines()
             if line.strip().startswith(f"| {version} ")]
    return row


@pytest.mark.parametrize("name, version", sorted(VERSIONS.items()))
def test_each_tightened_contract_publishes_its_new_version_with_a_changelog_row(name, version):
    """EC8: "Each contract change (envelope 1.3.0, moldina-runner 1.4.0, ligand-preparer 1.3.0
    ...) has its changelog row".

    The promise is that this stage's tightening was published as a *new* version carrying a
    changelog row that describes it, so the page must stand at that version or above and that
    version's own row must still name what this stage changed. A later additive change may
    publish a higher minor version on the same page; it does not undo this one.
    """
    text = _page(name)

    assert _as_numbers(_version(text)) >= _as_numbers(version), \
        f"{name} is published at {_version(text)}, below the {version} this stage published"
    assert version in _changelog_versions(text), _changelog_versions(text)
    row = _changelog_row(text, version)
    assert len(row.strip("| ")) > 20
    assert re.search(ROW_STATES[name], row, re.IGNORECASE), row


@pytest.mark.parametrize("name", sorted(MINOR_ROWS))
def test_the_two_remaining_pages_get_their_minor_row_for_the_empty_request_rule(name):
    """EC8: "protein-preparer and rcsb-downloader minor rows for the empty-request rule".

    The rule is looked for in the row of the version that introduced it, so a later version's
    row describes only its own change. Whatever version the page publishes has a row too.
    """
    text = _page(name)
    version = _version(text)
    introduced = MINOR_ROWS[name]

    assert _as_numbers(version) >= _as_numbers(introduced), \
        f"{name} is published at {version}, below the {introduced} that introduced the rule"
    assert version in _changelog_versions(text), _changelog_versions(text)
    assert introduced in _changelog_versions(text), _changelog_versions(text)
    row = _changelog_row(text, introduced)
    assert re.search(r"empty|nothing", row, re.IGNORECASE), row


def test_the_envelope_page_and_the_api_page_state_the_declared_type_case_the_same_way():
    """EC1: "`docs/contracts/mcp-envelope.md` (Version 1.3.0, a changelog row) and `docs/API.md`
    list the new `-32602` case identically."""
    envelope = _page("mcp-envelope")
    api = (REPO / "docs" / "API.md").read_text(encoding="utf-8")

    [api_row] = [line for line in api.splitlines() if line.strip().startswith("| -32602 ")]
    assert "declared type" in api_row.lower(), api_row
    assert "declared type" in envelope.lower(), "the envelope page does not state the type check"
    assert re.search(r"declared type", _changelog_row(envelope, "1.3.0"), re.IGNORECASE), \
        _changelog_row(envelope, "1.3.0")


def test_the_dock_contract_states_the_box_refusal():
    """EC2: "The contract page gains the Errors row and the Semantics sentence, as a minor
    version (1.4.0)."""
    text = _page("moldina-runner")
    errors = text[text.index("## Errors"):]
    semantics = text[text.index("## Semantics"): text.index("## Errors")]

    assert re.search(r"box", errors, re.IGNORECASE) and "-32000" in errors
    assert re.search(r"box.*(atom|receptor)", semantics, re.IGNORECASE | re.DOTALL)


def test_the_dock_contract_documents_the_applied_values():
    """EC5: "This is an additive field in the moldina-runner contract."""
    text = _page("moldina-runner")

    assert "applied" in text
    assert all(field in text for field in ("exhaustiveness", "population", "num_modes", "energy_range"))


def test_the_ligand_contract_documents_the_record_positions_and_the_unwritten_format():
    """EC4: "Contract `ligand-preparer` 1.3.0 documents it"; EC7's reply field belongs to the
    same page."""
    text = _page("ligand-preparer")

    assert "molecule_index" in text
    assert re.search(r"(unreadable|cannot be read|could not be read|cannot read)", text, re.IGNORECASE), \
        "the page does not say what happens to a record RDKit cannot read"
    assert re.search(r"(position|file order)", text, re.IGNORECASE), \
        "the page does not say that molecule_index is the record's position in the file"
    assert re.search(r"(not written|cannot write|never written)", text, re.IGNORECASE), \
        "the page does not say that a format it cannot write is reported"


@pytest.mark.parametrize("name", EMPTY_REQUEST_PAGES)
def test_every_service_contract_states_the_empty_request_rule(name):
    """EC3: "The docstrings, `common/batch_status.py`, GLOSSARY's **Partial** entry and the four
    contract pages state one rule.\""""
    text = _page(name)

    assert re.search(r"`?tool`?\W{0,12}\"?request\"?", text), \
        f"{name} does not state the entry an empty request is answered with"
    assert re.search(r"(empty|nothing to )", text, re.IGNORECASE), \
        f"{name} does not state the empty-request rule"


def test_the_glossary_no_longer_makes_the_empty_dock_an_exception():
    """EC3: GLOSSARY's **Partial** entry states the one rule, with no exception for a docking
    call with no ligands."""
    glossary = (REPO / "GLOSSARY.md").read_text(encoding="utf-8")
    entry = glossary[glossary.index("**Partial**:"):]
    entry = entry[: entry.index("\n\n**")]

    assert not re.search(r"exception.{0,120}(dock|ligand)", entry, re.IGNORECASE | re.DOTALL), entry
    assert "reports *ok*" not in entry, entry


def test_the_shared_batch_rule_states_the_one_rule():
    """EC3: "`common/batch_status.py` ... state[s] one rule" — the module that every service
    reads for its status."""
    text = (REPO / "common" / "batch_status.py").read_text(encoding="utf-8")

    assert "zero work is not success" in text
    assert not re.search(r"exception.{0,120}(dock|ligand)", text, re.IGNORECASE | re.DOTALL), text


def test_the_runners_docstring_states_the_empty_request_rule():
    """EC3: "The docstrings ... state one rule" — `run_docking`'s own, which must not
    promise that an empty batch is reported `ok`."""
    from services.moldina_runner import MoldinaRunner

    text = MoldinaRunner.run_moldina_docking.__doc__ or ""

    assert re.search(r"ligand_paths.{0,200}(refus|empty)", text, re.IGNORECASE | re.DOTALL) \
        or re.search(r"(refus|empty).{0,200}ligand_paths", text, re.IGNORECASE | re.DOTALL), text
    assert not re.search(r"empty batch.{0,80}ok", text, re.IGNORECASE | re.DOTALL), text


def test_the_contract_tightening_adr_records_the_rule():
    """EC8: "`docs/adr/0004-contract-tightening-as-a-minor-version.md` records the rule"."""
    path = REPO / "docs" / "adr" / "0004-contract-tightening-as-a-minor-version.md"

    assert path.is_file(), f"{path} is missing"
    text = path.read_text(encoding="utf-8").lower()

    assert "minor" in text and "tighten" in text
    assert "decision" in text and "consequence" in text


@pytest.mark.parametrize("tool", ["tools/check_contracts.py", "tools/ci_guard.py"])
def test_the_contract_and_ci_guards_stay_green(tool):
    """EC8: "`python3 tools/check_contracts.py` is clean.\""""
    finished = subprocess.run([sys.executable, str(REPO / tool)], cwd=str(REPO),
                              capture_output=True, text=True)

    assert finished.returncode == 0, finished.stdout + finished.stderr
