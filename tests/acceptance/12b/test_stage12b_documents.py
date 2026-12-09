"""Stage 12b, EC10: the documents state when ligands are docked together and what the
affinity then means, and the contract tooling stays green.

    python3 -m pytest tests/acceptance/12b/test_stage12b_documents.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest
from stage12b_support import REPO

pytestmark = pytest.mark.acceptance

CO_DOCK_WORDS = ("co-dock", "co_dock")


def _text(*parts) -> str:
    return REPO.joinpath(*parts).read_text(encoding="utf-8")


def _says_co_dock(text: str) -> bool:
    lowered = text.lower()
    return any(word in lowered for word in CO_DOCK_WORDS)


DOCUMENTS = [
    ("docs/contracts/moldina-runner.md", ("co_dock", "affinity_scope", "MAX_CO_DOCK_LIGANDS")),
    ("docs/contracts/job-folder.md", ("complex_",)),
    ("docs/BATCH_DOCKING.md", ("co-dock",)),
    ("docs/MOLDINA_DOCKING.md", ("co_dock",)),
    ("docs/LLM_ORCHESTRATION.md", ("co_dock",)),
    ("GLOSSARY.md", ("Co-dock",)),
]


@pytest.mark.parametrize("path, expected", DOCUMENTS)
def test_the_document_states_the_rule(path, expected):
    """EC10: "The `run_docking` contract, the job-folder contract's filenames,
    `docs/BATCH_DOCKING.md`'s "never batched" paragraph, `docs/MOLDINA_DOCKING.md`, the LLM
    prompt documentation and GLOSSARY's new terms all state when ligands are docked together
    and what the affinity then means"."""
    text = _text(*path.split("/"))

    missing = [word for word in expected if word not in text]
    assert missing == [], f"{path} does not mention {missing}"
    assert _says_co_dock(text)


def test_the_never_batched_paragraph_names_the_exception():
    """EC10 and the design: the docstring's "never batched into a single invocation" paragraph
    "becomes "never batched except when the caller asks to co-dock, which is bounded by
    `MAX_CO_DOCK_LIGANDS`""."""
    source = _text("services", "moldina_runner", "__init__.py")
    batch_text = _text("docs", "BATCH_DOCKING.md")

    assert "never batched" in source
    paragraph = source[source.index("never batched"): source.index("never batched") + 600]
    assert _says_co_dock(paragraph) and "MAX_CO_DOCK_LIGANDS" in paragraph
    assert "never batched" in batch_text.lower()
    assert "MAX_CO_DOCK_LIGANDS" in batch_text or "co-dock" in batch_text.lower()


def test_the_glossary_says_what_an_assembly_affinity_means():
    """EC10 and Q1: GLOSSARY's new terms say what the affinity means, which is the whole
    point of EC7."""
    glossary = _text("GLOSSARY.md")

    assert "Co-dock" in glossary
    assert "assembly" in glossary.lower()
    assert "affinity" in glossary.lower()


def test_the_run_docking_contract_describes_the_assembly_result():
    """EC10: the contract is what the separately deployed parts agree on."""
    contract = _text("docs", "contracts", "moldina-runner.md")

    for field in ("co_dock", "affinity_scope", "ligand_ids", "ligand_paths", "complex_"):
        assert field in contract, field
    assert "assembly" in contract.lower()


def test_the_measured_growth_is_recorded_where_ec9_says_it_is():
    """EC9: "The measured growth is recorded in `docking_timeout_seconds`' docstring and in
    `docs/MOLDINA_DOCKING.md`" -- the docstring is checked in the orchestrator file; this is the
    document half, which has to carry the number the rule was fitted to."""
    docking = _text("docs", "MOLDINA_DOCKING.md")

    assert "1008" in docking, "the measured two-copy Vina run is the basis of the Vina rule"
    assert "MAX_JOB_RUNTIME_SECONDS" in docking
    lowered = docking.lower()
    assert "timeout" in lowered or "budget" in lowered


def test_the_contract_states_the_two_refusals():
    """EC4 and EC9: a caller reads both bounds -- the count cap and a budget past the service's
    own `MAX_JOB_RUNTIME_SECONDS` -- from the contract, not from a failed call."""
    contract = _text("docs", "contracts", "moldina-runner.md")

    for word in ("MAX_CO_DOCK_LIGANDS", "MAX_JOB_RUNTIME_SECONDS", "-32000"):
        assert word in contract, word


def test_an_adr_records_the_decision():
    """Design, Files: "New: `docs/adr/0003-co-docking.md`"."""
    adr = _text("docs", "adr", "0003-co-docking.md")

    assert _says_co_dock(adr)
    for heading in ("Context", "Decision", "Consequences"):
        assert heading.lower() in adr.lower(), heading


def test_the_tool_schema_offers_co_dock():
    """EC10 and the contract: `tools/list` describes the new field, so a caller can find it."""
    from unittest.mock import patch

    import services.moldina_runner.server as server_module

    instance = server_module.MoldinaRunnerServer.__new__(server_module.MoldinaRunnerServer)
    instance.runner = None
    registered = {}

    def register(_server, name, description, handler, parameters, **kwargs):
        registered[name] = {"description": description, "parameters": parameters, **kwargs}

    with patch.object(server_module, "register_mcp_tool", register):
        server_module.MoldinaRunnerServer.setup_tools(instance)

    schema = json.dumps(registered["run_docking"], default=str)
    assert "co_dock" in schema
    assert "co-dock" in registered["run_docking"]["description"].lower()


@pytest.mark.parametrize("tool", ["tools/check_contracts.py", "tools/ci_guard.py"])
def test_the_contract_and_ci_guards_stay_green(tool):
    """EC10: "`python3 tools/check_contracts.py` and the CI guard stay green"."""
    finished = subprocess.run(
        [sys.executable, str(REPO / tool)], cwd=str(REPO), capture_output=True, text=True
    )

    assert finished.returncode == 0, finished.stdout + finished.stderr
