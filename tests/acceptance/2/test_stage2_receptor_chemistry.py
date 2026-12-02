"""Stage 2 acceptance — the receptor PDBQT itself (EC1, EC2, EC3, EC4, EC5, EC7, EC11).

Chemistry tier: RDKit, Meeko, gemmi, pdb2pqr and PROPKA exist only in
`mcp-protein-preparer`, so this module skips on the host and runs inside that image:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-protein-preparer:<tag> python -m pytest \
      tests/acceptance/2/test_stage2_receptor_chemistry.py tests/characterization/2 \
      -p no:cacheprovider --fail-on-skip

(Named file by file: the image has no `jsonschema`, so the host-tier contract module in
the same folder would not even import there.)

Black box throughout: every check goes through `prepare_proteins`, the receptor PDBQT it
names and the prepared PDB it names.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("rdkit")
pytest.importorskip("meeko")
pytest.importorskip("gemmi")
pytest.importorskip("pdb2pqr")
pytest.importorskip("propka")

from stage2_support import (  # noqa: E402
    ATOMS_REMOVED_6LU7,
    DROPPED_RESIDUES_6LU7,
    GOLDEN_PDBQT,
    GOLDEN_PDBQT_BYTES,
    GOLDEN_SUMMARY,
    INITIAL_ATOMS_6LU7,
    POLAR_HYDROGENS_PH5,
    POLAR_HYDROGENS_PH8,
    PRE_STAGE_ATOM_TYPES,
    PRE_STAGE_ATOMS,
    PRE_STAGE_SINGLE_CHARGE,
    PREPARATION_VERSION,
    REPO,
    TARGET_ATOM_TYPES,
    TARGET_ATOMS,
    TARGET_CHARGE_MAX,
    TARGET_CHARGE_MIN,
    TARGET_DISTINCT_CHARGES,
    TITRATABLE_HYDROGEN,
    TITRATABLE_RESIDUE,
    TOOLS,
    TOTAL_HYDROGENS_PH5,
    TOTAL_HYDROGENS_PH8,
    atom_lines,
    atom_name,
    atom_types,
    charge_fields,
    charges,
    golden_versions,
    hydrogen_count,
    installed_versions,
    lf_bytes,
    normalise_version,
    only_entry,
    prepare,
    prepared_pdb_text,
    receptor_text,
    residue_atom_names,
    residue_names_at,
    structure_6lu7,
)

pytestmark = pytest.mark.acceptance


# ---------------------------------------------------------------------------
# The three real 6LU7 runs, shared (≈4.5 s each)
# ---------------------------------------------------------------------------

def _run_6lu7(tmp_path_factory, label, **kwargs):
    out = tmp_path_factory.mktemp(f"6lu7_{label}")
    result = prepare([structure_6lu7()], out, **kwargs)
    return result, only_entry(result)


@pytest.fixture(scope="module")
def default_run(tmp_path_factory):
    """6LU7 at the default pH 7.4 with default flags — the stage's real-data example."""
    return _run_6lu7(tmp_path_factory, "default")


@pytest.fixture(scope="module")
def ph5_run(tmp_path_factory):
    return _run_6lu7(tmp_path_factory, "ph5", ph=5.0)


@pytest.fixture(scope="module")
def ph8_run(tmp_path_factory):
    return _run_6lu7(tmp_path_factory, "ph8", ph=8.0)


# ---------------------------------------------------------------------------
# EC1 — real charges, real atom types, a reader that accepts them
# ---------------------------------------------------------------------------

def test_receptor_charges_are_non_zero_and_non_uniform(default_run):
    """EC1: "non-zero, non-uniform partial charges" — 121 distinct values in
    [-0.549, +0.345]; the pre-stage shape was one value, `+0.000`, for every atom."""
    _, entry = default_run
    lines = atom_lines(receptor_text(entry))
    values = charges(lines)

    assert set(charge_fields(lines)) != {PRE_STAGE_SINGLE_CHARGE}
    assert any(value != 0.0 for value in values)
    assert len(set(values)) == TARGET_DISTINCT_CHARGES
    assert min(values) == pytest.approx(TARGET_CHARGE_MIN, abs=1e-3)
    assert max(values) == pytest.approx(TARGET_CHARGE_MAX, abs=1e-3)
    assert entry["charges"] == "amber"


