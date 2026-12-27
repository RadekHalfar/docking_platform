"""
Provider-neutral workflow parsing using an LLM client interface.
"""
import json
import logging
import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional

from common.docking_algorithm import normalize_docking_algorithm
from common.docking_bounds import load_bounds

from .box_numbers import keep_typed_boxes
from .intent_names import IntentName, SaveScope
from .llm_base import BaseLLMClient, LLMError
from .llm_policy import policy
from .request_copies import read_copies
from .workflow_definition import (
    PARAMETERS,
    WORKFLOW_STEPS,
    Shape,
    llm_settable_text,
    request_prompt_parameters,
    scalar_settable_text,
)
from .workflow_parser import WorkflowParser

logger = logging.getLogger(__name__)


class LLMReplyError(ValueError):
    """An LLM's reply that cannot be read as a request: *field* names the
    part of the wrong shape (None: the reply holds no JSON at all).

    Not an LLMError, which means the provider failed and makes callers fall
    back; here it answered, and the answer is no use."""

    def __init__(self, message: str, field: Optional[str] = None) -> None:
        super().__init__(message)
        self.field = field


_SYSTEM_PROMPT_TEMPLATE = """You are a molecular docking workflow parser. Extract structured information from user requests.

Extract the following:
1. Services needed (choose from: get_input_files, prepare_ligands, prepare_protein, dock, visualize)
   - Always include "get_input_files" if protein/ligand IDs or a ligand_folder are mentioned
   - Always include "prepare_ligands" and "prepare_protein" if preparing or docking
   - Always include "dock" if docking is requested
   - Include "visualize" if user mentions ANY of these keywords: visualize, visualization, visualise, visualisation, view, render, rendering, image, picture, photo, show results, create visualization, display, see results, generate image

2. Parameters:
{PARAMETER_LINES}
   - ligand_folder (path to a local directory of ligand files — ONLY set this when the user
     explicitly names a folder/directory of ligands, e.g. "all ligands in /data/ligands" or
     "every ligand file in ./my_ligands". Copy the path EXACTLY as the user wrote it, including
     "./" or "/" prefixes — do not normalize, expand, or guess it. When ligand_folder is set,
     do NOT also set ligand_ids — omit ligand_ids entirely.)

CRITICAL RULE FOR LIGAND_IDS:
- If user says "two WWO ligands", you MUST output: ["WWO", "WWO"]
- If user says "three ATP molecules", you MUST output: ["ATP", "ATP", "ATP"]
- If user says "dock protein and two WWO ligands", you MUST output: ["WWO", "WWO"]
- The array must contain the EXACT number of copies specified by the user!

CRITICAL RULE FOR CO_DOCK:
- Set "co_dock": true when the user asks for copies of one ligand (a count above one, "two",
  "a pair of", "copies of", "2 X molecules"), or asks for ligands together, in one box, at once,
  or says co-dock. Every ligand of that request is then docked together, in one box.
- Set "co_dock": false for one ligand, for a list of different ligands with no word asking for
  them together, for "each on its own" or "separately", for screening, and for a ligand_folder
  (a folder is never co-docked).
- co_dock never changes ligand_ids: the copies are still written out, ["WWO", "WWO"].

Correct Examples:
User: "Dock 6lu7 with ATP" -> ligand_ids: ["ATP"], co_dock: false, services: ["get_input_files", "prepare_ligands", "prepare_protein", "dock"]
User: "Dock protein with two WWO ligands" -> ligand_ids: ["WWO", "WWO"], co_dock: true
User: "Dock 5ogo and two WWO ligands" -> ligand_ids: ["WWO", "WWO"], co_dock: true
User: "Use three NAD molecules" -> ligand_ids: ["NAD", "NAD", "NAD"], co_dock: true
User: "Dock with NAD and two WWO" -> ligand_ids: ["NAD", "WWO", "WWO"], co_dock: true
User: "Dock NAD and WWO together into 5ogo" -> ligand_ids: ["NAD", "WWO"], co_dock: true
User: "Dock NAD and WWO into 5ogo" -> ligand_ids: ["NAD", "WWO"], co_dock: false
User: "Screen NAD, WWO and FAD against 5ogo" -> ligand_ids: ["NAD", "WWO", "FAD"], co_dock: false
User: "Dock and create visualization" -> services: ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"]
User: "Dock with ATP and render image" -> services: ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"]
User: "Dock and show results" -> services: ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"]
User: "Dock protein 6lu7 against all ligands in /data/ligands" -> ligand_folder: "/data/ligands" (no ligand_ids)
User: "Dock 6lu7 with every ligand file in ./my_ligands" -> ligand_folder: "./my_ligands" (no ligand_ids)
User: "Dock 6lu7 with ATP using vina" -> ligand_ids: ["ATP"], docking_algorithm: "vina"

Wrong Examples (DO NOT DO THIS):
User: "Dock with two WWO ligands" -> ligand_ids: ["WWO"] WRONG! Should be ["WWO", "WWO"]
User: "Use three ATP" -> ligand_ids: ["ATP"] WRONG! Should be ["ATP", "ATP", "ATP"]
User: "Dock with two WWO ligands" -> co_dock: false WRONG! Copies are docked together: co_dock: true
User: "Dock 6lu7 with every ligand in /data/ligands together" -> co_dock: true WRONG! A folder is never co-docked: co_dock: false
User: "Dock against all ligands in /data/ligands" -> ligand_ids: ["all ligands in /data/ligands"] WRONG! Should be ligand_folder: "/data/ligands"

CRITICAL RULE FOR CENTER AND BOX_SIZE:
- NEVER guess, invent, or use a default value for "center" or "box_size".
- Only include them in "parameters" if the user EXPLICITLY stated the numeric values.
- If either is not explicitly stated: OMIT it from "parameters" and add it to "missing_required".

Example 1 — center and box_size both explicitly given by the user:
{
  "services": ["get_input_files", "prepare_ligands", "prepare_protein", "dock"],
  "parameters": {
    "protein_id": "5ogo",
    "ligand_ids": ["WWO", "WWO"],
    "co_dock": true,
    "center": [16.0, 9.0, 12.0],
    "box_size": [24.0, 28.0, 32.0]
  },
  "missing_required": []
}

Example 2 — center given but box_size NOT given (must be listed as missing):
{
  "services": ["get_input_files", "prepare_ligands", "prepare_protein", "dock"],
  "parameters": {
    "protein_id": "6lu7",
    "ligand_ids": ["ATP"],
    "center": [10.0, 20.0, 30.0]
  },
  "missing_required": ["box_size"]
}

Example 3 — box_size given but center NOT given (must be listed as missing; NEVER copy box_size numbers into center):
{
  "services": ["get_input_files", "prepare_ligands", "prepare_protein", "dock"],
  "parameters": {
    "protein_id": "6lu7",
    "ligand_ids": ["ATP"],
    "box_size": [1.0, 10.0, 1.0]
  },
  "missing_required": ["center"]
}

Omit "ligand_ids" and instead include "ligand_folder": "<path>" in "parameters" when the user
named a folder of ligands instead of individual ligand IDs.

Do not add explanations, only return the JSON."""

