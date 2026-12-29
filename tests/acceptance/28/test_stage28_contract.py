"""Stage 28 acceptance, host tier: the contract for the two additive result fields (EC6), the
stage file's record of the two real receptors (EC7's recorded half), and the tier manifest that
makes the receptor-tier checks run in CI.

No chemistry: the schema, the committed producer examples, `tools/check_contracts.py`, the
contract page, the `returns` map the Tool declares through `tools/list`, `tools/tiers.py` and
`docs/stages/28/stage.md`.

    PLAYBOOK_RUN_ALL_SPECS=1 python3 -m pytest tests/acceptance/28/test_stage28_contract.py \
      -p no:cacheprovider

Both properties must be **optional**: `tests/service_stubs.py::stub_protein_preparer` overrides
`_prepare_through_polymer` wholesale, and its reply is checked against this schema by the frozen
contract-tier producer check (`tests/contract/14/test_14_producers.py`).
"""

from __future__ import annotations

import re

import pytest
from stage28_support import (
    CONTRACT_PAGE,
    CONTRACT_VERSION,
    ID_KEYS,
    NEW_FIELDS,
    RECEPTOR_TIER_FILE,
    REQUIRED_BEFORE,
    declared_returns,
    load_json,
    output_of,
    page_text,
    prepared_protein_definition,
    result_examples,
    run_tool,
    schema,
    stage_file_text,
)

pytestmark = pytest.mark.acceptance


def _properties() -> dict:
    return prepared_protein_definition().get("properties", {})


def _version(text: str) -> tuple:
    [version] = re.findall(r"^\|\s*Version\s*\|\s*([0-9]+\.[0-9]+\.[0-9]+)\s*\|", text, re.MULTILINE)
    return tuple(int(part) for part in version.split("."))


def _changelog_rows(text: str) -> dict:
    changelog = text[text.index("## Changelog"):]
    rows = {}
    for line in changelog.splitlines():
        match = re.match(r"^\|\s*([0-9]+\.[0-9]+\.[0-9]+)\s*\|", line.strip())
        if match:
            rows[match.group(1)] = line
    return rows


# ---------------------------------------------------------------------------
# EC6 — the schema
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("field", NEW_FIELDS)
def test_the_schema_declares_the_new_field_as_an_optional_property(field):
    """EC6: "The contract declares both fields optional" — in
    `$defs.preparedProtein.properties`, and **not** in its `required` list."""
    definition = prepared_protein_definition()

    assert field in definition.get("properties", {}), sorted(definition.get("properties", {}))
    assert field not in definition.get("required", []), definition.get("required")


def test_the_result_fields_earlier_stages_made_required_stay_required():
    """EC6, the other half of "optional": the new properties join the entry, they do not loosen it.
    `charges`, `ph_applied` and `preparation_version` are pinned as required by the frozen
    acceptance 14 check, and the rest of today's list stays with them."""
    required = prepared_protein_definition().get("required", [])

    assert set(REQUIRED_BEFORE) <= set(required), sorted(set(REQUIRED_BEFORE) - set(required))


def test_the_schema_says_what_dropped_residue_ids_holds():
    """Public interface 3: "`dropped_residue_ids`: the dropped residues as
    `{"chain", "number", "name"}` objects" — an array of objects declaring the identity triple."""
    field = _properties().get("dropped_residue_ids", {})

    assert field.get("type") == "array", field
    item = field.get("items", {})
    assert set(ID_KEYS) <= set(item.get("properties", {})), sorted(item.get("properties", {}))
    assert field.get("description", "").strip(), "the field says nothing about what it holds"


def test_the_schema_says_what_renumbered_residues_holds():
    """Public interface 3: "`renumbered_residues`: the map `renumber_insertion_codes` returned,
    empty for a receptor without insertion codes" — an object, described."""
    field = _properties().get("renumbered_residues", {})

    assert field.get("type") == "object", field
    assert field.get("description", "").strip(), "the field says nothing about what it holds"


# ---------------------------------------------------------------------------
# EC6 — the examples and the checker
# ---------------------------------------------------------------------------

def test_every_committed_example_validates_against_the_schema():
    """EC6: "every example validates"."""
    from jsonschema import Draft202012Validator

    whole = schema()
    kept = {key: whole[key] for key in ("$schema", "$id", "$defs") if key in whole}
    validator = Draft202012Validator({**kept, "$ref": "#/$defs/prepare_proteins"})
    found = result_examples()
    assert found, "no prepare_proteins example is committed"

    for path in found:
        errors = [f"{error.json_path}: {error.message}" for error in validator.iter_errors(load_json(path))]
        assert errors == [], (path.name, errors)


def test_a_producer_example_shows_both_new_fields_with_real_values():
    """EC6: "The committed examples gain the fields" — at least one `prepare_proteins` example
    carries both, with `dropped_residue_ids` naming the same residues as `dropped_residues` (the
    examples come from runs with no name split across chains) and `renumbered_residues` a map."""
    shown = []
    for path in result_examples():
        for entry in load_json(path).get("prepared_proteins", []):
            if all(field in entry for field in NEW_FIELDS):
                shown.append((path.name, entry))

    assert shown, f"no example entry carries {NEW_FIELDS}"
    for name, entry in shown:
        ids = entry["dropped_residue_ids"]
        assert isinstance(ids, list), (name, ids)
        for item in ids:
            assert set(ID_KEYS) <= set(item), (name, item)
        assert {item["name"] for item in ids} == set(entry.get("dropped_residues", [])), (name, entry)
        assert isinstance(entry["renumbered_residues"], dict), (name, entry["renumbered_residues"])


