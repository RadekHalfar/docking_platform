"""What a chat message means: the one Intent recognition both front ends call.

An Intent is ``{"intent": <name>, "name": <argument or None>}``, plus ``scope`` for
``save_results`` (the classifier adds it to every Intent) and ``rerun`` for
``set_docking_algorithm``. :func:`recognize_intent` decides it
in two tiers: the deterministic rules (:func:`deterministic_intent`, regexes in a fixed order),
then, during an active Job and only when no rule matches, the LLM classifier
(:func:`classify_session_intent`). :func:`split_commands` cuts a chained command ("state and
help") into the messages to recognise one by one.

The CLI (``nlp_orchestrator.py``) and the GUI (``ui.core.chat``) both call these; each front end
decides only what it does with an Intent. The three ``detect_*`` functions are rules of the
deterministic tier; the GUI also uses :func:`detect_run_command` to tell a bare "run" (start the
docking) from a ``rerun_steps`` with arguments.
"""
import logging
import re
from collections import Counter
from typing import Any, Dict, List, Optional, TypedDict, cast

from common.docking_algorithm import normalize_docking_algorithm

from .intent_names import IntentName, SaveScope
from .llm_base import BaseLLMClient, LLMError
from .llm_policy import policy
from .workflow_llm_parser import classify_intent_with_llm, extract_json_object

__all__ = [
    "Intent",
    "IntentName",
    "SaveScope",
    "asks_for_a_chain",
    "recognize_intent",
    "split_commands",
    "deterministic_intent",
    "classify_session_intent",
    "split_command_sequence",
    "llm_split_command_sequence",
    "detect_protein_geometry_command",
    "detect_docking_algorithm_command",
    "detect_run_command",
]

logger = logging.getLogger(__name__)


class _IntentKeys(TypedDict):
    intent: IntentName
    name: Optional[str]


class Intent(_IntentKeys, total=False):
    """What a message means. ``scope`` (save_results: docking, visualization or all) is set by
    the rules only for save_results and by the LLM classifier for every Intent it returns
    (``all`` unless it read another); ``rerun`` (set_docking_algorithm: redock after switching) is
    present only for that."""

    scope: SaveScope
    rerun: bool


_NEW_REQUEST = re.compile(r"^new\s+\S", re.IGNORECASE)
_THEN = re.compile(r"\bthen\b", re.IGNORECASE)

# A save prefix that names a scope; any other save prefix saves everything.
_SAVE_SCOPES = {
    "save visualization": SaveScope.VISUALIZATION,
    "save viz": SaveScope.VISUALIZATION,
    "save docking": SaveScope.DOCKING,
}

_SAVE_PREFIXES = (
    "save results",
    "save docking",
    "save visualization",
    "save viz",
    "save as",
)


# "set box center as protein center" / "use protein center" / "center the
# box on the protein" -- deliberately requires the word "protein" near
# "center" rather than matching "center" alone, since "set center to
# 10,20,30" must keep going to update_parameters.
_PROTEIN_CENTER_RE = re.compile(
    r"\bprotein\s+center\b"
    r"|\bcenter\b(?:\s+\S+){0,4}\s+protein\b",
    re.IGNORECASE,
)

# "look across all protein" / "cover the whole protein" / "whole protein
# box" / "box size for the entire protein". Anchored to end-of-string
# (allowing only trailing "box"/punctuation) rather than a bare .search()
# match: an unanchored match would hit "cover the whole protein
# pocket"/"...active site", silently swapping a user's targeted box-resize request for a full-protein blind-docking box.
# Requiring "protein" to end the phrase (mod "box"/punctuation) keeps the
# intended cases matching while rejecting phrases that qualify "protein"
# with something more specific than the whole structure.
_WHOLE_PROTEIN_BOX_RE = re.compile(
    r"\b(?:look(?:s|ing)?\s+across|cover(?:s|ing)?|encompass(?:es|ing)?|span(?:s|ning)?)\s+"
    r"(?:the\s+|all\s+)?(?:whole\s+|entire\s+)?protein(?:\s+box)?[\s.!?]*$"
    r"|\b(?:whole|entire|all)\s+protein\s+box[\s.!?]*$"
    r"|\bbox\b.{0,40}?\b(?:whole|entire)\s+protein(?:\s+box)?[\s.!?]*$",
    re.IGNORECASE,
)


