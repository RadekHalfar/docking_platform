"""Stage 28, EC7: the two receptors the stage's defects were found on, measured on real data.

Receptor tier **and** live tier: the structures are downloaded from RCSB and prepared with the
real pdb2pqr/PROPKA/Meeko stack, so this module runs inside `mcp-protein-preparer-test` with
`-m integration` and nowhere else (the opt-in tiers are deselected unless `-m` names them, so it
is deliberately **not** in `tools/tiers.py`'s receptor-tier file list, which runs without `-m`):

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-protein-preparer-test:<tag> python -m pytest \
      tests/acceptance/28/test_stage28_real_receptors.py -m integration -p no:cacheprovider

What these two runs measure is recorded in `docs/stages/28/stage.md` at close; that it is written
down is checked by `test_stage28_contract.py` on the host tier.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("rdkit")
pytest.importorskip("meeko")
pytest.importorskip("pdb2pqr")
pytest.importorskip("propka")

from stage28_support import (  # noqa: E402
    ID_KEYS,
    non_integer_fields,
    only_entry,
    prepare,
    residue_pairs,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.integration]

#: The insertion codes `.scratch/stage5-findings/issues/01` read out of 3PTB (column 27 non-blank).
CODED_3PTB = {"184A", "188A", "221A"}
#: The reason 3ERT reported before `_last_meaningful_line` carried pdb2pqr's own message.
BARE_REASON = "pdb2pqr exited 1: RuntimeError"


def _downloaded(pdb_id: str, tmp_path):
    from services.rcsb_downloader import RCSBDownloader

    result = RCSBDownloader(cache_dir=str(tmp_path / "cache")).download_protein(
        pdb_id, str(tmp_path / "downloads"), "pdb"
    )
    return result["file_path"]


def test_3ptb_prepares_on_the_trustworthy_path(tmp_path):
    """EC7: "3PTB prepares on the trustworthy path" — trypsin, chymotrypsin-numbered, the whole
    family `.scratch/stage5-findings/issues/01` reported as reachable only by the labelled
    fallback. Its three insertion-coded residues are checked in the downloaded file first, so the
    run cannot pass on a structure that does not carry the defect."""
    path = _downloaded("3PTB", tmp_path)
    deposited = residue_pairs(Path(path).read_text(encoding="utf-8", errors="replace"))
    assert CODED_3PTB <= {field for _chain, field in deposited}, sorted(
        field for _chain, field in deposited if not field.isdigit())

    entry = only_entry(prepare([path], tmp_path / "out"))

    assert entry["conversion_method"] == "meeko_polymer", entry.get("fallback_reason")
    assert entry["charges"] == "amber"
    assert entry["ph_applied"] is True and entry["ph_method"] == "propka"
    assert not entry.get("fallback_reason"), entry["fallback_reason"]
    assert CODED_3PTB <= {key.split("/")[1] for key in entry["renumbered_residues"]}, \
        entry["renumbered_residues"]
    assert non_integer_fields(Path(entry["pdb_path"]).read_text(encoding="utf-8")) == set()
    for item in entry["dropped_residue_ids"]:
        assert set(ID_KEYS) <= set(item), item


def test_3erts_reason_carries_pdb2pqrs_own_message_or_it_prepares(tmp_path):
    """EC7: "3ERT's fallback reason carries pdb2pqr's own message", and
    `.scratch/stage5-findings/issues/02`'s remaining question — "whether a real limitation hides
    behind its exit 1". Either answer is a pass; a bare exception class name is not."""
    path = _downloaded("3ERT", tmp_path)

    entry = only_entry(prepare([path], tmp_path / "out"))

    if entry["conversion_method"] == "meeko_polymer":
        assert entry["charges"] == "amber" and entry["ph_applied"] is True
        assert not entry.get("fallback_reason"), entry["fallback_reason"]
    else:
        reason = entry["fallback_reason"]
        assert "pdb2pqr" in reason, reason
        assert reason.strip() != BARE_REASON, "the reason is still only the exception class"
        assert len(reason) > len(BARE_REASON), reason
        assert entry["charges"] == "none" and entry["ph_applied"] is False
