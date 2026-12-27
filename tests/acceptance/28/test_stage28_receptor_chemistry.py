"""Stage 28 acceptance, receptor tier: the insertion-coded receptor really prepared (EC1), the
renumbering inert on the clean one (EC2) and visible on the coded one (EC3), and the unchanged
`dropped_residues` beside the new per-chain field (EC5, EC4).

pdb2pqr and PROPKA live in `mcp-protein-preparer-test` only, so this module skips on the host and
runs inside that image:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-protein-preparer-test:<tag> python -m pytest \
      tests/acceptance/28/test_stage28_receptor_chemistry.py -p no:cacheprovider --fail-on-skip

**This file is a new receptor-tier file**: `tools/tiers.py`, the CI `receptor-chemistry` job,
CLAUDE.md's "Receptor tier" bullet and `docs/DOCKER_DEPLOYMENT.md` must all name it, or Stage 25's
frozen manifest checks fail. See `docs/stages/28/acceptance.md`.

Black box throughout: every check goes through `prepare_proteins` and the two files it names; the
one exception is the fixture's own precondition, which calls `run_pdb2pqr` to show that pdb2pqr
really writes the insertion code into the PQR residue field (the defect's cause).
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("rdkit")
pytest.importorskip("meeko")
pytest.importorskip("gemmi")
pytest.importorskip("pdb2pqr")
pytest.importorskip("propka")

from stage28_support import (  # noqa: E402
    DROPPED_RESIDUES_6LU7,
    ID_KEYS,
    PLANTED_ATOMS,
    PLANTED_CHAIN,
    PLANTED_FIELD,
    PLANTED_IDENTITY,
    PLANTED_RES_NUM,
    SOURCE_6LU7,
    TARGET_ATOMS,
    atom_lines,
    atom_types,
    non_integer_fields,
    only_entry,
    planted_6lu7,
    prepare,
    prepared_pdb_text,
    receptor_text,
    residue_field,
    residue_pairs,
    residue_triples,
    run_pdb2pqr,
    source_6lu7,
)

pytestmark = pytest.mark.acceptance


# ---------------------------------------------------------------------------
# The two real runs, shared (about 4.5 s each)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def planted_file(tmp_path_factory) -> Path:
    """The committed 6LU7 with an insertion code planted on chain A residue 100."""
    path = tmp_path_factory.mktemp("stage28_input") / "6LU7_coded.pdb"
    path.write_text(planted_6lu7(), encoding="utf-8", newline="\n")
    return path


@pytest.fixture(scope="module")
def clean_run(tmp_path_factory) -> dict:
    """`prepare_proteins` on the committed file, which carries no insertion code."""
    out = tmp_path_factory.mktemp("stage28_clean")
    return prepare([SOURCE_6LU7], out)


@pytest.fixture(scope="module")
def planted_run(tmp_path_factory, planted_file) -> dict:
    """`prepare_proteins` on the planted file — the defect's own input."""
    out = tmp_path_factory.mktemp("stage28_planted")
    return prepare([planted_file], out)


# ---------------------------------------------------------------------------
# The fixture's precondition: the defect is really in the input
# ---------------------------------------------------------------------------

def test_pdb2pqr_writes_the_insertion_code_into_the_pqr_residue_field(tmp_path, planted_file):
    """The stage's measurement: "pdb2pqr writes insertion-coded residues into the PQR
    residue-number field unchanged", 22 rows for the planted 6LU7. Without this, EC1 would prove
    nothing: it is what Meeko 0.8 then hands to `int()`."""
    pqr_text = run_pdb2pqr(planted_file, tmp_path / "coded.pqr", ph=7.4, drop_water=True)

    assert non_integer_fields(pqr_text) == {PLANTED_FIELD}, non_integer_fields(pqr_text)
    coded = [line for line in atom_lines(pqr_text) if residue_field(line) == PLANTED_FIELD]
    assert len(coded) >= PLANTED_ATOMS, len(coded)
    assert {line[21] for line in coded} == {PLANTED_CHAIN}


# ---------------------------------------------------------------------------
# EC1 — the trustworthy path
# ---------------------------------------------------------------------------

def test_a_receptor_with_an_insertion_coded_residue_reaches_the_trustworthy_path(planted_run):
    """EC1: "`conversion_method == "meeko_polymer"`, `charges == "amber"`, `ph_applied is True`,
    `ph_method == "propka"`, and no `fallback_reason`". Today this receptor takes the labelled
    fallback with `PolymerBuildFailed: ... invalid literal for int() with base 10: '100A'`."""
    entry = only_entry(planted_run)

    assert entry["conversion_method"] == "meeko_polymer", entry.get("fallback_reason")
    assert entry["charges"] == "amber"
    assert entry["ph_applied"] is True
    assert entry["ph_method"] == "propka"
    assert not entry.get("fallback_reason"), entry["fallback_reason"]
    assert planted_run["status"] == "ok", planted_run.get("errors")