def detect_protein_geometry_command(text: str) -> Optional[str]:
    """Detect a chat command asking to auto-fill the docking box from the
    loaded protein's own bounding-box geometry (see
    :func:`common.pdb_geometry.compute_protein_center_and_box`).

    Pure regex, no LLM call -- deliberately deterministic, matching this
    codebase's existing rule that `center`/`box_size` are never guessed by
    the LLM. Returns ``"center"``, ``"box_size"``, or ``None`` (no match,
    caller should fall through to its normal parsing path).
    """
    if _PROTEIN_CENTER_RE.search(text):
        return "center"
    if _WHOLE_PROTEIN_BOX_RE.search(text):
        return "box_size"
    return None


# "use vina" / "switch to PSO" / "set docking_algorithm = vina" / "dock with
# vina". Anchored over the whole command (only "the", a trailing
# "algorithm"/"search"/"mode" and punctuation may surround the algorithm), so
# "dock 6lu7 with ATP" or "dock with vina and visualize" never match -- the
# former must stay a rerun, the latter a longer request.
_ALGORITHM_TERM = (
    r"(?P<alg>autodock[\s_-]+vina"
    r"|vina(?:\s*\(\s*monte[\s_-]+carlo\s*\)|[\s_-]+monte[\s_-]+carlo)?"
    r"|monte[\s_-]+carlo"
    r"|moldina(?:\s*\(\s*pso\s*\)|[\s_-]+pso)?"
    r"|pso)"
    r"(?:\s+(?:algorithm|search|mode))?[\s.!]*$"
)
_ALGORITHM_KEY_SEP = r"(?:\s+(?:to|as)\s+|\s*[=:]\s*|\s+)(?:the\s+)?"
_DOCK_WITH_ALGORITHM_RE = re.compile(
    r"^(?:please\s+)?(?:re[\s-]?dock|dock|re[\s-]?run|run|execute)"
    r"(?:\s+(?:it|docking))?(?:\s+again)?\s+(?:with|using)\s+(?:the\s+)?" + _ALGORITHM_TERM,
    re.IGNORECASE,
)
_SET_ALGORITHM_RE = re.compile(
    r"^(?:please\s+)?(?:"
    r"(?:use|switch\s+to|change\s+to)\s+(?:the\s+)?"
    r"|(?:(?:set|change|switch|use)\s+(?:the\s+)?)?(?:docking[\s_]+)?algorithm" + _ALGORITHM_KEY_SEP +
    r")" + _ALGORITHM_TERM,
    re.IGNORECASE,
)


def detect_docking_algorithm_command(text: str) -> Optional[Dict[str, Any]]:
    """Detect a chat command that switches the docking algorithm.

    Pure regex, no LLM call, like :func:`detect_protein_geometry_command`.
    Returns ``{"algorithm": "moldina"|"vina", "rerun": bool}`` -- *rerun* is
    True for "dock/rerun/run with <algorithm>", which also asks to redock --
    or ``None`` (no match; the caller falls through to its normal parsing).
    An unrecognised name ("use gnina") is not a match, so it reaches the
    LLM parameter extraction, whose output is validated.
    """
    stripped = text.strip()
    rerun = True
    match = _DOCK_WITH_ALGORITHM_RE.match(stripped)
    if match is None:
        rerun = False
        match = _SET_ALGORITHM_RE.match(stripped)
    if match is None:
        return None
    algorithm = normalize_docking_algorithm(match.group("alg"))
    if algorithm is None:
        return None
    return {"algorithm": algorithm, "rerun": rerun}


