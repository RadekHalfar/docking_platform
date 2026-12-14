"""Stage 12b, the NiceGUI page: EC2 and EC3's refusals as the user meets them, EC7's labelled
assembly row and Comparison warning.

GUI tier only (NiceGUI, pandas and plotly live in the UI image); skipped on the host:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest -c ui_nice/pytest.ini \
      tests/acceptance/12b/test_stage12b_gui.py -p no:cacheprovider --fail-on-skip

This file belongs in the CI `gui-tier` job's file list and in CLAUDE.md's GUI-tier command
(the stage adds it there).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("nicegui")

from nicegui.testing import User  # noqa: E402

from tests.nicegui_harness import click, element, eventually, set_value  # noqa: E402
from tests.ui_fakes import FakeBridge  # noqa: E402
from ui.core.form import BOX_FORM_KEYS  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))

from stage12b_support import assembly_entry, ligand_entry  # noqa: E402

pytestmark = pytest.mark.acceptance


@pytest.fixture
def bridges(monkeypatch):
    """Every bridge a run makes; each ends "cancelled", so the page stays on Setup.

    The stand-in takes whatever the GUI's composition root passes the bridge class (nothing
    today, the tool-call port once Stage 13 lands) and ignores it."""
    made = []

    def make(*_args, **_kwargs):
        bridge = FakeBridge(result={"status": "cancelled", "results": {}})
        made.append(bridge)
        return bridge

    monkeypatch.setattr("ui.orchestrator_bridge.OrchestratorBridge", make)
    return made


def _with_box(page):
    page.seed(lambda state: state.form.update(
        zip(BOX_FORM_KEYS, ("1", "2", "3", "24", "24", "24"), strict=True)
    ))


def _run_params(bridge) -> dict:
    args, _kwargs = bridge.started_with
    return args[0]["parameters"]


def _error(user) -> str:
    return element(user, "action-error").text


async def test_the_setup_tab_offers_the_co_dock_checkbox_clear(user: User, page):
    """Design: "The GUI form field is `param_co_dock`, the checkbox "Dock all ligands together
    in one box (co-dock)""; EC3: it starts clear."""
    _with_box(page)
    await user.open("/")

    checkbox = element(user, "param_co_dock")

    assert checkbox.value is False
    assert "co-dock" in (checkbox.text or "").lower()
    assert "together" in (checkbox.text or "").lower()


async def test_ticking_the_box_docks_the_copies(user: User, page, bridges):
    """EC2 and EC8: the same choice in the GUI form produces `co_dock` true and both copies."""
    _with_box(page)
    await user.open("/")
    set_value(user, "input_mode", "rcsb")
    set_value(user, "param_protein_id", "6LU7")
    set_value(user, "param_ligand_ids_text", "ATP, ATP")

    set_value(user, "param_co_dock", True)
    click(user, "run-docking")

    assert len(bridges) == 1 and bridges[0].started_with is not None
    params = _run_params(bridges[0])
    assert params["co_dock"] is True and params["ligand_ids"] == ["ATP", "ATP"]


async def test_copies_without_the_box_are_refused_on_the_form(user: User, page, bridges):
    """EC2: the GUI refuses the repeat while co-dock is off, naming co-docking as the way, and
    no run starts."""
    _with_box(page)
    await user.open("/")
    set_value(user, "input_mode", "rcsb")
    set_value(user, "param_protein_id", "6LU7")
    set_value(user, "param_ligand_ids_text", "ATP, ATP")

    click(user, "run-docking")

    await eventually(lambda: "ATP" in _error(user))
    assert "co-dock" in _error(user).lower() and bridges == []


async def test_a_ligand_folder_with_co_dock_is_refused_on_the_form(user: User, page, bridges):
    """EC3: ""`co_dock` true beside `ligand_folder` is refused ... in the GUI form"."""
    _with_box(page)
    page.seed(lambda state: state.params.update({"ligand_folder": "/data/ligs"}))
    await user.open("/")
    set_value(user, "input_mode", "folder")
    set_value(user, "param_protein_id", "6LU7")
    set_value(user, "param_co_dock", True)

    click(user, "run-docking")

    await eventually(lambda: "folder" in _error(user))
    assert "co-dock" in _error(user).lower() and bridges == []


def test_the_comparison_banner_carries_the_scope_warning(tmp_path):
    """EC7: "a Comparison that includes a job with assembly-scope affinities carries a warning
    line naming those jobs, in the GUI" -- the banner the comparison HTML renders."""
    pytest.importorskip("pandas")
    from stage12b_support import results_file

    from services.llm_orchestrator.job_comparator import compare_jobs
    from ui.results import build_comparison_html

    assembly = results_file(tmp_path / "a", [assembly_entry()], job_name="two ATP")
    screening = results_file(tmp_path / "b", [ligand_entry("ATP")], job_name="one ATP")

    html = build_comparison_html(compare_jobs([str(assembly), str(screening)]))

    assert "co-docked" in html and "not comparable" in html
    assert "two ATP" in html and "complex_2xATP" in html


def test_a_screening_comparison_carries_no_scope_banner(tmp_path):
    """EC3: the Comparison of screening runs is unchanged."""
    pytest.importorskip("pandas")
    from stage12b_support import results_file

    from services.llm_orchestrator.job_comparator import compare_jobs
    from ui.results import build_comparison_html

    first = results_file(tmp_path / "a", [ligand_entry("ATP")], job_name="one")
    second = results_file(tmp_path / "b", [ligand_entry("ATP", -8.9)], job_name="two")

    html = build_comparison_html(compare_jobs([str(first), str(second)]))

    assert "co-docked" not in html
