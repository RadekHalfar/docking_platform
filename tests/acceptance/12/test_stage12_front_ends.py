"""Stage 12, the one source rule in the CLI and the GUI: EC8, EC9, EC10 and EC11.

    python3 -m pytest tests/acceptance/12/test_stage12_front_ends.py -p no:cacheprovider

Amended 2026-12-09 (`/amend-acceptance 12`): every repeated-ligand check below is a run that does not
ask to co-dock -- co-docking is left unasked, or set false. A run that *does* ask to co-dock is Stage
12b's criterion (`tests/acceptance/12b/test_stage12b_front_ends.py`), so nothing here pins the
refusal's full wording, only the field, the ligand it names and that nothing was written.

Amended 2026-12-24 (`/amend-acceptance 12`, for Stage 23): a request whose fake reply carries `BOX` is
typed as `BOXED_REQUEST`, so the box the reply gives is the user's own and is kept (R9-14), and the
CLI's one change reader is `read_change` (R9-4).
"""

from __future__ import annotations

import copy
import json
import logging

import pytest
from stage12_support import (
    BOX,
    BOXED_REQUEST,
    FAILED,
    LIGAND_FILE,
    PROTEIN_FILE,
    REQUEST,
    STEPS,
    chat,
    cli,
    complaints,
    fake_client,
    gui_state,
    job_folders,
    saved_parameters,
    sources,
    updates_reply,
    workflow_reply,
)

from services.llm_orchestrator import WorkflowStateManager

pytestmark = pytest.mark.acceptance

TEXT_PROTEIN = "Protein: both a Protein ID and a protein upload are set — clear one."
TEXT_LIGANDS = "Ligands: both a ligand folder and ligand files are set — clear one."


@pytest.fixture
def folder(tmp_path):
    """A Ligand folder with one ligand."""
    path = tmp_path / "ligs"
    path.mkdir()
    (path / "benzene.sdf").write_bytes(LIGAND_FILE.read_bytes())
    return path


# ---------------------------------------------------------------------------
# EC8, EC9: a CLI request
# ---------------------------------------------------------------------------

BY_THE_LLM = {
    "protein": ({"protein_id": "6LU7", "protein_file": str(PROTEIN_FILE), "ligand_ids": ["ATP"]},
                "Protein: ", ["6lu7", PROTEIN_FILE.name]),
    "ligand folder and IDs": ({"protein_id": "6LU7", "ligand_folder": "FOLDER", "ligand_ids": ["ATP"]},
                              "Ligands: ", ["ligs", "atp"]),
    "ligand folder and files": ({"protein_id": "6LU7", "ligand_folder": "FOLDER", "ligand_files": [str(LIGAND_FILE)]},
                                "Ligands: ", ["ligs", LIGAND_FILE.name]),
    # EC9's repeats: read without co-docking, and read with co-docking switched off.
    "duplicates": ({"protein_id": "6LU7", "ligand_ids": ["ATP", "HEM", " atp"]}, "Ligands: ", ["atp"]),
    "duplicates, co-docking off": (
        {"protein_id": "6LU7", "ligand_ids": ["ATP", "ATP"], "co_dock": False}, "Ligands: ", ["atp"]),
    "a ligand's name twice": ({"protein_id": "6LU7", "ligand_ids": ["protoheme", "Protoheme"]}, "Ligands: ", ["protoheme"]),
}
BY_A_FLAG = {
    "--protein-file and a protein ID": (
        ["--protein-file", str(PROTEIN_FILE)], {"protein_id": "6LU7", "ligand_ids": ["ATP"]},
        "Protein: ", ["6lu7", PROTEIN_FILE.name]),
    "--ligand-folder and ligand IDs": (
        ["--ligand-folder", "FOLDER"], {"protein_id": "6LU7", "ligand_ids": ["ATP"]}, "Ligands: ", ["ligs", "atp"]),
    "--ligand-files and a ligand folder": (
        ["--ligand-files", str(LIGAND_FILE)], {"protein_id": "6LU7", "ligand_folder": "FOLDER"},
        "Ligands: ", ["ligs", LIGAND_FILE.name]),
}
CONTRADICTIONS = {**{k: ([], *v) for k, v in BY_THE_LLM.items()}, **BY_A_FLAG}


