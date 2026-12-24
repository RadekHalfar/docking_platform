"""The two orchestrator import contracts name their source modules one by one, so a new module
is unchecked until someone lists it (R5-12, then R9-15: `step_table` and `ligand_inputs` were
missed). Every module of `services/llm_orchestrator` must be in each list, but the ones the
contract is about."""

from __future__ import annotations

import configparser
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PACKAGE = "services.llm_orchestrator"

#: Contract -> the package's modules that are meant to be left out of its source list.
EXEMPT = {
    "http-only-in-adapters": {"llm_adapters"},  # the one module that talks HTTP itself
    "llm-adapters-via-factory": {"llm_adapters", "llm_factory"},  # the adapters and the one builder
}


def _modules() -> set:
    folder = REPO / "services" / "llm_orchestrator"
    return {path.stem for path in folder.glob("*.py") if path.stem != "__init__"}


def _sources(contract: str) -> set:
    config = configparser.ConfigParser()
    config.read(REPO / ".importlinter", encoding="utf-8")
    listed = config[f"importlinter:contract:{contract}"]["source_modules"].split()
    return {name.removeprefix(PACKAGE + ".") for name in listed if name.startswith(PACKAGE + ".")}


@pytest.mark.parametrize("contract", sorted(EXEMPT))
def test_every_orchestrator_module_is_a_source_of_the_contract(contract):
    assert _modules() - EXEMPT[contract] - _sources(contract) == set()


TOOL_PACKAGES = ("rcsb_downloader", "ligand_preparer", "protein_preparer", "moldina_runner")
TRANSPORT_CONTRACT = "tool-logic-is-transport-free"


def _tool_modules() -> set:
    """Every module of the four Tool service packages, as a dotted name, but each `server.py`
    (the inbound adapter, the one module allowed to speak HTTP)."""
    modules = set()
    for package in TOOL_PACKAGES:
        modules.add(f"services.{package}")
        for path in (REPO / "services" / package).glob("*.py"):
            if path.stem not in ("__init__", "server"):
                modules.add(f"services.{package}.{path.stem}")
    return modules


def test_every_tool_logic_module_is_a_source_of_the_transport_contract():
    """The same hole as the orchestrator lists, for the Tool services (R12-14)."""
    config = configparser.ConfigParser()
    config.read(REPO / ".importlinter", encoding="utf-8")
    listed = set(config[f"importlinter:contract:{TRANSPORT_CONTRACT}"]["source_modules"].split())
    assert _tool_modules() - listed == set()
