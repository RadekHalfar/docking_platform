"""Stage 28 acceptance, host tier: the renumbering step and the per-chain dropped-residue report.

EC2 (the renumbering is inert without insertion codes), EC3 (every renumbered residue is named by
its deposited identity, and its new number is free), EC4 (`dropped_residue_ids` reports the
identity triple) and EC5's hermetic half (`dropped_residues` keeps its name-only meaning). Pure
text: no chemistry package, no subprocess, no file written.

    PLAYBOOK_RUN_ALL_SPECS=1 python3 -m pytest tests/acceptance/28/test_stage28_insertion_codes.py \
      -p no:cacheprovider

The PQR fixtures are written in the column layout pdb2pqr writes (`stage28_support.pqr_row`), and
the real one is derived from the committed `docs/stages/22/rcsb-fixtures/6LU7.pdb`.
"""

from __future__ import annotations

import pytest
from stage28_support import (
    ID_KEYS,
    PLANTED_ATOMS,
    PLANTED_CHAIN,
    PLANTED_CODE,
    PLANTED_FIELD,
    PLANTED_IDENTITY,
    PLANTED_RES_NUM,
    atom_lines,
    dropped_residue_ids,
    dropped_residue_names,
    identity,
    non_integer_fields,
    outside_the_residue_field,
    pdb_text,
    planted_6lu7,
    pqr_text,
    renumber_insertion_codes,
    residue_field,
    residue_pairs,
    source_6lu7,
)

pytestmark = pytest.mark.acceptance

#: A PQR whose every residue field is already an integer, over two chains.
CLEAN_PQR = pqr_text([
    ("N", "LYS", "A", "100"),
    ("CA", "LYS", "A", "100"),
    ("N", "GLY", "A", "101"),
    ("N", "SER", "B", "100"),
    ("N", "SER", "B", "101"),
])

#: The defect's shape: three insertion-coded residues over two chains, beside integer ones. One
#: deposited number (``A/100``) is shared with a coded residue (``A/100A``), and ``100A`` occurs in
#: both chains, so a renumbering that forgets the chain cannot pass.
CODED_PQR = pqr_text([
    ("N", "LYS", "A", "100"),
    ("CA", "LYS", "A", "100"),
    ("N", "LYS", "A", "100A"),
    ("CA", "LYS", "A", "100A"),
    ("N", "GLY", "A", "100B"),
    ("N", "GLY", "A", "101"),
    ("N", "SER", "B", "100A"),
    ("N", "SER", "B", "101"),
])

#: The identities EC3 requires `renumbered_residues` to name for `CODED_PQR`.
CODED_IDENTITIES = {"A/100A", "A/100B", "B/100A"}
#: The identities it must leave alone: their fields are already integers.
UNTOUCHED_IDENTITIES = {"A/100", "A/101", "B/101"}


# ---------------------------------------------------------------------------
# EC2 — inert without insertion codes
# ---------------------------------------------------------------------------

def test_a_pqr_whose_residue_fields_are_all_integers_comes_back_unchanged_with_an_empty_map():
    """EC2: "`renumber_insertion_codes(text) == (text, {})` for a PQR whose residue fields are all
    integers". The guard for Stage 2's byte-exact golden receptor and its His172 pH check."""
    assert non_integer_fields(CLEAN_PQR) == set(), "the fixture itself carries an insertion code"

    renumbered, mapping = renumber_insertion_codes(CLEAN_PQR)

    assert renumbered == CLEAN_PQR
    assert mapping == {}


def test_the_committed_6lu7_text_is_returned_unchanged_and_renumbers_nothing():
    """EC2 on real data: 2500 deposited atom rows, every residue field an integer, so the step is
    inert byte for byte — which is what keeps the golden 6LU7 receptor byte-identical."""
    text = source_6lu7()
    assert non_integer_fields(text) == set(), "the committed fixture carries an insertion code"

    renumbered, mapping = renumber_insertion_codes(text)

    assert renumbered == text
    assert mapping == {}


# ---------------------------------------------------------------------------
# EC3 — every renumbered residue named, by its deposited identity, with a free number
# ---------------------------------------------------------------------------