def test_the_contract_checker_passes_on_this_repository():
    """EC6: "`tools/check_contracts.py` passes"."""
    done = run_tool("tools/check_contracts.py")

    assert done.returncode == 0, output_of(done)


# ---------------------------------------------------------------------------
# EC6 — the human page and the Tool
# ---------------------------------------------------------------------------

def test_the_contract_page_publishes_a_new_version_with_a_changelog_row_naming_both_fields():
    """EC6: "`docs/contracts/protein-preparer.md` 1.3.0 -> 1.4.0 with both field rows and a
    changelog row". The version is checked as "above 1.3.0" so an unrelated bump elsewhere cannot
    turn this red; the row for whatever version the page publishes must name both fields."""
    text = page_text()
    version = _version(text)

    assert version >= tuple(int(part) for part in CONTRACT_VERSION.split(".")), version
    row = _changelog_rows(text).get(".".join(str(part) for part in version))
    assert row, f"the page publishes {version} with no changelog row"
    for field in NEW_FIELDS:
        assert field in row, (field, row)


@pytest.mark.parametrize("field", NEW_FIELDS)
def test_the_contract_page_documents_the_new_field_in_the_per_receptor_table(field):
    """EC6: "the contract page names them" — a row of the per-receptor entry table, with text
    beside the name rather than a bare mention."""
    text = page_text()
    rows = [line for line in text.splitlines() if line.strip().startswith(f"| `{field}`")]

    assert len(rows) == 1, f"{CONTRACT_PAGE.name} has {len(rows)} rows for `{field}`"
    assert len(rows[0].strip("| ")) > 40, rows[0]


def test_the_contract_pages_real_example_shows_both_new_fields():
    """EC6: "... with a real example" — the page's one real JSON example carries both fields."""
    blocks = re.findall(r"```json\n(.*?)```", page_text(), re.DOTALL)
    assert blocks, "the page shows no JSON example"

    carrying = [block for block in blocks if all(field in block for field in NEW_FIELDS)]
    assert carrying, f"no JSON example on the page shows {NEW_FIELDS}"


@pytest.mark.parametrize("field", NEW_FIELDS)
def test_the_tool_declares_the_new_per_receptor_fields(tmp_path, field):
    """EC6: "`services/protein_preparer/server.py`'s nested `returns` map gains them too" — the
    page's rule is that `returns` names the schema's fields. Read where a caller reads it, in the
    server's `tools/list` reply."""
    returns = declared_returns(tmp_path / "server")
    [entry] = returns["prepared_proteins"]

    assert field in entry, sorted(entry)


# ---------------------------------------------------------------------------
# The receptor-tier check runs where CI can run it (Q6)
# ---------------------------------------------------------------------------

def test_the_receptor_tier_manifest_names_this_stages_chemistry_check():
    """The stage's own note: "Adding a receptor-tier file updates `tools/tiers.py`, the CI job,
    CLAUDE.md and `docs/DOCKER_DEPLOYMENT.md` in one change — four places pinned by frozen Stage 25
    checks". A check that never runs in CI is not a check (Q6), so EC1, EC2, EC3 and EC5's
    receptor-tier module belongs in the manifest; Stage 25's frozen checks hold the other three
    places to whatever the manifest says."""
    from tools.tiers import TIERS

    assert RECEPTOR_TIER_FILE in TIERS["receptor"].files, TIERS["receptor"].files


# ---------------------------------------------------------------------------
# EC7 — the two real receptors, measured once and written down
# ---------------------------------------------------------------------------

def test_the_stage_file_records_what_3ptb_prepared_as():
    """EC7: "3PTB prepares on the trustworthy path ... measured once on real data and recorded in
    this stage file". The measurement itself is the owner's real-data run (and the live check in
    `test_stage28_real_receptors.py`); this pins that its result is written down, as a line naming
    3PTB together with the method it really got."""
    lines = [line for line in stage_file_text().splitlines() if "3PTB" in line]
    assert lines, "the stage file does not name 3PTB"

    recorded = [line for line in lines if "meeko_polymer" in line]
    assert recorded, "no line of the stage file records 3PTB's conversion_method"


def test_the_stage_file_records_3erts_fallback_reason_in_full():
    """EC7: "3ERT's fallback reason carries pdb2pqr's own message", "3ERT's `fallback_reason` in
    full, and whether it prepares once the message is visible" — a line naming 3ERT together with
    pdb2pqr's own message, or with the trustworthy method if it prepares after all."""
    lines = [line for line in stage_file_text().splitlines() if "3ERT" in line]
    assert lines, "the stage file does not name 3ERT"

    recorded = [line for line in lines
                if "pdb2pqr exited" in line or "meeko_polymer" in line]
    assert recorded, "no line of the stage file records what 3ERT really reported"
