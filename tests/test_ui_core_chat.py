"""Tests for ui/core/chat.py -- hermetic, plain GuiSession,
fake LLM parse functions (no LLM client is ever called).

The NiceGUI page's own wiring over the same code is covered by
tests/test_nicegui_*.py (GUI test tier).
"""
import copy
from pathlib import Path

import pytest

from services.llm_orchestrator.workflow_parser import WorkflowParser
from services.llm_orchestrator.workflow_state_manager import WorkflowStateManager
from tests.ui_fakes import inline_run_save
from ui.core import chat
from ui.core.state import GuiSession
from ui.worker_cap import WorkerCap

FIXTURE_PDB = Path(__file__).parent / "fixtures" / "mini_protein.pdb"


def _boom(*_args, **_kwargs):
    raise AssertionError("the LLM must not be called for this message")


class FakeBridge:
    def start_workflow(self, *args, **kwargs):
        self.started_with = (args, kwargs)

    def is_running(self):
        return False


@pytest.fixture
def state():
    # A client is set, as with any configured provider; the fake parse
    # functions never call it. test_no_llm_* covers provider "none".
    s = GuiSession(worker_cap=WorkerCap(10, "compose"), llm_client="client")
    s.messages = []
    return s


def _contents(state):
    return [m["content"] for m in state.messages]


def _submit(state, message, output_base, run_docking=None):
    return chat.submit(
        state, message, output_base, FakeBridge,
        run_save=inline_run_save(state, output_base), run_docking=run_docking or _no_run,
    )


def _no_run():
    raise AssertionError("this message must not start docking")


# ---------------------------------------------------------------------------
# submit: deterministic commands never reach the LLM
# ---------------------------------------------------------------------------

def test_plain_message_is_posted_and_left_for_the_llm(state, tmp_path):
    assert _submit(state, "dock ATP into 6lu7", tmp_path) is False
    assert state.messages == [{"role": "user", "content": "dock ATP into 6lu7"}]


def test_no_llm_answers_free_text_with_the_setup_hint(state, tmp_path):
    # Provider "none" (the default) builds no client.
    state.llm_client = None

    assert _submit(state, "dock ATP into 6lu7", tmp_path) is True

    assert _contents(state) == ["dock ATP into 6lu7", chat.NO_LLM_REPLY]
    assert "Settings" in chat.NO_LLM_REPLY


def test_no_llm_still_runs_commands(state, tmp_path):
    state.llm_client = None
    runs = []

    assert _submit(state, "run", tmp_path, run_docking=lambda: runs.append(1)) is True

    assert runs == [1]
    assert chat.NO_LLM_REPLY not in _contents(state)


def test_geometry_command_uses_a_loaded_receptor(state, tmp_path):
    if not FIXTURE_PDB.exists():
        pytest.skip("Fixture file not available")
    receptor = tmp_path / "r.pdb"
    receptor.write_text(FIXTURE_PDB.read_text())
    state.box_picker_receptor_pdb = str(receptor)

    assert _submit(state, "look across all protein", tmp_path) is True

    assert "box_size" in state.params
    assert "cover the whole protein" in state.messages[-1]["content"]


def test_geometry_command_without_a_receptor_starts_the_prep_and_waits(state, tmp_path):
    state.form.update(input_mode="rcsb", param_protein_id="6lu7")

    assert _submit(state, "set box center as protein center", tmp_path) is True

    assert state.pending_geometry_targets == ("center",)
    assert isinstance(state.box_picker_bridge, FakeBridge)
    assert "fetching and preparing it now" in state.messages[-1]["content"]


def test_geometry_command_during_a_running_prep_waits_for_it(state, tmp_path):
    # A second prep must not start and replace the running one, whose
    # result would then never be processed.
    class RunningBridge(FakeBridge):
        def is_running(self):
            return True

    running = RunningBridge()
    state.box_picker_bridge = running

    chat.protein_geometry_command(state, "box_size", tmp_path, _boom)

    assert state.box_picker_bridge is running
    assert state.pending_geometry_targets == ("box_size",)
    assert "still preparing" in state.messages[-1]["content"]


class _RunningBridge(FakeBridge):
    def is_running(self):
        return True


def test_geometry_commands_during_a_prep_are_all_queued(state, tmp_path):
    # One slot kept only the last command,
    # though each had been told "I'll set this".
    state.box_picker_bridge = _RunningBridge()

    for target in ("center", "box_size", "center"):
        chat.protein_geometry_command(state, target, tmp_path, _boom)

    assert state.pending_geometry_targets == ("center", "box_size")