def test_every_insertion_coded_residue_is_named_by_its_deposited_identity():
    """EC3: "Every renumbered residue is named in `renumbered_residues` by its deposited identity"
    — keyed `"<chain>/<field>"`, one entry per coded residue and nothing else."""
    _renumbered, mapping = renumber_insertion_codes(CODED_PQR)

    assert set(mapping) == CODED_IDENTITIES, sorted(mapping)
    assert all(isinstance(number, int) for number in mapping.values()), mapping
    assert not (set(mapping) & UNTOUCHED_IDENTITIES)


def test_the_renumbered_text_carries_no_field_int_cannot_read():
    """The point of the step: Meeko 0.8 parses the residue field with `int()`, so after it every
    field must be an integer (the defect is `invalid literal for int() with base 10: '100A'`)."""
    renumbered, _mapping = renumber_insertion_codes(CODED_PQR)

    assert non_integer_fields(renumbered) == set(), non_integer_fields(renumbered)
    assert len(atom_lines(renumbered)) == len(atom_lines(CODED_PQR))


def test_a_residue_whose_field_is_already_an_integer_keeps_its_number():
    """EC3/EC2 together: "every **non-integer** residue field replaced" — an integer-fielded
    residue keeps the number the deposited file gave it, in the same chain."""
    renumbered, _mapping = renumber_insertion_codes(CODED_PQR)

    before = [identity(line) for line in atom_lines(CODED_PQR)]
    after = [identity(line) for line in atom_lines(renumbered)]
    kept = {old: new for old, new in zip(before, after, strict=True) if old in UNTOUCHED_IDENTITIES}

    assert kept == {name: name for name in UNTOUCHED_IDENTITIES}, kept


def test_no_two_residues_end_up_sharing_a_number():
    """EC3: "the number it was given is free (no two residues share one)" — after the step, each
    (chain, number) belongs to exactly one deposited residue, so no residue was merged into
    another. Checked over the pairing of the rows, not over the map, so any free-number policy
    passes."""
    renumbered, mapping = renumber_insertion_codes(CODED_PQR)

    before = [identity(line) for line in atom_lines(CODED_PQR)]
    after = [(line[21], residue_field(line)) for line in atom_lines(renumbered)]
    owners: dict = {}
    for new, old in zip(after, before, strict=True):
        owners.setdefault(new, set()).add(old)

    collisions = {pair: sorted(names) for pair, names in owners.items() if len(names) > 1}
    assert collisions == {}, f"residues merged onto one number: {collisions}"
    assert len(owners) == len(CODED_IDENTITIES | UNTOUCHED_IDENTITIES)
    for deposited, number in mapping.items():
        chain = deposited.split("/")[0]
        assert owners.get((chain, str(number))) == {deposited}, (deposited, number, owners)


def test_nothing_but_the_residue_field_changes():
    """EC3: the step renumbers and does nothing else — same rows in the same order, every byte
    outside columns 23-27 (atom serial and name, residue name, chain, coordinates, charge,
    radius) untouched, and the non-atom lines kept."""
    renumbered, _mapping = renumber_insertion_codes(CODED_PQR)

    assert [outside_the_residue_field(line) for line in atom_lines(renumbered)] == \
        [outside_the_residue_field(line) for line in atom_lines(CODED_PQR)]
    assert renumbered.splitlines()[0] == CODED_PQR.splitlines()[0]
    assert len(renumbered.splitlines()) == len(CODED_PQR.splitlines())


# ---------------------------------------------------------------------------
# EC4 — the per-chain identity of a dropped residue
# ---------------------------------------------------------------------------

#: `.scratch/stage5-findings/issues/03`: HEM is dropped from chain B and survives in chain A, so
#: the name-only field reports nothing. A water is dropped too (what `remove_waters` asks for).
SPLIT_SOURCE = pdb_text([
    ("N", "LYS", "A", "100"),
    ("FE", "HEM", "A", "400", "HETATM"),
    ("N", "LYS", "B", "100"),
    ("FE", "HEM", "B", "400", "HETATM"),
    ("O", "HOH", "B", "900", "HETATM"),
])
SPLIT_PQR = pqr_text([
    ("N", "LYS", "A", "100"),
    ("FE", "HEM", "A", "400"),
    ("N", "LYS", "B", "100"),
])


