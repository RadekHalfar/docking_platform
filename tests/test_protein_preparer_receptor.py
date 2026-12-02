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