# "run" / "start docking" / "redock it again" / "go ahead" -- the GUI chat's
# Run Docking. Anchored over the whole message, and only filler
# words may follow the verb, so a request that names anything ("dock ATP
# into 6lu7", "run 6lu7", "start a new session") never matches and still
# fills the form.
_RUN_COMMAND_RE = re.compile(
    r"^(?:(?:please|ok(?:ay)?|now|so)[\s,]+)*"
    r"(?:re[\s-]?run|run|re[\s-]?dock|dock|start|launch|execute|go(?:\s+ahead)?)"
    r"(?:\s+(?:it|the|docking|job|workflow|session|again|now|please))*"
    r"[\s.!]*$",
    re.IGNORECASE,
)


def detect_run_command(text: str) -> bool:
    """Whether *text* is a bare "start docking" command (the GUI chat's
    Run Docking): one of the ``rerun_steps`` rules of :func:`deterministic_intent`.
    The GUI also asks it to tell a bare run (start the docking) from a
    ``rerun_steps`` that names something ("run 6lu7": parse it). Pure regex."""
    return _RUN_COMMAND_RE.match(text.strip()) is not None


def deterministic_intent(text: str) -> Optional[Intent]:
    """Return an intent result dict if *text* matches an unambiguous pattern, else None."""
    t = text.strip().lower()

    if t in ("state", "status", "show state", "show status"):
        return {"intent": IntentName.SHOW_STATE, "name": None}

    if t in ("history", "show history", "revisions", "list revisions", "log"):
        return {"intent": IntentName.SHOW_HISTORY, "name": None}

    if t in ("end", "quit", "exit", "q", "end session", "quit session", "exit session"):
        return {"intent": IntentName.END_SESSION, "name": None}

    if t in ("help", "h", "?"):
        return {"intent": IntentName.HELP, "name": None}

    if re.match(r"^undo\b", t):
        # Only a number right after "undo" is the revision: taking the first
        # digit anywhere would make "undo the box change and set
        # exhaustiveness to 16" restore revision 16. Without one,
        # name is None and the caller asks which revision.
        match = re.match(r"^undo\s+(?:to\s+)?(?:rev(?:ision)?\s*)?#?(\d+)\s*$", t)
        return {"intent": IntentName.UNDO_REVISION, "name": match.group(1) if match else None}

    save_scope = next((scope for prefix, scope in _SAVE_SCOPES.items() if t.startswith(prefix)), None)
    if save_scope is not None or any(t.startswith(p) for p in _SAVE_PREFIXES):
        scope = save_scope or SaveScope.ALL
        match = re.search(r"\bas\s+(\S+)", text, re.IGNORECASE)
        return {"intent": IntentName.SAVE_RESULTS, "name": match.group(1) if match else None, "scope": scope}

    if _NEW_REQUEST.match(text):
        return {"intent": IntentName.NEW_WORKFLOW, "name": None}

    search_match = re.match(
        r"^(?:search|find|lookup)\s+(?:for\s+)?(?:a\s+)?(?:ligand\s+)?(?:named\s+)?(.+)$",
        text,
        re.IGNORECASE,
    )
    if search_match:
        query = search_match.group(1).strip()
        return {"intent": IntentName.SEARCH_LIGAND, "name": query or None}

    # Before the rerun prefix ("dock with vina" switches, then redocks) and
    # the generic update prefix ("use vina", "set docking_algorithm vina").
    algorithm_command = detect_docking_algorithm_command(text)
    if algorithm_command is not None:
        return {
            "intent": IntentName.SET_DOCKING_ALGORITHM,
            "name": algorithm_command["algorithm"],
            "rerun": algorithm_command["rerun"],
        }

    # A bare "start docking" / "go ahead" / "redock it" (the GUI's Run Docking) is a rerun too.
    if re.match(r"^(rerun|run|dock|execute)\b", t) or detect_run_command(text):
        return {"intent": IntentName.RERUN_STEPS, "name": None}

    # Must run before the generic update_parameters prefix match below --
    # "set up box center as protein center" and "use protein center" both
    # start with a word that prefix matches on.
    #
    # Revisit (docs/plan.md, Future Work "Box-centring commands"): unlike every other intent
    # here, set_protein_geometry has no LLM-classifier fallback, so a paraphrase
    # outside these two regexes falls through to update_parameters. Fix: add the
    # LLM-classifier fallback the other intents have. Trigger: real use shows a
    # common phrasing the regexes miss.
    geometry_target = detect_protein_geometry_command(text)
    if geometry_target is not None:
        return {"intent": IntentName.SET_PROTEIN_GEOMETRY, "name": geometry_target}

    # Common parameter-update prefixes — avoid LLM intent classification.
    if re.match(r"^(change|set|use|update|switch)\s+", t):
        return {"intent": IntentName.UPDATE_PARAMETERS, "name": None}

    return None


