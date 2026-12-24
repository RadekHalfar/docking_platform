"""Stage 6b, Step outcomes (R1-4, R1-A-3, R2-28, R2-30): EC11, EC12, EC13, EC14.

Hermetic: `interpret_step`/`outcome_notes` over result dicts (the preparers' fixtures are the
contract examples in `contracts/`, the dock's and the download's are the examples in
`docs/contracts/`); `execute_workflow` against the fake services of `stage6b_support`; the GUI's
`process_docking_bridge` with a fake bridge; the CLI's `process_workflow` with a canned result;
the shared rule in `common.batch_status`; source and config files read as text/AST.

    python3 -m pytest tests/acceptance/6b/test_stage6b_step_outcomes.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import configparser
import copy
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from stage6b_support import (
    BOX,
    FALLBACK_REASON,
    SALT_ERROR,
    job_dir,
    run_workflow,
    step_label,
    step_messages,
    workflow_steps,
)

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[3]


def _example(rel: str) -> dict:
    return json.loads((REPO / "contracts" / rel).read_text(encoding="utf-8"))


LIGANDS_PARTIAL = _example("ligand-preparer/examples/prepare_ligands.partial.json")
LIGANDS_OK = _example("ligand-preparer/examples/prepare_ligands.ok.json")
LIGANDS_FAILED = _example("ligand-preparer/examples/prepare_ligands.failed.json")
PROTEIN_FALLBACK = _example("protein-preparer/examples/prepare_proteins.fallback.json")
PROTEIN_OK = _example("protein-preparer/examples/prepare_proteins.ok.json")

#: docs/contracts/moldina-runner.md, the `partial` example (trimmed to the fields read).
DOCK_PARTIAL = {
    "status": "partial", "stopped": False, "total": 2, "successful": 1, "failed": 1, "skipped": 0,
    "errors": ["lig_b: cannot write log: [Errno 21] Is a directory"],
    "failed_ligands": [{"ligand_id": "lig_b", "ligand_path": "/tmp/ligands/lig_b.pdbqt",
                        "error": "cannot write log: [Errno 21] Is a directory"}],
    "results": [{"ligand_id": "lig_a", "output_path": "/tmp/docking_results/lig_a_out.pdbqt",
                 "best_affinity": -3.317, "modes": [{"mode": 1, "affinity": -3.317}]}],
}
DOCK_OK = {**copy.deepcopy(DOCK_PARTIAL), "status": "ok", "errors": [], "failed_ligands": [], "failed": 0, "total": 1}

#: docs/contracts/rcsb-downloader.md: one ligand not found, one name resolved; plus a rename.
DOWNLOAD_WITH_NOTES = {
    "protein_path": "/app/x/downloads/6LU7.pdb",
    "ligand_paths": ["/app/x/downloads/URE.sdf", "/app/x/local/ligands/ATP__2.sdf"],
    "failed_ligands": [{"ligand_id": "ATPP", "error": "Ligand ATPP not found on RCSB"}],
    "name_resolutions": [{"query": "urea", "component_id": "URE", "via": "search_after_not_found"}],
    "input_renames": [{"source": "/home/me/ATP.sdf", "ligand_id": "ATP__2", "renamed_from": "ATP"}],
    "status": "ok",
}
DOWNLOAD_OK = {"protein_path": "/app/x/downloads/6LU7.pdb", "ligand_paths": ["/app/x/downloads/ATP.sdf"],
               "failed_ligands": [], "name_resolutions": [], "input_renames": [], "status": "ok"}

POSES_PARTIAL = {
    "converted": [{"ligand_id": "lig_a", "sdf_path": "/x/lig_a.sdf", "conversion_method": "meeko"}],
    "errors": [{"ligand_id": "HEM", "error": "the pose file /x/HEM_out.pdbqt does not exist"}],
    "status": "partial",
}
POSES_OK = {"converted": POSES_PARTIAL["converted"], "errors": [], "status": "ok"}
POSES_SKIPPED = {"converted": [], "errors": [], "status": "skipped"}


def _joined(outcome) -> str:
    return "\n".join(outcome.notes)


# ---------------------------------------------------------------------------
# EC11 — the interpreter names each problem
# ---------------------------------------------------------------------------

def test_a_refused_ligand_is_named_with_its_reason():
    """EC11: "a refused ligand by name and reason"."""
    from services.llm_orchestrator.step_outcome import interpret_step

    outcome = interpret_step("prepare_ligands", LIGANDS_PARTIAL)

    assert outcome.status == "partial" and outcome.ok is False
    assert "sodium_acetate" in _joined(outcome)
    assert "2 fragments" in _joined(outcome)


def test_a_failed_ligand_batch_is_failed_and_still_names_the_ligand():
    """EC11: a `failed` result is not ok and names what failed."""
    from services.llm_orchestrator.step_outcome import interpret_step

    outcome = interpret_step("prepare_ligands", LIGANDS_FAILED)

    assert outcome.status == "failed" and outcome.ok is False
    assert "sodium_acetate" in _joined(outcome)


def test_a_receptor_fallback_reason_is_named():
    """EC11: "a receptor's `fallback_reason`"."""
    from services.llm_orchestrator.step_outcome import interpret_step

    outcome = interpret_step("prepare_protein", PROTEIN_FALLBACK)

    assert outcome.status == "partial" and outcome.ok is False
    assert FALLBACK_REASON in _joined(outcome)


def test_each_failed_dock_ligand_is_named():
    """EC11: "each dock `failed_ligands` entry" (R2-28)."""
    from services.llm_orchestrator.step_outcome import interpret_step

    outcome = interpret_step("dock", DOCK_PARTIAL)

    assert outcome.status == "partial" and outcome.ok is False
    assert "lig_b" in _joined(outcome) and "cannot write log" in _joined(outcome)


def test_download_failures_name_resolutions_and_renames_are_named():
    """EC11: "each download `failed_ligands` entry and each `name_resolutions` entry" (R2-28), and
    the Step-1 rename (EC1)."""
    from services.llm_orchestrator.step_outcome import interpret_step

    outcome = interpret_step("get_input_files", DOWNLOAD_WITH_NOTES)
    text = _joined(outcome)

    assert outcome.ok is False
    assert "ATPP" in text and "not found on RCSB" in text
    assert "urea" in text and "URE" in text
    assert "ATP__2" in text and "ATP" in text.replace("ATP__2", "")
    assert len(outcome.notes) >= 3, outcome.notes


def test_each_pose_conversion_error_is_named():
    """EC11: "each pose-conversion error"."""
    from services.llm_orchestrator.step_outcome import interpret_step

    outcome = interpret_step("visualize", POSES_PARTIAL)

    assert outcome.status == "partial" and outcome.ok is False
    assert "HEM" in _joined(outcome) and "does not exist" in _joined(outcome)


@pytest.mark.parametrize(
    "step, result",
    [
        ("dock", {**copy.deepcopy(DOCK_OK), "status": "partial"}),
        ("prepare_ligands", {**copy.deepcopy(LIGANDS_OK), "status": "partial"}),
        ("visualize", {**copy.deepcopy(POSES_OK), "status": "partial"}),
    ],
    ids=["dock", "prepare_ligands", "visualize"],
)
def test_a_partial_result_that_names_nothing_still_gets_one_line(step, result):
    """EC11: "A `partial` result that names nothing still gets one line saying so"."""
    from services.llm_orchestrator.step_outcome import interpret_step

    outcome = interpret_step(step, result)

    assert outcome.status == "partial" and outcome.ok is False
    assert len(outcome.notes) == 1, outcome.notes
    assert "partial" in outcome.notes[0].lower()


@pytest.mark.parametrize(
    "step, result",
    [("get_input_files", DOWNLOAD_OK), ("prepare_ligands", LIGANDS_OK), ("prepare_protein", PROTEIN_OK),
     ("dock", DOCK_OK), ("visualize", POSES_OK), ("visualize", POSES_SKIPPED)],
    ids=["download", "ligands", "receptor", "dock", "poses", "poses-skipped"],
)
def test_an_ok_result_has_no_notes(step, result):
    """EC11 negative case: an `ok` (or `skipped`) result with nothing to name is ok."""
    from services.llm_orchestrator.step_outcome import interpret_step

    outcome = interpret_step(step, result)

    assert outcome.ok is True, outcome
    assert outcome.notes == ()
    assert outcome.step == step


def test_the_interpreter_reads_the_status_it_does_not_redecide_it():
    """Design: the interpreter "reads only result fields … it does not re-decide `partial`" — a
    result carrying `ok` beside a degraded-looking entry keeps `ok` as its status."""
    from services.llm_orchestrator.step_outcome import interpret_step

    result = copy.deepcopy(LIGANDS_OK)
    for entry in result["prepared_ligands"]:
        entry["conversion_method"] = "openbabel"

    assert interpret_step("prepare_ligands", result).status == "ok"


# ---------------------------------------------------------------------------
# EC11 — outcome_notes over a whole run
# ---------------------------------------------------------------------------

def _run_results(**steps) -> dict:
    return {"job_id": "job_x", "status": "completed", "services_executed": list(steps), "results": steps,
            "errors": []}


def test_outcome_notes_are_labelled_and_in_workflow_order():
    """Interface: `outcome_notes(results)` gives "<Step label>: <note>" lines, Workflow order.

    Workflow order and each Step's label are read through `stage6b_support` (amended 2026-12-24,
    R9-33): the order is the step table's, the label the Step's own, wherever each is written."""
    from services.llm_orchestrator.step_outcome import interpret_step, outcome_notes

    # Inserted out of Workflow order on purpose.
    results = _run_results(dock=DOCK_PARTIAL, get_input_files=DOWNLOAD_WITH_NOTES, prepare_ligands=LIGANDS_PARTIAL,
                           prepare_protein=PROTEIN_OK, visualize=POSES_OK)

    expected = [
        f"{step_label(step)}: {note}"
        for step in workflow_steps() if step in results["results"]
        for note in interpret_step(step, results["results"][step]).notes
    ]
    assert outcome_notes(results) == expected
    assert len(expected) >= 5  # download x3, ligand, dock


def test_outcome_notes_is_empty_for_nothing_to_say():
    """Interface: "[] for None or no notes"."""
    from services.llm_orchestrator.step_outcome import outcome_notes

    assert outcome_notes(None) == []
    assert outcome_notes({"results": {}}) == []
    assert outcome_notes(_run_results(get_input_files=DOWNLOAD_OK, prepare_ligands=LIGANDS_OK,
                                      prepare_protein=PROTEIN_OK, dock=DOCK_OK, visualize=POSES_SKIPPED)) == []


# ---------------------------------------------------------------------------
# EC11 — the orchestrator's Step messages
# ---------------------------------------------------------------------------

def _ligands_partial(arguments, result):
    return {**result, "status": "partial", "failed": 1,
            "errors": [{"ligand": "/app/x/downloads/sodium_acetate.sdf", "error": SALT_ERROR, "tool": "rdkit"}]}


def _receptor_fallback(arguments, result):
    proteins = [{**p, "conversion_method": "manual_rigid", "fallback_reason": FALLBACK_REASON}
                for p in result["prepared_proteins"]]
    return {**result, "status": "partial", "prepared_proteins": proteins}


def _dock_partial(arguments, result):
    failed = [{"ligand_id": "lig_b", "ligand_path": "/x/lig_b.pdbqt", "error": "engine exited 1"}]
    return {**result, "status": "partial", "failed": 1, "errors": ["lig_b: engine exited 1"], "failed_ligands": failed}


def _dock_partial_naming_nothing(arguments, result):
    return {**result, "status": "partial"}


def _poses_partial(arguments, result):
    return {**result, "status": "partial", "errors": [{"ligand_id": "HEM", "error": "the pose file /x/HEM does not exist"}]}


def _download_skips_atpp(arguments, result):
    return {**result, "ligand_paths": [p for p in result["ligand_paths"] if not p.endswith("ATPP.sdf")],
            "failed_ligands": [{"ligand_id": "ATPP", "error": "Ligand ATPP not found on RCSB"}]}


STEP_CASES = {
    "prepare_ligands": ("prepare_ligands", _ligands_partial, ["sodium_acetate", "2 fragments", "partial"]),
    "prepare_protein": ("prepare_proteins", _receptor_fallback, [FALLBACK_REASON, "partial"]),
    "dock": ("run_docking", _dock_partial, ["lig_b", "engine exited 1", "partial"]),
    "dock-naming-nothing": ("run_docking", _dock_partial_naming_nothing, ["partial"]),
    "visualize": ("convert_docked_poses", _poses_partial, ["HEM", "does not exist", "partial"]),
    "get_input_files": ("download_structures", _download_skips_atpp, ["ATPP", "not found on RCSB"]),
}


@pytest.mark.parametrize("case", sorted(STEP_CASES))
def test_a_step_that_is_not_ok_prints_a_warning_naming_its_problems_not_success(tmp_path, case):
    """EC11: "A Step whose result is not `ok` does not print a '✅ … successfully' line. Its message
    says `partial` and names each problem"; EC12: "the stored `status` stays `completed`"."""
    tool, override, expected = STEP_CASES[case]
    step = case.split("-")[0]
    params = {"protein_id": "6lu7", "ligand_ids": ["ATP", "ATPP"] if step == "get_input_files" else ["ATP"], **BOX}

    results, fake, messages, _ = run_workflow(tmp_path, params, overrides={tool: override})

    assert results["status"] == "completed", results["errors"]
    stored = json.loads((job_dir(tmp_path) / "workflow_results.json").read_text(encoding="utf-8"))
    assert stored["status"] == "completed"
    mine = step_messages(fake, messages, step)
    text = "\n".join(mine)
    assert not any("✅" in m for m in mine), mine
    assert "⚠️" in text, mine
    for word in expected:
        assert word in text, (word, mine)
    # The Steps that were ok still say so.
    others = [s for s in ("prepare_ligands", "dock") if s != step]
    assert any("✅" in m for m in step_messages(fake, messages, others[0])), messages


