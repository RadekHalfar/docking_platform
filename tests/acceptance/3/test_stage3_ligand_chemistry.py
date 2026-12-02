"""Stage 3 acceptance — the ligand pipeline itself (EC1-EC9).

Chemistry tier: RDKit, Meeko, dimorphite-dl and Open Babel live in the preparer images, so
this module skips on the host and runs in the ligand-preparer image, after
`./docker_build.sh --tag <tag>`:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-ligand-preparer:<tag> python -m pytest \
      tests/acceptance/3/test_stage3_ligand_chemistry.py \
      tests/acceptance/3/test_stage3_pose_conversion.py tests/characterization/3 \
      -p no:cacheprovider --fail-on-skip

Named file by file because the image carries no `jsonschema`, so the host-tier contract
module in the same folder cannot even import here.

Every check works at `prepare_ligands` (or at `read_ligand` / `prepare_molecule` where the
criterion says so) and makes the converters fail from outside the service, so none of them
depends on where the stage puts its new code.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytest.importorskip("rdkit")
pytest.importorskip("meeko")

from stage3_support import (  # noqa: E402
    ATP_BY_PH,
    ATP_SMILES,
    BENZENE,
    CHARGE_METHOD,
    EXACT_COORDINATE_TOLERANCE,
    FORBIDDEN_ERROR_TEXT,
    HEM_BY_PH,
    HEM_IDEAL,
    HEM_REPAIRS,
    HEM_TORSDOF,
    HEM_UNPROTONATED_ATOM_TYPES,
    HEM_UNPROTONATED_TORSDOF,
    IBUPROFEN_BY_PH,
    IBUPROFEN_SMILES,
    MAX_HEAVY_ATOM_SHIFT_WITH_OPTIMISE,
    MEEKO_SODIUM_ACETATE_MESSAGES,
    OBABEL_FAILING,
    OBABEL_WITHOUT_TORSDOF,
    PH_METHOD,
    PINNED_VERSIONS,
    PREPARATION_VERSION,
    PROVIDED_LIGAND_PDBQT,
    RDKIT_SODIUM_ACETATE_MESSAGE,
    SODIUM_ACETATE,
    UNSANITIZABLE_SDF,
    VERSION_MODULES,
    WATER,
    all_error_text,
    anionic_oxygens,
    atom_types,
    entry_named,
    error_mentioning,
    fake_obabel,
    heavy_atom_coordinates,
    hydrogen_count,
    listing,
    max_heavy_atom_shift,
    meeko_absent,
    meeko_writer_returning,
    net_formal_charge,
    normalise_version,
    obabel_absent,
    only_entry,
    pdbqt_text,
    prepare,
    prepared_pdb_text,
    preparer,
    reason_text,
    torsdof,
    write_ligand_sdf,
)

pytestmark = pytest.mark.acceptance


# ---------------------------------------------------------------------------
# EC1 — the salt fails with a named reason, and leaves no 0-byte "prepared" file
# ---------------------------------------------------------------------------

def test_sodium_acetate_is_a_named_failure_not_a_zero_byte_success(tmp_path):
    """EC1: "Sodium acetate (the verified R0-2 case) fails with a named reason from
    whichever tool refused it, and no 0-byte PDBQT is written and no failed ligand is
    counted in `successful`."

    Today this returns `{"successful": 1, "failed": 0, "errors": [], "status": "ok"}` with a
    0-byte `sodium_acetate.pdbqt` (measured 2026-12-02) — the defect R0-2 names.
    """
    output = tmp_path / "prepared"

    result = prepare([SODIUM_ACETATE], output)

    assert result["prepared_ligands"] == [], result["prepared_ligands"]
    assert result["successful"] == 0
    assert result["failed"] == 1
    assert result["status"] == "failed"

    error = error_mentioning(result, "sodium_acetate")
    reason = str(error.get("error") or "")
    assert reason.strip(), f"the failure carries no reason: {error}"
    named = RDKIT_SODIUM_ACETATE_MESSAGE in reason or any(
        message in reason for message in MEEKO_SODIUM_ACETATE_MESSAGES
    )
    assert named, (
        "the reason names neither RDKit's fragment count nor Meeko's write_string "
        f"message: {reason!r}"
    )
    assert error.get("tool") in {"rdkit", "meeko"}, error

    for path in output.glob("*.pdbqt"):
        assert path.stat().st_size > 0, f"{path.name} is a 0-byte 'prepared' ligand"


def test_the_salt_is_not_quietly_repaired(tmp_path):
    """EC7's narrowness, from the other side: "the repair is narrow enough that counter-ion
    salts such as sodium acetate still fail" — so the metal repair must not touch an alkali
    counter-ion to make this molecule pass."""
    result = prepare([SODIUM_ACETATE], tmp_path / "prepared")

    assert result["status"] == "failed", result


# ---------------------------------------------------------------------------
# EC2 — both shapes of Meeko's (text, success, error) triple are failures
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "triple, expected_message",
    [
        (("", False, "atom number 4 has None type\nnon finite charge ... nan"),
         "atom number 4 has None type"),
        (("", True, ""), None),
    ],
    ids=["success-false-with-a-message", "empty-text-claiming-success"],
)
def test_a_write_string_triple_is_a_failure_whichever_way_it_presents(
    tmp_path, triple, expected_message
):
    """EC2: "a `(text, success, error)` triple whose `success` is false **or** whose text is
    empty is a failure whichever way it presents, reported with `tool: "meeko"` and Meeko's
    own message."

    Meeko's real writer is patched to return each shape (the first is what sodium acetate
    really produces), so this checks the service's handling of the triple. Today the code
    takes `[0]` and writes it, which is how a failure became a 0-byte success.
    """
    output = tmp_path / "prepared"

    with meeko_writer_returning(triple):
        result = prepare([BENZENE], output)

    assert result["prepared_ligands"] == [], result["prepared_ligands"]
    assert result["successful"] == 0
    assert result["status"] == "failed"
    error = error_mentioning(result, "benzene")
    assert error.get("tool") == "meeko", error
    if expected_message:
        assert expected_message in str(error.get("error")), error
    else:
        assert str(error.get("error") or "").strip(), error

    for path in output.glob("*.pdbqt"):
        assert path.stat().st_size > 0, f"{path.name} is a 0-byte 'prepared' ligand"


# ---------------------------------------------------------------------------
# EC3 — no converter available, and the hand-written writer is gone
# ---------------------------------------------------------------------------

def test_no_pdbqt_converter_available_is_a_refusal(tmp_path):
    """EC3: "With Meeko absent and Open Babel failing, the tool raises 'no PDBQT converter
    available'".

    Measured today: the batch reports `ok` with `conversion_method: "manual"` and a
    992-byte hand-written PDBQT (R0-27).
    """
    output = tmp_path / "prepared"

    with meeko_absent(), obabel_absent():
        result = prepare([BENZENE], output)

    assert result["prepared_ligands"] == [], result["prepared_ligands"]
    assert result["status"] == "failed"
    reason = all_error_text(result).lower()
    assert "no pdbqt converter available" in reason, all_error_text(result)
    assert list(output.glob("*.pdbqt")) == [], listing(output)


def test_the_hand_written_writer_is_gone(tmp_path):
    """EC3: "The hand-written writer is **deleted** as a converter" — its output is
    undockable (`PDBQT parsing error: Unknown or inappropriate tag found in flex residue or
    ligand`), so there is no degraded-but-usable result to label."""
    assert not hasattr(preparer(), "convert_to_pdbqt_manual"), (
        "convert_to_pdbqt_manual still exists; the stage deletes it"
    )

    with meeko_absent(), fake_obabel(tmp_path / "bin", OBABEL_FAILING):
        result = prepare([BENZENE], tmp_path / "prepared")

    methods = {entry.get("conversion_method") for entry in result["prepared_ligands"]}
    assert "manual" not in methods, result


def test_every_reported_success_passes_the_services_own_ligand_validator(tmp_path):
    """EC3: "it never writes a file its own validator rejects".

    Each produced PDBQT is handed back to `prepare_ligands` as an already-prepared ligand,
    which is the service's own `ROOT`/`TORSDOF`/atoms check (`_use_prepared_pdbqt`).
    """
    ibuprofen = write_ligand_sdf(tmp_path / "ibuprofen.sdf", IBUPROFEN_SMILES)

    result = prepare([BENZENE, HEM_IDEAL, ibuprofen], tmp_path / "prepared")

    assert result["prepared_ligands"], all_error_text(result)
    for entry in result["prepared_ligands"]:
        produced = Path(entry["pdbqt_path"])
        assert produced.stat().st_size > 0, entry
        again = prepare([produced], tmp_path / f"revalidated_{entry['id']}")
        assert again["errors"] == [], (
            f"the service refuses its own output for {entry['id']}: {again['errors']}"
        )


# ---------------------------------------------------------------------------
# EC5 — the batch status rule
# ---------------------------------------------------------------------------

def test_a_batch_where_every_ligand_came_through_meeko_is_ok(tmp_path):
    """EC5: "`ok` means every ligand was prepared by Meeko"."""
    result = prepare([BENZENE, WATER], tmp_path / "prepared")

    assert result["status"] == "ok", all_error_text(result)
    assert result["successful"] == 2
    assert result["failed"] == 0
    assert {entry["conversion_method"] for entry in result["prepared_ligands"]} == {"meeko"}


def test_a_batch_with_one_failure_is_partial_and_names_it(tmp_path):
    """EC5: "A batch where some ligands failed reports `partial`, with every failure named
    in `errors`" — and the stage's real-data example: benzene with the salt is `partial`,
    not `ok`. Today this batch reports `ok` (the defect R0-76 names)."""
    result = prepare([BENZENE, SODIUM_ACETATE], tmp_path / "prepared")

    assert result["status"] == "partial", result
    assert result["successful"] == 1
    assert result["failed"] == 1
    assert len(result["errors"]) == 1
    error_mentioning(result, "sodium_acetate")
    entry_named(result, "benzene")


def test_a_batch_where_every_ligand_failed_is_failed(tmp_path):
    """EC5: "a batch where every ligand failed ... reports `failed`"."""
    broken = tmp_path / "broken.sdf"
    broken.write_text("not an sdf at all\n", encoding="utf-8")

    result = prepare([broken, SODIUM_ACETATE], tmp_path / "prepared")

    assert result["status"] == "failed", result
    assert result["successful"] == 0
    assert result["failed"] == 2


def test_an_empty_batch_is_a_failed_result_with_a_reason(tmp_path):
    """EC5: "an empty `ligand_paths` reports `failed` ... a *result*, `status: "failed"`
    with the reason in `errors`, not a raised exception: this matches Stage 2"."""
    result = prepare([], tmp_path / "prepared")

    assert result["status"] == "failed", result
    assert result["successful"] == 0
    assert result["errors"], "an empty batch failed without saying why"