#: The request prompt: its parameter lines come from the parameter table.
SYSTEM_PROMPT = _SYSTEM_PROMPT_TEMPLATE.replace("{PARAMETER_LINES}", request_prompt_parameters())


def extract_json_object(raw: str, *keys: str) -> Optional[Dict[str, Any]]:
    """The JSON object in a reply that may hold other text, braces included:
    the first object with one of *keys*, else the first object, else None.
    An object inside one that never closes (a reply cut off) is not taken
    for the first object."""
    decoder = json.JSONDecoder()
    first: Optional[Dict[str, Any]] = None
    inside_unclosed = False
    start = (raw or "").find("{")
    while start != -1:
        try:
            found, end = decoder.raw_decode(raw, start)
        except RecursionError:
            break  # nested beyond any real reply, and so from every later brace
        except ValueError:
            end = start + 1
            # More braces open than close from here on: the object starting
            # here never ends, and every later one lies inside it.
            inside_unclosed = inside_unclosed or raw.count("{", start) > raw.count("}", start)
        else:
            if any(key in found for key in keys):
                return found
            if first is None and not inside_unclosed:
                first = found
        start = raw.find("{", end)
    return first


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_text_list(value: Any) -> bool:
    return isinstance(value, list) and all(_is_text(item) for item in value)