_CHAIN_BOUNDARY_RE = re.compile(r"\s+(?:and\s+then|then|and)\s+", re.IGNORECASE)


def split_command_sequence(text: str) -> List[str]:
    """Split *text* into ordered command segments at conjunction boundaries.

    A boundary (``" and "``, ``" then "``, ``" and then "``) is only accepted
    when the text immediately following it independently matches
    :func:`deterministic_intent` — i.e. looks like the start of its own
    complete command. This keeps a single compound command like
    ``"set center 5,6,7 and box 20,20,20"`` (whose tail ``"box 20,20,20"``
    matches no known command prefix) from being incorrectly split, while
    still splitting ``"change ligand to HEM and rerun docking"`` (whose tail
    ``"rerun docking"`` matches ``rerun_steps``).

    Returns ``[text.strip()]`` unchanged when no valid boundary is found —
    callers use ``len(result) == 1`` to detect "no chain detected".
    """
    stripped = text.strip()
    segments: List[str] = []
    head = 0
    found_cut = False

    for match in _CHAIN_BOUNDARY_RE.finditer(stripped):
        tail = stripped[match.end():].strip()
        if not tail or deterministic_intent(tail) is None:
            continue
        segment = stripped[head:match.start()].strip()
        if not segment:
            continue
        segments.append(segment)
        head = match.end()
        found_cut = True

    if not found_cut:
        return [stripped]

    tail = stripped[head:].strip()
    if tail:
        segments.append(tail)
    return segments


_SEGMENT_SPLIT_SYSTEM = (
    "You split one user input into an ordered list of separate, complete "
    "follow-up commands for an active molecular docking session, when it "
    "genuinely contains more than one command chained together (for example "
    "with 'and' or 'then'). Each command must be a complete, standalone "
    "instruction someone could type on its own, using words from the "
    "original input only:\n"
    "- new_workflow, search_ligand, update_parameters, "
    "rerun_steps, show_state, show_history, undo_revision, save_results, "
    "end_session, help\n\n"
    'Return JSON only with this exact shape: {"segments": ["<command 1>", "<command 2>", ...]}. '
    "If the input is really just one command, return it unchanged as the only element. "
    "Never invent words that are not in the original input. "
    "Never include markdown, explanations, or code fences."
)


# A leading "." is kept before a digit: ".5" is another number than "5".
_OUTER_PUNCTUATION_RE = re.compile(r"""^(?:[!?:"'“”‘’]|\.(?!\d))+|[.!?:"'“”‘’]+$""")


def _command_words(text: str) -> Counter[str]:
    """How often each word of *text* occurs, without letter case, commas,
    semicolons, outer punctuation and the connectors "and" and "then"."""
    words = (_OUTER_PUNCTUATION_RE.sub("", word) for word in re.sub("[,;]", " ", text).casefold().split())
    return Counter(word for word in words if word not in ("", "and", "then"))


