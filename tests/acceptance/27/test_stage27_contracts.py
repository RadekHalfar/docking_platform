"""Stage 27, EC6: the three contracts declare `seed`, their examples validate, the contract
checker passes, and `run_docking`'s `tools/list` `returns` still equals its schema's result
properties.

Host tier: the committed schemas, examples and pages, plus the real moldina-runner server's own
`tools/list`.

    python3 -m pytest tests/acceptance/27/test_stage27_contracts.py -p no:cacheprovider
"""

from __future__ import annotations

import re
import subprocess
import sys

import pytest
from stage27_support import (
    CONTRACT_VERSIONS,
    REPO,
    SEED,
    SEEDED_DEFINITIONS,
    contract_page,
    definition,
    example,
    problems,
    tools_list,
)

from tests import harness

pytestmark = pytest.mark.acceptance

NUMERIC = ("integer", "number")


@pytest.fixture
def server(tmp_path):
    """The real moldina-runner server around the stand-in binary, its Tools registered."""
    return harness.stubbed_tool_server("moldina_runner", tmp_path / "runner")


# ---------------------------------------------------------------------------
# EC6 — the three contracts declare `seed`, optional
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("contract, name, case", SEEDED_DEFINITIONS,
                         ids=[f"{contract}-{name}" for contract, name, _ in SEEDED_DEFINITIONS])
def test_each_definition_declares_seed_as_an_optional_number(contract, name, case):
    """EC6: "The three contracts declare `seed` optional" — declared in the definition's
    properties, as a number, and in no `required` list, so a document without one still
    validates."""
    declared = definition(contract, name)

    assert "seed" in declared.get("properties", {}), sorted(declared.get("properties", {}))
    assert declared["properties"]["seed"].get("type") in NUMERIC, declared["properties"]["seed"]
    assert "seed" not in declared.get("required", []), declared.get("required")
    assert problems(contract, name, example(contract, case)) == []


@pytest.mark.parametrize("contract, name, case", SEEDED_DEFINITIONS,
                         ids=[f"{contract}-{name}" for contract, name, _ in SEEDED_DEFINITIONS])
def test_a_document_that_names_a_seed_validates(contract, name, case):
    """EC6: "their examples validate" — the committed example with a seed added is a valid
    document of that definition. For `run_docking_request`, the one closed definition
    (`additionalProperties: false`), this is what an undeclared `seed` would fail."""
    document = {**example(contract, case), "seed": SEED}

    assert problems(contract, name, document) == []


def test_the_request_definition_is_still_the_closed_one():
    """The design: "`$defs.run_docking_request` is the only closed definition
    (`additionalProperties: false`), so `seed` must be declared there"."""
    assert definition("moldina-runner", "run_docking_request").get("additionalProperties") is False
    assert definition("moldina-runner", "run_docking").get("additionalProperties") is not False


def test_a_request_seed_below_zero_or_not_whole_is_refused_by_the_schema():
    """Public interface 1: the seed is an "integer, 0 or above"."""
    request = example("moldina-runner", "run_docking_request.ok.json")

    assert problems("moldina-runner", "run_docking_request", {**request, "seed": 0}) == []
    assert problems("moldina-runner", "run_docking_request", {**request, "seed": -5}) != []
    assert problems("moldina-runner", "run_docking_request", {**request, "seed": 2.5}) != []


@pytest.mark.parametrize("name, version", sorted(CONTRACT_VERSIONS.items()))
def test_each_changed_contract_publishes_its_new_version_with_a_changelog_row(name, version):
    """Public interface 6: "`moldina-runner` 1.4.0 → 1.5.0, `job-folder` 1.3.0 → 1.4.0,
    `saved-bundle` 1.2.0 → 1.3.0, each with a changelog row"."""
    text = contract_page(name)

    [published] = re.findall(r"^\|\s*Version\s*\|\s*([0-9]+\.[0-9]+\.[0-9]+)\s*\|", text, re.MULTILINE)
    assert published == version, published
    rows = [line for line in text.splitlines() if line.strip().startswith(f"| {version} |")]
    assert rows, f"{name}: no changelog row for {version}"
    assert "seed" in rows[0].lower(), rows[0]


@pytest.mark.parametrize("name", sorted(CONTRACT_VERSIONS))
def test_each_changed_page_states_what_the_seed_is(name):
    """EC6: a reader of the page finds the field. The page says what `seed` holds, so a consumer
    knows the number is the one the dock ran with."""
    assert "seed" in contract_page(name).lower(), name


def test_the_contract_checker_stays_green():
    """EC6: "`tools/check_contracts.py` passes"."""
    finished = subprocess.run([sys.executable, str(REPO / "tools" / "check_contracts.py")],
                              cwd=str(REPO), capture_output=True, text=True)

    assert finished.returncode == 0, finished.stdout + finished.stderr


# ---------------------------------------------------------------------------
# EC6 — the Tool's own declaration
# ---------------------------------------------------------------------------

def test_run_docking_declares_seed_as_an_optional_argument(server):
    """Public interface 1: "Declared in `services/moldina_runner/server.py`'s
    `build_tool_parameters` row" — `tools/list` offers it, optional, as a number."""
    declared = {parameter["name"]: parameter for parameter in tools_list(server)["run_docking"]["parameters"]}

    assert "seed" in declared, sorted(declared)
    assert declared["seed"]["type"] in NUMERIC, declared["seed"]
    assert declared["seed"].get("required") is not True, declared["seed"]
    assert str(declared["seed"].get("description", "")).strip(), declared["seed"]


def test_the_returns_map_still_equals_the_contracts_result_properties(server):
    """EC6: "every Tool's `tools/list` `returns` still equals its schema's result properties" —
    checked here for the one Tool whose result gains a field (Stage 14 checks all six)."""
    returns = tools_list(server)["run_docking"]["returns"]
    declared = set(definition("moldina-runner", "run_docking")["properties"])

    assert set(returns) == declared, sorted(set(returns) ^ declared)
    assert "seed" in returns, sorted(returns)