def _is_list(value: Any) -> bool:
    return isinstance(value, list)


def _is_number(value: Any) -> bool:
    """A number, or text that reads as one ("16", "6.5"); a word is not."""
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, str):
        try:
            float(value)
        except ValueError:
            return False
        return True
    return False


def _is_bool(value: Any) -> bool:
    return isinstance(value, bool)


def _is_mapping(value: Any) -> bool:
    return isinstance(value, dict)


_SHAPE_CHECKS: Dict[Shape, Callable[[Any], bool]] = {
    Shape.TEXT: _is_text,
    Shape.TEXT_LIST: _is_text_list,
    Shape.TRIPLE: _is_list,
    Shape.NUMBER: _is_number,
    Shape.BOOL: _is_bool,
    Shape.MAPPING: _is_mapping,
}

#: Each Parameter's shape check, from the parameter table.
_PARAMETER_SHAPES: Dict[str, Callable[[Any], bool]] = {
    name: _SHAPE_CHECKS[spec.shape] for name, spec in PARAMETERS.items()
}

#: The Parameters whose range is checked (``common/docking_bounds.json``). That check takes numbers
#: only; ``WorkflowParser`` reads ``cpu`` itself, text included.
_BOUNDED_PARAMETERS = frozenset(load_bounds().names())


def _number_from_text(value: Any) -> Any:
    """The number *value* writes out as text ("16" is 16, "6.5" is 6.5), whole when it is written
    whole. Anything else is returned as it is, text with no finite value ("nan") included: JSON
    has no such number."""
    if not isinstance(value, str):
        return value
    try:
        number = float(value)
    except ValueError:
        return value
    if not math.isfinite(number):
        return value
    try:
        return int(value)
    except ValueError:
        return number


def _well_shaped_parameters(parameters: Any) -> Dict[str, Any]:
    """*parameters* without the keys the parameter table does not hold and
    the values whose shape is wrong, as if the LLM had not given them, and
    with a bounded number the LLM wrote as text read as that number;
    whether a value is valid is WorkflowParser's concern. An invented key
    would otherwise be saved as a Revision and reach the Tool calls."""
    if not isinstance(parameters, dict):
        return {}
    kept: Dict[str, Any] = {}
    for key, value in parameters.items():
        shape = _PARAMETER_SHAPES.get(key)
        if shape is None:
            logger.info("Ignoring the LLM's %s: not a parameter", key)
        elif value is not None and shape(value):
            kept[key] = _number_from_text(value) if key in _BOUNDED_PARAMETERS else value
        else:
            logger.info("Ignoring the LLM's %s=%r: wrong shape", key, value)
    return kept


def _read_parameters(user_text: str, parameters: Any) -> Dict[str, Any]:
    """What a reader keeps of the LLM's *parameters* for the user's
    *user_text*: the well-shaped table keys, without a box whose numbers
    the user did not type (``box_numbers``)."""
    return keep_typed_boxes(user_text, _well_shaped_parameters(parameters))


def _known_steps(services: List[Any]) -> List[str]:
    return [service for service in services if service in WORKFLOW_STEPS]


# "show"/"see" ask for a picture only of results or poses, and "view"/"display"
# of anything but the session's own data; the object is one of the next four words.
_VISUALIZATION_RE = re.compile(
    r"\bvisuali[sz]"
    r"|\brender(?:s|ed|ing)?\b"
    r"|\b(?:image|picture|photo)s?\b"
    r"|\bcreate\s+vis"
    r"|\b(?:show|see)\b(?=\W*(?:\s+\S+){0,3}\s+\W*(?:results?|poses?)\b)"
    r"|\b(?:view|display)\b(?!\W*(?:\s+\S+){0,3}\s+\W*(?:parameters?|settings?|state|status|history)\b)",
    re.IGNORECASE,
)


