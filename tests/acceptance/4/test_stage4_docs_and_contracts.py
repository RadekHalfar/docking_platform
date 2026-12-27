"""Stage 4 acceptance — the two contract pages and `docs/API.md` say what the tools
produce (exit criterion 10).

Host tier.

    python3 -m pytest tests/acceptance/4 -p no:cacheprovider
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

import pytest
from stage4_support import REPO, read_doc

pytestmark = pytest.mark.acceptance

MOLDINA_CONTRACT = "docs/contracts/moldina-runner.md"
RCSB_CONTRACT = "docs/contracts/rcsb-downloader.md"
API_DOC = "docs/API.md"

#: Placeholders from `docs/contracts/_template.md` that a written page no longer holds.
TEMPLATE_PLACEHOLDERS = ("# Contract: <name>", "<module>", "`contracts/<name>/")

#: EC10's required `moldina-runner` result-field section.
MOLDINA_FIELDS = (
    "run_id",
    "failed_ligands",
    "progress_file",
    "partial",
    "center_<run_id>.txt",
    "parameters_<run_id>.txt",
    "docking_progress_<run_id>.json",
    "STOP_REQUESTED_<run_id>",
    "current_docking_run.json",
    "completed",
    "stopped",
)

#: EC10's required `rcsb-downloader` result-field section.
RCSB_FIELDS = ("name_resolutions", "failed_ligands", "search_after_not_found", "max_results")


def _schema_the_page_names(page: str, contract: str) -> dict:
    """The v1 schema that *page*'s "Machine-readable definition" row names, loaded from
    `contracts/<contract>/`."""
    row = re.search(r"^\| Machine-readable definition \|(.*)\|[ \t]*$", page, re.M)
    assert row, "the page has no Machine-readable definition row"
    schema_file = f"contracts/{contract}/{contract}.v1.schema.json"
    assert f"`{schema_file}`" in row.group(1), f"the row does not name {schema_file}: {row.group(0)}"
    assert (REPO / schema_file).is_file(), f"the row names {schema_file}, which does not exist"
    return json.loads((REPO / schema_file).read_text(encoding="utf-8"))


def test_the_moldina_runner_contract_documents_the_new_result_fields_and_states(tmp_path):
    """EC10: "`docs/contracts/moldina-runner.md` ... exist[s] with [its] result-field
    section[] (the terminal progress states, the run-id-suffixed per-run files and the
    pointer, `failed_ligands`, ...) and one real example"."""
    page = read_doc(MOLDINA_CONTRACT)

    for field in MOLDINA_FIELDS:
        assert field in page, field
    for placeholder in TEMPLATE_PLACEHOLDERS:
        assert placeholder not in page, placeholder
    definitions = _schema_the_page_names(page, "moldina-runner")["$defs"]
    assert {"run_docking", "run_docking_request"} <= set(definitions), sorted(definitions)
    assert "run_docking" in page

    examples = [json.loads(block) for block in re.findall(r"```json\n(.*?)```", page, re.S)]
    assert examples, "the page carries no JSON example"
    flattened = json.dumps(examples)
    assert '"run_id"' in flattened, flattened
    assert "failed_ligands" in flattened, flattened
    assert "docking_progress_" in flattened, flattened


def test_the_moldina_runner_contract_names_every_terminal_progress_state(tmp_path):
    """EC10 and the design's progress-file shape: the page lists `running`, `completed`,
    `failed` and `stopped`, and says readers tolerate the legacy `"done"` — a reader
    cannot be written without that list."""
    page = read_doc(MOLDINA_CONTRACT)

    for state in ("running", "completed", "failed", "stopped"):
        assert f"`{state}`" in page or f'"{state}"' in page, state
    assert "done" in page, "the page does not mention the legacy `done` state"


def test_the_rcsb_downloader_contract_documents_the_body_rule_and_resolutions(tmp_path):
    """EC10: "`docs/contracts/rcsb-downloader.md` exist[s] with [its] result-field section[]
    (... `name_resolutions`, the body-validation rule) and one real example"."""
    page = read_doc(RCSB_CONTRACT)

    for field in RCSB_FIELDS:
        assert field in page, field
    for placeholder in TEMPLATE_PLACEHOLDERS:
        assert placeholder not in page, placeholder
    definitions = _schema_the_page_names(page, "rcsb-downloader")["$defs"]
    for tool in ("download_structures", "search_ligands"):
        assert {tool, f"{tool}_request"} <= set(definitions), sorted(definitions)
    assert "download_structures" in page and "search_ligands" in page
    assert "M  END" in page, "the page does not state the SDF truncation rule"
    assert "data_" in page, "the page does not state the mmCIF rule"
    assert re.search(r"\bEND\b", page), "the page does not state the PDB rule"

    examples = [json.loads(block) for block in re.findall(r"```json\n(.*?)```", page, re.S)]
    assert examples, "the page carries no JSON example"
    assert "name_resolutions" in json.dumps(examples), examples


def test_the_api_doc_matches_the_contracts(tmp_path):
    """EC10: "and `docs/API.md` matches them" — the three tools the stage changes
    (`run_docking`, `download_structures`, `search_ligands`) describe `run_id`, the result
    fields and the per-run file names, and do not promise the fixed names."""
    page = read_doc(API_DOC)

    assert "`run_id`" in page, "run_docking's new parameter is undocumented"
    assert "failed_ligands" in page
    assert "name_resolutions" in page
    assert "center_<run_id>.txt" in page, "the per-run Docking box file name is undocumented"
    assert "docking_progress_<run_id>.json" in page
    assert "STOP_REQUESTED_<run_id>" in page, "the stop protocol still names the fixed flag only"
    assert "current_docking_run.json" in page
    assert "creating `STOP_REQUESTED` in `output_dir`" not in page, (
        "the stop protocol still tells callers to write the fixed flag name"
    )
    assert '"status": "partial"' in page or "`partial`" in page, (
        "run_docking's new partial status is undocumented"
    )


def test_the_glossary_defines_the_docking_run_id(tmp_path):
    """The design's Files table: "`GLOSSARY.md` gains **Docking run id**" — these checks and
    the contracts use the term, so it has one definition."""
    glossary = read_doc("GLOSSARY.md")

    assert "**Docking run id**" in glossary, "GLOSSARY.md has no Docking run id entry"
    entry = glossary.split("**Docking run id**", 1)[1][:600]
    assert "run" in entry.lower()
    assert "current_docking_run.json" in entry or "per-run" in entry, entry


def test_the_contract_checker_passes_on_this_repository():
    """The contract checker passes over `contracts/`, the producers' examples and the
    consumers' pinned copies."""
    proc = subprocess.run(
        [sys.executable, "tools/check_contracts.py"],
        cwd=REPO, check=False, capture_output=True, text=True, timeout=300,
    )

    assert proc.returncode == 0, proc.stdout + proc.stderr