@pytest.mark.parametrize("case", CONTRADICTIONS)
def test_a_contradictory_request_is_refused(case, folder, monkeypatch, tmp_path, capsys):
    """EC8, EC9: "`❌ Failed to process workflow: <message>`, exit 1, no traceback, no Job folder left".
    Nothing is downloaded or searched for, and no question is asked."""
    flags, parameters, field, named = CONTRADICTIONS[case]
    flags = [str(folder) if f == "FOLDER" else f for f in flags]
    parameters = {k: str(folder) if v == "FOLDER" else v for k, v in parameters.items()}
    asked: list = []

    code, _client, tools = cli(monkeypatch, tmp_path / "out", *flags, BOXED_REQUEST, asked=asked,
                               replies=[workflow_reply(**parameters, **BOX)], answers=["y", "y"])

    captured = capsys.readouterr()
    assert code == 1 and len(complaints(captured.out)) == 1, captured.out
    [complaint] = complaints(captured.out)
    assert complaint.startswith(FAILED + field) and all(n in complaint.lower() for n in named), complaint
    assert "Traceback" not in captured.out + captured.err
    assert job_folders(tmp_path / "out") == [] and tools.calls == [] and asked == []


def test_a_flag_beside_what_it_does_not_contradict_is_accepted(monkeypatch, tmp_path, capsys):
    """"`ligand_ids` with `ligand_files` stays allowed"; a protein file with ligand IDs too."""
    code, _client, _tools = cli(
        monkeypatch, tmp_path / "out", "--protein-file", str(PROTEIN_FILE), "--ligand-files", str(LIGAND_FILE),
        BOXED_REQUEST, replies=[workflow_reply(ligand_ids=["ATP"], **BOX)], answers=["n"])

    assert code == 0, capsys.readouterr().out
    assert sources(saved_parameters(tmp_path / "out")) == {
        "protein_file": str(PROTEIN_FILE), "ligand_files": [str(LIGAND_FILE)], "ligand_ids": ["ATP"]}


@pytest.mark.parametrize("flag, key, as_list", [
    ("--protein-file", "protein_file", False), ("--ligand-folder", "ligand_folder", False),
    ("--ligand-files", "ligand_files", True),
])
def test_a_flag_and_the_llm_giving_the_same_key(flag, key, as_list, folder, monkeypatch, tmp_path, capsys):
    """"the flag's path is used, as today"."""
    path = {"protein_file": str(PROTEIN_FILE), "ligand_folder": str(folder), "ligand_files": str(LIGAND_FILE)}[key]
    base = {"ligand_ids": ["ATP"]} if key == "protein_file" else {"protein_id": "6LU7"}
    read = {**base, key: ["/llm/a.sdf"] if as_list else "/llm/other"}

    code, _client, _tools = cli(monkeypatch, tmp_path / "out", flag, path, BOXED_REQUEST,
                                replies=[workflow_reply(**read, **BOX)], answers=["n"])

    assert code == 0, capsys.readouterr().out
    assert sources(saved_parameters(tmp_path / "out")) == {**base, key: [path] if as_list else path}