def _add_visualize_if_mentioned(user_input: str, services: List[str]) -> List[str]:
    """Append 'visualize' to *services* if user_input mentions a visualization keyword."""
    if 'visualize' not in services and _VISUALIZATION_RE.search(user_input):
        logger.info("Adding 'visualize' service based on keyword detection in user input")
        services.append('visualize')
    return services


def parse_workflow_with_llm(llm_client: BaseLLMClient, user_input: str) -> Dict[str, Any]:
    """Parse natural language workflow request into structured format."""
    user_prompt = f"Parse this workflow request:\n\n{user_input}"
    response = llm_client.generate(user_prompt, system=SYSTEM_PROMPT, temperature=policy().temperature)

    parsed = extract_json_object(response, "services")
    if parsed is None:
        logger.error("No JSON found in the LLM reply (%d characters)", len(response or ""))
        raise LLMReplyError("No JSON found in LLM response")

    services = parsed.get("services")
    if not isinstance(services, list) or not all(isinstance(service, str) for service in services):
        raise LLMReplyError("The LLM's reply is unusable: 'services' is not a list of Steps", "services")
    known = _known_steps(services)
    if services and not known:
        raise LLMReplyError("The LLM's reply is unusable: 'services' names no known Step", "services")
    parameters = parsed.get("parameters", {})
    if not isinstance(parameters, dict):
        raise LLMReplyError("The LLM's reply is unusable: 'parameters' is not an object", "parameters")

    parsed["parameters"] = read_copies(user_input, _read_parameters(user_input, parameters))
    logger.info(f"LLM parsed services: {services}")
    logger.info(f"LLM parsed ligand_ids: {parsed['parameters'].get('ligand_ids', [])}")

    parsed["services"] = _add_visualize_if_mentioned(user_input, known)

    return parsed


_FOLLOWUP_SYSTEM_PROMPT_TEMPLATE = """You are continuing to build a molecular docking workflow across multiple chat turns. \
The user already gave you some parameters in earlier turns; now they send one more message that adds to, \
changes, or clarifies the workflow. Extract ONLY what this new message changes.

Return strict JSON with this exact shape:
{
  "services_add": [],
  "parameters": {}
}

Rules:
1. "services_add" lists any NEW services this message implies (from: get_input_files, prepare_ligands,
   prepare_protein, dock, visualize) that were not already active. Return [] if none.
2. For scalar fields ({SCALAR_FIELDS}):
   include a field in "parameters" ONLY if this message explicitly gives or changes that value. If the message
   does not mention a field, OMIT it entirely — do not guess, repeat, or invent a value. Omitted fields keep
   their previous value; you don't need to restate it. docking_algorithm is "moldina" (Moldina PSO) or
   "vina" (AutoDock Vina Monte Carlo).
3. For ligand_ids: you are given the CURRENT ligand list already collected. Interpret this message against
   that current list and return the COMPLETE resulting array (not just the newly added/removed part):
   - "add"/"also"/"another"/"one more"/"plus" -> extend the current list with the new ligand(s), preserving
     the ligands already present.
   - "change"/"set"/"use"/"switch to"/"instead" (without "add") -> REPLACE the current list entirely with
     the new one.
   - "remove"/"drop"/"take out" -> remove the specified number of matching entries from the current list.
   - Preserve exact multiplicity: "two ATP" means two entries, "three HEM" means three entries.
   - If ligands are not mentioned at all in this message, OMIT "ligand_ids" from "parameters".
4. co_dock (true/false) docks every ligand together in one box. Include "co_dock": true when this message
   asks for copies of a ligand ("two ATP", "one more ATP" making two) or for ligands together / in one box;
   include "co_dock": false when it asks to dock them separately or each on its own. Otherwise omit it.
   A folder of ligands is never co-docked.
5. Never invent, guess, or default center/box_size — only include them if explicit numeric [x, y, z] values
   are stated in this message.
6. Do not add explanations, only return the JSON.

Examples:

Current ligand_ids: ["ATP"]
Message: "can you add one atp ligand?"
Output: {"services_add": [], "parameters": {"ligand_ids": ["ATP", "ATP"], "co_dock": true}}

Current ligand_ids: ["ATP"]
Message: "also add two HEM"
Output: {"services_add": [], "parameters": {"ligand_ids": ["ATP", "HEM", "HEM"], "co_dock": true}}

Current ligand_ids: ["ATP", "HEM"]
Message: "dock them separately"
Output: {"services_add": [], "parameters": {"co_dock": false}}

Current ligand_ids: ["ATP", "ATP"]
Message: "remove one ATP"
Output: {"services_add": [], "parameters": {"ligand_ids": ["ATP"]}}

Current ligand_ids: ["ATP"]
Message: "change ligand to HEM"
Output: {"services_add": [], "parameters": {"ligand_ids": ["HEM"]}}

Current ligand_ids: ["ATP"]
Message: "actually set pH to 6.5"
Output: {"services_add": [], "parameters": {"ph": 6.5}}

Current ligand_ids: ["ATP"]
Message: "and render an image of the result"
Output: {"services_add": ["visualize"], "parameters": {}}
"""

