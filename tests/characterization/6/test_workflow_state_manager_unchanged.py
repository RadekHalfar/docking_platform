"""What `services/llm_orchestrator/workflow_state_manager` does today, pinned at its public
interface (exit criterion "Characterisation tests over `file_io` and `workflow_state_manager`
stay green").

Left out on purpose — the behaviour the stage changes: a corrupt, unreadable or missing-beside-
checkpoints manifest treated as fresh (R0-4), a corrupt checkpoint read as "no parameters at that
Revision", and the Revision allocated apart from its file writes (R0-15).

    python3 -m pytest tests/characterization/6 -p no:cacheprovider
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d+\+00:00$")
LOG_LINE = re.compile(r"^\d{4}-\d{2}-\d{2}T\S+ \[INFO\] (.*)$")
PARAMS = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0],
          "box_size": [20.0, 20.0, 20.0]}


def _wsm(job_dir: Path):
    from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager

    return WorkflowStateManager(job_dir)


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _log_messages(job_dir: Path) -> list:
    lines = (job_dir / "job.log").read_text(encoding="utf-8").splitlines()
    messages = []
    for line in lines:
        match = LOG_LINE.match(line)
        assert match, line
        messages.append(match.group(1))
    return messages


def _defaults():
    from services.llm_orchestrator.workflow_definition import with_default_parameters

    return with_default_parameters


# ---------------------------------------------------------------------------
# A fresh Job folder
# ---------------------------------------------------------------------------

def test_a_new_job_folder_gets_a_fresh_manifest_and_a_checkpoints_folder(tmp_path):
    job_dir = tmp_path / "job_new"
    sm = _wsm(job_dir)

    assert sorted(p.name for p in job_dir.iterdir()) == ["checkpoints", "workflow_manifest.json"]
    assert list((job_dir / "checkpoints").iterdir()) == []
    assert (job_dir / "workflow_manifest.json").read_text(encoding="utf-8").replace("\r\n", "\n") == (
        '{\n  "current_revision": 0,\n  "events": []\n}')
    assert sm.get_current_revision() == 0
    assert sm.list_revisions() == []
    assert sm.load_latest_parameters() is None
    assert sm.load_latest_state() is None
    assert sm.get_parameters_revision() is None
    assert sm.parameters_ran() is True
    assert sm.load_draft_parameters() is None


def test_the_file_paths_the_callers_use(tmp_path):
    job_dir = tmp_path / "job"
    sm = _wsm(job_dir)

    assert sm.job_dir == job_dir
    assert sm.parameters_file == job_dir / "workflow_parameters.json"
    assert sm.draft_parameters_file == job_dir / "draft_parameters.json"
    assert sm.state_file == job_dir / "workflow_state.json"
    assert sm.manifest_file == job_dir / "workflow_manifest.json"
    assert sm.checkpoints_dir == job_dir / "checkpoints"


def test_reopening_a_job_keeps_its_history(tmp_path):
    job_dir = tmp_path / "job"
    first = _wsm(job_dir)
    first.save_parameters_checkpoint(dict(PARAMS), source="initial_parse")
    first.save_execution_state_checkpoint({"a": 1}, step="dock")
    manifest = (job_dir / "workflow_manifest.json").read_bytes()

    second = _wsm(job_dir)

    assert (job_dir / "workflow_manifest.json").read_bytes() == manifest
    assert second.get_current_revision() == 2
    assert [r["revision"] for r in second.list_revisions()] == [1, 2]


# ---------------------------------------------------------------------------
# Parameter and state checkpoints
# ---------------------------------------------------------------------------

def test_a_parameters_checkpoint_writes_latest_checkpoint_manifest_and_log(tmp_path):
    job_dir = tmp_path / "job"
    sm = _wsm(job_dir)

    revision = sm.save_parameters_checkpoint(dict(PARAMS), source="initial_parse")

    assert revision == 1
    latest = _read(job_dir / "workflow_parameters.json")
    assert latest == _read(job_dir / "checkpoints" / "rev_000001_parameters.json")
    assert set(latest) == {"revision", "timestamp", "source", "parameters"}
    assert latest["revision"] == 1 and latest["source"] == "initial_parse"
    assert TIMESTAMP.match(latest["timestamp"])
    assert latest["parameters"] == _defaults()(dict(PARAMS))
    manifest = _read(job_dir / "workflow_manifest.json")
    assert manifest["current_revision"] == 1
    [event] = manifest["events"]
    assert set(event) == {"revision", "timestamp", "event_type", "details"}
    assert (event["revision"], event["event_type"], event["details"]) == (
        1, "parameters_update", {"source": "initial_parse"})
    assert TIMESTAMP.match(event["timestamp"])
    assert sorted(p.name for p in job_dir.iterdir()) == [
        "checkpoints", "job.log", "workflow_manifest.json", "workflow_parameters.json"]
    [message] = _log_messages(job_dir)
    assert message.startswith("Parameters updated (source=initial_parse): ")
    assert "center: None -> [1.0, 2.0, 3.0]" in message
    assert "protein_id: None -> '6lu7'" in message


def test_the_log_line_names_each_changed_parameter_or_says_no_changes(tmp_path):
    job_dir = tmp_path / "job"
    sm = _wsm(job_dir)
    sm.save_parameters_checkpoint(dict(PARAMS), source="initial_parse")
    sm.save_parameters_checkpoint({**PARAMS, "center": [5.0, 6.0, 7.0]}, source="interactive_update")
    sm.save_parameters_checkpoint({**PARAMS, "center": [5.0, 6.0, 7.0]}, source="same")

    assert _log_messages(job_dir)[1:] == [
        "Parameters updated (source=interactive_update): center: [1.0, 2.0, 3.0] -> [5.0, 6.0, 7.0]",
        "Parameters checkpoint saved (source=same); no changes",
    ]


def test_the_default_source_is_unknown(tmp_path):
    job_dir = tmp_path / "job"
    sm = _wsm(job_dir)
    sm.save_parameters_checkpoint(dict(PARAMS))
    assert _read(job_dir / "workflow_parameters.json")["source"] == "unknown"
    assert sm.list_revisions()[0]["details"] == {"source": "unknown"}


def test_a_state_checkpoint_writes_latest_checkpoint_manifest_and_log(tmp_path):
    job_dir = tmp_path / "job"
    sm = _wsm(job_dir)
    sm.save_parameters_checkpoint(dict(PARAMS), source="initial_parse")

    revision = sm.save_execution_state_checkpoint({"protein_file": "/x.pdbqt", "n": [1]}, step="dock")

    assert revision == 2
    latest = _read(job_dir / "workflow_state.json")
    assert latest == _read(job_dir / "checkpoints" / "rev_000002_state.json")
    assert set(latest) == {"revision", "timestamp", "step", "state"}
    assert (latest["revision"], latest["step"], latest["state"]) == (2, "dock", {"protein_file": "/x.pdbqt", "n": [1]})
    event = _read(job_dir / "workflow_manifest.json")["events"][1]
    assert (event["revision"], event["event_type"], event["details"]) == (2, "state_update", {"step": "dock"})
    assert _log_messages(job_dir)[-1] == "State checkpoint saved (step=dock)"
    assert sm.load_latest_state() == {"protein_file": "/x.pdbqt", "n": [1]}


def test_revisions_count_up_across_both_kinds(tmp_path):
    sm = _wsm(tmp_path / "job")
    revisions = [
        sm.save_parameters_checkpoint(dict(PARAMS), source="a"),
        sm.save_execution_state_checkpoint({}, step="b"),
        sm.save_parameters_checkpoint(dict(PARAMS), source="c"),
    ]
    assert revisions == [1, 2, 3]
    assert sm.get_current_revision() == 3
    assert sorted(p.name for p in (tmp_path / "job" / "checkpoints").iterdir()) == [
        "rev_000001_parameters.json", "rev_000002_state.json", "rev_000003_parameters.json"]


def test_latest_parameters_are_upgraded_with_defaults_on_read(tmp_path):
    """A parameters file written before a parameter existed reads with every default filled."""
    job_dir = tmp_path / "job"
    sm = _wsm(job_dir)
    (job_dir / "workflow_parameters.json").write_text(json.dumps(
        {"revision": 4, "timestamp": "t", "source": "old", "parameters": {"protein_id": "1abc"}}))

    assert sm.load_latest_parameters() == _defaults()({"protein_id": "1abc"})
    assert sm.get_parameters_revision() == 4


# ---------------------------------------------------------------------------
# History, checkpoints and restore
# ---------------------------------------------------------------------------

def _job_with_history(tmp_path: Path):
    sm = _wsm(tmp_path / "job")
    sm.save_parameters_checkpoint(dict(PARAMS), source="initial_parse")
    sm.save_parameters_checkpoint({**PARAMS, "center": [5.0, 6.0, 7.0]}, source="interactive_update")
    sm.save_execution_state_checkpoint({"step_done": "dock"}, step="dock")
    return sm


def test_list_revisions_enriches_events_with_checkpoint_flags(tmp_path):
    sm = _job_with_history(tmp_path)
    revisions = sm.list_revisions()

    assert [set(r) for r in revisions] == [
        {"revision", "timestamp", "event_type", "details", "has_parameters", "has_state"}] * 3
    assert [(r["revision"], r["event_type"], r["details"], r["has_parameters"], r["has_state"])
            for r in revisions] == [
        (1, "parameters_update", {"source": "initial_parse"}, True, False),
        (2, "parameters_update", {"source": "interactive_update"}, True, False),
        (3, "state_update", {"step": "dock"}, False, True),
    ]


def test_describe_revision_formats_details_and_flags():
    from services.llm_orchestrator.workflow_state_manager import describe_revision

    assert describe_revision({"details": {"source": "x"}, "has_parameters": True, "has_state": False}) == \
        "source=x [params]"
    assert describe_revision({"details": {}, "has_parameters": True, "has_state": True}) == "[params, state]"
    assert describe_revision({"details": {"step": "dock"}, "has_parameters": False, "has_state": False}) == \
        "step=dock"


def test_load_checkpoint_returns_parameters_and_state_of_a_revision(tmp_path):
    sm = _job_with_history(tmp_path)

    assert sm.load_checkpoint(2) == {
        "revision": 2, "parameters": _defaults()({**PARAMS, "center": [5.0, 6.0, 7.0]}), "runtime_state": None}
    assert sm.load_checkpoint(3) == {"revision": 3, "parameters": None, "runtime_state": {"step_done": "dock"}}


def test_load_checkpoint_of_an_unknown_revision_raises_value_error_listing_the_available(tmp_path):
    sm = _job_with_history(tmp_path)

    with pytest.raises(ValueError) as caught:
        sm.load_checkpoint(99)
    assert str(caught.value) == "No checkpoint files found for revision 99. Available revisions: [1, 2, 3]"


def test_restoring_a_parameters_revision_records_a_new_revision(tmp_path):
    sm = _job_with_history(tmp_path)
    job_dir = tmp_path / "job"

    data = sm.restore_revision(1)

    assert data == {"revision": 1, "parameters": _defaults()(dict(PARAMS)), "runtime_state": None}
    assert sm.get_current_revision() == 4
    latest = _read(job_dir / "workflow_parameters.json")
    assert latest == _read(job_dir / "checkpoints" / "rev_000004_parameters.json")
    assert (latest["revision"], latest["source"], latest["parameters"]) == (
        4, "undo_restore_from_rev_1", _defaults()(dict(PARAMS)))
    assert not (job_dir / "checkpoints" / "rev_000004_state.json").exists()
    event = sm.list_revisions()[-1]
    assert (event["revision"], event["event_type"], event["details"], event["has_parameters"], event["has_state"]) == (
        4, "undo_restore", {"restored_from_revision": 1}, True, False)
    assert _log_messages(job_dir)[-1] == "Restored revision 1 (recorded as a new revision)"
    assert sm.load_latest_parameters() == _defaults()(dict(PARAMS))
    assert sm.get_parameters_revision() == 4


def test_restoring_a_state_revision_restores_only_the_state(tmp_path):
    sm = _job_with_history(tmp_path)
    job_dir = tmp_path / "job"
    parameters_before = (job_dir / "workflow_parameters.json").read_bytes()

    data = sm.restore_revision(3)

    assert data == {"revision": 3, "parameters": None, "runtime_state": {"step_done": "dock"}}
    latest = _read(job_dir / "workflow_state.json")
    assert latest == _read(job_dir / "checkpoints" / "rev_000004_state.json")
    assert (latest["revision"], latest["step"], latest["state"]) == (4, "undo_restore_from_rev_3", {"step_done": "dock"})
    assert (job_dir / "workflow_parameters.json").read_bytes() == parameters_before
    assert not (job_dir / "checkpoints" / "rev_000004_parameters.json").exists()


def test_restoring_an_unknown_revision_raises_and_records_nothing(tmp_path):
    sm = _job_with_history(tmp_path)
    manifest = (tmp_path / "job" / "workflow_manifest.json").read_bytes()

    with pytest.raises(ValueError):
        sm.restore_revision(42)

    assert (tmp_path / "job" / "workflow_manifest.json").read_bytes() == manifest


def test_the_job_folder_holds_only_the_known_files_after_a_session(tmp_path):
    """No lock, temp or other helper file is left once the calls return."""
    sm = _job_with_history(tmp_path)
    sm.restore_revision(1)
    sm.save_draft_parameters(dict(PARAMS))

    job_dir = tmp_path / "job"
    assert sorted(p.name for p in job_dir.iterdir()) == [
        "checkpoints", "draft_parameters.json", "job.log", "workflow_manifest.json",
        "workflow_parameters.json", "workflow_state.json"]
    assert sorted(p.name for p in (job_dir / "checkpoints").iterdir()) == [
        "rev_000001_parameters.json", "rev_000002_parameters.json", "rev_000003_state.json",
        "rev_000004_parameters.json"]


# ---------------------------------------------------------------------------
# parameters_ran and drafts
# ---------------------------------------------------------------------------

def test_parameters_ran_follows_state_events_after_the_parameters_revision(tmp_path):
    sm = _wsm(tmp_path / "job")
    sm.save_parameters_checkpoint(dict(PARAMS), source="a")
    assert sm.parameters_ran() is False
    sm.save_execution_state_checkpoint({}, step="dock")
    assert sm.parameters_ran() is True
    sm.restore_revision(1)
    assert sm.parameters_ran() is False


def test_drafts_are_saved_loaded_and_cleared_without_a_revision(tmp_path):
    job_dir = tmp_path / "job"
    sm = _wsm(job_dir)
    sm.save_parameters_checkpoint(dict(PARAMS), source="a")
    manifest = (job_dir / "workflow_manifest.json").read_bytes()
    log = (job_dir / "job.log").read_bytes()

    sm.save_draft_parameters({**PARAMS, "center": [8.0, 8.0, 8.0]})

    draft = _read(job_dir / "draft_parameters.json")
    assert set(draft) == {"timestamp", "parameters"}
    assert sm.load_draft_parameters() == _defaults()({**PARAMS, "center": [8.0, 8.0, 8.0]})
    assert (job_dir / "workflow_manifest.json").read_bytes() == manifest
    assert (job_dir / "job.log").read_bytes() == log
    sm.clear_draft_parameters()
    assert not (job_dir / "draft_parameters.json").exists()
    sm.clear_draft_parameters()  # already gone: no error
    assert sm.load_draft_parameters() is None


def test_corrupt_latest_and_draft_files_still_read_as_none(tmp_path):
    """The design keeps the tolerant read for the derived "latest" and draft files."""
    job_dir = tmp_path / "job"
    sm = _wsm(job_dir)
    sm.save_parameters_checkpoint(dict(PARAMS), source="a")
    sm.save_execution_state_checkpoint({"a": 1}, step="dock")
    for name in ("workflow_parameters.json", "workflow_state.json", "draft_parameters.json"):
        (job_dir / name).write_text("{truncated", encoding="utf-8")

    assert sm.load_latest_parameters() is None
    assert sm.get_parameters_revision() is None
    assert sm.load_latest_state() is None
    assert sm.load_draft_parameters() is None