@pytest.mark.parametrize("mode", [["--interactive"], [REQUEST]], ids=["session", "one-shot"])
def test_two_contradictory_flags_are_refused_at_startup(mode, folder, monkeypatch, tmp_path, capsys):
    """"at startup, one `❌ ` line naming both flags, exit 1, after the check that an LLM is configured
    and before any LLM call". Without an LLM: Stage 8's `test_valid_local_file_flags_pass_the_startup_check`."""
    asked: list = []

    code, client, tools = cli(monkeypatch, tmp_path / "out", "--ligand-folder", str(folder),
                              "--ligand-files", str(LIGAND_FILE), *mode, asked=asked)

    [complaint] = complaints(capsys.readouterr().out)
    assert complaint.startswith("❌ ") and "--ligand-folder" in complaint and "--ligand-files" in complaint
    assert code == 1 and client.calls == [] and tools.calls == [] and asked == []
    assert job_folders(tmp_path / "out") == []


@pytest.mark.parametrize("ligands", [["HEM", "protoheme"], ["protoheme", "ferroprotoporphyrin"]], ids=str)
def test_a_repeat_that_appears_once_a_name_is_resolved(ligands, monkeypatch, tmp_path, capsys):
    """EC9: "also when the repeat appears only after a ligand name is resolved to an ID"; the request
    asks for no co-docking."""
    code, _client, tools = cli(monkeypatch, tmp_path / "out", BOXED_REQUEST, answers=["1", "1", "y"],
                               replies=[workflow_reply(protein_id="6LU7", ligand_ids=ligands, **BOX)])

    [complaint] = complaints(capsys.readouterr().out)
    assert code == 1 and complaint.startswith(f"{FAILED}Ligands: ") and "HEM" in complaint
    assert set(tools.calls) == {"search_ligands"} and job_folders(tmp_path / "out") == []


# ---------------------------------------------------------------------------
# EC9, EC10: a clarification answer
# ---------------------------------------------------------------------------

QUESTION = "Which ligands?"


def _clarify(mode, first, answers_to_ligands):
    """``(LLM replies, typed answers)`` of a request answered *first*, then each list of ligands."""
    typed = [", ".join(ligands) for ligands in answers_to_ligands]
    if mode == "legacy":
        return [first], typed
    return [first, *(r for ligands in answers_to_ligands for r in (QUESTION, updates_reply(ligand_ids=ligands)))], typed


modes = pytest.mark.parametrize("mode", ["hybrid", "legacy"])


@modes
def test_a_repeated_ligand_in_an_answer_is_asked_again(mode, monkeypatch, tmp_path, capsys):
    """"prints the message and asks again", for an answer that asks for no co-docking."""
    replies, typed = _clarify(mode, workflow_reply(protein_id="6LU7", **BOX), [["ATP", "atp"], ["HEM"]])
    asked: list = []

    code, _client, _tools = cli(monkeypatch, tmp_path / "out", "--clarification-mode", mode, BOXED_REQUEST,
                                replies=replies, answers=[*typed, "n"], asked=asked)

    out = capsys.readouterr().out
    assert code == 0, out
    assert "Ligands: " in out and "Workflow cancelled." in out and FAILED not in out
    assert len(asked) == 3 and asked[0] == asked[1]
    assert sources(saved_parameters(tmp_path / "out")) == {"protein_id": "6LU7", "ligand_ids": ["HEM"]}


@modes
def test_an_answer_whose_name_resolves_to_a_repeat_runs_nothing(mode, monkeypatch, tmp_path, capsys):
    """EC9. Whether it is asked again is open; the input ends here, so no Job is left either way."""
    replies, typed = _clarify(mode, workflow_reply(protein_id="6LU7", **BOX), [["HEM", "protoheme"]])

    code, _client, tools = cli(monkeypatch, tmp_path / "out", "--clarification-mode", mode, BOXED_REQUEST,
                               replies=replies, answers=[*typed, "1"])

    out = capsys.readouterr().out
    assert code == 1 and "Ligands: " in out and "HEM" in out
    assert tools.calls == ["search_ligands"] and job_folders(tmp_path / "out") == []


