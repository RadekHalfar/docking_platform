"""The receptor path's text steps, which need no chemistry package: the renumbering of a
deposited insertion code into a free residue number, and what each dropped-residue field reports.

    python3 -m pytest tests/test_receptor_text.py -p no:cacheprovider

`tests/test_protein_preparer.py` skips without RDKit, and these steps are plain text, so they
live here and run in the host tier.
"""

from __future__ import annotations

import pytest

from services.protein_preparer.receptor import (
    ReceptorPreparationError,
    _last_meaningful_line,
    _write_receptor_pair,
    dropped_residue_ids,
    dropped_residue_names,
    renumber_insertion_codes,
)


def _pqr_row(serial, atom, res_name, chain, field, charge=-0.1, radius=1.8):
    """One PQR atom row in the columns pdb2pqr writes: digits in 23-26, insertion code in 27."""
    digits = field.rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    code = field[len(digits):]
    return (f"ATOM  {serial:5d} {atom:^4s} {res_name:>3s} {chain}{digits:>4s}{code:<1s}"
            f"      1.000   2.000   3.000 {charge:7.4f} {radius:6.4f}")


def _pqr(rows):
    lines = ["REMARK   1 PQR file"]
    lines += [_pqr_row(serial, *row) for serial, row in enumerate(rows, start=1)]
    return "\n".join(lines + ["TER", "END", ""])


