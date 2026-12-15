"""tools/check_contracts.py: schemas and both sides' examples are checked together."""

import json
from pathlib import Path

from tools import check_contracts

REPO = Path(__file__).resolve().parents[1]
DRAFT = "https://json-schema.org/draft/2020-12/schema"

SCHEMA = {"$schema": DRAFT, "type": "object", "required": ["n"], "properties": {"n": {"type": "integer"}}}


def _put(root: Path, rel: str, body) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")


def test_a_valid_tree_has_no_failures(tmp_path):
    _put(tmp_path, "contracts/c/c.v1.schema.json", SCHEMA)
    _put(tmp_path, "contracts/c/examples/ok.json", {"n": 1})
    assert check_contracts.check(tmp_path) == []


def test_a_mismatch_names_file_pointer_and_message(tmp_path):
    _put(tmp_path, "contracts/c/c.v1.schema.json", SCHEMA)
    _put(tmp_path, "contracts/c/examples/bad.json", {"n": "one"})
    [failure] = check_contracts.check(tmp_path)
    assert failure.startswith("contracts/c/examples/bad.json: /n: ")


def test_a_missing_required_field_points_at_the_parent(tmp_path):
    _put(tmp_path, "contracts/c/c.v1.schema.json", SCHEMA)
    _put(tmp_path, "contracts/c/examples/bad.json", {})
    [failure] = check_contracts.check(tmp_path)
    assert failure.startswith("contracts/c/examples/bad.json: /: ") and "'n'" in failure


def test_producer_examples_use_the_highest_version(tmp_path):
    _put(tmp_path, "contracts/c/c.v1.schema.json", {"$schema": DRAFT, "type": "string"})
    _put(tmp_path, "contracts/c/c.v10.schema.json", SCHEMA)
    _put(tmp_path, "contracts/c/examples/ok.json", {"n": 1})
    assert check_contracts.check(tmp_path) == []


def test_a_consumer_copy_needs_a_pinned_version_that_exists(tmp_path):
    _put(tmp_path, "contracts/c/c.v1.schema.json", SCHEMA)
    _put(tmp_path, "contracts/c/examples/ok.json", {"n": 1})
    _put(tmp_path, "tests/fixtures/contracts/c/copy.json", {"n": 1})
    assert "PINNED_VERSION" in check_contracts.check(tmp_path)[0]
    _put(tmp_path, "tests/fixtures/contracts/c/PINNED_VERSION", "3\n")
    assert "v3" in check_contracts.check(tmp_path)[0]


def test_a_contract_folder_without_a_schema_is_reported(tmp_path):
    _put(tmp_path, "contracts/c/examples/ok.json", {"n": 1})
    assert "no schema" in check_contracts.check(tmp_path)[0]


def test_an_unparseable_example_is_reported_not_raised(tmp_path):
    _put(tmp_path, "contracts/c/c.v1.schema.json", SCHEMA)
    _put(tmp_path, "contracts/c/examples/broken.json", "{not json")
    assert check_contracts.check(tmp_path)[0].startswith("contracts/c/examples/broken.json: ")


def test_files_at_the_contracts_root_are_not_contracts(tmp_path):
    _put(tmp_path, "contracts/README.md", "# Contracts\n")
    assert check_contracts.check(tmp_path) == []


def test_a_schema_with_no_producer_example_is_reported(tmp_path):
    """Each schema ships at least one real producer example; without one, nothing shows the
    schema matches what the producer emits."""
    _put(tmp_path, "contracts/c/c.v1.schema.json", SCHEMA)
    [failure] = check_contracts.check(tmp_path)
    assert failure.startswith("contracts/c/examples: ") and "no producer example" in failure


def test_a_root_without_a_contracts_folder_is_a_failure_not_a_pass(tmp_path):
    """A mistyped ROOT must not report "all valid" over nothing."""
    [failure] = check_contracts.check(tmp_path / "nowhere")
    assert "no contracts/ folder" in failure


def test_help_prints_the_usage_and_validates_nothing(capsys):
    assert check_contracts.main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "python3 tools/check_contracts.py" in out and "all valid" not in out


def test_an_unknown_option_is_a_usage_error(capsys):
    assert check_contracts.main(["--strict"]) == 2
    assert "usage" in capsys.readouterr().err.lower()