@modes
def test_an_answer_replaces_the_source_it_contradicts(mode, monkeypatch, tmp_path, capsys):
    """EC10: "A source given in a later … answer replaces the one it contradicts": a Ligand folder that
    does not exist."""
    first = workflow_reply(protein_id="6LU7", ligand_folder=str(tmp_path / "no_such_folder"), **BOX)
    replies, typed = _clarify(mode, first, [["ATP"]])

    code, _client, _tools = cli(monkeypatch, tmp_path / "out", "--clarification-mode", mode, BOXED_REQUEST,
                                replies=replies, answers=[*typed, "n"])

    assert code == 0, capsys.readouterr().out
    assert sources(saved_parameters(tmp_path / "out")) == {"protein_id": "6LU7", "ligand_ids": ["ATP"]}


# ---------------------------------------------------------------------------
# EC8, EC9, EC10: a CLI Session command
# ---------------------------------------------------------------------------

def _session(monkeypatch, out, flags, first, *commands, replies=(), answers=None):
    """The CLI's Session: a request the LLM reads as *first*, declined; then *commands*."""
    return cli(monkeypatch, out, "--interactive", *flags, replies=[workflow_reply(**first, **BOX), *replies],
               answers=[f"new {BOXED_REQUEST}", "n", *commands, "end"])


def test_the_protein_id_replaces_the_protein_file_flag(monkeypatch, tmp_path, capsys):
    """EC10, the criterion's example."""
    code, _client, _tools = _session(
        monkeypatch, tmp_path / "out", ["--protein-file", str(PROTEIN_FILE)], {"ligand_ids": ["ATP"]},
        "set protein to 6lu7", replies=[updates_reply(protein_id="6lu7")])

    out = capsys.readouterr().out
    assert code == 0 and complaints(out) == [], out
    assert sources(saved_parameters(tmp_path / "out")) == {"protein_id": "6lu7", "ligand_ids": ["ATP"]}


def test_ligand_ids_replace_the_ligand_folder_flag(folder, monkeypatch, tmp_path, capsys):
    code, _client, _tools = _session(
        monkeypatch, tmp_path / "out", ["--ligand-folder", str(folder)], {"protein_id": "6LU7"},
        "set ligands to ATP", replies=[updates_reply(ligand_ids=["ATP"])])

    out = capsys.readouterr().out
    assert code == 0 and complaints(out) == [], out
    assert sources(saved_parameters(tmp_path / "out")) == {"protein_id": "6LU7", "ligand_ids": ["ATP"]}


def test_a_searched_ligand_replaces_the_ligand_folder_flag(folder, monkeypatch, tmp_path, capsys):
    code, _client, _tools = _session(
        monkeypatch, tmp_path / "out", ["--ligand-folder", str(folder)], {"protein_id": "6LU7"},
        "search ligand protoheme", "1", "n")

    out = capsys.readouterr().out
    assert code == 0 and complaints(out) == [], out
    assert sources(saved_parameters(tmp_path / "out")) == {"protein_id": "6LU7", "ligand_ids": ["HEM"]}


def _docked_atp_and_hem(driver):
    """A Session with ATP and HEM docked."""
    driver.start()
    driver.change(ligand_ids=["ATP", "HEM"])
    assert driver.rerun() and driver.pending == set()
    return driver


def _reads_the_change(monkeypatch, updates):
    """The CLI's one change reader, given the LLM reply this row needs: the real `read_change` on a
    scripted `FakeLLMClient`, so what reaches the Session is a real parameter change.

    Amended 2026-12-24: the CLI reads a Session command's Parameter change through
    `read_change(user_input, *, llm, current)`, not `extract_updates_from_command_with_llm(llm, text)`.
    `ParameterChange`'s fields are settled in Stage 23's detailed design, so nothing here builds one --
    the reader itself turns the reply into it. Every key of the replies below is in the parameter
    table, so none of them is dropped, and none carries a box."""
    import nlp_orchestrator
    from services.llm_orchestrator.workflow_llm_parser import read_change

    def scripted(user_input, *, llm, current):
        return read_change(user_input, llm=fake_client(updates_reply(**updates)), current=current)

    monkeypatch.setattr(nlp_orchestrator, "read_change", scripted)


