"""The chat: session commands and the LLM parameter parse.

What a message means (its Intent) is decided by
``services.llm_orchestrator.intent``, the same decision the CLI makes:
:func:`recognize` asks it, with the classifier tier during an active Job.
:func:`submit` posts the user's message and acts on the Intents the GUI has
a handler for (geometry, algorithm, a bare ``run``, ``show history`` /
``undo``, ``save ... as``); any other message the LLM parses. A run command
does what a Run Docking click does, through the GUI's *run_docking*.
:func:`recognize` may call the LLM, so the GUI runs it off its event loop
and hands the Intent to :func:`submit`.

The LLM path is split so the GUI runs only the slow part off its event
loop: :func:`parse_message` makes the LLM call and touches no state;
:func:`apply_parsed_message` then applies the result to the state, unless
the session changed meanwhile (:func:`parse_context`); any failure is
:func:`parse_failed`'s reply. The parse functions are passed in, like the
bridge class in ``run_control``, so tests can swap them.

Two commands do slow file work: a geometry command reads the receptor, and
``save ... as`` copies the results into a bundle (tens of seconds for a
real session on a Docker Desktop bind mount). The GUI
passes *run_save* and *apply_geometry* to :func:`submit` to run those off
its event loop (``apply_geometry`` defaults to the inline read).
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Optional

from common.docking_algorithm import docking_algorithm_label, normalize_docking_algorithm
from services.llm_orchestrator import LLMError, LLMReplyError, workflow_llm_parser
from services.llm_orchestrator.intent import Intent, detect_run_command, recognize_intent
from services.llm_orchestrator.run_sources import SourceError, replace_sources
from ui.core import box_picker, sessions
from ui.core.form import apply_parsed_params, follow_named_source, selected_docking_algorithm
from ui.core.state import reply
from ui.job_history import code_span, plain_text

logger = logging.getLogger(__name__)

# Starts the box picker's receptor prep: () -> (started, message, severity).
StartPrep = Callable[[], tuple]
# Runs a ``save ... as`` command: (intent) -> None; it posts its own reply.
RunSave = Callable[[dict], None]
# Does what a Run Docking click does: () -> None; it posts its own reply.
RunDocking = Callable[[], None]

# The reply when no LLM is set up (provider "none", the default):
# the commands above still work, only free text needs the LLM.
NO_LLM_REPLY = (
    "Chat needs an LLM to read that. Open **Settings** (the gear icon, top "
    "right) to pick one: a cloud provider with an API key, or a local Ollama. "
    "Commands such as **run**, **use vina**, **history** and "
    "`save results as <name>` work without one."
)

STALE_PARSE_REPLY = (
    "The active Job changed while I was reading that message, so I didn't "
    "apply it — please send it again."
)


# The geometry commands' targets (the Intent's name).
_GEOMETRY_TARGETS = ("center", "box_size")
# submit()'s *intent* when the caller recognised none itself.
_RECOGNISE = object()


def recognize(state, message: str) -> Optional[Intent]:
    """The Intent of *message* (``services.llm_orchestrator.intent``), or None.

    During an active Job a message no rule matches costs one LLM classifier
    call: blocking; reads and writes no GUI state, so it may run on a worker
    thread, as :func:`parse_message` does."""
    return recognize_intent(message, llm_client=state.llm_client,
                            job_active=state.interactive_session.has_active_job())


def submit(
    state,
    message: str,
    output_base: Path,
    bridge_factory: Callable,
    *,
    run_save: RunSave,
    run_docking: RunDocking,
    apply_geometry: box_picker.ApplyGeometry = box_picker.apply_protein_geometry,
    intent: Any = _RECOGNISE,
    context: Optional[tuple] = None,
) -> bool:
    """Post the user's *message* and act on its Intent if the GUI has a
    handler for it, or answer with :data:`NO_LLM_REPLY` when no LLM is set
    up. Returns False otherwise -- the caller then has the LLM parse it
    (:func:`parse_message`).

    *intent* is what :func:`recognize` gave for *message* (recognised here
    when not given); with *context* (:func:`parse_context` taken before
    recognising), a session that changed meanwhile gets the stale reply
    instead. *run_save* runs a ``save ... as`` and *run_docking* a run
    command (each posts its own reply); *apply_geometry* replaces the inline
    geometry read (see the module docstring)."""
    state.messages.append({"role": "user", "content": message})
    if context is not None and _context_changed(context, parse_context(state)):
        reply(state, STALE_PARSE_REPLY)
        return True
    if intent is _RECOGNISE:
        intent = recognize(state, message)
    if intent is not None and _act_on(state, intent, message, output_base, bridge_factory,
                                      run_save=run_save, run_docking=run_docking, apply_geometry=apply_geometry):
        return True
    if state.llm_client is None:
        reply(state, NO_LLM_REPLY)
        return True
    return False


def _act_on(state, intent: Intent, message: str, output_base: Path, bridge_factory: Callable, *,
            run_save: RunSave, run_docking: RunDocking, apply_geometry: box_picker.ApplyGeometry) -> bool:
    """Act on *intent* if the GUI has a handler for it; False if not. A name
    the GUI does not know (a classifier's reply may hold any) is no command."""
    kind, name = intent["intent"], intent.get("name")
    if kind in ("show_history", "undo_revision"):
        reply(state, sessions.history_chat_reply(state, intent))
        return True
    if kind == "save_results":
        run_save(intent)
        return True
    if kind == "set_protein_geometry" and name in _GEOMETRY_TARGETS:
        protein_geometry_command(
            state, name, output_base,
            lambda: box_picker.start_box_picker_prep(state, output_base, bridge_factory),
            apply_geometry=apply_geometry,
        )
        return True
    algorithm = normalize_docking_algorithm(name) if kind == "set_docking_algorithm" and name else None
    if algorithm is not None:
        rerun = bool(intent.get("rerun"))
        docking_algorithm_command(state, algorithm, run=rerun)
        if rerun:
            run_docking()
        return True
    # A bare "run" starts the docking; "run 6lu7" names what to run, so the
    # LLM parse fills the form from it.
    if kind == "rerun_steps" and detect_run_command(message):
        run_docking()
        return True
    return False


def protein_geometry_command(
    state,
    target: str,
    output_base: Path,
    start_prep: StartPrep,
    *,
    apply_geometry: box_picker.ApplyGeometry = box_picker.apply_protein_geometry,
) -> None:
    """Compute center/box_size from the loaded protein's bounding box and
    apply it, in response to a "set box center as protein center" / "look
    across all protein" chat command -- see
    ``detect_protein_geometry_command()``.

    If no protein has been fetched/prepared yet but the form already has
    enough to do that (a protein source is set), this kicks off the same
    background get_input_files+prepare_protein job "Load receptor for box
    picking" uses, via *start_prep* (normally
    :func:`ui.core.box_picker.start_box_picker_prep`), and queues *target*
    in ``state.pending_geometry_targets`` --
    :func:`ui.core.box_picker.process_box_picker_bridge` applies them once
    that job completes -- instead of failing outright. This is what makes
    the geometry commands usable on a first message, before any button has
    been clicked.
    """
    prep = state.box_picker_bridge
    if prep is not None and prep.is_running():
        # The receptor is on its way (the button, or an earlier command):
        # wait for it rather than start a second prep job, which would
        # replace this bridge and orphan its result. Checked before
        # find_receptor_pdb(): starting the prep cleared the picker's
        # receptor, so that would fall back to the session's last prepared
        # protein, which may not be the one being prepared now.
        _queue_geometry_target(state, target)
        reply(state, "I'm still preparing the protein — I'll set this once it's ready.")
        return

    receptor_path = box_picker.find_receptor_pdb(state, output_base)
    if receptor_path is not None:
        apply_geometry(state, receptor_path, target)
        return

    started, message, _severity = start_prep()
    if started:
        _queue_geometry_target(state, target)
        reply(
            state,
            "I don't have the protein ready yet — fetching and "
            "preparing it now, then I'll set this.",
        )
    else:
        reply(state, message)


def _queue_geometry_target(state, target: str) -> None:
    """Add *target* to the commands waiting for the receptor, in order and
    once each: "center" then "whole protein" sets both, not just the last."""
    queued = state.pending_geometry_targets or ()
    state.pending_geometry_targets = tuple(dict.fromkeys((*queued, target)))


def docking_algorithm_command(state, algorithm: str, *, run: bool = False) -> None:
    """Apply a "use vina" / "dock with moldina" chat command. With *run*
    ("dock with ..."), :func:`submit` then runs, as the CLI does, so the
    reply carries no Run Docking hint. An algorithm the form already
    selects is said to be so (the run then plans only what is pending)."""
    label = docking_algorithm_label(algorithm)
    if selected_docking_algorithm(state) == algorithm:
        reply(state, f"Docking algorithm is already **{label}**.")
        return
    apply_parsed_params(state, {"docking_algorithm": algorithm})
    if run:
        hint = ""
    elif state.interactive_session.has_active_job():
        hint = " Say **redock** or click **Run Docking** to redock with it (docking and visualization only)."
    else:
        hint = " It will be used when you start docking."
    reply(state, f"Docking algorithm set to **{label}**.{hint}")


def parse_message(
    llm_client,
    message: str,
    prior_workflow: dict | None,
    *,
    parse_workflow: Optional[Callable] = None,
    parse_followup: Optional[Callable] = None,
    change_command: bool = False,
) -> tuple[dict, set]:
    """The LLM call: parse *message* into ``(parsed, named)`` -- the
    workflow, and the parameter names this message itself gave.

    With a *prior_workflow* (the parser's last result) it is a follow-up:
    only the delta is asked for and merged onto it, a source in it replacing
    the one it contradicts. Blocking; reads and
    writes no GUI state, so it may run on a worker thread. A GUI that does
    so takes :func:`parse_context` before the call and passes it to
    :func:`apply_parsed_message` after it. The parse functions default to
    ``workflow_llm_parser``'s, looked up at call time.

    A *change_command* (:func:`reads_a_change`) is read by the one reader of
    a Session command's Parameter change, ``read_change``, both front ends'
    reader; an algorithm it refuses is passed on as the LLM gave it, so
    :func:`apply_parsed_message` names it.
    """
    if change_command and prior_workflow and prior_workflow.get("parameters"):
        change = workflow_llm_parser.read_change(message, llm=llm_client, current=prior_workflow["parameters"])
        delta = {**change.updates, **change.refused}
        parameters = replace_sources(prior_workflow["parameters"], delta)
        return {"services": list(prior_workflow.get("services", [])), "parameters": parameters}, set(delta)
    if prior_workflow and prior_workflow.get("parameters"):
        delta = (parse_followup or workflow_llm_parser.parse_followup_with_llm)(
            llm_client,
            message,
            current_parameters=prior_workflow["parameters"],
            current_services=prior_workflow.get("services", []),
        )
        services = list(dict.fromkeys(
            prior_workflow.get("services", []) + delta.get("services_add", [])
        ))
        parameters = replace_sources(prior_workflow["parameters"], delta.get("parameters", {}))
        return {"services": services, "parameters": parameters}, set(delta.get("parameters", {}))
    parsed = (parse_workflow or workflow_llm_parser.parse_workflow_with_llm)(llm_client, message)
    return parsed, set(parsed.get("parameters") or {})


def reads_a_change(state, intent: Optional[Intent]) -> bool:
    """Whether :func:`parse_message` reads *intent*'s message as a Session
    command's Parameter change: an ``update_parameters`` during an active
    Job."""
    return bool(intent and intent["intent"] == "update_parameters"
                and state.interactive_session.has_active_job())


def parse_context(state) -> tuple[Any, Any, Any]:
    """What a :func:`parse_message` result was built on: the parser's
    workflow (the follow-up's prior), the active interactive session, and
    the job it is on.

    A Load, ``undo``, Run Docking or New Session while the LLM call is in
    flight replaces one of these, and the result must not be applied then:
    it was merged onto the *old* prior, and validating it would overwrite
    the new session's parser state and form.
    The job id is compared by value: a Load re-activates the same session
    object, and keeps the parser's workflow when the loaded job has no
    saved parameters.
    """
    return state.parser.parsed_workflow, state.interactive_session, state.job_id


def _context_changed(before: tuple, now: tuple) -> bool:
    (workflow, session, job_id), (workflow_now, session_now, job_id_now) = before, now
    return workflow is not workflow_now or session is not session_now or job_id != job_id_now


def context_changed(before: tuple, state) -> bool:
    """Whether what a slow command started on (:func:`parse_context`) is still
    in play, for a caller that reads off the event loop and applies the result
    afterwards (the GUI's geometry read)."""
    return _context_changed(before, parse_context(state))


def _triple(value) -> bool:
    """Whether a box value is the three the reply reads: the parser's shape
    check allows a shorter list, and names it in ``missing_required``."""
    return isinstance(value, (list, tuple)) and len(value) == 3


def apply_parsed_message(state, parsed: dict, named: set, *, context: Optional[tuple] = None) -> None:
    """Validate a :func:`parse_message` result, apply the parameters the
    message named to the form, and post the "Got it!" reply.

    With *context* (:func:`parse_context` taken before the LLM call), a
    result whose session has changed since is not applied; the reply says
    so instead."""
    if context is not None and _context_changed(context, parse_context(state)):
        reply(state, STALE_PARSE_REPLY)
        return
    validated = state.parser.validate_workflow(parsed)
    # Only what this message named reaches the form. validate_workflow()
    # fills every default (and the prior turn's values ride along in a
    # follow-up merge): applying those would reset the user's own
    # edits -- algorithm, CPUs per ligand, Exhaustiveness, pH -- on
    # every message.
    p = validated["parameters"]
    missing = validated.get("missing_required", [])
    unknown_algorithm = None
    if "docking_algorithm" in missing:
        # Unrecognised (the LLM's own word for it): the selector keeps
        # its choice, and the parser does too, or the bad name would
        # ride along into every later follow-up merge and be asked
        # about again on each one.
        unknown_algorithm = p["docking_algorithm"]
        p["docking_algorithm"] = selected_docking_algorithm(state)
        missing.remove("docking_algorithm")
        named.discard("docking_algorithm")
    # A value the parser named as missing is malformed (a box of two numbers,
    # say): applying it would change the form and the Parameters for a message
    # the reply then asks the user to complete.
    applied = {k: v for k, v in p.items() if k in named and k not in missing}
    apply_parsed_params(state, applied)
    switched = follow_named_source(state, named)

    lines = ["Got it! Here's what I extracted:"]
    if p.get("protein_id"):
        lines.append(f"- Protein: **{plain_text(str(p['protein_id']))}**")
    if p.get("ligand_ids"):
        lines.append(f"- Ligands: **{', '.join(plain_text(str(i)) for i in p['ligand_ids'])}**")
    if p.get("ligand_folder"):
        lines.append(f"- Ligand folder: {code_span(str(p['ligand_folder']))}")
    # The box elements are echoed as they came: the shape check requires a
    # list of three, not that each is a number, so they go in as text.
    if _triple(p.get("center")):
        c = [plain_text(str(v)) for v in p["center"]]
        lines.append(f"- Center: ({c[0]}, {c[1]}, {c[2]})")
    if _triple(p.get("box_size")):
        b = [plain_text(str(v)) for v in p["box_size"]]
        lines.append(f"- Box size: ({b[0]}, {b[1]}, {b[2]})")
    if "docking_algorithm" in named:
        lines.append(f"- Algorithm: **{docking_algorithm_label(p['docking_algorithm'])}**")
    if unknown_algorithm is not None:
        lines.append(
            f"- Docking algorithm '{plain_text(str(unknown_algorithm))}' is not recognised, so "
            f"{docking_algorithm_label(p['docking_algorithm'])} stays selected. "
            "Use Moldina (PSO) or Vina (Monte Carlo)."
        )
    if switched:
        lines.append(f"\n{switched}")
    if missing:
        lines.append(f"\nStill needed: **{', '.join(missing)}** — please fill them in.")
    elif state.interactive_session.has_active_job():
        lines.append("\nSay **redock** or click **Run Docking** to redock.")
    else:
        lines.append("\nSay **run** or click **Run Docking** to start.")

    reply(state, "\n".join(lines))


def parse_failed(state, exc: Exception) -> None:
    """The reply to any failure of the LLM parse: the GUI's boundary for it.

    What the provider (LLMError) or its model (LLMReplyError) got wrong, and
    sources that cannot be docked together (SourceError), are logged as one
    line; anything else may be a programming error and is logged with its
    traceback."""
    if isinstance(exc, (LLMError, LLMReplyError, SourceError)):
        logger.warning("parsing a chat message failed: %s", exc)
    else:
        logger.warning("parsing a chat message failed", exc_info=exc)
    reply(state, f"Sorry, I couldn't parse that: {plain_text(str(exc))}")