def test_a_run_with_notes_ends_workflow_completed_with_warnings(tmp_path):
    """EC11: "When the run has any note, the orchestrator's own end line reads `WORKFLOW COMPLETED
    WITH WARNINGS` instead of `WORKFLOW COMPLETED SUCCESSFULLY`"."""
    params = {"protein_id": "6lu7", "ligand_ids": ["ATP"], **BOX}

    results, _, messages, _ = run_workflow(tmp_path, params, overrides={"run_docking": _dock_partial})

    assert results["status"] == "completed", results["errors"]
    text = "\n".join(messages)
    assert "WORKFLOW COMPLETED WITH WARNINGS" in text, messages
    assert "WORKFLOW COMPLETED SUCCESSFULLY" not in text, messages


def test_a_clean_run_still_ends_workflow_completed_successfully(tmp_path):
    """EC11 negative case: no note, the end line is unchanged."""
    params = {"protein_id": "6lu7", "ligand_ids": ["ATP"], **BOX}

    results, _, messages, _ = run_workflow(tmp_path, params)

    assert results["status"] == "completed", results["errors"]
    text = "\n".join(messages)
    assert "WORKFLOW COMPLETED SUCCESSFULLY" in text, messages
    assert "WITH WARNINGS" not in text, messages


# ---------------------------------------------------------------------------
# EC12 — both front ends, through one function
# ---------------------------------------------------------------------------