DEFS = {"$schema": DRAFT,
        "$defs": {"alpha": {"type": "object", "required": ["a"], "properties": {"a": {"type": "integer"}}},
                  "beta": {"type": "object", "required": ["b"], "properties": {"b": {"type": "string"}}}},
        "anyOf": [{"$ref": "#/$defs/alpha"}, {"$ref": "#/$defs/beta"}]}


def test_an_example_named_after_a_definition_is_checked_against_that_definition(tmp_path):
    _put(tmp_path, "contracts/c/c.v1.schema.json", DEFS)
    _put(tmp_path, "contracts/c/examples/alpha.ok.json", {"a": 1})
    _put(tmp_path, "contracts/c/examples/alpha.wrong.json", {"b": "valid for beta only"})

    assert check_contracts.check(tmp_path) == ["contracts/c/examples/alpha.wrong.json: /: 'a' is a required property"]


def test_a_consumer_copy_named_after_a_definition_is_checked_against_it(tmp_path):
    _put(tmp_path, "contracts/c/c.v1.schema.json", DEFS)
    _put(tmp_path, "contracts/c/examples/beta.ok.json", {"b": "x"})
    _put(tmp_path, "tests/fixtures/contracts/c/PINNED_VERSION", "1")
    _put(tmp_path, "tests/fixtures/contracts/c/beta.copy.json", {"a": 1})

    assert check_contracts.check(tmp_path) == [
        "tests/fixtures/contracts/c/beta.copy.json: /: 'b' is a required property"]


def test_an_example_whose_name_is_no_definition_is_checked_against_the_whole_schema(tmp_path):
    _put(tmp_path, "contracts/c/c.v1.schema.json", DEFS)
    _put(tmp_path, "contracts/c/examples/other.json", {"b": "x"})

    assert check_contracts.check(tmp_path) == []


def test_a_definition_that_refers_to_the_schema_by_its_id_still_resolves(tmp_path):
    schema = {"$schema": DRAFT, "$id": "https://example.org/c.v1.schema.json",
              "$defs": {"inner": {"type": "integer"},
                        "outer": {"type": "object", "required": ["n"],
                                  "properties": {"n": {"$ref": "https://example.org/c.v1.schema.json#/$defs/inner"}}}},
              "anyOf": [{"$ref": "#/$defs/outer"}]}
    _put(tmp_path, "contracts/c/c.v1.schema.json", schema)
    _put(tmp_path, "contracts/c/examples/outer.ok.json", {"n": 1})
    _put(tmp_path, "contracts/c/examples/outer.wrong.json", {"n": "x"})

    assert check_contracts.check(tmp_path) == ["contracts/c/examples/outer.wrong.json: /n: 'x' is not of type 'integer'"]


def test_an_unparseable_example_does_not_stop_the_next_one_being_checked(tmp_path):
    _put(tmp_path, "contracts/c/c.v1.schema.json", SCHEMA)
    _put(tmp_path, "contracts/c/examples/a.json", "{not json")
    _put(tmp_path, "contracts/c/examples/b.json", {"n": "x"})

    failures = check_contracts.check(tmp_path)

    assert len(failures) == 2
    assert failures[0].startswith("contracts/c/examples/a.json: ")
    assert failures[1] == "contracts/c/examples/b.json: /n: 'x' is not of type 'integer'"


def test_a_documents_failures_are_listed_in_path_order(tmp_path):
    schema = {"$schema": DRAFT, "type": "object",
              "properties": {"b": {"type": "integer"}, "a": {"type": "integer"}}}
    _put(tmp_path, "contracts/c/c.v1.schema.json", schema)
    _put(tmp_path, "contracts/c/examples/x.json", {"b": "y", "a": "x"})

    assert check_contracts.check(tmp_path) == ["contracts/c/examples/x.json: /a: 'x' is not of type 'integer'",
                                               "contracts/c/examples/x.json: /b: 'y' is not of type 'integer'"]


def test_a_case_named_after_no_definition_is_reported_not_checked_against_the_whole_schema(tmp_path):
    """A misspelt definition in a `<def>.<case>.json` name used to fall back to the whole schema,
    whose root `anyOf` accepts almost any object, so the example was never really checked."""
    _put(tmp_path, "contracts/c/c.v1.schema.json", DEFS)
    _put(tmp_path, "contracts/c/examples/alpha.ok.json", {"a": 1})
    _put(tmp_path, "contracts/c/examples/alpa.typo.json", {"a": 1})

    assert check_contracts.check(tmp_path) == [
        "contracts/c/examples/alpa.typo.json: /: no definition 'alpa' in c.v1.schema.json's $defs"]