def test_receptor_atom_types_are_the_measured_target_with_no_blanket_typing(default_run):
    """EC1: the measured type histogram, and the three named negative assertions —
    no blanket `HD`/`NA`/`C`, aromatic carbons really typed `A`, backbone amide N
    typed `N` and not `NA`."""
    _, entry = default_run
    lines = atom_lines(receptor_text(entry))
    types = atom_types(lines)

    assert len(lines) == TARGET_ATOMS
    assert types == TARGET_ATOM_TYPES
    # The three counts are defined independently; the design forbids asserting the
    # subtraction, because the pipeline adds hydrogens and then merges the non-polar ones.
    assert entry["final_atoms"] == TARGET_ATOMS
    assert entry["initial_atoms"] == INITIAL_ATOMS_6LU7
    assert entry["atoms_removed"] == ATOMS_REMOVED_6LU7

    # The pre-stage shape, which must never return.
    assert types != PRE_STAGE_ATOM_TYPES
    assert len(lines) != PRE_STAGE_ATOMS
    assert types.get("A", 0) > 0, "zero atoms typed A: aromatic carbons were not typed"
    backbone_n = {line[77:].strip() for line in lines if atom_name(line) == "N"}
    assert backbone_n == {"N"}, f"backbone amide N typed {sorted(backbone_n)}"
    assert types["NA"] < types["N"], "N typed NA wholesale"
    # No blanket `HD`: the type is on hydrogens only, and only on the polar ones that
    # survive Meeko's merge (529 of the prepared structure's 2339 hydrogens).
    hd_lines = [line for line in lines if line[77:].strip() == "HD"]
    assert all(atom_name(line).lstrip("0123456789").startswith("H") for line in hd_lines)
    assert types["HD"] < TOTAL_HYDROGENS_PH8


def test_meekos_own_receptor_reader_accepts_the_output(default_run):
    """EC1: "types Meeko's own receptor reader accepts" — `PDBQTReceptor` parses the
    receptor string and finds the same atoms."""
    from meeko import PDBQTReceptor

    _, entry = default_run
    receptor = PDBQTReceptor(receptor_text(entry))

    assert len(receptor.atoms()) == TARGET_ATOMS


def test_the_receptor_is_byte_identical_to_the_golden_file(default_run):
    """EC1: "the golden file records the new expected output"."""
    _, entry = default_run
    assert GOLDEN_PDBQT.exists(), (
        f"missing golden receptor {GOLDEN_PDBQT.name}; regenerate it from the real-data run"
    )
    produced = Path(entry["pdbqt_path"]).read_bytes().replace(b"\r\n", b"\n")

    assert produced == lf_bytes(GOLDEN_PDBQT)
    assert len(produced) == GOLDEN_PDBQT_BYTES


def test_the_golden_file_itself_carries_the_measured_shape():
    """EC1: the committed golden file is the measured output, not whatever was produced
    last — checked against the stage's numbers without running the pipeline."""
    assert GOLDEN_PDBQT.exists(), f"missing {GOLDEN_PDBQT.name}"
    lines = atom_lines(lf_bytes(GOLDEN_PDBQT).decode("utf-8"))

    assert len(lines) == TARGET_ATOMS
    assert atom_types(lines) == TARGET_ATOM_TYPES
    assert len(set(charges(lines))) == TARGET_DISTINCT_CHARGES

    assert GOLDEN_SUMMARY.exists(), "the golden set records its measured shape in summary.json"
    summary = json.loads(GOLDEN_SUMMARY.read_text(encoding="utf-8"))
    assert summary["atoms"] == TARGET_ATOMS
    assert {str(k): v for k, v in summary["atom_types"].items()} == TARGET_ATOM_TYPES


# ---------------------------------------------------------------------------
# EC2 — pH is really applied
# ---------------------------------------------------------------------------