RUN_WITH_NOTES = _run_results(get_input_files=DOWNLOAD_WITH_NOTES, prepare_ligands=LIGANDS_PARTIAL,
                              prepare_protein=PROTEIN_FALLBACK, dock=DOCK_PARTIAL, visualize=POSES_PARTIAL)
RUN_WITHOUT_NOTES = _run_results(get_input_files=DOWNLOAD_OK, prepare_ligands=LIGANDS_OK, prepare_protein=PROTEIN_OK,
                                 dock=DOCK_OK, visualize=POSES_OK)


class _FinishedBridge:
    def __init__(self, result):
        self._result = result

    def is_running(self):
        return False

    def get_log_lines(self):
        return []

    def get_result(self):
        return self._result

    def get_error(self):
        return None


def _gui_reply(result) -> str:
    from ui.core import run_control
    from ui.core.state import GuiSession
    from ui.worker_cap import WorkerCap

    state = GuiSession(worker_cap=WorkerCap(10, "compose"))
    state.bridge = _FinishedBridge(result)
    run_control.process_docking_bridge(state)
    assert state.job_done is True
    return state.messages[-1]["content"]


def test_the_gui_outcome_message_lists_every_note_and_ends_with_warnings():
    """EC12: "The same notes reach both front ends after the run: the GUI's outcome message … A run
    with notes ends 'completed with warnings'"."""
    from services.llm_orchestrator.step_outcome import outcome_notes

    notes = outcome_notes(RUN_WITH_NOTES)
    reply = _gui_reply(copy.deepcopy(RUN_WITH_NOTES))
    plain = reply.replace("\\", "")  # the chat escapes markdown in notes

    assert "completed with warnings" in plain.lower(), reply
    assert "completed successfully" not in plain.lower(), reply
    for note in notes:
        assert note in plain, (note, reply)