REFUSED_UPDATES = {
    "duplicates": ({"ligand_ids": ["ATP", "ATP"]}, "❌ Ligands: ", "ATP"),
    "duplicates, co-docking off": ({"ligand_ids": ["ATP", "ATP"], "co_dock": False}, "❌ Ligands: ", "ATP"),
    "ligands": ({"ligand_ids": ["ATP"], "ligand_folder": "/data/ligs", "ph": 3.0}, "❌ Ligands: ", "ligs"),
    "protein": ({"protein_id": "1ABC", "protein_file": str(PROTEIN_FILE)}, "❌ Protein: ", "1ABC"),
}


@pytest.mark.parametrize("case", REFUSED_UPDATES)
def test_a_refused_session_command_changes_nothing(case, monkeypatch, tmp_path):
    """EC9: "`set ligands to ATP` read as `['ATP', 'ATP']` writes no Revision and leaves nothing pending",
    in a run that does not ask to co-dock; "prints `❌ <message>`; nothing changes"."""
    from session_driver import CliDriver

    updates, starts, named = REFUSED_UPDATES[case]
    front = _docked_atp_and_hem(CliDriver(tmp_path, monkeypatch))
    before = front.sm.list_revisions(), front.sm.load_latest_parameters()
    _reads_the_change(monkeypatch, updates)

    _value, printed = front.dispatch({"intent": "update_parameters", "name": None}, "set ligands to ATP")

    assert len(complaints(printed)) == 1, printed
    [complaint] = complaints(printed)
    assert complaint.startswith(starts) and named in complaint
    assert "✅" not in printed and "Type 'rerun'" not in printed
    assert (front.sm.list_revisions(), front.sm.load_latest_parameters()) == before
    assert front.pending == set()
    saved, text = front.save()
    assert saved, text


@pytest.mark.parametrize("case", REFUSED_UPDATES)
def test_a_refused_session_command_stops_a_chain(case, monkeypatch, tmp_path):
    """"a command chain stops there, so `… then rerun` does not run the old Parameters"."""
    from session_driver import CliDriver

    updates, starts, _named = REFUSED_UPDATES[case]
    front = _docked_atp_and_hem(CliDriver(tmp_path, monkeypatch))
    runs, revisions = list(front.planned), front.sm.list_revisions()
    _reads_the_change(monkeypatch, updates)

    printed = front.chain("set ligands to ATP", "rerun")

    assert [line for line in complaints(printed) if line.startswith(starts)], printed
    assert "0/2 steps completed. Stopped after step 1" in printed
    assert front.planned == runs and front.sm.list_revisions() == revisions and front.pending == set()


# ---------------------------------------------------------------------------
# EC8, EC9: the GUI's form
# ---------------------------------------------------------------------------

class Bridges:
    """A bridge factory that counts the runs it starts."""

    def __init__(self):
        self.started: list = []

    def __call__(self):
        return self

    def start_workflow(self, *args, **_kwargs):
        self.started.append(args)

    def is_running(self):
        return False


FORMS = {
    "protein": ({"input_mode": "mixed", "param_protein_id": "6LU7", "param_ligand_ids_text": "ATP"},
                {"protein_file": str(PROTEIN_FILE)}, TEXT_PROTEIN),
    "ligands": ({"input_mode": "folder", "param_protein_id": "6LU7", "param_ligand_folder_path": "/data/ligs"},
                {"ligand_folder": "/data/ligs", "ligand_files": [str(LIGAND_FILE)]}, TEXT_LIGANDS),
    "duplicates": ({"input_mode": "rcsb", "param_protein_id": "6LU7", "param_ligand_ids_text": "HEM, ATP, atp "}, {}, None),
    "duplicates, mixed": ({"input_mode": "mixed", "param_protein_id": "6LU7", "param_ligand_ids_text": "ATP,ATP"},
                          {"ligand_files": [str(LIGAND_FILE)]}, None),
}
forms = pytest.mark.parametrize("case", FORMS)