def test_a_provided_pdbqt_keeps_the_batch_ok(tmp_path):
    """EC5: "A ligand supplied as an already-prepared `.pdbqt` keeps the batch `ok` -- it is
    the caller's explicit choice and is already labelled `conversion_method: "provided"`
    with its note"."""
    provided = tmp_path / "ethanol.pdbqt"
    provided.write_text(PROVIDED_LIGAND_PDBQT, encoding="utf-8")

    result = prepare([BENZENE, provided], tmp_path / "prepared")

    assert result["status"] == "ok", all_error_text(result)
    entry = entry_named(result, "ethanol")
    assert entry["conversion_method"] == "provided"
    assert reason_text(entry).strip(), "a provided ligand carries no note"


def test_an_open_babel_fallback_forces_partial(tmp_path):
    """EC5: "a ligand that fell through to the Open Babel fallback forces `partial`"."""
    with meeko_absent():
        result = prepare([BENZENE], tmp_path / "prepared")

    assert result["status"] == "partial", result
    entry = only_entry(result)
    assert entry["conversion_method"] == "openbabel"
    assert reason_text(entry).strip(), (
        "a fallback entry must say why it fell back (the design's `fallback_reason`)"
    )


# ---------------------------------------------------------------------------
# EC6 — ph is applied through dimorphite-dl, or reported as not applied
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ph", [2.0, 7.4], ids=["ph-2.0", "ph-7.4"])
def test_ph_changes_the_ligands_protonation_and_the_result_names_the_method(tmp_path, ph):
    """EC6: "`ph` changes the ligand's protonation and reports `ph_applied: true` with
    `ph_method: "dimorphite-dl"`. Measured on ibuprofen: at pH 2.0 the carboxyl stays
    neutral and at pH 7.4 it is `[O-]` -- one fewer hydrogen and net formal charge 0
    against -1."

    Today `ph` reaches nothing at all: the parameter is accepted, echoed in
    `preparation_params` and ignored.
    """
    expected = IBUPROFEN_BY_PH[ph]
    ibuprofen = write_ligand_sdf(tmp_path / "ibuprofen.sdf", IBUPROFEN_SMILES)

    result = prepare([ibuprofen], tmp_path / f"prepared_{ph}", ph=ph)
    entry = only_entry(result)

    assert entry["ph_applied"] is True, entry
    assert entry["ph_method"] == PH_METHOD, entry
    assert entry["charges"] == CHARGE_METHOD, entry
    assert hydrogen_count(prepared_pdb_text(entry)) == expected["hydrogens"]
    assert net_formal_charge(entry) == expected["formal_charge"]
    assert anionic_oxygens(entry) == expected["anionic_oxygens"]
    assert atom_types(pdbqt_text(entry)).get("HD", 0) == expected["polar_hydrogens"]