class TestRenumberingInsertionCodes:
    """The step between pdb2pqr and Meeko: Meeko 0.8 reads the residue field with `int()`, so a
    deposited insertion code has to become a free number first, and the map back is the result."""

    def test_a_coded_residue_is_given_the_next_number_free_in_its_own_chain(self):
        """The policy the stage measured: one above the chain's largest integer field, counting
        up. Chain B's own maximum is what its coded residue is numbered from, not chain A's."""
        text = _pqr([("N", "LYS", "A", "100"), ("N", "GLY", "A", "306"),
                     ("N", "LYS", "A", "100A"), ("N", "SER", "B", "50"),
                     ("N", "SER", "B", "50A")])

        _renumbered, mapping = renumber_insertion_codes(text)

        assert mapping == {"A/100A": 307, "B/50A": 51}

    def test_two_coded_residues_of_one_chain_count_up(self):
        text = _pqr([("N", "LYS", "A", "10"), ("N", "LYS", "A", "10A"), ("N", "GLY", "A", "10B")])

        _renumbered, mapping = renumber_insertion_codes(text)

        assert mapping == {"A/10A": 11, "A/10B": 12}

    def test_a_chain_of_coded_residues_only_is_numbered_from_one(self):
        """No integer field to count from: the chain starts at 1, which collides with nothing."""
        _renumbered, mapping = renumber_insertion_codes(_pqr([("N", "LYS", "A", "5A")]))

        assert mapping == {"A/5A": 1}

    def test_text_without_an_atom_line_is_returned_unchanged(self):
        """`tests/test_protein_preparer.py` and real failures both feed header-only text through
        this path, so it must not reach for a residue field that is not there."""
        text = "REMARK   1 PQR file\nEND\n"

        assert renumber_insertion_codes(text) == (text, {})

    def test_a_renumbered_row_keeps_every_other_column(self):
        text = _pqr([("N", "LYS", "A", "1"), ("CA", "LYS", "A", "1A")])

        renumbered, _mapping = renumber_insertion_codes(text)

        before, after = text.splitlines()[2], renumbered.splitlines()[2]
        assert (before[:22], before[27:]) == (after[:22], after[27:])
        assert after[22:27] == "    2"
        assert after[21] == "A", "the chain letter keeps the space that separates it"

    def test_a_four_digit_number_still_leaves_a_space_after_the_chain(self):
        """Meeko splits a PQR row on whitespace, so a number filling columns 23-26 would run
        into the chain letter (`LYS A4661`) and shift every field after it."""
        text = _pqr([("N", "LYS", "A", "999"), ("N", "GLY", "A", "999A")])

        renumbered, mapping = renumber_insertion_codes(text)

        assert mapping == {"A/999A": 1000}
        row = [line for line in renumbered.splitlines() if line[22:27].strip() == "1000"][0]
        assert row[21:27] == "A 1000"

    def test_windows_line_endings_survive(self):
        text = _pqr([("N", "LYS", "A", "1"), ("CA", "LYS", "A", "1A")]).replace("\n", "\r\n")

        renumbered, mapping = renumber_insertion_codes(text)

        assert mapping == {"A/1A": 2}
        assert renumbered.count("\r\n") == text.count("\r\n")

    def test_a_number_that_would_not_fit_the_field_is_refused(self):
        """Columns 23-26 hold four digits. Rather than write a corrupt field, the step says so;
        no deposited structure comes near it."""
        text = _pqr([("N", "LYS", "A", "9999"), ("N", "GLY", "A", "9999A")])

        with pytest.raises(ReceptorPreparationError, match="10000"):
            renumber_insertion_codes(text)



    def test_a_negative_residue_number_is_a_number_and_is_not_renumbered(self):
        """A deposited file may number residues from below zero (an expression tag, say). The
        minus sign is part of the number, not an insertion code, so the residue keeps it and the
        chain's maximum is still read from the integers."""
        text = _pqr([("N", "GLY", "A", "-5"), ("N", "LYS", "A", "12"),
                     ("N", "LYS", "A", "12A")])

        renumbered, mapping = renumber_insertion_codes(text)

        assert mapping == {"A/12A": 13}
        assert "  -5 " in renumbered

    def test_the_chains_maximum_is_its_largest_number_not_its_last_one(self):
        """The number has to be free, and a PQR need not list residues in ascending order: taking
        the last row's number would hand out one that a later residue already has."""
        text = _pqr([("N", "GLY", "A", "80"), ("N", "SER", "A", "12"),
                     ("N", "LYS", "A", "12A")])

        _renumbered, mapping = renumber_insertion_codes(text)

        assert mapping == {"A/12A": 81}

    def test_the_last_number_the_residue_columns_hold_is_still_given(self):
        """9999 fits the four digit columns and leaves the space that separates the field from
        the chain letter; 10000 would run into it, and is refused rather than written."""
        fits = _pqr([("N", "GLY", "A", "9998"), ("N", "LYS", "A", "12A")])

        _renumbered, mapping = renumber_insertion_codes(fits)
        assert mapping == {"A/12A": 9999}

        with pytest.raises(ReceptorPreparationError) as refused:
            renumber_insertion_codes(_pqr([("N", "GLY", "A", "9999"),
                                           ("N", "LYS", "A", "12A")]))
        assert "10000" in str(refused.value)

    def test_a_row_that_ends_at_the_residue_field_is_still_an_atom_row(self):
        """The residue field ends at column 27, so a row truncated there carries everything the
        renumbering reads; requiring more would skip it and leave the code in place."""
        rows = _pqr([("N", "GLY", "A", "40"), ("N", "LYS", "A", "40A")]).splitlines()
        rows[2] = rows[2][:27]
        assert len(rows[2]) == 27

        _renumbered, mapping = renumber_insertion_codes("\n".join(rows) + "\n")

        assert mapping == {"A/40A": 41}

    def test_a_file_that_ends_mid_row_without_a_newline_is_read_to_its_last_residue(self):
        """The same row as the file's last line, with no trailing newline, so it really is 27
        characters long: a file cut off at the residue field still has its code renumbered."""
        rows = _pqr([("N", "LYS", "A", "40A"), ("N", "GLY", "A", "40")]).splitlines()
        text = "\n".join(rows[:2]) + "\n" + rows[2][:27]
        assert len(rows[2][:27]) == 27

        _renumbered, mapping = renumber_insertion_codes(text)

        assert mapping == {"A/40A": 41}


    def test_a_residue_field_of_look_alike_digits_is_not_read_as_a_number(self):
        """`str.isdigit()` is true for a superscript, which `int()` then refuses, so a structure
        carrying one in the residue columns would end preparation with a bare ValueError. Such a
        field is not a decimal number: it is treated as a coded one and given a free number."""
        text = _pqr([("N", "GLY", "A", "12"), ("N", "LYS", "A", "1\u00b2")])

        renumbered, mapping = renumber_insertion_codes(text)

        assert mapping == {"A/1\u00b2": 13}
        assert "\u00b2" not in renumbered