def _says(message, text):
    """*message* is *text*, one of today's two, or else names the repeated ligand. A repeat's wording
    beyond the field and the ligand belongs to Stage 12b."""
    if text is not None:
        return message is not None and message.endswith(text)
    return message is not None and "Ligands: " in message and "atp" in message.lower()


def _not_co_docking(state):
    """EC9 refuses a repeat in a run that does not ask to co-dock, which is what every form here is:
    the co-dock choice is left as it comes, and it never asks for co-docking."""
    assert not state.form.get("param_co_dock"), state.form
    return state


@forms
def test_run_docking_refuses_the_form(case, tmp_path):
    from ui.core import run_control

    form, uploads, text = FORMS[case]
    state, bridges = _not_co_docking(gui_state(**form)), Bridges()
    state.params.update(uploads)

    outcome = run_control.run_docking(state, tmp_path, bridges)

    assert _says(outcome.error, text) and outcome.error.startswith(("Protein: ", "Ligands: ")), outcome
    assert bridges.started == [] and job_folders(tmp_path) == [] and state.job_id is None


@forms
def test_the_box_picker_refuses_the_form(case, tmp_path):
    from ui.core import box_picker

    form, uploads, text = FORMS[case]
    state, bridges = _not_co_docking(gui_state(**form)), Bridges()
    state.params.update(uploads)

    started, message, severity = box_picker.start_box_picker_prep(state, tmp_path, bridges)

    assert started is False and severity == "error" and _says(message, text), message
    assert bridges.started == [] and job_folders(tmp_path) == []


@forms
def test_a_redock_and_save_session_refuse_the_form(case, monkeypatch, tmp_path):
    """EC9: no Revision, nothing pending, no draft; the Session's results can still be saved."""
    from session_driver import GuiDriver

    from ui.core import run_control

    form, uploads, text = FORMS[case]
    front, bridges = _docked_atp_and_hem(GuiDriver(tmp_path, monkeypatch)), Bridges()
    before = front.sm.list_revisions(), front.sm.load_latest_parameters()
    front.state.form.update(form)
    front.state.params.update(uploads)
    _not_co_docking(front.state)

    redock = run_control.run_docking(front.state, tmp_path, bridges)
    save = run_control.save_session(front.state)

    assert _says(redock.error, text) and _says(save.error, text), (redock, save)
    assert front.state.pending_rerun is None and bridges.started == []
    assert (front.sm.list_revisions(), front.sm.load_latest_parameters()) == before
    assert front.pending == set() and front.sm.load_draft_parameters() is None


# ---------------------------------------------------------------------------
# EC8, EC9, EC10: the GUI's chat
# ---------------------------------------------------------------------------

SORRY = "Sorry, I couldn't parse that: "


def _snapshot(state):
    return copy.deepcopy((state.form, state.params, state.parser.parsed_workflow))


@pytest.mark.parametrize("case", BY_THE_LLM)
def test_a_contradictory_first_message_is_refused(case, caplog):
    """"`Sorry, I couldn't parse that: <message>`; form and Parameters unchanged; logged without a
    traceback"."""
    caplog.set_level(logging.DEBUG)
    parameters, field, _named = BY_THE_LLM[case]
    state = gui_state()
    before = _snapshot(state)

    said = chat(state, fake_client(workflow_reply(**parameters, **BOX)), BOXED_REQUEST)

    assert said.startswith(SORRY + field) and _snapshot(state) == before
    [record] = [r for r in caplog.records if r.name == "ui.core.chat"]
    assert not record.exc_info and "Traceback" not in caplog.text