def test_the_two_ph_values_really_differ(tmp_path):
    """EC6's point, stated as a single comparison: the same ligand at pH 2.0 and pH 7.4 must
    not produce the same molecule. A pair that matched would make the check above vacuous."""
    ibuprofen = write_ligand_sdf(tmp_path / "ibuprofen.sdf", IBUPROFEN_SMILES)

    acidic = only_entry(prepare([ibuprofen], tmp_path / "acidic", ph=2.0))
    neutral = only_entry(prepare([ibuprofen], tmp_path / "neutral", ph=7.4))

    assert hydrogen_count(prepared_pdb_text(acidic)) == hydrogen_count(
        prepared_pdb_text(neutral)
    ) + 1
    assert net_formal_charge(acidic) != net_formal_charge(neutral)
    assert pdbqt_text(acidic) != pdbqt_text(neutral)


@pytest.mark.parametrize("ph", [2.0, 7.4], ids=["ph-2.0", "ph-7.4"])
def test_atp_carries_four_anionic_phosphate_oxygens_at_physiological_ph(tmp_path, ph):
    """EC6: "On ATP four phosphate oxygens carry `[O-]` at pH 7.4 against one at pH 2.0; the
    observable is that count, **not** the net formal charge, because at pH 2.0 dimorphite
    also protonates adenine N1 and the net charge is 0"."""
    expected = ATP_BY_PH[ph]
    atp = write_ligand_sdf(tmp_path / "atp.sdf", ATP_SMILES)

    entry = only_entry(prepare([atp], tmp_path / f"prepared_{ph}", ph=ph))

    assert anionic_oxygens(entry) == expected["anionic_oxygens"], entry
    assert hydrogen_count(prepared_pdb_text(entry)) == expected["hydrogens"]
    assert entry["ph_applied"] is True
    assert entry["ph_method"] == PH_METHOD


