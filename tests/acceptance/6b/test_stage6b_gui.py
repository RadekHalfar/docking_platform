"""Stage 6b, the NiceGUI half of EC7 and EC12.

GUI tier only (NiceGUI exists only in the UI image); skipped on the host:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest -c ui_nice/pytest.ini \
      tests/acceptance/6b/test_stage6b_gui.py -p no:cacheprovider --fail-on-skip

The checks read the text of what is mounted (labels and markdown, markdown escapes removed), not
particular markers, so they hold whatever element the stage chooses to show a note in.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("nicegui")

from nicegui import ElementFilter  # noqa: E402
from nicegui.testing import User  # noqa: E402

from tests.nicegui_harness import (  # noqa: E402
    click,
    completed_job_data,
    element,
    eventually,
    open_sessions,
    results_loaded,
    sessions_listed,
)

pytestmark = pytest.mark.acceptance

JOB_ID = "job_20261205_000001_abcdef"
DAMAGED_ID = "job_20261205_000002_dam002"
GOOD_ID = "job_20261205_000003_good03"

REPO = Path(__file__).resolve().parents[3]
LIGANDS_PARTIAL = json.loads((REPO / "contracts/ligand-preparer/examples/prepare_ligands.partial.json").read_text())
PROTEIN_FALLBACK = json.loads((REPO / "contracts/protein-preparer/examples/prepare_proteins.fallback.json").read_text())


def _texts(user, root=None) -> str:
    """Every label/markdown text mounted (under *root* when given), markdown escapes removed."""
    with user.client:
        elements = list(root.descendants()) if root is not None else list(ElementFilter(local_scope=False))
    parts = []
    for el in elements:
        for attr in ("text", "content"):
            value = getattr(el, attr, None)
            if isinstance(value, str):
                parts.append(value)
    return "\n".join(parts).replace("\\", "")


async def test_the_results_view_shows_each_outcome_note(user: User, page, output_base):
    """EC12: "The same notes reach both front ends after the run: the GUI's … Results view" — each
    `outcome_notes` line of a Session with a refused ligand and a receptor fallback is shown."""
    from services.llm_orchestrator.step_outcome import outcome_notes

    data = completed_job_data(Path("/nonexistent.pdb"))
    data["results"]["prepare_ligands"] = LIGANDS_PARTIAL
    data["results"]["prepare_protein"] = PROTEIN_FALLBACK
    data["results"]["get_input_files"]["failed_ligands"] = [{"ligand_id": "ATPP", "error": "Ligand ATPP not found on RCSB"}]
    (output_base / JOB_ID).mkdir()
    (output_base / JOB_ID / "workflow_results.json").write_text(json.dumps(data))
    page.seed(lambda state: setattr(state, "viewed_job_id", JOB_ID))
    notes = outcome_notes(data)
    assert len(notes) >= 3, notes

    await user.open("/")
    await results_loaded(page)

    await eventually(lambda: all(note in _texts(user) for note in notes))
    shown = _texts(user)
    assert "sodium_acetate" in shown and "pdb2pqr exited 1" in shown and "ATPP" in shown


async def test_a_damaged_session_is_listed_among_the_failed(user: User, page, output_base):
    """EC7 and the real-data example: "a hand-damaged results file in one of the owner's Sessions:
    the Sessions list still renders, with that one Session among the failed ones, marked
    damaged"."""
    good = output_base / GOOD_ID
    good.mkdir()
    (good / "workflow_results.json").write_text(json.dumps(completed_job_data(Path("/nonexistent.pdb"))))
    damaged = output_base / DAMAGED_ID
    damaged.mkdir()
    (damaged / "workflow_results.json").write_bytes(b'{"status": "completed", "results": {"do')

    await user.open("/")
    open_sessions(user, page)
    await sessions_listed(page)

    failed = element(user, "failed-sessions")
    completed = element(user, "session-history")
    row = element(user, f"session-row-{DAMAGED_ID}")
    with user.client:
        assert row in list(failed.descendants())
        assert element(user, f"session-row-{GOOD_ID}") in list(completed.descendants())
    assert "damaged" in _texts(user, row).lower(), _texts(user, row)


async def test_the_comparison_shows_its_warnings(user: User, page, output_base):
    """EC7: the Comparison's omissions are listed "in `warnings`, which both front ends show" —
    the GUI's Comparison, reached as a user does: select two Sessions, click Compare."""
    from services.llm_orchestrator.job_comparator import compare_jobs

    first, second = output_base / JOB_ID, output_base / GOOD_ID
    for job, extra in ((first, {"best_affinity": -5.0}), (second, "not an entry")):
        job.mkdir()
        data = completed_job_data(Path("/nonexistent.pdb"))
        data["job_name"] = job.name
        data["results"]["dock"]["results"].append(extra)  # an entry without ligand_id / not a dict
        (job / "workflow_results.json").write_text(json.dumps(data))
    expected = compare_jobs([str(second), str(first)])["warnings"]
    assert expected

    await user.open("/")
    open_sessions(user, page)
    await sessions_listed(page)
    element(user, f"select-{JOB_ID}").value = True
    element(user, f"select-{GOOD_ID}").value = True
    click(user, "compare-sessions")
    await eventually(lambda: page.state.comparison is not None)
    assert sorted(page.state.comparison["warnings"]) == sorted(expected)

    await eventually(lambda: all(w.replace("\\", "") in _texts(user) for w in expected))
