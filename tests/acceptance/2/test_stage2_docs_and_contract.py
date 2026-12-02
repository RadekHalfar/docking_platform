"""Stage 2 acceptance — the contract, the docs and the golden set's bookkeeping.

Covers EC1's golden-set infrastructure, EC7 (recorded versions equal Stage 1's pins),
EC9 (the `prepare_proteins` result-field contract) and EC10 (what `ph` now does).

Host tier (no chemistry packages needed):

    python3 -m pytest tests/acceptance/2 -p no:cacheprovider
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

import pytest
from jsonschema import Draft202012Validator
from stage2_support import (
    GOLDEN_INPUT,
    GOLDEN_PDBQT,
    GOLDEN_REGENERATE,
    GOLDEN_SET,
    GOLDEN_VERSIONS,
    PINNED_VERSIONS,
    PREPARATION_VERSION,
    REPO,
    TOOLS,
    git,
    golden_versions,
    lock_pins,
    normalise_version,
    read_doc,
)

pytestmark = pytest.mark.acceptance

CONTRACT_DIR = REPO / "contracts" / "protein-preparer"
RESULT_FIELDS = ("charges", "ph_applied", "preparation_version")


# ---------------------------------------------------------------------------
# EC1 — the golden set is committed, reproducibly
# ---------------------------------------------------------------------------

def test_the_whole_golden_set_is_committed():
    """EC1: "The golden set is `tests/golden/2/`: the committed real input `6LU7.cif`, the
    expected `6LU7.receptor.pdbqt`, a `versions.json` …, a `summary.json` … and a
    `REGENERATE.md` …". `cache/` is git-ignored, so an uncommitted input would make the
    golden file unreproducible in CI."""
    tracked = set(git("ls-files", "tests/golden/2").stdout.split())

    assert tracked, "tests/golden/2 is not committed"
    assert set(GOLDEN_SET) <= tracked, sorted(set(GOLDEN_SET) - tracked)


def test_the_golden_set_is_kept_at_lf():
    """EC1: the comparison is byte-exact, and this working tree has `core.autocrlf=true`,
    so the golden set needs a `.gitattributes` rule to survive a Windows checkout."""
    rules = read_doc(".gitattributes")
    relevant = [
        line
        for line in rules.splitlines()
        if not line.lstrip().startswith("#")
        and ("golden" in line or "pdbqt" in line)
        and ("eol=lf" in line or "-text" in line or "binary" in line)
    ]

    assert relevant, (
        ".gitattributes has no rule keeping the golden receptor at LF "
        "(e.g. `tests/golden/** text eol=lf`)"
    )
    eol = git("ls-files", "--eol", "tests/golden/2").stdout
    assert "w/crlf" not in eol, f"a golden file is CRLF in the working tree:\n{eol}"


def test_regenerate_md_records_the_exact_reproduction_command():
    """EC1: "a `REGENERATE.md` recording the exact command that reproduces the set" — a
    pin change regenerates the golden file in its own commit, which needs that command."""
    assert GOLDEN_REGENERATE.exists(), "missing tests/golden/2/REGENERATE.md"
    notes = GOLDEN_REGENERATE.read_text(encoding="utf-8")

    assert "docker run" in notes, "name the image the set is produced in"
    assert "mcp-protein-preparer" in notes
    assert GOLDEN_INPUT.name in notes and GOLDEN_PDBQT.name in notes
    assert GOLDEN_VERSIONS.name in notes, "say which pins the set was produced under"


# ---------------------------------------------------------------------------
# EC7 — the recorded versions are Stage 1's pins
# ---------------------------------------------------------------------------

def test_the_golden_sets_versions_are_the_versions_stage_1_pins_install():
    """EC7: "they are the versions Stage 1's per-service pins install" (CF-12)."""
    recorded = golden_versions()
    pins = lock_pins(REPO / "requirements" / "chemistry.in")
    pins.update(lock_pins(REPO / "requirements" / "protein-preparer.in"))
    locked = lock_pins(REPO / "requirements" / "protein-preparer.txt")

    assert set(TOOLS) <= set(recorded), sorted(set(TOOLS) - set(recorded))
    for tool in TOOLS:
        assert normalise_version(recorded[tool]) == normalise_version(PINNED_VERSIONS[tool]), tool
        assert normalise_version(pins[tool]) == normalise_version(recorded[tool]), tool
        assert normalise_version(locked[tool]) == normalise_version(recorded[tool]), tool


# ---------------------------------------------------------------------------
# EC9 — the result-field contract
# ---------------------------------------------------------------------------

def _schema_path():
    paths = sorted(CONTRACT_DIR.glob("protein-preparer.v*.schema.json"))
    assert paths, f"no schema in {CONTRACT_DIR.relative_to(REPO).as_posix()}"
    return paths[-1]


def test_the_protein_preparer_schema_describes_the_new_result_fields():
    """EC9: "The `prepare_proteins` result-field section of
    `docs/contracts/protein-preparer.md` is written in this stage (`charges`,
    `ph_applied`, `preparation_version`)" — with the machine-readable schema beside it."""
    schema = json.loads(_schema_path().read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    text = json.dumps(schema)

    for field in RESULT_FIELDS + ("conversion_method", "ph_method", "dropped_residues"):
        assert f'"{field}"' in text, field
    assert "partial" in text, "the status enum must carry the new `partial` value"


def test_a_real_producer_example_validates_against_the_schema():
    """EC9: "with one real example, so Stage 14 assembles rather than invents"."""
    schema = json.loads(_schema_path().read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    examples = sorted((CONTRACT_DIR / "examples").glob("*.json"))

    assert examples, "the contract carries no producer example"
    payloads = []
    for path in examples:
        payload = json.loads(path.read_text(encoding="utf-8"))
        errors = sorted(validator.iter_errors(payload), key=lambda e: list(e.path))
        assert not errors, f"{path.name}: {[e.message for e in errors]}"
        payloads.append(json.dumps(payload))
    together = "\n".join(payloads)
    assert '"meeko_polymer"' in together and '"amber"' in together
    assert f'"preparation_version": {PREPARATION_VERSION}' in together.replace("\n", "")


def test_the_contract_checker_passes_on_this_repository():
    """EC9: the `contracts` CI job's tool accepts the new contract."""
    proc = subprocess.run(
        [sys.executable, str(REPO / "tools" / "check_contracts.py")],
        cwd=REPO,
        check=False,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_the_human_contract_page_documents_the_result_fields_with_a_real_example():
    """EC9: the prose half of the contract."""
    page = read_doc("docs/contracts/protein-preparer.md")

    for field in RESULT_FIELDS:
        assert field in page, field
    assert "meeko_polymer" in page and "manual_rigid" in page
    assert "6LU7" in page, "the one real example"
    assert "```json" in page
    # No template placeholder left (docs/contracts/_template.md's `<…>` fields).
    prose = re.sub(r"```.*?```", "", page, flags=re.S)
    assert not re.search(r"<(name|module|What|…|ext)", prose), prose


# ---------------------------------------------------------------------------
# EC10 — the docs say what `ph` now does
# ---------------------------------------------------------------------------

def test_api_doc_describes_the_receptor_pipeline_and_what_ph_does():
    """EC10: "`docs/API.md` ... describe[s] what `ph` now does" — and no longer promises
    the opposite of what the service produces (Q1)."""
    api = read_doc("docs/API.md")
    section = api.split("### Tool: prepare_proteins", 1)
    assert len(section) == 2, "the prepare_proteins section moved"
    body = section[1].split("\n### ", 1)[0]

    assert "charges written as" not in body, (
        "the doc still says the receptor's charges are written as 0.000"
    )
    assert re.search(r"pdb2pqr", body, re.I), "name the tool that applies pH"
    assert re.search(r"propka", body, re.I)
    ph_row = [line for line in body.splitlines() if line.startswith("| `ph`")]
    assert ph_row, "no `ph` parameter row"
    assert re.search(r"propka|pdb2pqr|titrat|protonation state of", ph_row[0], re.I), ph_row[0]
    assert re.search(r"preparation_version", body), "the response example records the version"


def test_docking_parameters_doc_no_longer_defers_ph_to_the_ligand_section():
    """EC10: "`docs/DOCKING_PARAMETERS.md` describe[s] what `ph` now does" — the stale
    "Same as ligand preparation" line is the thing R0-9 named."""
    doc = read_doc("docs/DOCKING_PARAMETERS.md")
    section = doc.split("#### `ph` (pH Value)")
    assert len(section) >= 2, "the receptor `ph` section moved"
    receptor_part = section[-1].split("####", 1)[0]

    assert "Same as ligand preparation" not in receptor_part
    assert re.search(r"pdb2pqr|propka|titrat", receptor_part, re.I), receptor_part


def _tests_workflow_runs() -> dict[str, str]:
    """``{job id: every `run:` of that job, joined}`` from `.github/workflows/tests.yml`."""
    import yaml

    workflow = yaml.safe_load(read_doc(".github/workflows/tests.yml"))
    return {
        job_id: "\n".join(str(step.get("run", "")) for step in job.get("steps", []))
        for job_id, job in workflow["jobs"].items()
    }


def test_a_protein_preparer_ci_leg_runs_the_receptor_and_characterisation_checks():
    """The stage's Files table and its risk row: "a check that never runs in CI is not a
    check" (Q6). Today's `chemistry` job uses `mcp-ligand-preparer`, which has no
    pdb2pqr/PROPKA, so the receptor checks need their own leg."""
    legs = [
        (job_id, runs)
        for job_id, runs in _tests_workflow_runs().items()
        if "mcp-protein-preparer" in runs and "pytest" in runs
    ]

    assert legs, "no CI job runs pytest in mcp-protein-preparer"
    job_id, runs = legs[0]
    assert "tests/acceptance/2/test_stage2_receptor_chemistry.py" in runs, job_id
    assert "tests/characterization/2" in runs, job_id
    assert "--fail-on-skip" in runs, job_id
    assert "--service protein-preparer" in runs or "docker_build.sh" in runs, (
        f"{job_id} does not build the image it runs in"
    )


def test_the_gui_tier_job_runs_this_stages_comparison_warning_checks():
    """The stage's Files table: the `gui-tier` job lists its test files explicitly."""
    runs = _tests_workflow_runs()["gui-tier"]

    assert "tests/acceptance/2/test_stage2_comparison_warning.py" in runs or (
        "tests/acceptance/2" in runs
    )
    assert "--fail-on-skip" in runs


def test_no_preparation_doc_still_claims_the_receptor_has_no_charges():
    """Q1: the docs and the output must agree. The fallback may still be documented as
    charge-free, but it has to be named as the fallback."""
    for name in ("docs/API.md", "docs/DOCKING_PARAMETERS.md", "docs/PROTEIN_PREPARATION.md"):
        text = read_doc(name)
        for line in text.splitlines():
            if "0.000" in line and "charge" in line.lower():
                assert re.search(r"fallback|manual", line, re.I), f"{name}: {line.strip()}"