def test_a_ligand_with_nothing_to_titrate_is_unchanged_and_still_reports_ph_applied(
    tmp_path,
):
    """EC6: "A ligand with no titratable site (benzene) is unchanged and still reports
    `ph_applied: true`, because the method ran and found nothing to do"."""
    acidic = only_entry(prepare([BENZENE], tmp_path / "acidic", ph=2.0))
    neutral = only_entry(prepare([BENZENE], tmp_path / "neutral", ph=7.4))

    for entry in (acidic, neutral):
        assert entry["ph_applied"] is True, entry
        assert entry["ph_method"] == PH_METHOD, entry
    assert hydrogen_count(prepared_pdb_text(acidic)) == hydrogen_count(
        prepared_pdb_text(neutral)
    )
    assert atom_types(pdbqt_text(acidic)) == atom_types(pdbqt_text(neutral))
    assert net_formal_charge(acidic) == net_formal_charge(neutral) == 0


def test_the_heavy_atoms_keep_the_inputs_coordinates_exactly_without_optimisation(tmp_path):
    """EC6: "The heavy atoms keep the input's coordinates: **exactly** with
    `optimize=False` (measured shift 0.000 Å)" — a ligand handed in at its crystal pose
    keeps that geometry."""
    ibuprofen = write_ligand_sdf(tmp_path / "ibuprofen.sdf", IBUPROFEN_SMILES)
    before = heavy_atom_coordinates(ibuprofen)

    entry = only_entry(
        prepare([ibuprofen], tmp_path / "prepared", ph=7.4, optimize=False)
    )

    shift = max_heavy_atom_shift(before, heavy_atom_coordinates(entry["pdb_path"]))
    assert shift <= EXACT_COORDINATE_TOLERANCE, f"heavy atoms moved {shift:.3f} A"