def test_the_insertion_coded_receptor_has_the_atoms_and_types_of_the_clean_one(
    clean_run, planted_run
):
    """EC1: "whose 2918 atoms match the clean run's" — one residue renumbered changes no chemistry,
    so both receptors carry the same atom count and the same AutoDock type histogram."""
    coded = only_entry(planted_run)
    clean = only_entry(clean_run)

    assert coded["final_atoms"] == clean["final_atoms"] == TARGET_ATOMS
    coded_receptor = receptor_text(coded)
    assert len(atom_lines(coded_receptor)) == TARGET_ATOMS
    assert atom_types(coded_receptor) == atom_types(receptor_text(clean))


# ---------------------------------------------------------------------------
# EC2 — inert on a receptor without insertion codes, at the level of the receptor produced
# ---------------------------------------------------------------------------

def test_a_receptor_without_insertion_codes_is_renumbered_nowhere(clean_run):
    """EC2: "The renumbering is inert without insertion codes" at the level of the produced
    receptor: nothing is reported as renumbered, and every (chain, residue number) of the prepared
    receptor is one the deposited file gave it — the invariant Stage 2's byte-exact golden receptor
    and its His172 pH check rest on."""
    entry = only_entry(clean_run)

    assert entry["renumbered_residues"] == {}
    deposited = residue_pairs(source_6lu7())
    invented = residue_pairs(prepared_pdb_text(entry)) - deposited
    assert invented == set(), f"the prepared receptor speaks numbers the deposit does not: {invented}"


# ---------------------------------------------------------------------------
# EC3 — the renumbered residue, named by its deposited identity
# ---------------------------------------------------------------------------

def test_the_renumbered_residue_is_named_by_its_deposited_identity_and_reached_the_receptor(
    planted_run
):
    """EC3 at the level of the produced receptor: the one coded residue is named in
    `renumbered_residues` by the identity the deposited file gave it, and the receptor really
    carries that residue under the number it was given (the risk the map answers: "a renumbered
    residue's number reaches the written PDBQT and PDB")."""
    entry = only_entry(planted_run)
    mapping = entry["renumbered_residues"]

    assert set(mapping) == {PLANTED_IDENTITY}, mapping
    number = str(mapping[PLANTED_IDENTITY])
    prepared = prepared_pdb_text(entry)
    names = {line[12:16].strip() for line in atom_lines(prepared)
             if line[21] == PLANTED_CHAIN and residue_field(line) == number}
    assert {"N", "CA", "C", "O", "CB", "CG", "CD", "CE", "NZ"} <= names, sorted(names)
    assert non_integer_fields(prepared) == set(), non_integer_fields(prepared)
    assert (PLANTED_CHAIN, PLANTED_FIELD) not in residue_pairs(prepared)
    assert (PLANTED_CHAIN, PLANTED_RES_NUM) not in residue_pairs(prepared)


# ---------------------------------------------------------------------------
# EC5 and EC4 — the old field unchanged, the new one beside it
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("run", ["clean_run", "planted_run"])
def test_dropped_residues_is_unchanged(run, request):
    """EC5: "`dropped_residues` is unchanged: the same names, in the same order, for the 6LU7 case
    that pins `["010", "02J", "PJE"]`" — on the clean receptor and on the renumbered one, so the
    renumbering does not change what the old field says."""
    entry = only_entry(request.getfixturevalue(run))

    assert entry["dropped_residues"] == DROPPED_RESIDUES_6LU7


def test_dropped_residue_ids_names_each_dropped_residue_by_chain_and_number(clean_run):
    """EC4 on real data: the same loss, told per chain — for 6LU7 the three components of the N3
    inhibitor, with the chain and number the deposited file gives them."""
    entry = only_entry(clean_run)
    ids = entry["dropped_residue_ids"]
    deposited = {triple for triple in residue_triples(source_6lu7())
                 if triple[2] in DROPPED_RESIDUES_6LU7}

    assert isinstance(ids, list) and ids, ids
    for item in ids:
        assert set(ID_KEYS) <= set(item), item
    assert {(item["chain"], str(item["number"]), item["name"]) for item in ids} == deposited
    assert {item["name"] for item in ids} == set(entry["dropped_residues"])