def _pdb(rows):
    """Deposited-structure text in the same columns, for the source side of a drop."""
    lines = []
    for serial, row in enumerate(rows, start=1):
        atom, res_name, chain, field = row[:4]
        record = row[4] if len(row) > 4 else "ATOM"
        body = _pqr_row(serial, atom, res_name, chain, field)[:54]
        lines.append(record.ljust(6) + body[6:])
    return "\n".join(lines + ["TER", "END", ""])


class TestWhatTheDroppedResidueFieldsReport:
    """Both fields answer one question — which residues pdb2pqr left behind — the old one by
    name, the new one by the (chain, number, name) identity the deposited file gives."""

    SOURCE = _pdb([
        ("N", "LYS", "A", "100"),
        ("FE", "HEM", "A", "400", "HETATM"),
        ("FE", "HEM", "B", "400", "HETATM"),
        ("ZN", "ZN", "B", "500", "HETATM"),
        ("O", "HOH", "B", "900", "HETATM"),
    ])
    KEPT = _pqr([("N", "LYS", "A", "100"), ("FE", "HEM", "A", "400")])

    def test_each_dropped_residue_is_one_entry_of_chain_number_and_name(self):
        assert dropped_residue_ids(self.SOURCE, self.KEPT) == [
            {"chain": "B", "number": "400", "name": "HEM"},
            {"chain": "B", "number": "500", "name": "ZN"},
        ]

    def test_the_entries_are_ordered_by_chain_then_number(self):
        """A stable order, so a reader and a test see the same list twice."""
        source = _pdb([("N", "LYS", "B", "20"), ("N", "GLY", "A", "9"), ("N", "SER", "A", "100")])

        reported = dropped_residue_ids(source, _pqr([("N", "VAL", "C", "1")]))

        assert [(item["chain"], item["number"]) for item in reported] == [
            ("A", "9"), ("A", "100"), ("B", "20")]

    def test_a_deposited_insertion_code_is_reported_as_deposited(self):
        """The identity is the deposited one, so a dropped `100A` is not forced through int()."""
        source = _pdb([("FE", "HEM", "A", "100A", "HETATM")])

        assert dropped_residue_ids(source, _pqr([])) == [
            {"chain": "A", "number": "100A", "name": "HEM"}]

    def test_water_is_not_a_drop_in_either_field(self):
        """Dropping water is what `remove_waters` asks for, so neither field reports it."""
        source = _pdb([("N", "LYS", "A", "1"), ("O", "HOH", "A", "900", "HETATM")])
        kept = _pqr([("N", "LYS", "A", "1")])

        assert dropped_residue_ids(source, kept) == []
        assert dropped_residue_names(source, kept) == []

    def test_the_name_only_field_still_answers_sorted_names(self):
        """EC5: `dropped_residues` keeps its meaning and its readers."""
        assert dropped_residue_names(self.SOURCE, self.KEPT) == ["ZN"]