def test_the_heavy_atoms_are_relaxed_not_regenerated_with_the_default_optimise(tmp_path):
    """EC6: "within the MMFF relaxation with the default `optimize=True` (measured max
    0.68 Å, mean 0.24, against max 9.08 Å for a fresh embedding — the comparison that shows
    the coordinates were transferred rather than regenerated)"."""
    ibuprofen = write_ligand_sdf(tmp_path / "ibuprofen.sdf", IBUPROFEN_SMILES)
    before = heavy_atom_coordinates(ibuprofen)

    entry = only_entry(prepare([ibuprofen], tmp_path / "prepared", ph=7.4))

    shift = max_heavy_atom_shift(before, heavy_atom_coordinates(entry["pdb_path"]))
    assert shift <= MAX_HEAVY_ATOM_SHIFT_WITH_OPTIMISE, (
        f"heavy atoms moved {shift:.3f} A: that is a re-embedding, not an MMFF relaxation"
    )


def test_a_protonation_that_cannot_run_claims_no_method(tmp_path):
    """EC6: "When the protonation step cannot run, the result reports `ph_applied: false`
    with `ph_method: null` and a reason, and claims no method it did not use."

    `add_hydrogens=False` is that case (design decision, 2026-12-02: "a protonation state
    that cannot place its hydrogens is not applied").
    """
    ibuprofen = write_ligand_sdf(tmp_path / "ibuprofen.sdf", IBUPROFEN_SMILES)

    entry = only_entry(
        prepare([ibuprofen], tmp_path / "prepared", ph=7.4, add_hydrogens=False)
    )

    assert entry["ph_applied"] is False, entry
    assert entry["ph_method"] is None, entry
    assert reason_text(entry).strip(), "nothing says why the pH was not applied"


def test_a_provided_pdbqt_claims_neither_a_ph_method_nor_charges_it_did_not_compute(
    tmp_path,
):
    """EC6/EC9: a `provided` entry "reports `ph_applied: false`, `ph_method: null` and
    `charges: "unknown"`" — we did not protonate or charge that file."""
    provided = tmp_path / "ethanol.pdbqt"
    provided.write_text(PROVIDED_LIGAND_PDBQT, encoding="utf-8")

    entry = only_entry(prepare([provided], tmp_path / "prepared"))

    assert entry["ph_applied"] is False, entry
    assert entry["ph_method"] is None, entry
    assert entry.get("charges") in (None, "unknown", "none"), entry
    assert entry.get("charges") != CHARGE_METHOD