def _triples(ids) -> set:
    assert isinstance(ids, list), f"dropped_residue_ids is {type(ids).__name__}, not a list"
    for item in ids:
        assert set(ID_KEYS) <= set(item), f"{item} does not carry {ID_KEYS}"
    return {(item["chain"], str(item["number"]), item["name"]) for item in ids}


def test_a_residue_dropped_from_one_chain_only_is_reported_with_its_chain_and_number():
    """EC4: "`dropped_residue_ids` reports (chain, number, name) per dropped residue, so a residue
    dropped from one chain while a same-named one survives in another is visible" — the defect of
    `.scratch/stage5-findings/issues/03`, beside the name-only field that still misses it."""
    ids = dropped_residue_ids(SPLIT_SOURCE, SPLIT_PQR)

    assert _triples(ids) == {("B", "400", "HEM")}
    assert dropped_residue_names(SPLIT_SOURCE, SPLIT_PQR) == [], "EC5: the old field is name-only"


def test_a_receptor_with_nothing_dropped_reports_an_empty_list():
    """EC4: "a receptor with nothing dropped reports an empty list"."""
    kept = pqr_text([("N", "LYS", "A", "100"), ("N", "SER", "B", "101")])

    assert dropped_residue_ids(pdb_text([("N", "LYS", "A", "100"), ("N", "SER", "B", "101")]),
                               kept) == []


def test_both_dropped_fields_name_the_same_residues_when_no_name_is_split_across_chains():
    """EC4 with EC5: the additive field is the same loss told per chain. With nothing split across
    chains the two fields must agree about which residue *names* were lost — water included, which
    neither reports, because dropping it is what `remove_waters` asked for."""
    source = pdb_text([
        ("N", "LYS", "A", "100"),
        ("ZN", "ZN", "A", "500", "HETATM"),
        ("O", "HOH", "A", "900", "HETATM"),
    ])
    pqr = pqr_text([("N", "LYS", "A", "100")])

    ids = dropped_residue_ids(source, pqr)
    names = dropped_residue_names(source, pqr)

    assert _triples(ids) == {("A", "500", "ZN")}
    assert {triple[2] for triple in _triples(ids)} == set(names), (ids, names)


# ---------------------------------------------------------------------------
# EC5's hermetic half — `dropped_residues` is unchanged
# ---------------------------------------------------------------------------

def test_dropped_residues_keeps_its_name_only_meaning():
    """EC5: "`dropped_residues` is unchanged" — still a sorted list of residue *names*, compared by
    name alone, so a reader that expects strings (`tools/redocking_run._receptor_facts`, the
    Stage 5 checks) keeps working."""
    source = pdb_text([
        ("N", "LYS", "A", "100"),
        ("FE", "HEM", "A", "400", "HETATM"),
        ("ZN", "ZN", "B", "500", "HETATM"),
    ])
    pqr = pqr_text([("N", "LYS", "A", "100")])

    names = dropped_residue_names(source, pqr)

    assert names == ["HEM", "ZN"]
    assert all(isinstance(name, str) for name in names), names


# ---------------------------------------------------------------------------
# The fixture the receptor tier runs on, pinned here so EC1 cannot be vacuous
# ---------------------------------------------------------------------------

def test_the_planted_fixture_is_the_committed_file_with_one_column_changed():
    """The stage's recipe: "for every ATOM/HETATM line of chain A residue 100 replace column 27
    with "A"". Nine lines change, each only in column 27, and the result carries exactly one
    insertion-coded identity — so the receptor-tier run really exercises the defect."""
    source = source_6lu7()
    planted = planted_6lu7()

    changed = [(before, after) for before, after in
               zip(source.splitlines(), planted.splitlines(), strict=True) if before != after]
    assert len(changed) == PLANTED_ATOMS
    for before, after in changed:
        assert before[:26] == after[:26] and before[27:] == after[27:]
        assert after[26] == PLANTED_CODE and before[26] == " "
        assert (before[21], before[22:26].strip()) == (PLANTED_CHAIN, PLANTED_RES_NUM)
    assert non_integer_fields(planted) == {PLANTED_FIELD}
    assert (PLANTED_CHAIN, PLANTED_RES_NUM) not in residue_pairs(planted)
    assert PLANTED_IDENTITY in {f"{chain}/{field}" for chain, field in residue_pairs(planted)}
    assert len(atom_lines(planted)) == len(atom_lines(source))