class TestWritingTheReceptorPair:
    """The PDBQT and the all-hydrogen PDB belong together: a reader that finds one without the
    other cannot tell a half-written receptor from a prepared one."""

    def test_both_files_are_there_when_both_writes_succeed(self, tmp_path):
        _write_receptor_pair(tmp_path / "r.pdbqt", "PDBQT\n", tmp_path / "r.pdb", "PDB\n")

        assert (tmp_path / "r.pdbqt").read_text() == "PDBQT\n"
        assert (tmp_path / "r.pdb").read_text() == "PDB\n"

    def test_a_rerun_over_an_earlier_receptor_leaves_nothing_beside_the_pair(self, tmp_path):
        """The earlier pair is kept aside until both moves have succeeded; once they have, the
        copies go, or every rerun would leave a second receptor in the folder."""
        (tmp_path / "r.pdbqt").write_text("OLD PDBQT\n", encoding="utf-8")
        (tmp_path / "r.pdb").write_text("OLD PDB\n", encoding="utf-8")

        _write_receptor_pair(tmp_path / "r.pdbqt", "NEW PDBQT\n",
                             tmp_path / "r.pdb", "NEW PDB\n")

        assert sorted(path.name for path in tmp_path.iterdir()) == ["r.pdb", "r.pdbqt"]
        assert (tmp_path / "r.pdbqt").read_text() == "NEW PDBQT\n"

    def test_a_failure_on_the_second_write_leaves_neither(self, tmp_path):
        """Neither file is in place until both are written, so a failure on the second leaves no
        half of a receptor behind."""
        with pytest.raises(OSError):
            _write_receptor_pair(tmp_path / "r.pdbqt", "PDBQT\n",
                                 tmp_path / "missing" / "r.pdb", "PDB\n")

        assert sorted(path.name for path in tmp_path.iterdir()) == []

    def test_a_failure_part_way_through_a_write_leaves_no_scratch_file(self, tmp_path):
        """The scratch file exists from the moment it is created, so the cleanup has to know
        about it before the bytes are in it: a disk-full on the second write must not leave a
        stray file beside the receptor the Results view lists."""
        import services.protein_preparer.receptor as module

        real_write = module.os.write

        def write(handle, data):
            if (tmp_path / "r.pdbqt").exists() or len(scratch_names(tmp_path)) == 2:
                raise OSError(28, "no space left on device")
            return real_write(handle, data)

        def scratch_names(folder):
            return [path.name for path in folder.iterdir() if path.name.endswith(".tmp")]

        monkey = pytest.MonkeyPatch()
        monkey.setattr(module.os, "write", write)
        try:
            with pytest.raises(OSError):
                _write_receptor_pair(tmp_path / "r.pdbqt", "PDBQT\n", tmp_path / "r.pdb", "PDB\n")
        finally:
            monkey.undo()

        assert sorted(path.name for path in tmp_path.iterdir()) == []

    def test_an_earlier_receptor_is_left_alone_when_the_write_fails(self, tmp_path):
        """A rerun that fails must not destroy the receptor the last good run wrote."""
        pdbqt = tmp_path / "r.pdbqt"
        pdbqt.write_text("OLD\n", encoding="utf-8")

        with pytest.raises(OSError):
            _write_receptor_pair(pdbqt, "PDBQT\n", tmp_path / "missing" / "r.pdb", "PDB\n")

        assert pdbqt.read_text() == "OLD\n"
        assert sorted(path.name for path in tmp_path.iterdir()) == ["r.pdbqt"]

    def test_a_failure_while_moving_the_second_file_puts_the_first_back(self, monkeypatch,
                                                                       tmp_path):
        """The window the temporary names alone leave open: the PDBQT is already in place when
        the PDB cannot be moved, so the earlier pair has to come back."""
        import services.protein_preparer.receptor as module

        pdbqt, pdb = tmp_path / "r.pdbqt", tmp_path / "r.pdb"
        pdbqt.write_text("OLD PDBQT\n", encoding="utf-8")
        pdb.write_text("OLD PDB\n", encoding="utf-8")
        real_replace = module.os.replace
        calls = []

        def replace(src, dst):
            calls.append(dst)
            if len(calls) == 4:  # the second file's move into place
                raise OSError("stubbed failure")
            return real_replace(src, dst)

        monkeypatch.setattr(module.os, "replace", replace)

        with pytest.raises(OSError):
            _write_receptor_pair(pdbqt, "NEW PDBQT\n", pdb, "NEW PDB\n")

        assert pdbqt.read_text() == "OLD PDBQT\n"
        assert pdb.read_text() == "OLD PDB\n"
        assert sorted(path.name for path in tmp_path.iterdir()) == ["r.pdb", "r.pdbqt"]

    def test_a_file_already_at_a_temporary_name_is_not_clobbered(self, tmp_path):
        """Two preparations of one receptor folder must not share a scratch file, and a scratch
        name must not be something another writer can occupy: each write gets a name of its own."""
        planted = tmp_path / "r.pdbqt.tmp"
        planted.write_text("SOMEBODY ELSE\n", encoding="utf-8")

        _write_receptor_pair(tmp_path / "r.pdbqt", "PDBQT\n", tmp_path / "r.pdb", "PDB\n")

        assert planted.read_text() == "SOMEBODY ELSE\n"
        assert (tmp_path / "r.pdbqt").read_text() == "PDBQT\n"

    def test_a_replace_the_system_refuses_while_a_reader_holds_the_file_is_retried(
        self, monkeypatch, tmp_path
    ):
        """Windows refuses to replace a file another process has open. One reader holding the
        earlier receptor must not fail the preparation that writes the next one."""
        import services.protein_preparer.receptor as module

        real_replace = module.os.replace
        refusals = []

        def replace(src, dst):
            if len(refusals) < 1:
                refusals.append(dst)
                raise PermissionError(32, "being used by another process")
            return real_replace(src, dst)

        monkeypatch.setattr(module.os, "replace", replace)

        _write_receptor_pair(tmp_path / "r.pdbqt", "PDBQT\n", tmp_path / "r.pdb", "PDB\n")

        assert refusals, "the test did not exercise a refused replace"
        assert (tmp_path / "r.pdbqt").read_text() == "PDBQT\n"
        assert (tmp_path / "r.pdb").read_text() == "PDB\n"
        assert sorted(path.name for path in tmp_path.iterdir()) == ["r.pdb", "r.pdbqt"]

    def test_the_files_are_written_with_unix_line_endings(self, tmp_path):
        _write_receptor_pair(tmp_path / "r.pdbqt", "A\nB\n", tmp_path / "r.pdb", "C\nD\n")

        assert (tmp_path / "r.pdbqt").read_bytes() == b"A\nB\n"
        assert (tmp_path / "r.pdb").read_bytes() == b"C\nD\n"


