"""Stage 3 acceptance — the contract page, the docs and the CI legs (EC13, EC14, Q6).

Host tier: `jsonschema` lives in the host requirements and in no service image, so this
module must not be named in the chemistry run.

    python3 -m pytest tests/acceptance/3 -p no:cacheprovider
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from stage3_support import PREPARATION_VERSION, REPO, read_doc

pytestmark = pytest.mark.acceptance

CONTRACT_PAGE = "docs/contracts/ligand-preparer.md"
CONTRACT_DIR = REPO / "contracts" / "ligand-preparer"
SCHEMA = CONTRACT_DIR / "ligand-preparer.v1.schema.json"

#: EC13: the result fields the page must document.
RESULT_FIELDS = (
    "preparation_version",
    "charges",
    "ph_applied",
    "ph_method",
    "repairs",
    "partial",
)
#: Placeholders from `docs/contracts/_template.md` that a written page no longer holds.
TEMPLATE_PLACEHOLDERS = ("# Contract: <name>", "<module>", "`contracts/<name>/")


# ---------------------------------------------------------------------------
# EC13 — the result-field section of the contract
# ---------------------------------------------------------------------------

def test_the_contract_page_documents_the_result_fields_with_a_real_example():
    """EC13: "The result-field section of `docs/contracts/ligand-preparer.md` is written in
    this stage (`preparation_version`, `charges`, `ph_applied`, `ph_method`, `repairs`, the
    `partial` status) with one real example, so Stage 14 assembles rather than invents"
    (CF-6)."""
    page = read_doc(CONTRACT_PAGE)

    for field in RESULT_FIELDS:
        assert field in page, field
    for placeholder in TEMPLATE_PLACEHOLDERS:
        assert placeholder not in page, placeholder

    assert "dimorphite-dl" in page
    assert "prepare_ligands" in page
    assert "provided" in page and "openbabel" in page
    assert "manual" not in page.replace("manual_rigid", ""), (
        "the page still offers the deleted hand-written ligand writer as a method"
    )

    blocks = re.findall(r"```json\n(.*?)```", page, re.S)
    assert blocks, "the page carries no JSON example"
    examples = [json.loads(block) for block in blocks]
    flattened = json.dumps(examples)
    assert "dimorphite-dl" in flattened, flattened
    assert f'"preparation_version": {PREPARATION_VERSION}' in flattened, flattened
    assert "pdbqt_path" in flattened


def test_the_machine_readable_contract_names_the_new_result_fields():
    """CF-6 and the plan's Part 2 row for `ligand-preparer`: "`preparation_version`,
    `ph_applied` and a `partial` status are required result fields from Stage 3", carried by
    the schema the design's Files table adds."""
    jsonschema = pytest.importorskip("jsonschema")

    assert SCHEMA.exists(), f"missing {SCHEMA.relative_to(REPO).as_posix()}"
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)

    text = json.dumps(schema)
    for field in RESULT_FIELDS:
        assert field in text, field
    assert "dimorphite-dl" in text or "ph_method" in text


def test_the_producer_examples_cover_ok_partial_and_failure():
    """The design's Files table: "an `ok`, a `partial` and a failure example" — the three
    shapes a consumer has to handle, each validating against the schema."""
    jsonschema = pytest.importorskip("jsonschema")

    examples = sorted((CONTRACT_DIR / "examples").glob("*.json"))
    assert examples, "no producer examples committed"
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)

    statuses = set()
    for path in examples:
        document = json.loads(path.read_text(encoding="utf-8"))
        errors = sorted(validator.iter_errors(document), key=lambda e: list(e.absolute_path))
        assert not errors, f"{path.name}: {[error.message for error in errors]}"
        statuses.add(document.get("status"))
    assert {"ok", "partial", "failed"} <= statuses, statuses


def test_the_contract_checker_passes_on_this_repository():
    """Stage 1's contract tooling must stay green over whatever this stage adds: the
    schema, the producer examples and the consumer's pinned copies."""
    proc = subprocess.run(
        [sys.executable, "tools/check_contracts.py"],
        cwd=REPO, check=False, capture_output=True, text=True, timeout=300,
    )

    assert proc.returncode == 0, proc.stdout + proc.stderr


# ---------------------------------------------------------------------------
# EC14 — the docs say what ligand `ph` now does
# ---------------------------------------------------------------------------

def test_api_doc_says_what_ligand_ph_does_and_shows_the_new_result():
    """EC14: "`docs/API.md` ... describe what ligand `ph` now does and name its method"."""
    api = read_doc("docs/API.md")
    section = api[api.index("prepare_ligands"):api.index("prepare_proteins")]

    assert "dimorphite" in section.lower(), "the prepare_ligands section does not name the method"
    assert re.search(r"`ph`.*(protonat|pKa|dimorphite)", section, re.I | re.S), section[:400]
    for field in ("preparation_version", "ph_applied", "ph_method", "charges", "repairs"):
        assert field in section, field
    assert "manual conversion" not in section, (
        "API.md still offers the deleted hand-written ligand writer"
    )


def test_docking_parameters_names_the_ligand_method_and_corrects_the_stage_two_claim():
    """EC14: "`docs/DOCKING_PARAMETERS.md` ... and the claim Stage 2 left in
    `docs/DOCKING_PARAMETERS.md:154` ("unlike the ligand's `ph`, which is a functional-group
    rule" -- written while the ligand `ph` was applied by nothing at all) is corrected"."""
    doc = read_doc("docs/DOCKING_PARAMETERS.md")
    lowered = doc.lower()

    assert "dimorphite" in lowered, "the document never names the ligand pH method"

    ligand_section = doc[: doc.index("prepare_proteins")] if "prepare_proteins" in doc else doc
    assert "dimorphite" in ligand_section.lower(), (
        "the ligand `ph` block does not name the method that now applies it"
    )

    for match in re.finditer(r"unlike the ligand's `ph`[^\n]*", doc):
        neighbourhood = doc[max(0, match.start() - 400): match.end() + 400].lower()
        assert "dimorphite" in neighbourhood, (
            "the receptor/ligand comparison still describes the ligand's `ph` without "
            f"naming the method that runs: {match.group(0)!r}"
        )