# ---------------------------------------------------------------------------
# EC7 — metal-coordinated ligands
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("ph", "kwargs"),
    [(7.4, {}), (2.0, {"ph": 2.0})],
    ids=["default-ph-7.4", "ph-2.0"],
)
def test_the_metal_coordinated_ligand_prepares_with_its_iron_typed(tmp_path, ph, kwargs):
    """EC7: "today's RCSB `HEM_ideal.sdf` prepares, its PDBQT types the iron `Fe`, and the
    result records `repairs: ["metal_ligated_charge"]`. Measured target, pinned versions,
    **at the default pH 7.4**: atom types `{C: 34, N: 4, Fe: 1, OA: 4}` and `TORSDOF 8` --
    haem's two propionic acid groups ionise at physiological pH, which takes their two `HD`
    hydroxyl hydrogens and the two O-H torsions with them. At pH 2.0 ... the same file gives
    `{C: 34, N: 4, Fe: 1, OA: 4, HD: 2}` and `TORSDOF 10`. This criterion pins both, so the
    metal check is a pH check as well."

    The pH-7.4 case runs with **no** `ph` argument, because EC7's target is the default; the
    pH-2.0 case is the same real cofactor protonated differently, so together they prove the
    metal path *and* that EC6's pH reached a biological metal ligand, not only ibuprofen.

    Today this ligand fails with a bare `UnboundLocalError` from Meeko.
    """
    expected = HEM_BY_PH[ph]

    result = prepare([HEM_IDEAL], tmp_path / f"prepared_{ph}", **kwargs)

    assert result["status"] == "ok", all_error_text(result)
    entry = only_entry(result)
    text = pdbqt_text(entry)

    assert atom_types(text) == expected["atom_types"], atom_types(text)
    assert torsdof(text) == expected["torsdof"]
    assert entry["rotatable_bonds"] == expected["torsdof"]
    assert entry["repairs"] == HEM_REPAIRS, entry
    assert entry["conversion_method"] == "meeko"
    assert entry["ph_applied"] is True, entry
    assert entry["ph_method"] == PH_METHOD, entry


def test_the_two_ph_values_reach_the_metal_ligand_differently(tmp_path):
    """EC7's "This criterion pins both" stated as one comparison, so neither case can go
    vacuous: the default pH 7.4 and pH 2.0 must give the real cofactor *different* torsion
    trees — the two propionate O-H torsions EC7 names."""
    default = only_entry(prepare([HEM_IDEAL], tmp_path / "default"))
    acidic = only_entry(prepare([HEM_IDEAL], tmp_path / "acidic", ph=2.0))

    assert torsdof(pdbqt_text(default)) == torsdof(pdbqt_text(acidic)) - 2
    assert atom_types(pdbqt_text(default)).get("HD", 0) == 0
    assert atom_types(pdbqt_text(acidic))["HD"] == 2


def test_the_metal_ligand_without_hydrogens_is_the_ph_not_applied_state(tmp_path):
    """EC7: "At pH 2.0, and **equally with `add_hydrogens=False`**, the same file gives
    `{C: 34, N: 4, Fe: 1, OA: 4, HD: 2}` and `TORSDOF 10`" — the pH-not-applied state, which
    EC7 names so that it can never again be read as the pH-7.4 target.

    The two states side by side are what makes the pair of checks above meaningful: a
    pipeline that silently skipped protonation would produce this histogram at pH 7.4 and
    fail the default case, instead of passing it by accident.
    """
    entry = only_entry(
        prepare([HEM_IDEAL], tmp_path / "prepared", ph=7.4, add_hydrogens=False)
    )
    text = pdbqt_text(entry)

    assert atom_types(text) == HEM_UNPROTONATED_ATOM_TYPES, atom_types(text)
    assert torsdof(text) == HEM_UNPROTONATED_TORSDOF
    assert entry["ph_applied"] is False, entry
    assert entry["ph_method"] is None, entry
    assert reason_text(entry).strip(), "nothing says why the pH was not applied"


def test_no_bare_unbound_local_error_reaches_the_caller(tmp_path):
    """EC7's named negative assertion: "the pre-stage behaviour that must never return -- is
    the bare `UnboundLocalError: cannot access local variable 'charges'` reaching the caller
    as a ligand error"."""
    result = prepare([HEM_IDEAL], tmp_path / "prepared")

    reported = all_error_text(result)
    for forbidden in FORBIDDEN_ERROR_TEXT:
        assert forbidden not in reported, reported


def test_nothing_is_repaired_silently(tmp_path):
    """EC7: "Every applied repair is named in `repairs`; nothing is repaired silently" — a
    ligand that needed no repair says so with an empty list, so `repairs` cannot be read as
    "whatever happened"."""
    entry = only_entry(prepare([BENZENE], tmp_path / "prepared"))

    assert entry["repairs"] == [], entry