def llm_split_command_sequence(llm_client: BaseLLMClient, text: str) -> List[str]:
    """Ask the LLM to split *text* into ordered plain-text command segments.

    Used only as a second attempt after :func:`split_command_sequence` finds
    no valid boundary. Every proposed segment is a plain natural-language
    command string (not a pre-resolved intent/parameter object) so it can
    re-enter the normal :func:`classify_session_intent` /
    ``extract_updates_from_command_with_llm`` pipeline unchanged, exactly like
    a deterministically-split segment would.

    Returns ``[text]`` unchanged on any failure to produce a validated,
    multi-segment split: malformed/missing JSON, fewer than two segments, a
    segment that classifies to ``"unknown"``, segments that drop, repeat or
    invent a word of the original input, or an LLM/network error.
    """
    stripped = text.strip()
    prompt = f"Split this session command if it contains more than one command:\n\n{stripped}"
    try:
        raw = llm_client.generate(prompt, system=_SEGMENT_SPLIT_SYSTEM, temperature=policy().temperature)
    except LLMError as exc:
        logger.warning("LLM command-sequence split failed for %r: %s", stripped, exc)
        return [stripped]

    payload = extract_json_object(raw, "segments")
    if not payload:
        return [stripped]

    segments = payload.get("segments")
    if not isinstance(segments, list) or len(segments) < 2:
        return [stripped]

    cleaned: List[str] = []
    for segment in segments:
        if not isinstance(segment, str) or not segment.strip():
            return [stripped]
        cleaned.append(segment.strip())

    # Anti-hallucination check: the segments run, so they may hold only what
    # the user wrote.
    if _command_words(" ".join(cleaned)) != _command_words(stripped):
        return [stripped]

    for segment in cleaned:
        if classify_session_intent(llm_client, segment)["intent"] == "unknown":
            return [stripped]

    return cleaned


def classify_session_intent(
    llm_client: BaseLLMClient,
    user_input: str,
) -> Intent:
    """Classify a follow-up command inside an active interactive session.

    Runs deterministic pattern matching first; falls back to the LLM classifier
    (:func:`~services.llm_orchestrator.workflow_llm_parser.classify_intent_with_llm`) for the rest.

    Returns ``{"intent": str, "name": Optional[str]}`` where *name* carries
    the save-bundle name (save_results) or revision number (undo_revision) when present.
    """
    det = deterministic_intent(user_input)
    if det is not None:
        return det
    return cast(Intent, classify_intent_with_llm(llm_client, user_input))


def recognize_intent(text: str, *, llm_client: Optional[BaseLLMClient], job_active: bool) -> Optional[Intent]:
    """The Intent of *text*, or None when nothing recognises it.

    With no active Job, or no *llm_client*, the deterministic tier alone. During a Job the
    classifier answers what no rule matches (one LLM call); its failure is ``unknown``."""
    if job_active and llm_client is not None:
        return classify_session_intent(llm_client, text)
    return deterministic_intent(text)


def asks_for_a_chain(text: str, *, job_active: bool) -> bool:
    """Whether *text* says "then" where it may chain commands: during an active Job, and not in a
    ``new <request>`` (one natural-language request)."""
    stripped = text.strip()
    return job_active and not _NEW_REQUEST.match(stripped) and bool(_THEN.search(stripped))


def split_commands(text: str, *, llm_client: Optional[BaseLLMClient], job_active: bool) -> List[str]:
    """*text* cut into the commands it chains, in order; ``[text]`` when it is one.

    Only during an active Job, and never for ``new <request>`` (one natural-language request). The
    deterministic cut comes first; when it finds none and the text says "then"
    (:func:`asks_for_a_chain`), the LLM is asked (bare "and" is too common in single commands to
    spend a call on)."""
    stripped = text.strip()
    if not job_active or _NEW_REQUEST.match(stripped):
        return [stripped]
    segments = split_command_sequence(stripped)
    if len(segments) == 1 and llm_client is not None and asks_for_a_chain(stripped, job_active=job_active):
        segments = llm_split_command_sequence(llm_client, stripped)
    return segments