def test_the_gui_outcome_message_without_notes_is_unchanged():
    """EC12 negative case: a clean run still reads "Workflow completed successfully!"."""
    reply = _gui_reply(copy.deepcopy(RUN_WITHOUT_NOTES))

    assert reply == "Workflow completed successfully!"


def test_the_results_view_reads_the_notes_through_outcome_notes():
    """EC12/EC14: the GUI's Results view reads the notes through `ui.core.results_view.outcome_notes`,
    the same function's answer as the interpreter's."""
    from services.llm_orchestrator.step_outcome import outcome_notes
    from ui.core import results_view

    assert results_view.outcome_notes(copy.deepcopy(RUN_WITH_NOTES)) == outcome_notes(RUN_WITH_NOTES)
    assert results_view.outcome_notes(copy.deepcopy(RUN_WITHOUT_NOTES)) == []


def test_the_cli_post_run_summary_lists_every_note_and_ends_with_warnings(monkeypatch, tmp_path, capsys, llm_client):
    """EC12: "… and the CLI's post-run summary … A run with notes ends 'completed with warnings'"."""
    import nlp_orchestrator as cli
    from services.llm_orchestrator import WorkflowParser
    from services.llm_orchestrator.step_outcome import outcome_notes

    parsed = {"services": workflow_steps(),
              "parameters": {"protein_id": "6lu7", "ligand_ids": ["ATP"], **BOX}}
    monkeypatch.setattr(cli, "parse_workflow_with_llm", lambda *a, **k: parsed)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "y")
    orchestrator = Mock()
    orchestrator.output_base = Path(tmp_path)
    orchestrator.execute_workflow.return_value = copy.deepcopy(RUN_WITH_NOTES)

    cli.process_workflow("dock ATP into 6lu7", llm_client, orchestrator, WorkflowParser())

    out = capsys.readouterr().out
    assert orchestrator.execute_workflow.called
    assert "completed with warnings" in out.lower(), out
    assert "workflow completed successfully" not in out.lower(), out
    for note in outcome_notes(RUN_WITH_NOTES):
        assert note in out, (note, out)


