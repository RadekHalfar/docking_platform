"""Stage 12, the one source rule in the modules: EC8 and EC9 (`resolve_sources` and its callers below the
front ends) and EC10 (`replace_sources`).

    python3 -m pytest tests/acceptance/12/test_stage12_sources.py -p no:cacheprovider

Amended 2026-12-09 (`/amend-acceptance 12`): a repeated ligand is refused in a run that does not ask to
co-dock. Co-docking itself -- the pass path and the message that names it -- is Stage 12b's criterion.

Amended 2026-12-24 (`/amend-acceptance 14 12 6b`, for Stage 23's A37: the parser writes no Revision):
`test_update_parameters_refuses_it` gives the parser no state manager and no longer asserts that one went
uncalled; it still asserts the refusal and the unchanged parsed Workflow.
"""

from __future__ import annotations

import ast
import copy
import dataclasses
import sys

import pytest
from stage12_support import BOX, REPO, STEPS, job_folders, sources

from services.llm_orchestrator import InteractiveSession, WorkflowParser, WorkflowStateManager
from tests import harness

pytestmark = pytest.mark.acceptance

KEYS = {"protein_id", "protein_file", "ligand_ids", "ligand_files", "ligand_folder"}
PROTEIN = {"protein_id": "6LU7"}
# What is set together: (the Parameters, the field refused, the keys involved, what the message names).
CONTRADICTORY = {
    "protein ID and file": (
        {"protein_id": "6LU7", "protein_file": "/data/receptor.pdb", "ligand_ids": ["ATP"]},
        "Protein", {"protein_id", "protein_file"}, ["6lu7", "receptor.pdb"]),
    "ligand folder and files": (
        {**PROTEIN, "ligand_folder": "/data/ligs", "ligand_files": ["/data/benzene.sdf"]},
        "Ligands", {"ligand_folder", "ligand_files"}, ["ligs", "benzene.sdf"]),
    "ligand folder and IDs": (
        {**PROTEIN, "ligand_folder": "/data/ligs", "ligand_ids": ["ATP"]},
        "Ligands", {"ligand_folder", "ligand_ids"}, ["ligs", "atp"]),
}
# One ligand named twice: (the Parameters, what the message names). EC9 refuses these in a run that
# does **not** ask to co-dock, so every row below is run in each way a run can leave co-docking
# unasked (`NOT_CO_DOCKING`). What a repeat means when the run *does* ask to co-dock is Stage 12b's
# criterion, checked in `tests/acceptance/12b/test_stage12b_sources.py` (amended 2026-12-09).
REPEATED = {
    "one ligand twice": ({**PROTEIN, "ligand_ids": ["ATP", "ATP"]}, ["atp"]),
    "in another case": ({**PROTEIN, "ligand_ids": ["HEM", "atp", "ATP"]}, ["atp"]),
    "with outer spaces": ({**PROTEIN, "ligand_ids": ["ATP", "HEM", " Atp "]}, ["atp"]),
    "a name twice": ({**PROTEIN, "ligand_ids": ["aspirin", "Aspirin"]}, ["aspirin"]),
    "twice, beside a file": (
        {**PROTEIN, "ligand_ids": ["ATP", "ATP"], "ligand_files": ["/data/benzene.sdf"]}, ["atp"]),
}
NOT_CO_DOCKING = {"unasked": {}, "off": {"co_dock": False}}
REFUSED = {
    **CONTRADICTORY,
    **{f"{case}, co-docking {how}": ({**parameters, **asked}, "Ligands", {"ligand_ids"}, named)
       for case, (parameters, named) in REPEATED.items()
       for how, asked in NOT_CO_DOCKING.items()},
}
ALLOWED = {
    "nothing": {},
    "IDs": {"protein_id": "6LU7", "ligand_ids": ["ATP", "HEM"]},
    "files": {"protein_file": "/data/r.pdb", "ligand_files": ["/data/a.sdf", "/data/b.sdf"]},
    "ligand IDs and files": {"protein_id": "6LU7", "ligand_ids": ["ATP"], "ligand_files": ["/data/ATP.sdf"]},
    "the same path twice": {"protein_id": "6LU7", "ligand_files": ["/data/a.sdf", "/data/a.sdf"]},
    "a folder": {"protein_file": "/data/r.pdb", "ligand_folder": "/data/ligs"},
    "not a valid one": {"protein_id": "not an id", "ligand_ids": ["no such ligand"]},
    "ligands alone": {"ligand_ids": ["ATP"]},
}
UNSET = {
    "None": {"protein_file": None, "ligand_files": None, "ligand_folder": None},
    "empty": {"protein_file": "", "ligand_files": [], "ligand_folder": ""},
    "blank": {"protein_file": "  ", "ligand_files": [], "ligand_folder": "\t"},
}
refused = pytest.mark.parametrize("case", REFUSED)


def _rules():
    from services.llm_orchestrator import run_sources

    return run_sources