@pytest.mark.parametrize("updates, field", [
    ({"ligand_ids": ["ATP", "ATP"]}, "Ligands: "),
    ({"ligand_ids": ["ATP", "ATP"], "co_dock": False}, "Ligands: "),
    ({"ligand_ids": ["HEM"], "ligand_folder": "/data/ligs"}, "Ligands: "),
    ({"protein_id": "1ABC", "protein_file": "/data/r.pdb"}, "Protein: "),
], ids=str)
def test_a_contradictory_follow_up_is_refused(updates, field, monkeypatch, tmp_path):
    """EC9 in the chat, on a Session with ATP and HEM docked, for a follow-up that asks for no
    co-docking."""
    from session_driver import GuiDriver

    front = _docked_atp_and_hem(GuiDriver(tmp_path, monkeypatch))
    state = front.state
    state.parser.validate_workflow({"services": list(STEPS), "parameters": front.sm.load_latest_parameters()})
    before, revisions = _snapshot(state), front.sm.list_revisions()
    reply = json.dumps({"services_add": [], "parameters": {**updates, "ph": 3.0}})

    said = chat(state, fake_client(reply), "set ligands to ATP")

    assert said.startswith(SORRY + field) and _snapshot(state) == before
    assert front.sm.list_revisions() == revisions and front.pending == set()


FOLLOW_UPS = [
    # before, the mode it is shown in, what the message gives, what a run then docks
    ({"protein_file": str(PROTEIN_FILE), "ligand_ids": ["ATP"]}, "mixed", {"protein_id": "6lu7"},
     {"protein_id": "6lu7", "ligand_ids": ["ATP"]}),
    ({"protein_id": "6LU7", "ligand_folder": "/data/ligs"}, "folder", {"ligand_ids": ["ATP"]},
     {"protein_id": "6LU7", "ligand_ids": ["ATP"]}),
    ({"protein_id": "6LU7", "ligand_files": [str(LIGAND_FILE)]}, "folder", {"ligand_folder": "/data/ligs"},
     {"protein_id": "6LU7", "ligand_folder": "/data/ligs"}),
]


@pytest.mark.parametrize("before, mode, updates, after", FOLLOW_UPS)
def test_a_follow_up_replaces_the_source_it_contradicts(before, mode, updates, after):
    """EC10: "in the CLI as in the GUI chat"."""
    from ui.core.form import run_source
    from ui.core.sessions import load_params_into_form

    state = gui_state()
    state.form["input_mode"] = mode
    load_params_into_form(state, {**before, **BOX})
    reply = json.dumps({"services_add": [], "parameters": updates})

    said = chat(state, fake_client(reply), "use this instead")

    assert said.startswith("Got it!"), said
    assert sources(state.parser.parsed_workflow["parameters"]) == after
    assert run_source(state) == after


def test_parse_message_merges_with_the_rule():
    """"`replace_sources` is used … by `ui.core.chat.parse_message` when it merges a follow-up"."""
    from ui.core.chat import parse_message

    prior = {"services": ["dock"], "parameters": {"protein_file": "/data/r.pdb", "ligand_folder": "/data/ligs", "ph": 7.4}}
    reply = json.dumps({"services_add": [], "parameters": {"protein_id": "6lu7", "ligand_ids": ["ATP"]}})

    parsed, named = parse_message(fake_client(reply), "use 6lu7 and ATP", prior)

    assert sources(parsed["parameters"]) == {"protein_id": "6lu7", "ligand_ids": ["ATP"]}
    assert parsed["parameters"]["ph"] == 7.4 and named == {"protein_id", "ligand_ids"}


# ---------------------------------------------------------------------------
# EC11: Jobs saved before this stage
# ---------------------------------------------------------------------------

OLD_JOB = "job_20261201_000000_old012"
DUPLICATES = {"protein_id": "6LU7", "ligand_ids": ["ATP", "ATP"], **BOX}
CONTRADICTION = {"protein_id": "6LU7", "protein_file": str(PROTEIN_FILE), "ligand_ids": ["ATP"], **BOX}