def test_geometry_command_during_a_prep_ignores_the_sessions_old_receptor(state, tmp_path):
    # Starting the prep clears the picker's
    # receptor, so the command fell back to the active session's last
    # prepared protein -- possibly another protein than the one being
    # prepared -- and applied its geometry at once.
    if not FIXTURE_PDB.exists():
        pytest.skip("Fixture file not available")
    old = tmp_path / "old_receptor.pdb"
    old.write_text(FIXTURE_PDB.read_text())
    state.interactive_session.last_results = {
        "results": {"prepare_protein": {"prepared_proteins": [{"pdb_path": str(old)}]}}
    }
    state.box_picker_bridge = _RunningBridge()

    chat.protein_geometry_command(state, "center", tmp_path, _boom)

    assert "center" not in state.params
    assert state.pending_geometry_targets == ("center",)
    assert "still preparing" in state.messages[-1]["content"]


def test_geometry_command_with_no_protein_source_says_what_is_missing(state, tmp_path):
    chat.protein_geometry_command(state, "center", tmp_path, lambda: (False, "Provide a protein source first — missing: protein_id", "warning"))
    assert state.pending_geometry_targets is None
    assert _contents(state) == ["Provide a protein source first — missing: protein_id"]


@pytest.mark.parametrize("active,hint", [(False, "It will be used"), (True, "redock with it")])
def test_algorithm_command_switches_the_selector(state, tmp_path, active, hint):
    if active:
        state.interactive_session.activate("job_x", WorkflowStateManager(tmp_path / "job_x"))

    assert _submit(state, "use vina", tmp_path) is True

    assert state.form["param_docking_algorithm"] == "vina"
    assert state.params["docking_algorithm"] == "vina"
    assert "Docking algorithm set to **Vina (Monte Carlo)**" in state.messages[-1]["content"]
    assert hint in state.messages[-1]["content"]


@pytest.mark.parametrize("message", ["run", "Start docking.", "redock it"])
def test_run_command_starts_docking(state, tmp_path, message):
    runs = []

    assert _submit(state, message, tmp_path, run_docking=lambda: runs.append(1)) is True

    assert runs == [1]
    assert state.messages == [{"role": "user", "content": message}]


def test_dock_with_algorithm_switches_then_runs(state, tmp_path):
    order = []
    run = lambda: order.append(state.form["param_docking_algorithm"])  # noqa: E731

    assert _submit(state, "dock with vina", tmp_path, run_docking=run) is True

    assert order == ["vina"]
    assert state.messages[-1]["content"] == "Docking algorithm set to **Vina (Monte Carlo)**."


def test_history_command_is_answered(state, tmp_path):
    assert _submit(state, "show history", tmp_path) is True
    assert state.messages[-1]["content"] == "No active session — no history yet."


@pytest.mark.parametrize("message,reply", [
    ("save results as run1", "Cannot save: No active session"),
    ("save results as", "Give the bundle a name"),
])
def test_save_command_is_answered(state, tmp_path, message, reply):
    assert _submit(state, message, tmp_path) is True
    assert state.messages[-1]["content"].startswith(reply)


# ---------------------------------------------------------------------------
# The LLM path
# ---------------------------------------------------------------------------

def test_first_message_is_a_full_parse(state):
    parsed = {"services": ["dock"], "parameters": {"protein_id": "6lu7", "ligand_ids": ["ATP"]}}
    result = chat.parse_message(
        "client", "dock ATP into 6lu7", None,
        parse_workflow=lambda client, msg: parsed, parse_followup=_boom,
    )
    assert result == (parsed, {"protein_id", "ligand_ids"})


def test_follow_up_merges_onto_the_prior_workflow_without_touching_it():
    prior = {"services": ["get_input_files", "dock"], "parameters": {"protein_id": "6lu7", "ph": 7.4}}
    prior_copy = copy.deepcopy(prior)
    seen = {}

    def followup(client, msg, *, current_parameters, current_services):
        seen.update(current_parameters=current_parameters, current_services=current_services)
        return {"services_add": ["dock", "visualize"], "parameters": {"ph": 6.5}}

    parsed, named = chat.parse_message("client", "pH 6.5", prior, parse_workflow=_boom, parse_followup=followup)

    assert parsed == {
        "services": ["get_input_files", "dock", "visualize"],
        "parameters": {"protein_id": "6lu7", "ph": 6.5},
    }
    assert named == {"ph"}
    assert seen == {"current_parameters": prior_copy["parameters"], "current_services": prior_copy["services"]}
    assert prior == prior_copy