#: The follow-up prompt: its scalar fields come from the parameter table.
_FOLLOWUP_SYSTEM_PROMPT = _FOLLOWUP_SYSTEM_PROMPT_TEMPLATE.replace("{SCALAR_FIELDS}", scalar_settable_text())



def parse_followup_with_llm(
    llm_client: BaseLLMClient,
    user_input: str,
    current_parameters: Dict[str, Any],
    current_services: List[str],
) -> Dict[str, Any]:
    """Extract what one follow-up chat message changes, given the workflow already
    collected so far. Returns ``{"services_add": [...], "parameters": {...}}``
    containing ONLY fields this message actually touches — callers merge the
    result onto the prior state instead of replacing it.
    """
    user_prompt = (
        f"Current ligand_ids: {current_parameters.get('ligand_ids', [])}\n"
        f"Current parameters: {current_parameters}\n"
        f"Current services: {current_services}\n\n"
        f"New message:\n{user_input}"
    )
    response = llm_client.generate(user_prompt, system=_FOLLOWUP_SYSTEM_PROMPT, temperature=policy().temperature)

    parsed = extract_json_object(response, "parameters", "services_add")
    if parsed is None:
        logger.error("No JSON found in the follow-up LLM reply (%d characters)", len(response or ""))
        raise LLMReplyError("No JSON found in LLM response")

    parameters = _read_parameters(user_input, parsed.get("parameters"))

    services_add = parsed.get("services_add")
    known = _known_steps(services_add) if isinstance(services_add, list) else []
    services_add = _add_visualize_if_mentioned(user_input, known)

    logger.info(f"LLM follow-up services_add: {services_add}")
    logger.info(f"LLM follow-up parameters: {parameters}")

    return {"services_add": services_add, "parameters": parameters}


_FOLLOW_UP_QUESTION_SYSTEM = (
    "You are a concise assistant for molecular docking workflow clarification. "
    "Given current workflow state and one target parameter, produce ONE short question to ask the user. "
    "Do not provide explanations, lists, or JSON."
)

_EXTRACT_UPDATES_SYSTEM = (
    "You extract structured parameter updates for a molecular docking workflow from one user clarification turn. "
    'Return JSON only with this exact shape: {"parameter_updates": {...}}. '
    "Never include markdown, explanations, comments, or code fences. "
    'Do not invent values. If the answer is ambiguous, unrelated, or insufficient, return {"parameter_updates": {}}.'
)

