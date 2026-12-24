"""The names an Intent may hold, and the scopes of a save.

Both are ``StrEnum``: a member equals its string, so every comparison with the old strings,
every JSON file and every chat reply that shows one stays as it was.
"""

from enum import StrEnum


class IntentName(StrEnum):
    """What a chat message asks for (``services.llm_orchestrator.intent``)."""

    NEW_WORKFLOW = "new_workflow"
    SEARCH_LIGAND = "search_ligand"
    UPDATE_PARAMETERS = "update_parameters"
    SET_PROTEIN_GEOMETRY = "set_protein_geometry"
    SET_DOCKING_ALGORITHM = "set_docking_algorithm"
    RERUN_STEPS = "rerun_steps"
    SHOW_STATE = "show_state"
    SHOW_HISTORY = "show_history"
    UNDO_REVISION = "undo_revision"
    SAVE_RESULTS = "save_results"
    END_SESSION = "end_session"
    HELP = "help"
    UNKNOWN = "unknown"


class SaveScope(StrEnum):
    """Which results a save copies."""

    ALL = "all"
    DOCKING = "docking"
    VISUALIZATION = "visualization"