def test_only_named_parameters_reach_the_form(state):
    # validate_workflow() fills the default "moldina" -- it must
    # not overwrite the selector's choice.
    state.form["param_docking_algorithm"] = "vina"
    state.form["param_ph"] = "6.0"

    chat.apply_parsed_message(state, {"services": ["dock"], "parameters": {"protein_id": "6lu7"}}, {"protein_id"})

    assert state.form["param_docking_algorithm"] == "vina"
    assert state.form["param_ph"] == "6.0"
    assert state.form["param_protein_id"] == "6lu7"
    reply = state.messages[-1]["content"]
    assert reply.startswith("Got it! Here's what I extracted:")
    assert "- Protein: **6lu7**" in reply
    assert "Algorithm" not in reply
    assert "Still needed:" in reply
    assert "Run Docking" not in reply


COMPLETE_PARAMS = {
    "protein_id": "6lu7", "ligand_ids": ["ATP"], "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0],
}


@pytest.mark.parametrize("active,hint", [
    (False, "Say **run** or click **Run Docking** to start."),
    (True, "Say **redock** or click **Run Docking** to redock."),
])
def test_complete_parse_ends_with_the_run_hint(state, tmp_path, active, hint):
    if active:
        state.interactive_session.activate("job_x", WorkflowStateManager(tmp_path / "job_x"))

    chat.apply_parsed_message(state, {"services": ["dock"], "parameters": dict(COMPLETE_PARAMS)}, set(COMPLETE_PARAMS))

    reply = state.messages[-1]["content"]
    assert "Still needed:" not in reply
    assert reply.endswith(hint)


def test_named_algorithm_is_applied_and_echoed(state):
    chat.apply_parsed_message(
        state, {"services": ["dock"], "parameters": {"docking_algorithm": "PSO"}}, {"docking_algorithm"}
    )
    assert state.form["param_docking_algorithm"] == "moldina"
    assert "- Algorithm: **Moldina (PSO)**" in state.messages[-1]["content"]


def test_unknown_algorithm_keeps_the_selection_and_says_so(state):
    state.form["param_docking_algorithm"] = "vina"

    chat.apply_parsed_message(
        state, {"services": ["dock"], "parameters": {"docking_algorithm": "genetic"}}, {"docking_algorithm"}
    )

    assert state.form["param_docking_algorithm"] == "vina"
    assert state.parser.parsed_workflow["parameters"]["docking_algorithm"] == "vina"
    reply = state.messages[-1]["content"]
    assert "Docking algorithm 'genetic' is not recognised, so Vina (Monte Carlo) stays selected." in reply


def test_a_box_of_fewer_than_three_numbers_is_not_applied(state):
    """The parser names such a box in missing_required: it must not reach the
    form or the Parameters, and the reply must say what is still needed
    instead of failing halfway through."""
    state.form["param_center_x"] = "1.0"

    chat.apply_parsed_message(
        state,
        {"services": ["dock"], "parameters": {"protein_id": "6LU7", "center": [1, 2]},
         "missing_required": ["center"]},
        {"protein_id", "center"},
    )

    assert "center" not in state.params
    assert state.form["param_center_x"] == "1.0"
    reply = state.messages[-1]["content"]
    assert "- Center:" not in reply
    assert "Still needed:" in reply and "center" in reply


def test_an_llm_value_echoed_back_is_shown_as_text(state):
    """The reply echoes what the model sent: an unrecognised algorithm is kept
    as it came, and a box element may be any value the shape check allowed."""
    chat.apply_parsed_message(
        state,
        {"services": ["dock"], "parameters": {
            "docking_algorithm": "[click](http://e.t)",
            "center": ["![x](i.png)", 2, 3],
        }},
        {"docking_algorithm", "center"},
    )

    reply = state.messages[-1]["content"]
    assert r"\[click\]" in reply and r"!\[x\]" in reply
    assert "docking_algorithm" not in reply.split("Still needed:")[-1]


def _answer(state, message, *, parse_workflow, parse_followup):
    """The GUI's LLM path, run inline: parse, apply, any failure as the reply."""
    try:
        parsed, named = chat.parse_message(
            state.llm_client, message, state.parser.parsed_workflow,
            parse_workflow=parse_workflow, parse_followup=parse_followup,
        )
        chat.apply_parsed_message(state, parsed, named)
    except Exception as exc:
        chat.parse_failed(state, exc)