def test_ph_changes_the_protonation_of_his172_and_the_total_hydrogen_count(ph5_run, ph8_run):
    """EC2: His172 of the S1 pocket carries `HE2` at pH 5.0 and not at pH 8.0, and
    `pdb_path` holds 2345 hydrogens at pH 5.0 against 2339 at pH 8.0 — observed on the
    `Polymer.to_pdb()` output, **not** on the PDBQT, which keeps only the polar hydrogens
    (535 against 529)."""
    chain, res_num, res_name = TITRATABLE_RESIDUE
    _, entry5 = ph5_run
    _, entry8 = ph8_run
    pdb5, pdb8 = prepared_pdb_text(entry5), prepared_pdb_text(entry8)

    assert residue_names_at(pdb5, chain, res_num) == {res_name}
    assert TITRATABLE_HYDROGEN in residue_atom_names(pdb5, chain, res_num)
    assert TITRATABLE_HYDROGEN not in residue_atom_names(pdb8, chain, res_num)

    assert hydrogen_count(pdb5) == TOTAL_HYDROGENS_PH5
    assert hydrogen_count(pdb8) == TOTAL_HYDROGENS_PH8

    # The receptor that is actually docked changes too, by the polar hydrogens it keeps.
    receptor5, receptor8 = receptor_text(entry5), receptor_text(entry8)
    assert receptor5 != receptor8
    assert atom_types(atom_lines(receptor5))["HD"] == POLAR_HYDROGENS_PH5
    assert atom_types(atom_lines(receptor8))["HD"] == POLAR_HYDROGENS_PH8


def test_the_ph_pair_has_to_be_five_against_eight(default_run, ph8_run):
    """EC2: "The pair must stay 5.0 against 8.0: pH 7.4 and pH 8.0 produce byte-identical
    output, so a 7.4-against-8.0 comparison would prove nothing." Pinned so that nobody
    can later "simplify" the pH check into a vacuous one."""
    _, default_entry = default_run
    _, entry8 = ph8_run

    assert receptor_text(default_entry) == receptor_text(entry8)
    assert hydrogen_count(prepared_pdb_text(default_entry)) == TOTAL_HYDROGENS_PH8


def test_every_result_names_the_method_that_really_ran(default_run, ph5_run):
    """EC2/EC5: `ph_applied: true` naming the method, the preparation version, and the
    versions of the tools that produced the output."""
    for result, entry in (default_run, ph5_run):
        # EC4's status rule: every receptor came through the `meeko_polymer` path.
        assert result["status"] == "ok"
        assert entry["conversion_method"] == "meeko_polymer"
        assert entry["ph_applied"] is True
        assert entry["ph_method"] == "propka"
        assert entry["charges"] == "amber"
        assert entry["preparation_version"] == PREPARATION_VERSION
        assert result["preparation_version"] == PREPARATION_VERSION
        assert isinstance(entry["warnings"], list)
        assert set(TOOLS) <= set(entry["tool_versions"])
        assert "fallback_reason" not in entry


def test_the_labelled_fallback_claims_no_method_it_did_not_use(tmp_path):
    """EC2: "When the fallback runs instead, the result reports `charges: "none"` and
    `ph_applied: false` and claims no method it did not use."

    `tests/fixtures/mini_protein.pdb` makes pdb2pqr exit 1 (design finding 10), so the
    fallback is reached without mocking. EC4: a receptor that fell back forces the batch to
    `status: "partial"` — the batch did not deliver the receptor it was asked for."""
    result = prepare([REPO / "tests" / "fixtures" / "mini_protein.pdb"], tmp_path)

    assert result["status"] != "ok", result
    if not result["prepared_proteins"]:
        assert result["status"] == "failed" and result["errors"], (
            "a refused preparation is named in errors"
        )
        return
    assert result["status"] == "partial"
    entry = only_entry(result)
    assert entry["charges"] == "none"
    assert entry["ph_applied"] is False
    assert entry["ph_method"] is None
    assert entry["conversion_method"] == "manual_rigid"
    assert entry["fallback_reason"], "the fallback names the typed failure that caused it"
    assert entry["preparation_version"] == PREPARATION_VERSION