def test_the_ligand_preparation_doc_describes_the_pipeline_as_it_now_is():
    """EC14: "`docs/LIGAND_PREPARATION.md` describe[s] what ligand `ph` now does and name[s]
    its method", plus the metal-ligand section the design's Files table adds."""
    doc = read_doc("docs/LIGAND_PREPARATION.md")
    lowered = doc.lower()

    assert "dimorphite" in lowered
    assert "metal" in lowered, "no metal-ligand section"
    assert "repairs" in doc or "metal_ligated_charge" in doc
    for method in ("meeko", "openbabel", "provided"):
        assert method in lowered, method
    assert not re.search(r"consider tools like dimorphite", lowered), (
        "the document still treats pH-specific protonation as something to consider"
    )
    assert not re.search(r"(current implementation|currently) uses standard protonation", lowered)


#: The pre-stage sentences, measured in the three documents on 2026-12-02. Each was written
#: while ligand `ph` was applied by nothing, or while the hand-written writer still existed.
PRE_STAGE_DOC_CLAIMS = {
    "docs/LIGAND_PREPARATION.md": (
        "pH consideration: Current implementation uses standard protonation",
        "For pH-specific protonation, consider tools like Dimorphite-DL",
        "For specific pH, use specialized tools:",
    ),
    "docs/API.md": (
        "Falls back to OpenBabel or manual conversion if Meeko unavailable",
    ),
}


def test_no_document_still_sends_the_reader_elsewhere_for_ph():
    """EC14, as the named negative: the sentences written while ligand `ph` reached nothing
    (and while the hand-written writer was a converter) are gone, not merely surrounded by
    newer text."""
    for relative, claims in PRE_STAGE_DOC_CLAIMS.items():
        document = read_doc(relative)
        for claim in claims:
            assert claim not in document, f"{relative} still says: {claim}"


# ---------------------------------------------------------------------------
# Q6 — a check that never runs in CI is not a check
# ---------------------------------------------------------------------------

def _workflow() -> str:
    return read_doc(".github/workflows/tests.yml")


def test_the_chemistry_ci_leg_runs_this_stages_chemistry_checks():
    """The stage's Files table: "the `chemistry` job ... gains `tests/acceptance/3/...` and
    `tests/characterization/3`" (Q6)."""
    workflow = _workflow()
    chemistry = workflow[workflow.index("chemistry:"):]
    chemistry = chemistry[: chemistry.index("receptor-chemistry:")]

    assert "mcp-ligand-preparer" in chemistry
    assert "tests/acceptance/3/test_stage3_ligand_chemistry.py" in chemistry
    assert "tests/acceptance/3/test_stage3_pose_conversion.py" in chemistry
    assert "tests/characterization/3" in chemistry
    assert "--fail-on-skip" in chemistry
    assert "tests/acceptance/3/test_stage3_docs_and_contract.py" not in chemistry, (
        "the host-tier contract module cannot import in an image without jsonschema"
    )


def test_the_gui_tier_job_runs_this_stages_comparison_warning_check():
    """The stage's Files table: "the `gui-tier` job gains this stage's comparison-warning
    acceptance file" (Q6)."""
    workflow = _workflow()
    gui = workflow[workflow.index("gui-tier:"):]
    gui = gui[: gui.index("chemistry:")]

    assert "tests/acceptance/3/test_stage3_comparison_warning.py" in gui
    assert "--fail-on-skip" in gui


def test_the_spec_tests_of_this_stage_are_runnable_as_one_set():
    """CLAUDE.md's "Spec tests of a stage" command must mean something: every module this
    stage adds is inside the two folders that command names."""
    acceptance = sorted(
        path.name for path in (REPO / "tests" / "acceptance" / "3").glob("test_*.py")
    )
    characterisation = sorted(
        path.name for path in (REPO / "tests" / "characterization" / "3").glob("test_*.py")
    )

    assert len(acceptance) >= 6, acceptance
    assert characterisation, characterisation
    for name in acceptance:
        body = (REPO / "tests" / "acceptance" / "3" / name).read_text(encoding="utf-8")
        assert "pytest.mark.acceptance" in body, f"{name} carries no acceptance marker"


def test_the_golden_folder_of_this_stage_is_kept_at_lf():
    """A committed real input checked out with CRLF would make the chemistry checks fail
    for a line-ending reason — the trap Stage 2's golden set already guards against."""
    from stage3_support import git

    listing = git("ls-files", "--eol", "tests/golden/3", "tests/fixtures/sodium_acetate.sdf")
    assert listing.returncode == 0, listing.stderr
    assert "w/crlf" not in listing.stdout, listing.stdout


def test_the_stage_file_records_the_measured_targets_the_checks_use():
    """G3: every number these checks assert is in the stage file, so the owner can read the
    promise and the check side by side."""
    stage = read_doc("docs/stages/3/stage.md")

    for quoted in (
        "{C: 34, N: 4, Fe: 1, OA: 4}",
        "TORSDOF 8",
        "{C: 34, N: 4, Fe: 1, OA: 4, HD: 2}",
        "TORSDOF 10",
        "metal_ligated_charge",
        "dimorphite-dl",
        "2 fragments",
        "1 958 000 000",
    ):
        assert quoted in stage, quoted
    assert str(Path(CONTRACT_PAGE).name) in stage