def test_a_parse_seeds_the_follow_up(state):
    state.llm_client = "client"
    _answer(
        state, "dock 6lu7",
        parse_workflow=lambda c, m: {"services": ["dock"], "parameters": {"protein_id": "6lu7"}},
        parse_followup=_boom,
    )
    assert state.params["protein_id"] == "6lu7"

    _answer(
        state, "pH 6.5", parse_workflow=_boom,
        parse_followup=lambda c, m, **k: {"services_add": [], "parameters": {"ph": 6.5}},
    )
    assert state.params["ph"] == 6.5
    assert state.form["param_protein_id"] == "6lu7"


def test_a_parse_failure_is_the_reply(state):
    def fail(*_a, **_k):
        raise RuntimeError("LLM offline")

    _answer(state, "dock 6lu7", parse_workflow=fail, parse_followup=_boom)

    assert _contents(state) == ["Sorry, I couldn't parse that: LLM offline"]
    assert state.params == {}


def test_a_missing_parser_is_the_reply(state):
    state.parser = None
    _answer(state, "dock 6lu7", parse_workflow=_boom, parse_followup=_boom)
    assert state.messages[-1]["content"].startswith("Sorry, I couldn't parse that:")


# ---------------------------------------------------------------------------
# A parse that ran off the event loop is applied only to the
# session it was built on
# ---------------------------------------------------------------------------

_PARSED = {"services": ["dock"], "parameters": {"protein_id": "1abc"}}


def test_parse_applied_when_the_session_is_unchanged(state):
    context = chat.parse_context(state)
    chat.apply_parsed_message(state, copy.deepcopy(_PARSED), {"protein_id"}, context=context)
    assert state.form["param_protein_id"] == "1abc"


def test_parse_dropped_when_the_parser_moved_on(state):
    # e.g. a Load or `undo` re-seeded the parser while the LLM call ran.
    context = chat.parse_context(state)
    state.parser.validate_workflow({"services": ["dock"], "parameters": {"protein_id": "6lu7"}})
    seeded = state.parser.parsed_workflow

    chat.apply_parsed_message(state, copy.deepcopy(_PARSED), {"protein_id"}, context=context)

    assert state.parser.parsed_workflow is seeded
    assert state.form["param_protein_id"] == ""
    assert _contents(state) == [chat.STALE_PARSE_REPLY]


def test_parse_dropped_after_loading_a_session_without_saved_parameters(state, tmp_path):
    # Load re-activates the same InteractiveSession and, with no draft or
    # checkpoint on disk, leaves the parser's workflow as it was: only the
    # job id shows the change.
    from ui.core.sessions import resume_session

    job_id = "job_20261012_000000_abcdef"
    context = chat.parse_context(state)
    resume_session(state, {"job_id": job_id, "job_dir": str(tmp_path / job_id)}, tmp_path)

    chat.apply_parsed_message(state, copy.deepcopy(_PARSED), {"protein_id"}, context=context)

    assert state.form["param_protein_id"] == ""
    assert _contents(state)[-1] == chat.STALE_PARSE_REPLY


def test_parse_dropped_after_a_new_session(state):
    # New Session replaces the interactive session but not the parser.
    from ui.core.form import start_new_session

    context = chat.parse_context(state)
    start_new_session(state)

    chat.apply_parsed_message(state, copy.deepcopy(_PARSED), {"protein_id"}, context=context)

    assert state.params == {}
    assert _contents(state)[-1] == chat.STALE_PARSE_REPLY


def test_parse_failed_logs_what_failed(caplog):
    from ui.core import chat
    from ui.core.state import GuiSession
    from ui.worker_cap import WorkerCap

    state = GuiSession(worker_cap=WorkerCap(10, "compose"))
    chat.parse_failed(state, RuntimeError("LLM offline"))

    [record] = [r for r in caplog.records if r.name == "ui.core.chat"]
    assert record.getMessage() == "parsing a chat message failed"


def test_a_providers_message_is_shown_as_plain_text():
    from ui.core import chat
    from ui.core.state import GuiSession
    from ui.worker_cap import WorkerCap

    state = GuiSession(worker_cap=WorkerCap(10, "compose"))
    chat.parse_failed(state, RuntimeError("![x](http://h/p.png) <img src=x>"))
    assert state.messages[-1]["content"] == (
        r"Sorry, I couldn't parse that: !\[x\](http://h/p.png) &lt;img src=x>")