# ---------------------------------------------------------------------------
# EC3 — the same-stem collision guard
# ---------------------------------------------------------------------------

def _two_structures_with_one_stem(tmp_path, suffix_a=".pdb", suffix_b=".pdb"):
    """`a/1abc<suffix_a>` and `b/1abc<suffix_b>`, both holding the real 6LU7 structure."""
    from services.protein_preparer import cif_to_pdb_text

    mmcif = structure_6lu7()
    as_pdb = cif_to_pdb_text(str(mmcif))
    paths = []
    for folder, suffix in (("a", suffix_a), ("b", suffix_b)):
        directory = tmp_path / folder
        directory.mkdir()
        path = directory / f"1abc{suffix}"
        if suffix == ".pdb":
            path.write_text(as_pdb, encoding="utf-8")
        else:
            path.write_bytes(mmcif.read_bytes())
        paths.append(path)
    return paths


@pytest.mark.parametrize(
    "suffix_a,suffix_b",
    [(".pdb", ".pdb"), (".pdb", ".cif")],
    ids=["two-directories-same-extension", "pdb-and-cif-of-the-same-stem"],
)
def test_the_same_stem_never_silently_overwrites(tmp_path, suffix_a, suffix_b):
    """EC3: "`a/1abc.pdb` + `b/1abc.pdb` (and `.pdb` + `.cif` of the same stem) either
    both produce distinct outputs or fail naming the collision; neither silently
    overwrites the other."

    The same real structure is used twice on purpose: identical content makes a silent
    overwrite invisible in a checksum comparison, so only distinct output *paths* (or a
    named collision) can pass.
    """
    first, second = _two_structures_with_one_stem(tmp_path, suffix_a, suffix_b)

    result = prepare([first, second], tmp_path / "out")

    entries = result["prepared_proteins"]
    if len(entries) < 2:
        collision_reports = [
            json.dumps(item) for item in result["errors"] + entries
        ]
        assert any(
            "collision" in text.lower() or "1abc" in text for text in collision_reports
        ), f"a refused collision must name it: {result}"
        assert result["status"] != "ok"
        return
    paths = [entry["pdbqt_path"] for entry in entries]
    assert len(set(paths)) == len(paths), f"one output overwrote the other: {paths}"
    assert all(Path(path).exists() for path in paths)
    assert len({entry["pdb_path"] for entry in entries}) == len(entries)


# ---------------------------------------------------------------------------
# EC4 — a failure is never a success-shaped default
# ---------------------------------------------------------------------------

#: One ALA whose N has six neighbours: `Chem.SanitizeMol` raises "Explicit valence for
#: atom # 0 N, 6, is greater than permitted", which today is swallowed (R0-76).
VALENCE_OVERLOAD_PDB = """\
ATOM      1  N   ALA A   1       0.000   0.000   0.000  1.00  0.00           N
ATOM      2  CA  ALA A   1       1.470   0.000   0.000  1.00  0.00           C
ATOM      3  C   ALA A   1      -1.470   0.000   0.000  1.00  0.00           C
ATOM      4  O   ALA A   1       0.000   1.470   0.000  1.00  0.00           O
ATOM      5  CB  ALA A   1       0.000  -1.470   0.000  1.00  0.00           C
ATOM      6  OXT ALA A   1       0.000   0.000   1.470  1.00  0.00           O
ATOM      7  OT2 ALA A   1       0.000   0.000  -1.470  1.00  0.00           O
END
"""


def test_a_structure_reading_or_charge_failure_is_never_a_silent_default(tmp_path):
    """EC4: "A structure-reading or charge-assignment failure produces either a typed
    failure in `errors` or a labelled fallback entry with a non-empty `fallback_reason`,
    never a silent default." Neither outcome may report `status: ok`."""
    broken = tmp_path / "valence_overload.pdb"
    broken.write_text(VALENCE_OVERLOAD_PDB, encoding="utf-8")

    result = prepare([broken], tmp_path / "out")

    assert result["status"] != "ok", result
    if not result["prepared_proteins"]:
        assert result["status"] == "failed" and result["errors"]
        return
    assert result["status"] == "partial"
    entry = only_entry(result)
    # Not a success-shaped default: the entry says which chemistry it really did.
    assert entry["charges"] == "none"
    assert entry["ph_applied"] is False
    assert entry["ph_method"] is None
    assert entry["warnings"] or entry.get("fallback_reason"), (
        "a swallowed failure must reach the caller as a warning or a fallback reason"
    )