def _error(parameters) -> str:
    """What `resolve_sources` says of *parameters*."""
    with pytest.raises(_rules().SourceError) as raised:
        _rules().resolve_sources(parameters)
    return str(raised.value)


# ---------------------------------------------------------------------------
# resolve_sources
# ---------------------------------------------------------------------------

@refused
def test_a_contradiction_is_refused(case):
    """EC8, EC9: the source table; `SourceError`'s field, keys and the values its message names. The
    rest of the wording is not pinned here: Stage 12b rewrites a repeat's message."""
    parameters, field, keys, named = REFUSED[case]

    with pytest.raises(_rules().SourceError) as raised:
        _rules().resolve_sources(parameters)

    error = raised.value
    assert isinstance(error, ValueError) and error.field == field and set(error.keys) == keys
    assert str(error).startswith(f"{field}: ") and "\n" not in str(error)
    assert all(name in str(error).lower() for name in named), error


@pytest.mark.parametrize("unset", UNSET)
@pytest.mark.parametrize("case", ALLOWED)
def test_anything_else_is_resolved(case, unset):
    """"Blank, empty and `None` values count as not set … Does not check that a source is present or
    valid"; "`ligand_ids` with `ligand_files` stays allowed"."""
    given = ALLOWED[case]

    found = _rules().resolve_sources({**UNSET[unset], **given, "ph": 7.4})

    assert {f.name for f in dataclasses.fields(found)} == KEYS
    for key in KEYS:
        empty = [] if key in ("ligand_ids", "ligand_files") else None
        assert getattr(found, key) == given.get(key, empty), key
    with pytest.raises(dataclasses.FrozenInstanceError):
        found.protein_id = "1ABC"


def test_the_gui_shares_the_source_keys():
    from ui.core import form

    assert set(_rules().SOURCE_KEYS) == KEYS and len(_rules().SOURCE_KEYS) == 5
    assert form.SOURCE_KEYS is _rules().SOURCE_KEYS


def test_the_rule_needs_the_standard_library_only():
    tree = ast.parse((REPO / "services" / "llm_orchestrator" / "run_sources.py").read_text(encoding="utf-8"))
    imported = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    imported += ["." if n.level else n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]

    assert [m for m in imported if m.split(".")[0] not in sys.stdlib_module_names] == []


# ---------------------------------------------------------------------------
# WorkflowParser
# ---------------------------------------------------------------------------

def _loaded():
    parser = WorkflowParser()
    parser.validate_workflow({"services": ["dock"], "parameters": {"protein_id": "1ABC", "ligand_ids": ["NAD"]}})
    return parser


@refused
def test_validate_workflow_refuses_it(case):
    """"raises, leaving `parsed_workflow` as it was"."""
    parameters = REFUSED[case][0]
    for parser in (WorkflowParser(), _loaded()):
        before = copy.deepcopy(parser.parsed_workflow)

        with pytest.raises(_rules().SourceError) as raised:
            parser.validate_workflow({"services": list(STEPS), "parameters": copy.deepcopy(parameters)})

        assert str(raised.value) == _error(parameters) and parser.parsed_workflow == before


@refused
def test_update_parameters_refuses_it(case):
    """"raises, leaving `parsed_workflow` as it was"; the whole update is dropped. "Persisting nothing"
    holds because the parser writes no Revision at all (Stage 23's A37), so no state manager is given."""
    parser = _loaded()
    before = copy.deepcopy(parser.parsed_workflow)

    with pytest.raises(_rules().SourceError):
        parser.update_parameters({**copy.deepcopy(REFUSED[case][0]), "ph": 3.0})

    assert parser.parsed_workflow == before


# ---------------------------------------------------------------------------
# The Session
# ---------------------------------------------------------------------------

def _session(tmp_path, **parameters):
    sm = WorkflowStateManager(tmp_path / "job_x")
    sm.save_parameters_checkpoint(parameters, source="initial_parse")
    session = InteractiveSession()
    session.activate("job_x", sm, last_results={"status": "completed", "services_executed": list(STEPS)})
    return session


@pytest.mark.parametrize("replace", [False, True], ids=["merge", "replace"])
@refused
def test_change_parameters_refuses_it(case, replace, tmp_path):
    """"raises before anything is written": no Revision, nothing pending, the draft kept."""
    session = _session(tmp_path, protein_id="1ABC", ligand_ids=["NAD"], **BOX)
    sm = session.state_manager
    sm.save_draft_parameters({"protein_id": "2DEF", "ligand_ids": ["NAD"]})

    def on_disk():
        return sm.list_revisions(), sm.load_latest_parameters(), sm.load_draft_parameters()

    before = on_disk()

    with pytest.raises(_rules().SourceError):
        session.change_parameters({**REFUSED[case][0], "ph": 3.0}, replace=replace)

    assert on_disk() == before and session.pending_changed_params == set()