# ---------------------------------------------------------------------------
# The Intent: recognised by services.llm_orchestrator.intent, acted on here
# ---------------------------------------------------------------------------

def _with_job(state, tmp_path, *replies):
    """An active Job, and an LLM that gives *replies* (the classifier's) and nothing more."""
    from services.llm_orchestrator.llm_fake import FakeLLMClient

    state.interactive_session.activate("job_x", WorkflowStateManager(tmp_path / "job_x"))
    state.llm_client = FakeLLMClient(list(replies))
    return state.llm_client


def test_recognize_asks_the_classifier_during_a_job(state, tmp_path):
    client = _with_job(state, tmp_path, '{"intent": "show_history", "name": null}')

    assert chat.recognize(state, "what did I change so far")["intent"] == "show_history"
    assert len(client.calls) == 1


def test_recognize_without_a_job_needs_no_llm(state):
    assert chat.recognize(state, "undo") == {"intent": "undo_revision", "name": None}
    assert chat.recognize(state, "what did I change so far") is None


def test_a_classified_intent_takes_the_guis_handler(state, tmp_path):
    _with_job(state, tmp_path, '{"intent": "show_history", "name": null}')

    assert _submit(state, "what did I change so far", tmp_path) is True
    assert _contents(state)[0] == "what did I change so far"
    assert len(state.messages) == 2


def test_the_undo_rule_comes_before_the_geometry_rule(state, tmp_path):
    assert _submit(state, "undo protein center", tmp_path) is True

    assert state.pending_geometry_targets in (None, ())
    assert state.box_picker_bridge is None


@pytest.mark.parametrize("intent", [
    {"intent": "set_docking_algorithm", "name": "gnina", "scope": "all"},
    {"intent": "set_docking_algorithm", "name": None, "scope": "all"},
    {"intent": "set_protein_geometry", "name": "pocket", "scope": "all"},
    {"intent": "set_protein_geometry", "name": None, "scope": "all"},
])
def test_a_classifier_name_the_gui_does_not_know_is_left_to_the_parse(state, tmp_path, intent):
    before = copy.deepcopy(state.params)

    assert chat.submit(state, "do the thing", tmp_path, FakeBridge, run_save=_boom, run_docking=_no_run,
                       intent=intent) is False

    assert state.params == before
    assert state.pending_geometry_targets in (None, ())


def test_a_classified_algorithm_is_applied_by_its_known_name(state, tmp_path):
    intent = {"intent": "set_docking_algorithm", "name": "vina", "scope": "all"}

    assert chat.submit(state, "use the monte carlo one", tmp_path, FakeBridge, run_save=_boom,
                       run_docking=_no_run, intent=intent) is True

    assert state.params["docking_algorithm"] == "vina"


def test_only_a_bare_run_starts_docking(state, tmp_path):
    runs = []

    assert _submit(state, "run", tmp_path, run_docking=lambda: runs.append(1)) is True
    assert _submit(state, "run 6lu7", tmp_path) is False
    assert runs == [1]


def test_a_given_intent_is_not_recognised_again(state, tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "recognize_intent", _boom)

    assert chat.submit(state, "history", tmp_path, FakeBridge, run_save=_boom, run_docking=_no_run,
                       intent={"intent": "show_history", "name": None}) is True


def test_none_given_as_the_intent_means_none_was_recognised(state, tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "recognize_intent", _boom)

    assert chat.submit(state, "history", tmp_path, FakeBridge, run_save=_boom, run_docking=_no_run,
                       intent=None) is False


def test_a_session_changed_while_recognising_is_not_acted_on(state, tmp_path):
    from ui.core.sessions import start_new_session

    context = chat.parse_context(state)
    start_new_session(state)

    assert chat.submit(state, "save as x", tmp_path, FakeBridge, run_save=_boom, run_docking=_no_run,
                       intent={"intent": "save_results", "name": "x", "scope": "all"}, context=context) is True

    assert _contents(state)[-2:] == ["save as x", chat.STALE_PARSE_REPLY]


def test_parse_message_looks_the_parse_functions_up_when_called(monkeypatch):
    from services.llm_orchestrator import workflow_llm_parser

    monkeypatch.setattr(workflow_llm_parser, "parse_workflow_with_llm",
                        lambda client, message: {"services": ["dock"], "parameters": {"protein_id": "6lu7"}})

    parsed, named = chat.parse_message("client", "dock 6lu7", None)

    assert parsed["parameters"] == {"protein_id": "6lu7"} and named == {"protein_id"}