def test_a_batch_where_nine_of_ten_failed_is_not_ok(tmp_path):
    """EC4: "a batch where 9 of 10 proteins failed does not report `status: ok`"."""
    paths = [structure_6lu7()] + [tmp_path / f"missing_{i}.pdb" for i in range(9)]

    result = prepare(paths, tmp_path / "out")

    assert result["status"] == "partial", result["status"]
    assert result["successful"] == 1
    assert result["failed"] == 9
    assert result["total"] == 10
    assert len(result["errors"]) == 9


def test_every_protein_failing_is_failed_and_an_empty_batch_is_an_error(tmp_path):
    """EC4, the two ends of the status rule: none succeeded → `failed`; zero work is an
    error rather than success on nothing (design: "Empty `protein_paths` is an error")."""
    result = prepare([tmp_path / "nope.pdb"], tmp_path / "out")
    assert result["status"] == "failed"
    assert result["successful"] == 0 and result["failed"] == 1

    try:
        empty = prepare([], tmp_path / "out2")
    except ValueError as exc:
        assert str(exc)
        return
    assert empty["status"] != "ok", empty
    assert empty["errors"], "an empty batch names why it did no work"


def test_every_reported_success_has_a_receptor_a_reader_could_use(default_run):
    """EC4/Q1: no entry reports success for an empty or missing PDBQT."""
    result, _ = default_run
    for entry in result["prepared_proteins"]:
        receptor = Path(entry["pdbqt_path"])
        assert receptor.exists() and receptor.stat().st_size > 0
        assert atom_lines(receptor.read_text(encoding="utf-8"))
        assert Path(entry["pdb_path"]).exists()


# ---------------------------------------------------------------------------
# EC11 — dropped residues and an un-honoured keep_residues
# ---------------------------------------------------------------------------

def test_dropped_non_standard_residues_are_listed(default_run):
    """EC11: "A receptor whose non-standard residues are dropped says so: the result
    lists `dropped_residues`" — for 6LU7 the three parts of the N3 inhibitor."""
    _, entry = default_run

    assert sorted(entry["dropped_residues"]) == DROPPED_RESIDUES_6LU7
    present = {line[17:20].strip() for line in atom_lines(receptor_text(entry))}
    assert present.isdisjoint(DROPPED_RESIDUES_6LU7)


def test_keep_residues_that_cannot_be_honoured_produces_a_warning(tmp_path):
    """EC11: "a non-empty `keep_residues` produces a warning that it was not honoured"."""
    result = prepare(
        [structure_6lu7()], tmp_path / "out", remove_heteroatoms=True, keep_residues=["PJE", "HEM"]
    )
    entry = only_entry(result)

    warnings = " ".join(entry["warnings"]).lower()
    assert entry["warnings"], "keep_residues was silently dropped"
    assert "keep_residues" in warnings or "not honoured" in warnings or "not kept" in warnings
    assert "pje" in warnings
    assert entry["preparation_params"]["keep_residues"] == ["PJE", "HEM"]


# ---------------------------------------------------------------------------
# EC7 — the versions that produced the golden file
# ---------------------------------------------------------------------------

def test_the_installed_versions_are_the_versions_recorded_beside_the_golden_file(default_run):
    """EC7: "The exact versions of meeko, rdkit, gemmi, pdb2pqr and propka that produced
    the golden file are recorded beside it"."""
    _, entry = default_run
    recorded = golden_versions()
    installed = installed_versions()

    for tool in TOOLS:
        assert normalise_version(recorded[tool]) == normalise_version(installed[tool]), tool
        assert normalise_version(entry["tool_versions"][tool]) == normalise_version(installed[tool])