def generate_llm_follow_up_question(
    llm_client: BaseLLMClient,
    parser_obj: WorkflowParser,
    current_param: str,
) -> str:
    """Generate a concise follow-up question for one missing/invalid parameter.

    Falls back to a deterministic question if the LLM call fails or gives no text.
    """
    issue = parser_obj.get_parameter_issue(current_param)
    current_workflow: Dict[str, Any] = parser_obj.parsed_workflow or {"services": [], "parameters": {}, "missing_required": []}

    prompt = (
        f"Target parameter: {current_param}\n"
        f"Issue type: {issue or 'missing'}\n"
        f"Missing required: {current_workflow.get('missing_required', [])}\n"
        f"Current parameters: {current_workflow.get('parameters', {})}\n"
        "Ask one short question to resolve only the target parameter."
    )

    try:
        response = llm_client.generate(prompt, system=_FOLLOW_UP_QUESTION_SYSTEM, temperature=policy().temperature)
        if isinstance(response, str) and response.strip():
            return response.strip().splitlines()[0].strip()
    except LLMError as exc:
        logger.warning(f"Failed to generate LLM follow-up question for '{current_param}': {exc}")

    if current_param == "protein_id":
        if issue == "invalid":
            return "The protein PDB ID looks invalid. Please provide a valid 4-character ID (e.g., 6lu7):"
        return "I am missing the protein PDB ID. Please provide it (e.g., 6lu7):"
    if current_param == "ligand_ids":
        return "I am missing ligand IDs or names. Please provide comma-separated values (e.g., ATP,HEM,aspirin):"
    if current_param == "center":
        return "Please provide docking box center as x,y,z (e.g., 10,20,30):"
    if current_param == "box_size":
        return "Please provide docking box size as x,y,z (e.g., 25,30,35):"
    return f"Please provide {current_param}:"


def extract_updates_with_llm(
    llm_client: BaseLLMClient,
    parser_obj: WorkflowParser,
    user_answer: str,
    target_param: str,
) -> Dict[str, Any]:
    """Use LLM to convert one user clarification reply into strict JSON parameter updates.

    Returns an empty dict when the LLM call fails or produces no usable value.
    """
    workflow: Dict[str, Any] = parser_obj.parsed_workflow or {"services": [], "parameters": {}, "missing_required": []}

    prompt = (
        "Task: read one user reply and convert it into workflow parameter updates.\n\n"
        f"Current services: {workflow.get('services', [])}\n"
        f"Current parameters: {workflow.get('parameters', {})}\n"
        f"Missing required: {workflow.get('missing_required', [])}\n"
        f"Target parameter: {target_param}\n"
        f"User answer: {user_answer}\n\n"
        "Rules:\n"
        "1. Update only values that are explicitly supported by the user answer.\n"
        "2. Prefer the target parameter. Do not modify unrelated fields unless the user answer clearly provides them too.\n"
        f"3. Change only these fields: {llm_settable_text()}.\n"
        "4. Never infer missing scientific values from defaults, prior examples, or typical practice.\n"
        '5. If the user answer is ambiguous, partial, contradictory, or not machine-usable, return {"parameter_updates": {}}.\n'
        "6. Keep existing workflow capabilities intact: do not invent new services or new parameter names.\n"
        "7. Deterministic UI choices like manual/default selection are handled elsewhere; only extract concrete parameter values from the answer.\n\n"
        "Field constraints:\n"
        '- protein_id: exactly one 4-character alphanumeric string, for example "6lu7".\n'
        "- ligand_ids: JSON array of strings. Preserve multiplicity exactly when the user specifies counts.\n"
        '- Count words must be expanded when explicit, e.g. one/two/three ATP -> ["ATP"], ["ATP", "ATP"], ["ATP", "ATP", "ATP"].\n'
        '- center and box_size: JSON array of exactly 3 numbers, extracted from forms like "10,20,30" or "[10, 20, 30]".\n'
        "- Numeric scalar fields must be returned as numbers, not strings.\n"
        '- docking_algorithm: exactly "moldina" (Moldina PSO) or "vina" (AutoDock Vina Monte Carlo).\n'
        "- co_dock: true or false; true only when the answer asks for copies of a ligand or for ligands docked together in one box.\n\n"
        "Examples:\n"
        "User answer: 6lu7\n"
        'Output: {"parameter_updates": {"protein_id": "6lu7"}}\n\n'
        "User answer: use ATP and two HEM ligands\n"
        'Output: {"parameter_updates": {"ligand_ids": ["ATP", "HEM", "HEM"]}}\n\n'
        "User answer: center should be 10, 20, 30\n"
        'Output: {"parameter_updates": {"center": [10.0, 20.0, 30.0]}}\n\n'
        "User answer: not sure\n"
        'Output: {"parameter_updates": {}}'
    )

    try:
        raw = llm_client.generate(prompt, system=_EXTRACT_UPDATES_SYSTEM, temperature=policy().temperature)
    except LLMError as exc:
        logger.warning(f"Failed to extract parameter updates with LLM: {exc}")
        return {}

    payload = extract_json_object(raw, "parameter_updates")
    if not payload:
        logger.warning("LLM returned non-JSON output for parameter updates")
        return {}

    return _read_parameters(user_answer, payload.get("parameter_updates"))