def _partial_rerun_output(monkeypatch, tmp_path, capsys, rerun_result) -> str:
    import nlp_orchestrator as cli
    from services.llm_orchestrator import InteractiveSession, WorkflowStateManager

    session = InteractiveSession()
    state_manager = WorkflowStateManager(Path(tmp_path) / "job_rerun")
    state_manager.save_parameters_checkpoint({"protein_id": "6lu7", "ligand_ids": ["ATP"], **BOX}, source="test")
    session.activate("job_rerun", state_manager, last_results={
        "status": "completed",
        "services_executed": workflow_steps(),
        "results": {},
    })
    orchestrator = Mock()
    orchestrator.output_base = Path(tmp_path)
    orchestrator.execute_workflow.return_value = rerun_result
    monkeypatch.setattr("builtins.input", lambda _prompt="": "y")

    returned = cli._execute_partial_rerun(session, orchestrator, changed_params={"center"})

    assert returned is not None and orchestrator.execute_workflow.called
    return capsys.readouterr().out


def test_the_cli_partial_rerun_summary_lists_every_note_and_ends_with_warnings(monkeypatch, tmp_path, capsys):
    """EC12: "both CLI post-run summaries (`process_workflow`'s and the partial-rerun summary in
    `_execute_partial_rerun`)" list the notes and end "completed with warnings"."""
    from services.llm_orchestrator.step_outcome import outcome_notes

    rerun = _run_results(dock=DOCK_PARTIAL, visualize=POSES_PARTIAL)
    rerun["job_id"] = "job_rerun"
    out = _partial_rerun_output(monkeypatch, tmp_path, capsys, copy.deepcopy(rerun))

    assert "completed with warnings" in out.lower(), out
    assert "completed successfully" not in out.lower(), out
    notes = outcome_notes(rerun)
    assert len(notes) >= 2, notes
    for note in notes:
        assert note in out, (note, out)


def test_the_cli_partial_rerun_summary_without_notes_still_succeeds(monkeypatch, tmp_path, capsys):
    """EC12 negative case: a clean partial rerun still reports success, with no warnings."""
    rerun = _run_results(dock=DOCK_OK, visualize=POSES_OK)
    rerun["job_id"] = "job_rerun"
    out = _partial_rerun_output(monkeypatch, tmp_path, capsys, copy.deepcopy(rerun))

    assert "completed successfully" in out.lower(), out
    assert "with warnings" not in out.lower(), out


def test_skipped_ligand_notes_is_gone():
    """Design: "`skipped_ligand_notes` is removed" — one reader of a Step's outcome."""
    import services.llm_orchestrator.orchestrator as orchestrator

    assert not hasattr(orchestrator, "skipped_ligand_notes")