# ---------------------------------------------------------------------------
# EC8 — no failure yields a success-shaped default
# ---------------------------------------------------------------------------

def test_a_sanitization_failure_stays_a_typed_failure_from_read_ligand(tmp_path):
    """EC8: "a sanitization failure is a typed failure from `read_ligand` (today already
    `No valid molecules in <path>`, because `SDMolSupplier` drops unsanitizable records --
    it must stay a typed failure and not regress into a default)"."""
    overvalent = tmp_path / "overvalent.sdf"
    overvalent.write_text(UNSANITIZABLE_SDF, encoding="utf-8")

    with pytest.raises(ValueError, match="No valid molecules|Failed to read|sanitiz"):
        preparer().read_ligand(str(overvalent))

    result = prepare([overvalent], tmp_path / "prepared")

    assert result["status"] == "failed", result
    assert result["prepared_ligands"] == []
    assert str(error_mentioning(result, "overvalent").get("error") or "").strip()


def test_a_failed_embedding_never_returns_a_coordinateless_molecule():
    """EC8: "a failed 3D embedding is checked on `prepare_molecule`, the only interface
    where a molecule can arrive without a conformer, and must never return a coordinateless
    molecule."

    RDKit's own `EmbedMolecule` is patched to fail (every embedding attempt returns -1).
    Today both attempts are swallowed as warnings and a molecule with no conformer comes
    back, which then becomes a PDB of nothing.
    """
    from unittest.mock import patch

    from rdkit import Chem

    mol = Chem.MolFromSmiles("CCO")
    assert mol.GetNumConformers() == 0

    with patch("rdkit.Chem.AllChem.EmbedMolecule", return_value=-1):
        try:
            prepared = preparer().prepare_molecule(mol, ph=7.4, generate_3d=True)
        except Exception as failure:  # a typed failure is the other honest outcome
            assert str(failure).strip(), "the failure carries no reason"
            return

    assert prepared.GetNumConformers() > 0, (
        "prepare_molecule returned a molecule with no coordinates after the embedding failed"
    )


def test_a_missing_torsdof_is_null_with_a_warning_never_a_silent_zero(tmp_path):
    """EC8: "a missing `TORSDOF` gives `rotatable_bonds: null` with a `warnings` entry
    naming it, never a silent `0`".

    A stand-in `obabel` exits 0 having written a PDBQT with a `ROOT` but no `TORSDOF`.
    Measured today: the entry reports `rotatable_bonds: 0` and the batch reports `ok`.
    """
    with meeko_absent(), fake_obabel(tmp_path / "bin", OBABEL_WITHOUT_TORSDOF):
        result = prepare([BENZENE], tmp_path / "prepared")

    assert result["status"] != "ok", result
    if not result["prepared_ligands"]:
        assert str(error_mentioning(result, "benzene").get("error") or "").strip()
        return

    entry = only_entry(result)
    assert entry["rotatable_bonds"] is None, entry
    assert "torsdof" in reason_text(entry).lower(), reason_text(entry)


@pytest.mark.parametrize("ligand", [WATER, BENZENE], ids=["water", "benzene"])
def test_a_real_torsdof_zero_stays_zero(tmp_path, ligand):
    """EC8: "while a real `TORSDOF 0` (water, benzene) stays `0`" — the honest 0 must not be
    turned into `null` by the fix for the fabricated one."""
    entry = only_entry(prepare([ligand], tmp_path / "prepared"))

    assert torsdof(pdbqt_text(entry)) == 0
    assert entry["rotatable_bonds"] == 0, entry


# ---------------------------------------------------------------------------
# EC9 — every result records the provenance
# ---------------------------------------------------------------------------