_SESSION_INTENTS = frozenset(IntentName)

_INTENT_CLASSIFIER_SYSTEM = (
    "You classify follow-up commands inside an active molecular docking session. "
    "The session already has a running job. Classify the user's intent to exactly one of these values:\n"
    "- new_workflow: user wants to start a completely new workflow or switch to a different protein/job\n"
    "- search_ligand: user wants to search ligand candidates by common name before choosing one\n"
    "- update_parameters: user wants to change one or more docking parameters (ligand, center, box size, "
    "co_dock -- docking copies of a ligand or several ligands together in one box, or separately again -- etc.)\n"
    "- rerun_steps: user explicitly asks to rerun a docking or preparation step\n"
    "- show_state: user wants to inspect current active job parameters or status\n"
    "- show_history: user wants to see the list of saved revisions or parameter history\n"
    "- undo_revision: user wants to revert parameters/state to a prior revision\n"
    "- save_results: user wants to save/copy current docking or visualization outputs under a name\n"
    "- end_session: user wants to end or quit the session\n"
    "- help: user wants to see available commands\n"
    "- unknown: the intent does not match any of the above\n\n"
    'Return JSON only with this exact shape: {"intent": "<intent_name>", "name": null, "scope": "all"}. '
    "For save_results, set name to the save target name if the user provided one, else null. "
    "For search_ligand, set name to the ligand query string to search (for example 'aspirin'). "
    "For save_results, set scope to 'docking' when only docking results are requested, "
    "'visualization' when only visualization is requested, else 'all'. "
    "For undo_revision, set name to the revision number string if provided, else null. "
    "Never include markdown, explanations, or code fences."
)

def classify_intent_with_llm(llm_client: BaseLLMClient, user_input: str) -> Dict[str, Any]:
    """The LLM classifier tier of Intent recognition (``services.llm_orchestrator.intent``):
    one call, its reply read as ``{"intent", "name", "scope"}``. A failed call, or a reply that
    names no known intent, is ``unknown``."""
    prompt = f"Classify this session command:\n\n{user_input}"
    try:
        raw = llm_client.generate(prompt, system=_INTENT_CLASSIFIER_SYSTEM, temperature=policy().temperature)
    except LLMError as exc:
        logger.warning("Intent classification failed for %r: %s", user_input, exc)
        return {"intent": IntentName.UNKNOWN, "name": None}

    payload = extract_json_object(raw, "intent")
    if not payload or "intent" not in payload:
        return {"intent": IntentName.UNKNOWN, "name": None}

    raw_intent = payload.get("intent")
    intent = IntentName(raw_intent) if isinstance(raw_intent, str) and raw_intent in _SESSION_INTENTS \
        else IntentName.UNKNOWN

    raw_scope = payload.get("scope")
    scope = SaveScope(raw_scope) if isinstance(raw_scope, str) and raw_scope in set(SaveScope) else SaveScope.ALL
    name = payload.get("name")
    if isinstance(name, (int, float)) and not isinstance(name, bool):
        name = str(name)
    elif not isinstance(name, str):
        name = None
    return {"intent": intent, "name": name, "scope": scope}