# ---------------------------------------------------------------------------
# EC13 — the ok/partial/failed rule exists once
# ---------------------------------------------------------------------------

def test_the_shared_rule_on_hand_computed_cases():
    """EC13 / design: "`ok` when every item was delivered by a trusted method and nothing failed;
    `failed` when nothing was delivered or nothing was asked; otherwise `partial`"."""
    from common.batch_status import FAILED, OK, PARTIAL, batch_status

    assert (OK, PARTIAL, FAILED) == ("ok", "partial", "failed")
    item = {"conversion_method": "meeko"}
    weak = {"conversion_method": "openbabel"}
    trusted = lambda entry: entry.get("conversion_method") == "meeko"  # noqa: E731

    assert batch_status([item], [], total=1) == OK
    assert batch_status([item], [], total=None) == OK
    assert batch_status([item, weak], [], total=2) == OK  # trusted=None: everything delivered is trusted
    assert batch_status([item, weak], [], total=2, trusted=trusted) == PARTIAL
    assert batch_status([item], [{"error": "x"}], total=2) == PARTIAL
    assert batch_status([item], ["lig_b: exit 1"], total=None) == PARTIAL
    assert batch_status([], [{"error": "x"}], total=1) == FAILED
    assert batch_status([], [], total=0) == FAILED
    assert batch_status([], [], total=None) == FAILED
    assert batch_status([item], [], total=0) == FAILED


@pytest.mark.parametrize("status, usable", [("ok", True), ("partial", True), ("failed", False), ("stopped", False),
                                            ("skipped", False), (None, False), ("", False), (1, False)])
def test_is_usable_is_true_for_ok_and_partial_only(status, usable):
    """Interface: `is_usable(status)` — "True for OK and PARTIAL only"."""
    from common.batch_status import is_usable

    assert is_usable(status) is usable


def _imports_of(path: Path) -> set:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found.update(f"{node.module}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return found


@pytest.mark.parametrize(
    "rel",
    ["services/ligand_preparer/status.py", "services/protein_preparer/__init__.py",
     "services/moldina_runner/__init__.py", "tools/redocking_run.py"],
)
def test_each_producer_and_the_redocking_tool_use_the_shared_rule(rel):
    """EC13: "ligand preparation, pose conversion, receptor preparation and docking derive their
    `status` from it …, and `tools/redocking_run.py` tests usability through it"."""
    assert "common.batch_status" in _imports_of(REPO / rel), rel


def test_no_partial_literal_remains_in_services_or_tools():
    """EC13: "No `"partial"` string literal remains in `services/` or `tools/` outside the
    interpreter's message text" (the interpreter, `step_outcome.py`, is the carve-out)."""
    offenders = []
    for folder in ("services", "tools"):
        for path in sorted((REPO / folder).rglob("*.py")):
            if path.name == "step_outcome.py" and path.parent.name == "llm_orchestrator":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and node.value == "partial":
                    offenders.append(f"{path.relative_to(REPO).as_posix()}:{node.lineno}")
    assert offenders == [], offenders


# ---------------------------------------------------------------------------
# EC14 — the import-linter exception is gone
# ---------------------------------------------------------------------------

def test_the_results_tab_exception_is_deleted_from_the_import_contract():
    """EC14: "The import-linter exception `ui_nice.results_tab -> services.llm_orchestrator.orchestrator`
    is deleted"."""
    config = configparser.ConfigParser()
    config.read(REPO / ".importlinter", encoding="utf-8")
    ignored = []
    for section in config.sections():
        raw = config[section].get("ignore_imports", "")
        ignored += [line.strip() for line in raw.splitlines() if line.strip() and not line.strip().startswith("#")]
    assert "ui_nice.results_tab -> services.llm_orchestrator.orchestrator" not in ignored, ignored


def test_the_results_tab_no_longer_imports_the_orchestrator():
    """EC14: "the GUI reaches the notes through `ui/core/results_view`" — the results tab imports
    no `services.llm_orchestrator.orchestrator` (the contract itself is run with `lint-imports`;
    see acceptance.md)."""
    imports = _imports_of(REPO / "ui_nice" / "results_tab.py")
    assert "services.llm_orchestrator.orchestrator" not in imports, imports
    assert not any(m.startswith("services.llm_orchestrator.step_outcome") for m in imports), imports