class TestTheReasonPdb2pqrGives:
    """A refusal is only useful if it says what pdb2pqr refused. Its stderr ends in a traceback
    whose last line is often the bare exception class, so the picker looks past it."""

    #: 3ERT as RCSB serves it, abridged: the cause is three lines above the bare class.
    REAL_3ERT = """INFO:Checking that main chain atoms are present.
CRITICAL:Too few atoms present to reconstruct or cap residue PRO A 552 in structure! This error is generally caused by missing backbone atoms in this biomolecule; you must use an external program to add them.
CRITICAL:Giving up.
Traceback (most recent call last):
ValueError: Too few atoms present to reconstruct or cap residue PRO A 552 in structure! This error is generally caused by missing backbone atoms in this biomolecule; you must use an external program to add them.
The above exception was the direct cause of the following exception:
Traceback (most recent call last):
  raise RuntimeError from err
RuntimeError
"""

    def test_the_last_bare_class_is_the_fallback_when_nothing_carries_a_message(self):
        """Every marked line a bare class: there is no message to find, so the reason is the last
        one, which is the exception the run actually died of."""
        stderr = "ValueError\nTraceback\nRuntimeError\n"

        assert _last_meaningful_line(stderr) == "RuntimeError"

    def test_a_bare_exception_class_is_not_the_reason(self):
        """The defect of `.scratch/stage5-findings/issues/02`: 3ERT's receptor was refused with
        `pdb2pqr exited 1: RuntimeError`, which says nothing a reader can act on."""
        reason = _last_meaningful_line(self.REAL_3ERT)

        assert reason != "RuntimeError"
        assert "Too few atoms present" in reason
        assert "PRO A 552" in reason

    def test_the_most_specific_message_wins(self):
        """Two lines carry the cause; the later one is the exception pdb2pqr raised."""
        stderr = "CRITICAL:first cause\nValueError: the real cause\nRuntimeError\n"

        assert _last_meaningful_line(stderr) == "ValueError: the real cause"

    def test_a_stderr_of_bare_classes_only_still_answers_the_class(self):
        """Nothing better to say: the class is still better than silence."""
        assert _last_meaningful_line("Traceback (most recent call last):\nRuntimeError\n") == \
            "RuntimeError"

    def test_an_unmarked_tail_is_the_last_resort(self):
        assert _last_meaningful_line("something went wrong\n") == "something went wrong"

    def test_no_output_answers_nothing(self):
        assert _last_meaningful_line("") == ""