# ---------------------------------------------------------------------------
# Step 1
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("held_by", ["workflow", "job"])
@refused
def test_step_1_refuses_it(case, held_by, tmp_path):
    """EC8: "the run fails with the message in `errors`; no tool is called", whether the Parameters come
    with the Workflow or are the Job's latest. The orchestrator's Tool services are a fake that answers
    no Tool (`harness.fake_tools()`); its recorded calls must stay empty."""
    parameters = {**REFUSED[case][0], **BOX}
    tools = harness.fake_tools()
    orchestrator = harness.orchestrator(tmp_path, tools, on_message=lambda _m: None)
    sm, given = None, parameters
    if held_by == "job":
        sm = WorkflowStateManager(tmp_path / "job_x")
        sm.save_parameters_checkpoint(parameters, source="initial_parse")
        given = {"protein_id": "1ABC", "ligand_ids": ["NAD"], **BOX}

    results = orchestrator.execute_workflow(
        {"services": list(STEPS), "parameters": given}, job_id="job_x", state_manager=sm)

    assert results["status"] == "failed" and results["services_executed"] == []
    assert results["errors"] == [_error(parameters)]
    assert tools.calls == []
    [job] = job_folders(tmp_path)
    assert [p for p in (job / "local").rglob("*") if p.is_file()] == []


# ---------------------------------------------------------------------------
# EC10: a later source replaces the one it contradicts
# ---------------------------------------------------------------------------

P_ID, P_FILE = {"protein_id": "6lu7"}, {"protein_file": "/data/r.pdb"}
L_IDS, L_FILES, L_FOLDER = {"ligand_ids": ["ATP"]}, {"ligand_files": ["/data/a.sdf"]}, {"ligand_folder": "/data/ligs"}
REPLACED = [
    # current, updates, the sources after
    ({**P_FILE, **L_IDS}, P_ID, {**P_ID, **L_IDS}),
    ({**P_ID, **L_IDS}, P_FILE, {**P_FILE, **L_IDS}),
    ({**P_ID, **L_FOLDER}, L_IDS, {**P_ID, **L_IDS}),
    ({**P_ID, **L_FOLDER}, L_FILES, {**P_ID, **L_FILES}),
    ({**P_ID, **L_IDS, **L_FILES}, L_FOLDER, {**P_ID, **L_FOLDER}),
    ({**P_ID, **L_FILES}, L_IDS, {**P_ID, **L_IDS, **L_FILES}),
    ({**P_ID, **L_IDS}, L_FILES, {**P_ID, **L_IDS, **L_FILES}),
    ({**P_FILE, **L_FOLDER}, {**P_ID, **L_IDS}, {**P_ID, **L_IDS}),
    ({**P_ID, **L_IDS}, {"ligand_ids": ["HEM"]}, {**P_ID, "ligand_ids": ["HEM"]}),
    ({**P_FILE, **L_FOLDER}, {"ph": 6.5}, {**P_FILE, **L_FOLDER}),
    ({**P_FILE, **L_FOLDER}, {"protein_id": " ", "ligand_ids": []}, {**P_FILE, **L_FOLDER}),
    ({**P_FILE, **L_IDS}, {**P_ID, "protein_file": None}, {**P_ID, **L_IDS}),
    ({}, P_ID, P_ID),
]


def _set_sources(parameters):
    return {k: v for k, v in sources(parameters).items() if not isinstance(v, str) or v.strip()}


@pytest.mark.parametrize("current, updates, after", REPLACED)
def test_a_set_source_replaces_what_it_contradicts(current, updates, after):
    """"a new dict, *updates* merged onto *current*, without the sources of *current* that a set source
    in *updates* contradicts"."""
    current = {"ph": 7.4, "center": [1, 2, 3], **current}
    given = copy.deepcopy((current, updates))

    merged = _rules().replace_sources(current, updates)

    assert _set_sources(merged) == after
    assert merged["ph"] == updates.get("ph", 7.4) and merged["center"] == [1, 2, 3]
    assert (current, updates) == given and merged is not current


def test_replacing_does_not_hide_a_contradiction_in_the_updates():
    merged = _rules().replace_sources({"ph": 7.4}, {**P_ID, **P_FILE})

    assert _error(merged).startswith("Protein: ")


@pytest.mark.parametrize("current, updates, after", REPLACED[:6])
def test_update_parameters_and_change_parameters_replace(current, updates, after, tmp_path):
    """"`replace_sources` is used by `update_parameters`, by `change_parameters` without `replace`"."""
    parser = WorkflowParser()
    parser.validate_workflow({"services": ["dock"], "parameters": copy.deepcopy(current)})
    parser.update_parameters(copy.deepcopy(updates))
    assert _set_sources(parser.parsed_workflow["parameters"]) == after

    session = _session(tmp_path, **current, **BOX)
    changed = session.change_parameters(copy.deepcopy(updates))
    assert _set_sources(session.state_manager.load_latest_parameters()) == after
    assert set(updates) <= changed
