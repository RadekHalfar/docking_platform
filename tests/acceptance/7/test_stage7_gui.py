"""Stage 7, the NiceGUI half of EC1, EC2 and EC8.

GUI tier only (NiceGUI exists only in the UI image); skipped on the host:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest -c ui_nice/pytest.ini \
      tests/acceptance/7/test_stage7_gui.py -p no:cacheprovider --fail-on-skip

The checks act as a user does (the radio, the fields, the upload widgets, the buttons) and read
what reached the bridge's `start_workflow`, which `tests.nicegui_harness` makes a fake.
"""

from __future__ import annotations

import json
import threading

import pytest

pytest.importorskip("nicegui")

from nicegui.elements.upload_files import SmallFileUpload  # noqa: E402
from nicegui.testing import User  # noqa: E402

from tests.nicegui_harness import (  # noqa: E402
    click,
    completed_job_data,
    completed_session_with_artifacts,
    element,
    eventually,
    open_sessions,
    sessions_listed,
    set_value,
)
from tests.ui_fakes import FIXTURE_PDB, FakeBridge  # noqa: E402
from ui.core import sessions as core_sessions  # noqa: E402
from ui.core.form import BOX_FORM_KEYS  # noqa: E402

pytestmark = pytest.mark.acceptance

JOB_A = "job_20261205_000001_aaaaaa"
SOURCE_KEYS = ("protein_id", "protein_file", "ligand_ids", "ligand_files", "ligand_folder")


@pytest.fixture
def bridges(monkeypatch):
    """Every bridge a run makes; each ends "cancelled", so the page stays on the Setup tab.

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
    page.seed(lambda state: state.form.update(zip(BOX_FORM_KEYS, ("1", "2", "3", "20", "20", "20"), strict=True)))


def _run_params(bridge) -> dict:
    args, _kwargs = bridge.started_with
    return args[0]["parameters"]


def _sources(params) -> set:
    return {k for k in SOURCE_KEYS if params.get(k)}


def _summary(user) -> str:
    return element(user, "params-summary").content.replace("\\", "")


async def test_switching_to_rcsb_ids_runs_6lu7_and_back_runs_the_upload(user: User, page, bridges):
    """EC1 (GUI-tier test): after a protein upload, RCSB IDs with 6LU7 runs `protein_id` 6LU7 and no
    `protein_file`, and the summary shows 6LU7; back in Local Files, the upload runs again."""
    _with_box(page)
    await user.open("/")
    await element(user, "upload-protein").handle_uploads(
        [SmallFileUpload("receptor.pdb", "chemical/x-pdb", b"ATOM\n")]
    )
    await element(user, "upload-ligands").handle_uploads([SmallFileUpload("a.sdf", "chemical/x-mdl-sdfile", b"a")])
    await eventually(lambda: "protein_file" in page.state.params and "ligand_files" in page.state.params)
    upload = page.state.params["protein_file"]

    set_value(user, "input_mode", "rcsb")
    set_value(user, "param_protein_id", "6LU7")
    set_value(user, "param_ligand_ids_text", "ATP")
    assert "6LU7" in _summary(user) and "receptor.pdb" not in _summary(user)
    click(user, "run-docking")

    assert len(bridges) == 1 and bridges[0].started_with is not None
    params = _run_params(bridges[0])
    assert params["protein_id"] == "6LU7" and _sources(params) == {"protein_id", "ligand_ids"}

    await eventually(lambda: element(user, "new-session").enabled)
    click(user, "new-session")
    set_value(user, "input_mode", "local_files")
    assert "receptor.pdb" in _summary(user)
    click(user, "run-docking")

    assert len(bridges) == 2 and bridges[1].started_with is not None
    params = _run_params(bridges[1])
    assert params["protein_file"] == upload and _sources(params) == {"protein_file", "ligand_files"}


async def test_the_mixed_panel_runs_an_upload_with_ligand_ids_and_uploads(user: User, page, bridges):
    """EC2: Mixed "shows the Protein ID field, the protein upload, the Ligand IDs field and the
    ligand upload", and runs `protein_file`, `ligand_ids` and `ligand_files`."""
    _with_box(page)
    await user.open("/")
    assert element(user, "input_mode").options.get("mixed") == "Mixed"

    set_value(user, "input_mode", "mixed")
    for marker in ("param_protein_id", "upload-mixed-protein", "param_ligand_ids_text", "upload-mixed-ligands"):
        await user.should_see(marker=marker)

    await element(user, "upload-mixed-protein").handle_uploads(
        [SmallFileUpload("receptor.pdb", "chemical/x-pdb", b"ATOM\n")]
    )
    await element(user, "upload-mixed-ligands").handle_uploads(
        [SmallFileUpload("a.sdf", "chemical/x-mdl-sdfile", b"a")]
    )
    await eventually(lambda: "protein_file" in page.state.params and "ligand_files" in page.state.params)
    set_value(user, "param_ligand_ids_text", "ATP")
    assert "receptor.pdb" in _summary(user) and "ATP" in _summary(user)
    click(user, "run-docking")

    assert len(bridges) == 1 and bridges[0].started_with is not None
    params = _run_params(bridges[0])
    assert _sources(params) == {"protein_file", "ligand_ids", "ligand_files"}
    assert params["ligand_ids"] == ["ATP"]