def test_a_geometry_intent_reads_the_receptor_with_the_guis_apply_geometry(state, tmp_path):
    receptor = tmp_path / "r.pdb"
    receptor.write_text("ATOM\n")
    state.box_picker_receptor_pdb = str(receptor)
    applied = []

    assert chat.submit(state, "use protein center", tmp_path, FakeBridge, run_save=_boom, run_docking=_no_run,
                       apply_geometry=lambda s, path, target: applied.append((path, target))) is True

    assert [target for _path, target in applied] == ["center"]


def test_a_geometry_intent_without_a_receptor_preps_it_under_the_output_base(state, tmp_path):
    state.form.update(input_mode="rcsb", param_protein_id="6lu7")

    assert _submit(state, "use protein center", tmp_path) is True

    assert state.box_picker_bridge.started_with[0][2] == str(tmp_path)


def test_an_algorithm_name_on_another_intent_is_no_algorithm_command(state, tmp_path):
    before = copy.deepcopy(state.params)

    assert chat.submit(state, "find vina", tmp_path, FakeBridge, run_save=_boom, run_docking=_no_run,
                       intent={"intent": "search_ligand", "name": "vina"}) is False
    assert state.params == before


def test_parse_message_hands_the_client_and_message_to_the_parse():
    seen = []

    chat.parse_message("client", "dock 6lu7", None,
                       parse_workflow=lambda c, m: seen.append((c, m)) or {"services": [], "parameters": {}})

    assert seen == [("client", "dock 6lu7")]


def test_a_follow_up_with_missing_keys_keeps_the_prior_parameters():
    seen = []

    def followup(client, message, *, current_parameters, current_services):
        seen.append((client, message, current_services))
        return {}

    parsed, named = chat.parse_message("client", "hm", {"parameters": {"protein_id": "6lu7"}},
                                       parse_workflow=_boom, parse_followup=followup)

    assert seen == [("client", "hm", [])]
    assert parsed == {"services": [], "parameters": {"protein_id": "6lu7"}} and named == set()


# --- A Session command's Parameter change --------------------------------------

def _updates(updates):
    import json

    from services.llm_orchestrator.llm_fake import FakeLLMClient

    return FakeLLMClient([json.dumps({"parameter_updates": updates})])


def test_a_change_command_is_read_by_the_one_change_reader():
    prior = {"services": ["get_input_files", "dock"], "parameters": {"protein_id": "6lu7", "ph": 7.4}}
    prior_copy = copy.deepcopy(prior)

    parsed, named = chat.parse_message(_updates({"ph": 6.5}), "set pH to 6.5", prior,
                                       parse_workflow=_boom, parse_followup=_boom, change_command=True)

    assert parsed == {"services": ["get_input_files", "dock"], "parameters": {"protein_id": "6lu7", "ph": 6.5}}
    assert named == {"ph"}
    assert prior == prior_copy


def test_a_refused_algorithm_reaches_the_reply_as_the_llm_gave_it(state):
    state.parser.validate_workflow({"services": ["dock"], "parameters": {"protein_id": "6lu7"}})

    parsed, named = chat.parse_message(_updates({"docking_algorithm": "gnina"}), "use gnina",
                                       state.parser.parsed_workflow, change_command=True)
    chat.apply_parsed_message(state, parsed, named)

    assert "'gnina' is not recognised" in state.messages[-1]["content"]


def test_a_change_the_llm_cannot_read_reaches_the_reply(state):
    from services.llm_orchestrator.llm_base import LLMTransportError
    from services.llm_orchestrator.llm_fake import FakeLLMClient

    prior = {"services": ["dock"], "parameters": {"protein_id": "6lu7"}}
    try:
        chat.parse_message(FakeLLMClient([LLMTransportError("the provider is down")]), "set pH to 6", prior,
                           change_command=True)
    except Exception as exc:  # the drawer's boundary
        chat.parse_failed(state, exc)

    assert "the provider is down" in state.messages[-1]["content"]


def test_only_an_update_command_during_an_active_job_reads_a_change(state, tmp_path):
    update = {"intent": "update_parameters", "name": None}
    assert not chat.reads_a_change(state, update)

    state.interactive_session.activate("job", WorkflowStateManager(tmp_path / "job"))

    assert chat.reads_a_change(state, update)
    assert not chat.reads_a_change(state, {"intent": "rerun_steps", "name": None})
    assert not chat.reads_a_change(state, None)
