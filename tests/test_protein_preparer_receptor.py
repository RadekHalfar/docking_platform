"""The receptor pipeline's typed failures and labels (`services.protein_preparer.receptor`).

Host tier: these tests drive the pipeline's *decision* logic with the pdb2pqr step stubbed,
so they run without RDKit, Meeko or pdb2pqr. The real chemistry is exercised in the
chemistry tier (`tests/acceptance/2/test_stage2_receptor_chemistry.py`).

What this seam catches: that the fallback fires only on a typed failure, and that every
outcome is labelled with the chemistry that really ran. What it misses: whether the real
pdb2pqr and Meeko fail in the ways stubbed here.
"""
from __future__ import annotations

import pytest

from services.protein_preparer.receptor import (
    Pdb2pqrFailed,
    ReceptorPreparationError,
    run_pdb2pqr,
)


class _Completed:
    def __init__(self, returncode, stderr=""):
        self.returncode = returncode
        self.stderr = stderr
        self.stdout = ""


class TestRunPdb2pqr:
    def test_a_non_zero_exit_raises_a_typed_failure_naming_the_tool(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "services.protein_preparer.receptor.subprocess.run",
            lambda *a, **k: _Completed(1, "RuntimeError: could not debump"),
        )

        with pytest.raises(Pdb2pqrFailed) as raised:
            run_pdb2pqr(tmp_path / "in.pdb", tmp_path / "out.pqr", ph=7.4, drop_water=True)

        assert "pdb2pqr" in str(raised.value)
        assert isinstance(raised.value, ReceptorPreparationError)

    def test_the_typed_failure_carries_the_tools_own_message(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "services.protein_preparer.receptor.subprocess.run",
            lambda *a, **k: _Completed(1, "ERROR:Unable to find amino acid definition"),
        )

        with pytest.raises(Pdb2pqrFailed) as raised:
            run_pdb2pqr(tmp_path / "in.pdb", tmp_path / "out.pqr", ph=7.4, drop_water=True)

        assert "amino acid definition" in str(raised.value)

    def test_exit_zero_without_an_output_file_is_still_a_failure(self, tmp_path, monkeypatch):
        """pdb2pqr can report success and write nothing; a missing PQR is not a success."""
        monkeypatch.setattr(
            "services.protein_preparer.receptor.subprocess.run",
            lambda *a, **k: _Completed(0, ""),
        )

        with pytest.raises(Pdb2pqrFailed):
            run_pdb2pqr(tmp_path / "in.pdb", tmp_path / "missing.pqr", ph=7.4, drop_water=True)

    def test_a_written_pqr_is_returned_as_text(self, tmp_path, monkeypatch):
        pqr = tmp_path / "out.pqr"

        def fake_run(command, **kwargs):
            pqr.write_text("ATOM      1  N   SER A   1 0.0 0.0 0.0 0.1849 1.8240\n")
            return _Completed(0, "")

        monkeypatch.setattr("services.protein_preparer.receptor.subprocess.run", fake_run)

        text = run_pdb2pqr(tmp_path / "in.pdb", pqr, ph=7.4, drop_water=True)

        assert text.startswith("ATOM")

    def test_the_command_applies_the_requested_ph_through_propka(self, tmp_path, monkeypatch):
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            (tmp_path / "out.pqr").write_text("ATOM\n")
            return _Completed(0, "")

        monkeypatch.setattr("services.protein_preparer.receptor.subprocess.run", fake_run)

        run_pdb2pqr(tmp_path / "in.pdb", tmp_path / "out.pqr", ph=6.5, drop_water=True)

        command = seen["command"]
        assert "--with-ph=6.5" in command
        assert "--titration-state-method=propka" in command
        assert "--ff=AMBER" in command
        assert "--drop-water" in command

    def test_keeping_waters_omits_drop_water(self, tmp_path, monkeypatch):
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            (tmp_path / "out.pqr").write_text("ATOM\n")
            return _Completed(0, "")

        monkeypatch.setattr("services.protein_preparer.receptor.subprocess.run", fake_run)

        run_pdb2pqr(tmp_path / "in.pdb", tmp_path / "out.pqr", ph=7.4, drop_water=False)

        assert "--drop-water" not in seen["command"]


class TestSwallowedSanitizeFailureReachesTheCaller:
    """R0-76: a structure RDKit cannot sanitize is still usable for a rigid receptor, so
    reading it does not raise -- but the failure must not vanish either."""

    VALENCE_OVERLOAD = """\
ATOM      1  N   ALA A   1       0.000   0.000   0.000  1.00  0.00           N
ATOM      2  CA  ALA A   1       1.470   0.000   0.000  1.00  0.00           C
ATOM      3  C   ALA A   1      -1.470   0.000   0.000  1.00  0.00           C
ATOM      4  O   ALA A   1       0.000   1.470   0.000  1.00  0.00           O
ATOM      5  CB  ALA A   1       0.000  -1.470   0.000  1.00  0.00           C
ATOM      6  OXT ALA A   1       0.000   0.000   1.470  1.00  0.00           O
ATOM      7  OT2 ALA A   1       0.000   0.000  -1.470  1.00  0.00           O
END
"""

    def test_the_note_is_recorded_and_names_the_file(self, tmp_path):
        pytest.importorskip("rdkit")
        from services.protein_preparer import ProteinPreparer

        broken = tmp_path / "overloaded.pdb"
        broken.write_text(self.VALENCE_OVERLOAD, encoding="utf-8")
        preparer = ProteinPreparer()

        preparer.read_protein(str(broken))

        assert preparer.last_read_warnings, "a swallowed sanitize failure left no trace"
        assert "overloaded.pdb" in preparer.last_read_warnings[0]
        assert "sanitize" in preparer.last_read_warnings[0].lower()

    def test_a_clean_structure_records_nothing(self, tmp_path):
        pytest.importorskip("rdkit")
        from services.protein_preparer import ProteinPreparer

        clean = tmp_path / "clean.pdb"
        clean.write_text(
            "ATOM      1  N   ALA A   1       0.000   0.000   0.000  1.00  0.00           N\nEND\n",
            encoding="utf-8",
        )
        preparer = ProteinPreparer()

        preparer.read_protein(str(clean))

        assert preparer.last_read_warnings == []

    def test_the_notes_are_reset_between_reads(self, tmp_path):
        pytest.importorskip("rdkit")
        from services.protein_preparer import ProteinPreparer

        broken = tmp_path / "overloaded.pdb"
        broken.write_text(self.VALENCE_OVERLOAD, encoding="utf-8")
        clean = tmp_path / "clean.pdb"
        clean.write_text(
            "ATOM      1  N   ALA A   1       0.000   0.000   0.000  1.00  0.00           N\nEND\n",
            encoding="utf-8",
        )
        preparer = ProteinPreparer()

        preparer.read_protein(str(broken))
        preparer.read_protein(str(clean))

        assert preparer.last_read_warnings == [], "a stale note leaked into the next read"