async def test_mixed_refuses_a_protein_id_with_an_upload(user: User, page, bridges):
    """EC2: "A Protein ID together with a protein upload is refused with an error naming the
    protein, and no run starts" — shown next to the action buttons."""
    _with_box(page)
    page.seed(lambda state: state.form.update(input_mode="mixed"))
    await user.open("/")
    await element(user, "upload-mixed-protein").handle_uploads(
        [SmallFileUpload("receptor.pdb", "chemical/x-pdb", b"ATOM\n")]
    )
    await eventually(lambda: "protein_file" in page.state.params)
    set_value(user, "param_protein_id", "6LU7")
    set_value(user, "param_ligand_ids_text", "ATP")

    click(user, "run-docking")

    assert bridges == []
    error = element(user, "action-error")
    assert error.visible and "Protein" in error.text


async def test_save_session_is_off_while_a_delete_runs(user: User, page, output_base, monkeypatch):
    """EC8: "In the GUI, Save Session is disabled while a delete runs"; `PageController.busy` is
    `state.busy`, and `ui_nice.controller` still exports SAVING and DELETING.

    The marker is compared with `ui.core.state.DELETING` rather than its text: Stage 23's EC7
    (R10-18) rewords it, and EC8 is about the button, not the wording."""
    from ui.core import state as core_state

    gate, started = threading.Event(), threading.Event()
    real = core_sessions.remove_session_dir

    def remove(job):
        started.set()
        gate.wait(5)
        return real(job)

    monkeypatch.setattr(core_sessions, "remove_session_dir", remove)
    (output_base / JOB_A).mkdir()
    (output_base / JOB_A / "workflow_results.json").write_text(json.dumps(completed_job_data(FIXTURE_PDB)))
    page.seed(lambda state: completed_session_with_artifacts(state, output_base))
    await user.open("/")
    controller = page.parts[-1].controller
    assert element(user, "save-session").enabled

    open_sessions(user, page)
    await sessions_listed(page)
    click(user, f"delete-{JOB_A}")
    click(user, "delete-confirm")
    await eventually(started.is_set)
    try:
        assert controller.busy == core_state.DELETING
        await eventually(lambda: not element(user, "save-session").enabled)
        state_busy = getattr(page.state, "busy", "<no GuiSession.busy>")
    finally:
        gate.set()
    await eventually(lambda: controller.busy is None)
    await eventually(lambda: element(user, "save-session").enabled)

    from ui_nice.controller import DELETING, SAVING

    assert state_busy == core_state.DELETING == DELETING
    assert page.state.busy is None
    assert (SAVING, DELETING) == (core_state.SAVING, core_state.DELETING)