def test_every_result_records_the_version_and_the_methods_that_really_ran(tmp_path):
    """EC9: "Every `prepare_ligands` result records `preparation_version`, the charge method
    and the pH method" (CF-3: the preparation change makes earlier affinities
    incomparable)."""
    ibuprofen = write_ligand_sdf(tmp_path / "ibuprofen.sdf", IBUPROFEN_SMILES)

    result = prepare([BENZENE, ibuprofen], tmp_path / "prepared")

    assert result["preparation_version"] == PREPARATION_VERSION, result
    for entry in result["prepared_ligands"]:
        assert entry["preparation_version"] == PREPARATION_VERSION, entry
        assert entry["charges"] == CHARGE_METHOD, entry
        assert entry["ph_applied"] is True, entry
        assert entry["ph_method"] == PH_METHOD, entry
        assert isinstance(entry.get("warnings"), list), entry
        assert entry["preparation_params"]["ph"] == 7.4, entry


def test_the_result_names_the_versions_of_the_tools_that_ran(tmp_path):
    """EC9/CF-12: the design's per-ligand entry carries `tool_versions`, and EC1/EC2/EC7
    speak of "pinned versions" — so the versions in the result are the versions Stage 1
    pinned and the image installs."""
    import importlib

    entry = only_entry(prepare([BENZENE], tmp_path / "prepared"))
    reported = {
        name.lower().replace("_", "-"): version
        for name, version in (entry.get("tool_versions") or {}).items()
    }
    assert reported, entry

    for module_name, distribution in VERSION_MODULES.items():
        module = importlib.import_module(module_name)
        installed = getattr(module, "__version__", "") or getattr(module, "VERSION", "")
        assert normalise_version(installed) == normalise_version(
            PINNED_VERSIONS[distribution]
        ), f"{distribution}: image has {installed}, Stage 1 pinned {PINNED_VERSIONS[distribution]}"
        if distribution in reported:
            assert normalise_version(reported[distribution]) == normalise_version(installed)

    assert {"rdkit", "meeko", "dimorphite-dl"} <= set(reported), reported


def test_the_metadata_file_carries_the_same_batch_result(tmp_path):
    """EC9: the provenance must reach the job folder, not only the return value —
    `preparation_meta.json` is what a later reader (and the Comparison view) sees."""
    import json

    output = tmp_path / "prepared"
    result = prepare([BENZENE], output)

    saved = json.loads((output / "preparation_meta.json").read_text(encoding="utf-8"))

    assert saved["status"] == result["status"]
    assert saved["preparation_version"] == PREPARATION_VERSION, saved


# ---------------------------------------------------------------------------
# The real-data example, as one run
# ---------------------------------------------------------------------------

def test_the_real_data_example_of_the_stage(tmp_path):
    """The stage's Real-data example: "`prepare_ligands` on sodium acetate and on today's
    RCSB `HEM_ideal.sdf` ... HEM prepares with its iron typed `Fe`, its torsion tree intact
    (`TORSDOF 8` at the default pH 7.4, `TORSDOF 10` at pH 2.0) ... The same batch reports
    `partial`, not `ok`".

    The batch runs at the default pH, so `HEM_TORSDOF` here is EC7's pH-7.4 target, 8.
    """
    output = tmp_path / "prepared"

    result = prepare([SODIUM_ACETATE, HEM_IDEAL], output)

    assert result["status"] == "partial", result
    assert result["successful"] == 1
    assert result["failed"] == 1
    hem = entry_named(result, "HEM_ideal")
    assert hem["repairs"] == HEM_REPAIRS
    assert "Fe" in atom_types(pdbqt_text(hem))
    assert torsdof(pdbqt_text(hem)) == HEM_TORSDOF
    error_mentioning(result, "sodium_acetate")
    assert not any(
        path.stat().st_size == 0 for path in output.glob("*.pdbqt")
    ), listing(output)


def test_the_run_writes_nothing_outside_the_output_directory(tmp_path):
    """Q6: "The default `pytest` invocation ... writes no repo state" — and a preparer that
    leaves files beside its inputs would break the suite guard as well as the job folder."""
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    ibuprofen = write_ligand_sdf(inputs / "ibuprofen.sdf", IBUPROFEN_SMILES)
    before = listing(inputs)

    prepare([ibuprofen], tmp_path / "prepared")

    assert listing(inputs) == before, listing(inputs)
    assert os.path.exists(ibuprofen)