def _old_job(out, *revisions):
    """A finished Job whose Parameters were *revisions* in turn."""
    sm = WorkflowStateManager(out / OLD_JOB)
    for parameters in revisions:
        sm.save_parameters_checkpoint(parameters, source="initial_parse")
    sm.save_execution_state_checkpoint({"protein_file": "/x"}, step="visualize")
    (out / OLD_JOB / "workflow_results.json").write_text(
        json.dumps({"job_id": OLD_JOB, "status": "completed", "services_executed": list(STEPS), "results": {}}))
    return sm


def _load(state, out):
    from ui.core.sessions import resume_session

    return resume_session(state, {"job_id": OLD_JOB, "job_dir": str(out / OLD_JOB), "job_name": ""}, out)


def _earlier_chat(state):
    """The chat has already built a Workflow, of another protein."""
    state.parser.validate_workflow({"services": ["dock"], "parameters": {"protein_id": "9XYZ", "ligand_ids": ["NAD"]}})


def _next_message_is_a_new_request(state):
    """"the next chat message counts as a new request": the parser is asked for a whole Workflow."""
    client = fake_client(workflow_reply(protein_id="1ABC", ligand_ids=["HEM"], **BOX))
    said = chat(state, client, BOXED_REQUEST)
    assert said.startswith("Got it!") and "9XYZ" not in client.calls[0][0], said
    assert sources(state.parser.parsed_workflow["parameters"]) == {"protein_id": "1ABC", "ligand_ids": ["HEM"]}


def test_a_job_with_duplicate_ligands_loads_and_runs_once_corrected(tmp_path):
    """EC11: "still loads in the GUI; with co-docking off, Run refuses it until the form is corrected".
    The saved Job asks for no co-docking, so loading it leaves the form asking for none either."""
    from ui.core import run_control

    sm, state, bridges = _old_job(tmp_path, DUPLICATES), gui_state(), Bridges()

    assert _load(state, tmp_path) is True
    assert state.job_id == OLD_JOB and state.form["param_ligand_ids_text"] == "ATP, ATP"
    _not_co_docking(state)
    revisions = sm.list_revisions()

    refused = run_control.run_docking(state, tmp_path, bridges)
    assert _says(refused.error, None) and state.pending_rerun is None
    assert sm.list_revisions() == revisions

    state.form["param_ligand_ids_text"] = "ATP"
    assert run_control.run_docking(state, tmp_path, bridges).error is None
    assert state.pending_rerun["params"]["ligand_ids"] == ["ATP"]


def test_after_loading_duplicates_a_message_is_a_new_request(tmp_path):
    _old_job(tmp_path, DUPLICATES)
    state = gui_state()
    _earlier_chat(state)

    assert _load(state, tmp_path) is True
    _next_message_is_a_new_request(state)


@pytest.mark.parametrize("old", [DUPLICATES, CONTRADICTION], ids=["duplicates", "contradiction"])
def test_undo_to_such_parameters_is_no_error(old, tmp_path):
    from ui.core.sessions import undo_to_revision

    sm = _old_job(tmp_path, old, {"protein_id": "6LU7", "ligand_ids": ["HEM"], **BOX})
    first = min(r["revision"] for r in sm.list_revisions() if r["has_parameters"])
    state = gui_state()
    assert _load(state, tmp_path) is True
    _earlier_chat(state)

    said = undo_to_revision(state, first)

    assert said.startswith(f"Restored revision {first}.")
    assert sources(sm.load_latest_parameters()) == sources(old)
    _next_message_is_a_new_request(state)


def test_a_job_with_a_contradiction_still_loads_view_only(tmp_path):
    sm = _old_job(tmp_path, CONTRADICTION)
    revisions, state = sm.list_revisions(), gui_state()

    assert _load(state, tmp_path) is False
    assert state.viewed_job_id == OLD_JOB and not state.interactive_session.has_active_job()
    assert "combine sources no input mode can" in state.messages[-1]["content"]
    assert sm.list_revisions() == revisions