_EXTRACT_PARAM_UPDATES_FROM_COMMAND_SYSTEM = (
    "You extract structured docking parameter updates from a natural language command. "
    'Return JSON only with this exact shape: {"parameter_updates": {...}}. '
    "Never include markdown, explanations, comments, or code fences. "
    'Do not invent values. If the command is ambiguous or unrelated, return {"parameter_updates": {}}. '
    f"Allowed fields: {llm_settable_text()}. "
    "ligand_ids must be a JSON array of strings. "
    "co_dock is true or false: true docks every ligand together in one box (copies of a ligand, or ligands asked for together); "
    "false docks each on its own. Include it only when the command asks for one of the two; a ligand folder is never co-docked. "
    'docking_algorithm must be exactly "moldina" (Moldina PSO) or "vina" (AutoDock Vina Monte Carlo). '
    "center and box_size must be JSON arrays of exactly 3 numbers. "
    "Preserve multiplicity when counts are stated: 'two ATP' → [\"ATP\",\"ATP\"], 'three HEM' → [\"HEM\",\"HEM\",\"HEM\"]. "
    "Examples:\n"
    "Command: change ligand to HEM\n"
    'Output: {"parameter_updates": {"ligand_ids": ["HEM"]}}\n\n'
    "Command: set center to 10, 20, 30\n"
    'Output: {"parameter_updates": {"center": [10.0, 20.0, 30.0]}}\n\n'
    "Command: use two ATP ligands\n"
    'Output: {"parameter_updates": {"ligand_ids": ["ATP", "ATP"], "co_dock": true}}\n\n'
    "Command: dock the ligands separately\n"
    'Output: {"parameter_updates": {"co_dock": false}}\n\n'
    "Command: set the docking algorithm to autodock vina\n"
    'Output: {"parameter_updates": {"docking_algorithm": "vina"}}\n\n'
    "Command: save results as hem_trial\n"
    'Output: {"parameter_updates": {}}'
)


def _command_updates(llm_client: BaseLLMClient, user_input: str, prompt: str) -> Dict[str, Any]:
    """What :func:`_read_parameters` keeps of a ``{"parameter_updates": {...}}``
    reply to *prompt*, which asks about *user_input*. Raises ``LLMError``
    when the provider fails."""
    raw = llm_client.generate(prompt, system=_EXTRACT_PARAM_UPDATES_FROM_COMMAND_SYSTEM,
                              temperature=policy().temperature)
    payload = extract_json_object(raw, "parameter_updates")
    if not payload:
        return {}
    return _read_parameters(user_input, payload.get("parameter_updates"))


def _command_prompt(user_input: str) -> str:
    return f"Extract all workflow parameter updates from this command:\n\n{user_input}"


def extract_updates_from_command_with_llm(
    llm_client: BaseLLMClient,
    user_input: str,
) -> Dict[str, Any]:
    """Extract all docking parameter updates from a free-form natural language command.

    Unlike :func:`extract_updates_with_llm`, this does not require a target parameter name.
    Returns a dict of parameter updates (empty if none could be extracted, or
    the provider failed). A Session command reads its change with
    :func:`read_change` instead, which reports the failure.
    """
    try:
        return _command_updates(llm_client, user_input, _command_prompt(user_input))
    except LLMError as exc:
        logger.warning(f"Parameter extraction from command failed: {exc}")
        return {}


@dataclass(frozen=True)
class ParameterChange:
    """What a Session command asks to change.

    *updates* are the Parameters to set, in the parameter table's shapes;
    *refused* are values read from the command that no Parameter takes
    (an algorithm no Tool runs), keyed by Parameter, for the front end to
    name to the user."""

    updates: Dict[str, Any] = field(default_factory=dict)
    refused: Dict[str, Any] = field(default_factory=dict)


def read_change(user_input: str, *, llm: BaseLLMClient, current: Mapping[str, Any]) -> ParameterChange:
    """The one reader of a Parameter change typed during an active Job, for
    both front ends.

    *current* is the Job's Parameters, given to the LLM so a relative change
    ("one more ATP") can be read. Raises ``LLMError`` when the provider
    fails, so the front end can tell the user why nothing changed."""
    known = json.dumps({k: v for k, v in current.items() if k in PARAMETERS and v is not None}, default=str)
    prompt = f"{_command_prompt(user_input)}\n\nThe current parameters, for reference: {known}"
    updates = _command_updates(llm, user_input, prompt)
    refused: Dict[str, Any] = {}
    if "docking_algorithm" in updates:
        raw = updates.pop("docking_algorithm")
        algorithm = normalize_docking_algorithm(raw)
        if algorithm is None:
            refused["docking_algorithm"] = raw
        else:
            updates["docking_algorithm"] = algorithm
    return ParameterChange(updates=updates, refused=refused)
