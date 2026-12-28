"""
LLM Orchestrator CLI

Command-line interface for natural language workflow orchestration.
"""
import sys
import os
import logging
import argparse
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

from services.llm_orchestrator import (
    BaseLLMClient,
    LLMError,
    LLMReplyError,
    WorkflowOrchestrator,
    WorkflowParser,
    InteractiveSession,
    SaveBlock,
    save_block,
    describe_rerun_plan,
    create_llm_client,
    is_llm_configured,
    NO_LLM_PROVIDER,
    parse_workflow_with_llm,
    generate_llm_follow_up_question,
    extract_updates_with_llm,
    read_change,
    recognize_intent,
    split_commands,
    asks_for_a_chain,
    timestamped_bundle_name,
    validate_bundle_name,
    compare_jobs,
    find_prunable_jobs,
    delete_jobs,
)
from services.llm_orchestrator.box_numbers import names_parameter
from services.llm_orchestrator.intent import IntentName, detect_run_command
from services.llm_orchestrator.llm_factory import LLM_PROVIDERS
from services.llm_orchestrator import workflow_definition
from services.llm_orchestrator.run_sources import SourceError
from services.llm_orchestrator.job_run import JobAlreadyRunning
from services.llm_orchestrator.workflow_state_manager import ManifestMissingError, describe_revision
from services.llm_orchestrator.interactive_session import (
    EmptyPlan,
    NewJob,
    NoParametersError,
    ParameterRefused,
    SaveBlockCode,
    resolve_prepared_protein_pdb_path,
    describe_steps_saved,
    local_input_problems,
    save_session_results,
    start_job,
)
from services.llm_orchestrator.job_comparator import preparation_warning, scope_warning
from services.rcsb_downloader.structure_source import is_probable_component_id
from services.llm_orchestrator.orchestrator import VERBOSITY_LOW, VERBOSITY_NORMAL, VERBOSITY_MCP_DEMO
from services.llm_orchestrator.step_outcome import RunVerdict, run_outcome
from common.config import ConfigError, load_ligand_folder_roots, load_tool_service_settings
from common.docking_algorithm import DEFAULT_DOCKING_ALGORITHM, docking_algorithm_label, normalize_docking_algorithm
from common.docking_bounds import load_bounds
from common.pdb_geometry import read_protein_geometry
from common.path_utils import from_container_path
from common.file_io import JsonFileError
from services.llm_orchestrator.workflow_definition import WORKFLOW_STEPS
from services.llm_orchestrator.workflow_results import read_results
from common.mcp_client import HttpToolServices

# Global verbosity setting
current_verbosity = VERBOSITY_NORMAL

# Setup logging with custom filter
class VerbosityFilter(logging.Filter):
    """Filter log messages based on verbosity level."""
    
    def filter(self, record):
        global current_verbosity
        
        # In low verbosity, suppress all service logs
        if current_verbosity == VERBOSITY_LOW:
            # Only allow messages from nlp_orchestrator main module
            if not record.name.startswith('__main__'):
                return False
        
        # In MCP demo mode, suppress all logs (we show custom formatted output)
        elif current_verbosity == VERBOSITY_MCP_DEMO:
            # Suppress all logging - we'll use print statements for clean MCP protocol display
            return False
        
        # In normal verbosity, show all INFO logs (current behavior)
        return True

logger = logging.getLogger(__name__)

CLARIFICATION_MODE_HYBRID = "hybrid"

# Printed when a natural-language command arrives with no LLM set up
# (provider "none", the default).
NO_LLM_MESSAGE = (
    "No LLM provider is configured, and natural-language commands need one.\n"
    "Pick one of:\n"
    "  - a cloud provider, e.g.: --llm-provider openai|anthropic|metacentrum --llm-model <model>,\n"
    "    with its API key in LLM_API_KEY (or set LLM_PROVIDER, LLM_MODEL and LLM_API_KEY in .env)\n"
    "  - a local Ollama: docker compose --profile local-llm up -d ollama\n"
    "    then --llm-provider ollama --llm-model gemma3:4b (the model downloads on first use)\n"
    "The GUI (http://localhost:3000) runs docking from its forms without an LLM."
)
# Printed when a provider is set but no model (LLM_MODEL defaults to
# empty); the GUI's Apply refuses the same.
NO_MODEL_MESSAGE = (
    "LLM provider '{provider}' has no model set. Pass --llm-model <model> or set "
    "LLM_MODEL in .env (--list-models shows an Ollama's models)."
)
CLARIFICATION_MODE_LEGACY = "legacy"
CLARIFICATION_MODES = (CLARIFICATION_MODE_HYBRID, CLARIFICATION_MODE_LEGACY)

verbosity_filter = VerbosityFilter()


def configure_cli_logging(debug: bool = False) -> None:
    """Configure logging for the CLI process (called from :func:`main`, never
    on import): INFO, or DEBUG with *debug*, through a root handler that
    carries the verbosity filter. A root logger that already has handlers
    (an embedding program, a test runner) keeps them and its level; each of
    them gets the verbosity filter."""
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s"))
        root.addHandler(handler)
        root.setLevel(logging.INFO)
    for handler in root.handlers:
        if verbosity_filter not in handler.filters:
            handler.addFilter(verbosity_filter)
    if debug:
        root.setLevel(logging.DEBUG)


def _reconfigure_streams() -> None:
    """Replace what the console's encoding can't show (emoji on a cp1250
    pipe) instead of failing with ``UnicodeEncodeError``."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(errors="replace")
            except (ValueError, OSError):  # a closed or detached stream
                pass


def _print_interactive_help() -> None:
    """Print supported interactive session commands."""
    print("\nSupported commands:")
    print("  - <request>                  # Start first workflow (no active job yet)")
    print("  - new <request>              # Start a fresh workflow in current session")
    print("  - change ligand to HEM       # Update parameters (natural language)")
    print("  - set center to 10,20,30     # Update docking box center")
    print("  - set up box center as protein center  # Center box on the loaded protein")
    print("  - look across all protein    # Size box to cover the whole protein (+10%)")
    print("  - use vina / use moldina     # Switch docking algorithm (Vina Monte Carlo | Moldina PSO)")
    print("  - dock with vina             # Switch algorithm and redock (dock + visualize only)")
    print("  - search ligand adenosine     # Search RCSB ligands by name and choose one")
    print("  - state / show state         # Show active job state from disk")
    print("  - end / quit / exit          # End session")
    print("  - help                       # Show this help")
    print("  - run / dock / rerun         # Execute (or re-execute) workflow steps")
    print("  - save results as <name>     # Save named result bundle")
    print("  - save docking as <name>     # Save docking-only bundle")
    print("  - save visualization as <name>  # Save visualization-only bundle")
    print("  - history                    # Show revision history")
    print("  - undo <revision>            # Restore parameters/state to a prior revision")


def _change_parameters(updates: Dict[str, Any], session: "InteractiveSession") -> Set[str]:
    """Apply *updates* to the session's Parameters, saying whether anything
    changed; returns the changed keys."""
    if session.state_manager is None:
        print("⚠️  No active state manager — parameters could not be persisted.")
        return set()
    changed = session.change_parameters(updates)
    print("✅ Parameters saved to disk." if changed else "No parameter changed — nothing saved.")
    return changed


def _handle_update_parameters(
    user_input: str,
    llm_client: "BaseLLMClient",
    session: "InteractiveSession",
) -> Set[str]:
    """Read the Parameter change a natural language command asks for and persist it.

    Returns the set of changed parameter keys (empty if nothing changed).
    """
    current = (session.state_manager.load_latest_parameters() or {}) if session.state_manager else {}
    try:
        change = read_change(user_input, llm=llm_client, current=current)
    except LLMError as exc:
        print(f"❌ Could not read that change, so nothing changed: {exc}")
        return set()
    # An algorithm no Tool runs would only fail later inside moldina-runner.
    if "docking_algorithm" in change.refused:
        print(_unrecognised_algorithm_message(change.refused["docking_algorithm"]))
    updates = dict(change.updates)
    if not updates:
        print("Could not extract any parameter updates from that command.")
        print("Examples: 'change ligand to HEM', 'set center to 10,20,30'")
        return set()

    print("Parameter updates:")
    for key, value in updates.items():
        print(f"  {key}: {value}")

    return _change_parameters(updates, session)


def _handle_set_protein_geometry(
    target: Optional[str],
    session: "InteractiveSession",
    orchestrator: WorkflowOrchestrator,
) -> Set[str]:
    """Compute center/box_size from the loaded protein's own bounding box
    and persist it -- the "set up box center as protein center" / "look
    across all protein" commands.

    Returns the set of changed parameter keys (empty on any no-op: no
    protein loaded yet, the prepared file is gone, or the computation
    failed) -- mirrors :func:`_handle_update_parameters`'s own "could not
    extract" branch, an informational no-op rather than a chain-halting
    failure.
    """
    # The protein the Parameters now name, so a receptor prepared from the
    # protein before a change is not read for the one asked for.
    current = (session.state_manager.load_latest_parameters() or {}) if session.state_manager else {}
    raw_path = resolve_prepared_protein_pdb_path(
        session.last_results,
        protein_id=current.get("protein_id"),
        protein_file=current.get("protein_file"),
    )
    if not raw_path:
        print("No prepared protein yet. Run a workflow through protein preparation first, then ask again.")
        return set()

    # The path is as the protein_preparer MCP service's own container sees
    # it (e.g. "/app/orchestrator_output/..."); translate to this process's
    # own local mount of the same shared volume before reading it directly.
    local_path = from_container_path(raw_path, orchestrator.output_base)  # None: outside it
    if local_path is None or not local_path.exists():
        print(f"Prepared receptor not on disk under the output folder: {raw_path}")
        return set()

    try:
        center, box_size = read_protein_geometry(local_path)
    except (OSError, ValueError) as exc:
        print(f"Could not compute protein geometry: {exc}")
        return set()

    if target == "center":
        updates: Dict[str, Any] = {"center": center}
        print(f"Protein center: {center}")
    else:
        updates = {"box_size": box_size}
        print(f"Box size to cover the whole protein (+10% margin): {box_size}")

    return _change_parameters(updates, session)


def _unrecognised_algorithm_message(name: Any) -> str:
    return f"Docking algorithm '{name}' is not recognised. Use 'moldina' (PSO) or 'vina' (Monte Carlo)."


def _handle_set_docking_algorithm(
    algorithm: str,
    session: "InteractiveSession",
) -> Set[str]:
    """Persist a ``docking_algorithm`` switch ("use vina", "dock with
    moldina"). *algorithm* is canonical (normalised by the caller). Returns
    the changed keys -- empty when the session already uses *algorithm* (or
    nothing could be persisted)."""
    label = docking_algorithm_label(algorithm)
    if session.state_manager is not None:
        current = (session.state_manager.load_latest_parameters() or {}).get(
            "docking_algorithm", DEFAULT_DOCKING_ALGORITHM
        )
        if current == algorithm:
            print(f"Docking algorithm is already {label}.")
            return set()
    print(f"Docking algorithm: {label}")
    return _change_parameters({"docking_algorithm": algorithm}, session)


def _rerun_pending(
    session: "InteractiveSession",
    orchestrator: WorkflowOrchestrator,
    extra: Optional[Set[str]] = None,
) -> bool:
    """The ``rerun`` command: the Rerun the Session module plans for what is
    pending (plus *extra*, what the command just changed), confirmed and run.
    True only when the rerun completed."""
    result = _execute_partial_rerun(session, orchestrator, changed_params=set(extra or ()))
    return result is not None and result.get("status") == "completed"


#: How the CLI words each reason a Rerun plan is empty (``EmptyPlan``).
EMPTY_PLAN_REPLIES = {
    EmptyPlan.NOTHING_CHANGED: "No parameter changes since the last run — nothing to rerun.",
    EmptyPlan.NO_STEP_AFFECTED: "The changed parameters affect no step this job has run — nothing to rerun.",
}


def _hint_rerun(changed: Set[str], prefix: str = "") -> None:
    """After a command that *changed* these Parameters (none: no hint)."""
    if changed:
        print(f"\n{prefix}Type 'rerun' or 'dock' to re-execute affected steps.")


def _handle_search_ligand(
    orchestrator: WorkflowOrchestrator,
    session: "InteractiveSession",
    query_name: Optional[str],
) -> bool:
    """Search ligands by name, let user select one, and store it in session parameters."""
    if session.state_manager is None:
        print("No active workflow state found. Start a workflow first.")
        return False

    query = (query_name or "").strip()
    if not query:
        query = input("Ligand name to search: ").strip()
    if not query:
        print("No search query provided.")
        return False

    selected_id = _search_and_select_ligand_id(orchestrator, query)
    if not selected_id:
        print("Search cancelled.")
        return False

    if not session.change_parameters({"ligand_ids": [selected_id]}, source="search_ligand"):
        print(f"{selected_id} is already the ligand — nothing changed.")
        return True
    print(f"✅ Selected ligand: {selected_id}")
    print("Type 'rerun' to continue workflow with the selected ligand.")
    return True


def _search_and_select_ligand_id(
    orchestrator: WorkflowOrchestrator,
    query_name: str,
) -> Optional[str]:
    """Search ligands by name and return the component ID the user chose, or
    None (nothing found, the search failed, or a blank answer). The one
    search-and-select for the ``search ligand`` command and for ligand names
    in a request; an answer that is neither a listed number nor a plausible
    component ID is refused and asked again."""
    query = (query_name or "").strip()
    if not query:
        return None

    try:
        result = orchestrator.call_tool("rcsb_downloader", "search_ligands", {"name": query, "max_results": 10})
    except Exception as exc:
        print(f"❌ Ligand search failed for '{query}': {exc}")
        return None

    candidates = result.get("candidates", []) if isinstance(result, dict) else []
    if not candidates:
        print(f"No ligands found for '{query}'.")
        return None

    print(f"\nFound {len(candidates)} ligand candidate(s) for '{query}':")
    for idx, cand in enumerate(candidates, start=1):
        comp_id = str(cand.get("component_id", "")).strip() or "?"
        name = str(cand.get("name", "")).strip() or "(no name)"
        score = cand.get("score")
        score_text = f" score={score:.3f}" if isinstance(score, (int, float)) else ""
        print(f"  {idx}. {comp_id} - {name}{score_text}")

    while True:
        selection = input("Choose ligand by index or component ID (blank to cancel): ").strip()
        if not selection:
            return None
        if selection.isdigit():
            idx = int(selection)
            if 1 <= idx <= len(candidates):
                chosen = str(candidates[idx - 1].get("component_id", "")).strip().upper()
                if chosen:
                    return chosen
            print(f"'{selection}' is not one of the listed numbers (1-{len(candidates)}).")
            continue
        if is_probable_component_id(selection):
            return selection.upper()
        # A free-text answer stored as an ID would only fail at download.
        print(f"'{selection}' is not a component ID (1-4 letters or digits). "
              "Choose a listed number or type an ID, blank to cancel.")


def _auto_resolve_named_ligands_for_workflow(
    orchestrator: WorkflowOrchestrator,
    workflow: Dict[str, Any],
) -> bool:
    """Resolve non-code ligand tokens via mandatory interactive search-and-selection."""
    params = workflow.get("parameters", {}) if isinstance(workflow, dict) else {}
    ligands = params.get("ligand_ids")
    if not isinstance(ligands, list) or not ligands:
        return True

    tokens = [str(x).strip() for x in ligands if str(x).strip()]
    unresolved_names = [tok for tok in tokens if not is_probable_component_id(tok)]
    if not unresolved_names:
        return True

    name_to_selected: Dict[str, str] = {}
    for ligand_name in unresolved_names:
        key = ligand_name.lower()
        if key in name_to_selected:
            continue

        print(
            f"\nDetected ligand name '{ligand_name}' in workflow input. "
            "You must choose a specific RCSB ligand before execution."
        )
        selected = _search_and_select_ligand_id(orchestrator, ligand_name)
        if not selected:
            print("Workflow cancelled: ligand selection was not completed.")
            return False
        name_to_selected[key] = selected

    params["ligand_ids"] = [
        tok.upper() if is_probable_component_id(tok) else name_to_selected[tok.lower()]
        for tok in tokens
    ]
    workflow["parameters"] = params
    return True


def _execute_partial_rerun(
    session: "InteractiveSession",
    orchestrator: WorkflowOrchestrator,
    changed_params: Set[str],
) -> Optional[Dict[str, Any]]:
    """Plan a Rerun (``InteractiveSession.plan_rerun``), confirm it and run it.

    Returns the execution results dict, or None if the user cancelled or
    no steps needed re-execution.
    """
    if not session.has_active_job() or session.state_manager is None:
        print("No active job to rerun.")
        return None

    plan = session.plan_rerun(changed_params)
    if not plan.steps:
        print(EMPTY_PLAN_REPLIES[plan.reason or EmptyPlan.NOTHING_CHANGED])
        return None
    if plan.missing:
        print("\n❌ Cannot rerun — required parameters are missing:")
        for m in sorted(set(plan.missing)):
            print(f"   • {m}")
        print("   Update them with a command like 'set protein to 6lu7' or restore a complete revision.")
        return None

    print(f"\n{describe_rerun_plan(plan.steps)}")

    confirm = input("Execute partial rerun? [Y/n]: ").strip().lower()
    if confirm and confirm not in ("y", "yes"):
        print("Partial rerun cancelled.")
        return None

    rerun_workflow: Dict[str, Any] = {
        "services": plan.steps,
        "parameters": session.state_manager.load_latest_parameters() or {},
    }

    print("\n" + "=" * 80)
    print("Executing partial rerun...")
    print("=" * 80 + "\n")

    try:
        results = orchestrator.execute_workflow(
            rerun_workflow,
            job_id=session.job_id,
            state_manager=session.state_manager,
        )
    except JobAlreadyRunning as exc:
        # Another live run holds the Job: nothing ran or was recorded.
        print(f"\n❌ {exc}")
        return None

    session.record_run(results)

    print(f"\nPartial rerun status: {results.get('status', 'unknown')}")
    _print_run_outcome(results, "Partial rerun")
    return results


def _print_run_outcome(results: Dict[str, Any], run: str, *, spaced: bool = False) -> bool:
    """Print how a run ended, as ``run_outcome`` words it; True when it completed.
    *run* names it ("Workflow", "Partial rerun"). *spaced* sets the ending
    apart with a blank line and heads the errors."""
    outcome = run_outcome(results)
    gap = "\n" if spaced else ""
    if outcome.notes:
        print("\n⚠️ Warnings:")
        for note in outcome.notes:
            print(f"  - {note}")
    if outcome.verdict is RunVerdict.COMPLETED:
        print(f"{gap}✅ {run} completed successfully!")
    elif outcome.verdict is RunVerdict.COMPLETED_WITH_WARNINGS:
        print(f"{gap}⚠️ {run} completed with warnings (above).")
    else:
        if spaced:
            print("\nErrors:")
        for error in outcome.errors or (outcome.verdict.value,):
            print(f"  ❌ {error}")
    return outcome.verdict.completed


def _handle_show_history(session: "InteractiveSession") -> None:
    """Print the revision history for the active job."""
    if session.state_manager is None:
        print("No active job — no history available.")
        return

    try:
        revisions = session.state_manager.list_revisions()
        parameters_revision = session.state_manager.get_parameters_revision()
    except (JsonFileError, ManifestMissingError) as exc:
        print(f"❌ Cannot read the revision history: {exc}")
        return
    except TimeoutError as exc:
        print(f"❌ The revision history is busy: {exc}")
        return
    if not revisions:
        print("No revisions recorded yet.")
        return

    print(f"\nRevision history for job {session.job_id}:")
    print(f"  {'Rev':>5}  {'Timestamp':26}  {'Type':22}  {'Details'}")
    print("  " + "-" * 80)
    for r in revisions:
        ts = r["timestamp"][:26] if r["timestamp"] else ""
        print(f"  {r['revision']:>5}  {ts}  {r['event_type']:<22}  {describe_revision(r)}")
    # The parameters' revision, as the GUI shows it -- not
    # get_current_revision(), which also counts state_update events and so
    # named a revision whose parameters aren't the current ones.
    print(f"\n  Parameters are currently at revision {parameters_revision}.")
    print("  Use 'undo <revision>' to restore any prior revision.")


def _handle_undo_revision(
    rev_str: Optional[str],
    session: "InteractiveSession",
) -> bool:
    """Restore a prior revision and suggest a follow-up rerun.

    Returns True when a revision was successfully restored, False otherwise
    (no active job, invalid/missing revision number, or unknown revision).
    """
    if session.state_manager is None:
        print("No active job — cannot undo.")
        return False

    # Resolve revision number.
    revision: Optional[int] = None
    if rev_str:
        try:
            revision = int(rev_str)
        except ValueError:
            pass  # rev_str was not numeric; will prompt interactively below

    if revision is None:
        try:
            raw = input("Revision number to restore: ").strip()
            revision = int(raw)
        except (ValueError, EOFError, KeyboardInterrupt):
            print("Invalid or no revision number provided. Undo cancelled.")
            return False

    try:
        data = session.undo(revision)
    except NoParametersError:
        print(
            f"❌ Revision {revision} has no parameter checkpoint — only revisions marked "
            "[params] in 'history' can be restored."
        )
        return False
    except (JsonFileError, ManifestMissingError) as exc:
        print(f"❌ Cannot read the revision history: {exc}")
        return False
    except TimeoutError as exc:
        print(f"❌ The revision history is busy: {exc}")
        return False
    except ValueError as exc:  # no checkpoint for that Revision
        print(f"❌ {exc}")
        return False

    print(f"\n✅ Revision {revision} restored.")

    print("  Parameters restored:")
    for k in ("protein_id", "ligand_ids", "center", "box_size"):
        if k in data["parameters"]:
            print(f"    {k}: {data['parameters'][k]}")

    if data["runtime_state"] is not None:
        keys = sorted(data["runtime_state"].keys())
        print(f"  Runtime state restored ({', '.join(keys)}).")
    else:
        print("  No state checkpoint at that revision — runtime state unchanged.")

    if save_block(session) is None:
        print("\n  The results on disk come from these parameters: nothing to rerun.")
    else:
        print("\n  ⚠️  Parameters changed. Type 'rerun' to re-execute affected steps.")

    return True


# The CLI's words for each reason the save gate refuses.
SAVE_REFUSALS: Dict[SaveBlockCode, Callable[[SaveBlock], str]] = {
    SaveBlockCode.NO_JOB: lambda block: "No active job state manager — cannot save results.",
    # The run lock is shared, so the run going is one the GUI or another window started: this
    # session's own run holds the CLI in the foreground.
    SaveBlockCode.RUNNING: lambda block: (
        "❌ Cannot save: a run of this job is going (started in another window or front end).\n"
        "   Wait for it to finish."
    ),
    SaveBlockCode.PENDING_CHANGES: lambda block: (
        f"❌ Cannot save: parameters changed since last docking ({', '.join(block.changed)}).\n"
        "   Run 'rerun' first, or 'undo' to revert parameters."
    ),
    SaveBlockCode.PARAMETERS_NOT_RUN: lambda block: (
        f"❌ Cannot save: the parameters (revision {block.revision}) have not been run yet.\n"
        "   Run 'rerun' first, or 'undo' to the revision the results came from."
    ),
    SaveBlockCode.LAST_RUN_NOT_COMPLETED: lambda block: (
        "❌ Cannot save: a run of this job has not finished (it is still going, or was interrupted).\n"
        "   Wait for it, or run 'rerun'."
    ) if block.status == "running" else (
        f"❌ Cannot save: the last run did not complete (status: {block.status or 'no results'}).\n"
        "   Run 'rerun' first."
    ),
}


def _print_save_refusal(block: SaveBlock) -> None:
    print(SAVE_REFUSALS[block.code](block))


def _handle_save_results(
    intent_result: Dict[str, Any],
    session: "InteractiveSession",
) -> bool:
    """Execute the save_results intent: resolve name/scope, copy artifacts, write metadata.

    Returns True when a bundle was successfully saved, False otherwise (no
    active job, unsaved parameter changes, cancelled/invalid name, or a
    filesystem save failure).
    """
    # The shared save gate (the GUI's too); this only words its answer. The
    # CLI runs in the foreground, so a run is never going here.
    block = save_block(session)
    if block is not None:
        _print_save_refusal(block)
        return False
    assert session.state_manager is not None  # save_block refuses a session without a Job

    scope: str = (intent_result or {}).get("scope") or "all"
    name: Optional[str] = (intent_result or {}).get("name")

    # Prompt for name when not supplied in the command.
    if not name:
        try:
            name = input("Enter a name for this result bundle: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSave cancelled.")
            return False
        if not name:
            print("No name provided. Save cancelled.")
            return False

    # Validate before any filesystem work.
    err = validate_bundle_name(name)
    if err:
        print(f"❌ Invalid bundle name: {err}")
        return False

    # First attempt without overwrite.
    result = save_session_results(session.state_manager, name, scope, recheck=True)

    if not result["success"] and result["error"] == "exists":
        print(f"A bundle named '{name}' already exists.")
        try:
            choice = input("Overwrite? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nSave cancelled.")
            return False
        if choice not in ("y", "yes"):
            # Offer auto-suffix fallback.
            new_name = timestamped_bundle_name(session.state_manager.job_dir, name)
            print(f"Saving as '{new_name}' instead.")
            result = save_session_results(session.state_manager, new_name, scope, recheck=True)
        else:
            result = save_session_results(session.state_manager, name, scope, overwrite=True, recheck=True)

    if result["success"]:
        arts = result["artifacts"]
        # The final name, which differs from *name* after the suffix fallback.
        print(f"\n✅ Saved bundle '{Path(result['bundle_path']).name}' (scope: {scope})")
        print(f"   Path: {result['bundle_path']}")
        print(f"   {describe_steps_saved(result.get('steps_saved') or [])}")
        if arts:
            print(f"   Artifacts: {', '.join(arts)}")
        else:
            print("   ⚠️  No artifacts were available to copy into the bundle.")
    else:
        print(f"❌ Save failed: {result['error']}")

    return bool(result["success"])


def _dispatch_intent(
    intent_result: Optional[Dict[str, Any]],
    user_input: str,
    llm_client: BaseLLMClient,
    orchestrator: WorkflowOrchestrator,
    parser_obj: WorkflowParser,
    session: "InteractiveSession",
    clarification_mode: str,
    protein_file: Optional[str],
    ligand_files: Optional[List[str]],
    ligand_folder: Optional[str],
) -> bool:
    """Execute one already-classified session intent.

    Returns True on success/no-op, False on a failure that should halt a
    multi-intent chain (see ``_run_command_chain``). The single-intent path
    in ``_run_interactive_loop`` calls this too and simply ignores the
    return value, so single-intent behavior is unchanged.
    """
    intent = (intent_result or {}).get("intent")

    if intent == IntentName.END_SESSION:
        session.session_active = False
        print("Goodbye!")
        return True

    if intent == IntentName.HELP:
        _print_interactive_help()
        return True

    if intent == IntentName.SHOW_STATE:
        print("\n" + session.format_state_summary())
        return True

    if intent == IntentName.SHOW_HISTORY:
        _handle_show_history(session)
        return True

    if intent == IntentName.NEW_WORKFLOW:
        parts = user_input.split(maxsplit=1)
        new_req = parts[1].strip() if len(parts) > 1 and user_input.lower().startswith("new ") else user_input.strip()
        if not new_req:
            print("Please provide a workflow request.")
            return True
        # A failed `new` halts a command chain: the session is now on the
        # failed Job or on none (process_workflow).
        return process_workflow(
            new_req,
            llm_client,
            orchestrator,
            parser_obj,
            clarification_mode=clarification_mode,
            session=session,
            protein_file=protein_file,
            ligand_files=ligand_files,
            ligand_folder=ligand_folder,
        ) == 0

    # "dock ATP into 6lu7" or "run 6lu7" with no Job names what to dock, so it is a request and
    # not a rerun of nothing; a bare "run" or "rerun" names nothing and falls through to the
    # refusal below. This is the GUI chat's rule (`ui/core/chat.py`), applied here too.
    if intent == IntentName.RERUN_STEPS and not session.has_active_job() and not detect_run_command(user_input):
        return process_workflow(
            user_input,
            llm_client,
            orchestrator,
            parser_obj,
            clarification_mode=clarification_mode,
            session=session,
            protein_file=protein_file,
            ligand_files=ligand_files,
            ligand_folder=ligand_folder,
        ) == 0

    # Intents below require an active job.
    if intent and intent != IntentName.UNKNOWN and not session.has_active_job():
        print("No active job yet. Start a workflow first.")
        return False

    try:
        if intent == IntentName.UPDATE_PARAMETERS:
            changed = _handle_update_parameters(user_input, llm_client, session)
            _hint_rerun(changed, prefix="Parameters updated. ")
            return True

        if intent == IntentName.SET_PROTEIN_GEOMETRY:
            target = (intent_result or {}).get("name")
            changed = _handle_set_protein_geometry(target, session, orchestrator)
            _hint_rerun(changed)
            return True

        if intent == IntentName.SET_DOCKING_ALGORITHM:
            # The deterministic detector only yields canonical names, but the LLM
            # classifier can return this intent too, with any "name".
            raw_name = (intent_result or {}).get("name")
            algorithm = normalize_docking_algorithm(raw_name)
            if algorithm is None:
                print(_unrecognised_algorithm_message(raw_name))
                return True
            changed = _handle_set_docking_algorithm(algorithm, session)
            if (intent_result or {}).get("rerun"):
                # "dock with vina": switch, then redock what is pending. Already
                # on vina with nothing pending, the plan is empty and nothing
                # runs. A switch the rerun doesn't complete stays pending.
                return _rerun_pending(session, orchestrator, extra=changed)
            _hint_rerun(changed)
            return True

        if intent == IntentName.SEARCH_LIGAND:
            applied = _handle_search_ligand(
                orchestrator=orchestrator,
                session=session,
                query_name=(intent_result or {}).get("name"),
            )
            if applied and _ask_yes_no("Continue now with rerun of affected steps? [Y/n]: ", default_yes=True):
                # The shared rerun, so a session whose first workflow was
                # cancelled (nothing executed yet) runs its planned steps too.
                _rerun_pending(session, orchestrator, extra={"ligand_ids"})
            return True
    except (SourceError, ParameterRefused) as exc:
        # False: "... then rerun" must not run the old Parameters.
        print(f"❌ {exc}")
        return False

    if intent == IntentName.RERUN_STEPS:
        return _rerun_pending(session, orchestrator)

    if intent == IntentName.SAVE_RESULTS:
        return _handle_save_results(intent_result or {}, session)

    if intent == IntentName.UNDO_REVISION:
        rev = (intent_result or {}).get("name")
        return _handle_undo_revision(rev, session)

    # No recognised intent — if there's an active job, we don't know
    # what the user meant; otherwise treat as a new workflow request.
    if session.has_active_job():
        print("I didn't understand that command. Type 'help' to see supported commands.")
        return False
    return process_workflow(
        user_input,
        llm_client,
        orchestrator,
        parser_obj,
        clarification_mode=clarification_mode,
        session=session,
        protein_file=protein_file,
        ligand_files=ligand_files,
        ligand_folder=ligand_folder,
    ) == 0


def _run_command_chain(
    segments: List[str],
    llm_client: BaseLLMClient,
    orchestrator: WorkflowOrchestrator,
    parser_obj: WorkflowParser,
    session: "InteractiveSession",
    clarification_mode: str,
    protein_file: Optional[str],
    ligand_files: Optional[List[str]],
    ligand_folder: Optional[str],
) -> None:
    """Classify and execute each segment of a multi-intent command in order.

    Stops at the first step that fails (or that ends the session), and
    prints a partial-completion summary explaining why.
    """
    total = len(segments)
    print(f"\nMulti-step command detected ({total} steps):")
    for i, segment in enumerate(segments, 1):
        print(f"  {i}. {segment}")

    if not _ask_yes_no(f"Execute these {total} steps in order? [Y/n]: ", default_yes=True):
        print("Multi-step command cancelled.")
        return

    completed = 0
    stop_reason: Optional[str] = None
    for i, segment in enumerate(segments, 1):
        print(f"\n[Step {i}/{total}] {segment}")
        intent_result = recognize_intent(segment, llm_client=llm_client, job_active=True)
        ok = _dispatch_intent(
            intent_result,
            segment,
            llm_client,
            orchestrator,
            parser_obj,
            session,
            clarification_mode,
            protein_file,
            ligand_files,
            ligand_folder,
        )
        if ok:
            completed += 1
        else:
            stop_reason = f'step {i} ("{segment}") failed'
        if not ok or not session.session_active:
            break

    summary = f"\nMulti-step command summary: {completed}/{total} steps completed."
    if stop_reason:
        summary += f" Stopped after {stop_reason}."
    print(summary)


def _run_interactive_loop(
    llm_client: BaseLLMClient,
    orchestrator: WorkflowOrchestrator,
    parser_obj: WorkflowParser,
    clarification_mode: str,
    protein_file: Optional[str] = None,
    ligand_files: Optional[List[str]] = None,
    ligand_folder: Optional[str] = None,
) -> int:
    """Run the interactive session loop with persistent active job context."""
    session = InteractiveSession()

    print("=" * 80)
    print("LLM Workflow Orchestrator - Interactive Session")
    print("=" * 80)
    print("\nType your workflow request in natural language.")
    print("Example: 'Download ligands ATP, HEM and protein 6lu7, prepare and dock'")
    print("\nAfter first workflow completes, use 'state', 'new <request>', or 'end'.")
    print("Type 'help' to see all commands.\n")

    while session.session_active:
        try:
            _prompt = f"🧬 [{session.job_id}] > " if session.has_active_job() else "🧬 > "
            user_input = input(_prompt).strip()

            if not user_input:
                continue

            # A chain ("state and save results as a") runs step by step; the
            # intent module decides the cut and what each message means.
            job_active = session.has_active_job()
            segments = split_commands(user_input, llm_client=llm_client, job_active=job_active)
            if len(segments) >= 2:
                _run_command_chain(
                    segments,
                    llm_client,
                    orchestrator,
                    parser_obj,
                    session,
                    clarification_mode,
                    protein_file,
                    ligand_files,
                    ligand_folder,
                )
                continue
            if asks_for_a_chain(user_input, job_active=job_active):
                print(
                    "Note: treating this as a single command — chain complete "
                    "commands with 'and'/'then', e.g. 'state and save results as trial_a'."
                )

            intent_result = recognize_intent(user_input, llm_client=llm_client, job_active=job_active)

            _dispatch_intent(
                intent_result,
                user_input,
                llm_client,
                orchestrator,
                parser_obj,
                session,
                clarification_mode,
                protein_file,
                ligand_files,
                ligand_folder,
            )
            if not session.session_active:
                break

        except (KeyboardInterrupt, EOFError):
            # Ctrl+C, Ctrl+D, or the end of piped input: every later
            # input() would fail the same way, so leave instead of re-prompting.
            print("\nGoodbye!")
            break
        except Exception as e:
            logger.error(f"Error: {e}", exc_info=True)
            print(f"❌ Error: {e}")

    return 0


def _format_comparison_table(comparison: Dict[str, Any]) -> str:
    """Format a compare_jobs() result as a fixed-width ASCII table."""
    ligands = comparison["ligands"]
    jobs = comparison["jobs"]
    affinities = comparison["affinities"]

    ligand_width = max([len("Ligand")] + [len(l) for l in ligands])
    job_widths = [max(len(j), 10) for j in jobs]

    header = f"{'Ligand':<{ligand_width}} " + " ".join(f"{j:<{w}}" for j, w in zip(jobs, job_widths))
    separator = "-" * ligand_width + " " + " ".join("-" * w for w in job_widths)

    lines = [header, separator]
    for ligand, row in zip(ligands, affinities):
        cells = []
        for val, w in zip(row, job_widths):
            cell = f"{val:.1f}" if isinstance(val, (int, float)) else "N/A"
            cells.append(f"{cell:<{w}}")
        lines.append(f"{ligand:<{ligand_width}} " + " ".join(cells))

    return "\n".join(lines)


def _run_compare_command(argv: List[str]) -> int:
    """Handle `nlp_orchestrator.py compare JOB_DIR [JOB_DIR ...]`."""
    parser = argparse.ArgumentParser(
        prog="nlp_orchestrator.py compare",
        description="Compare the best affinity per ligand across job folders.",
    )
    parser.add_argument("job_dirs", nargs="*", metavar="JOB_DIR", help="A job folder under orchestrator_output/")
    job_dirs = parser.parse_args(argv).job_dirs
    if not job_dirs:
        print("Usage: python nlp_orchestrator.py compare JOB_DIR [JOB_DIR ...]")
        return 1

    try:
        comparison = compare_jobs(job_dirs)
    except (FileNotFoundError, ValueError) as exc:
        print(f"❌ {exc}")
        return 1

    print(_format_comparison_table(comparison))
    for warning in comparison.get("warnings") or []:
        print(f"⚠️ {warning}")
    prepared_differently = preparation_warning(comparison)
    if prepared_differently:
        print(prepared_differently)
    co_docked = scope_warning(comparison)
    if co_docked:
        print(co_docked)
    return 0


def _run_cleanup_jobs_command(argv: List[str]) -> int:
    """Handle `nlp_orchestrator.py cleanup-jobs [options]`.

    orchestrator_output/ has no automatic retention -- job directories
    accumulate forever. This is a manual, opt-in tool for pruning old ones:
    dry-run by default (just lists what matches), nothing is deleted
    without --yes.
    """
    parser = argparse.ArgumentParser(
        prog="nlp_orchestrator.py cleanup-jobs",
        description="List (and optionally delete) old job directories under orchestrator_output/.",
    )
    parser.add_argument(
        "--output-dir", default="./orchestrator_output",
        help="Base directory to scan (default: ./orchestrator_output)",
    )
    parser.add_argument(
        "--keep-last", type=int, default=None,
        help="Keep the N most recent jobs; consider the rest for cleanup",
    )
    parser.add_argument(
        "--older-than-days", type=float, default=None,
        help="Only consider jobs older than this many days",
    )
    parser.add_argument(
        "--yes", action="store_true",
        help="Actually delete the matched job directories (default: dry-run, just list them)",
    )
    args = parser.parse_args(argv)

    if args.keep_last is None and args.older_than_days is None:
        print("Specify at least one of --keep-last N or --older-than-days D.")
        return 1

    prunable = find_prunable_jobs(
        args.output_dir, keep_last=args.keep_last, older_than_days=args.older_than_days,
    )
    if not prunable:
        print("No jobs match the given criteria.")
        return 0

    print(f"{len(prunable)} job(s) match:")
    for job in prunable:
        print(f"  {job['job_id']}  ({job['timestamp']})")

    if not args.yes:
        print("\nDry run -- nothing deleted. Re-run with --yes to actually delete these.")
        return 0

    deleted, errors = delete_jobs([job["job_dir"] for job in prunable])
    print(f"\nDeleted {deleted} job director{'y' if deleted == 1 else 'ies'}.")
    for err in errors:
        print(f"  Failed: {err}")
    return 1 if errors else 0


def main():
    """Main entry point for orchestrator CLI."""
    _reconfigure_streams()
    configure_cli_logging()
    if len(sys.argv) > 1 and sys.argv[1] == "compare":
        return _run_compare_command(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "cleanup-jobs":
        return _run_cleanup_jobs_command(sys.argv[2:])

    parser = argparse.ArgumentParser(
        description="Natural Language Molecular Docking Workflow Orchestrator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Default (low verbosity) - minimal output
  python nlp_orchestrator.py "Download ligands ATP, HEM and protein 6lu7, prepare them and dock with center 10,20,30 and box size 25,30,35"
  
  # Normal verbosity - show service logs
  python nlp_orchestrator.py --verbose normal "Download 6lu7 and ATP, prepare and dock"
  
  # MCP demo mode - show full JSON-RPC communication
  python nlp_orchestrator.py --verbose mcp_demo "Download 6lu7 and ATP, prepare and dock"
  
  # Interactive mode
  python nlp_orchestrator.py --interactive
  
  # Health check
  python nlp_orchestrator.py --check-health

  # Compare results across jobs
  python nlp_orchestrator.py compare orchestrator_output/job_A orchestrator_output/job_B

  # List old jobs older than 30 days (dry run -- add --yes to actually delete)
  python nlp_orchestrator.py cleanup-jobs --older-than-days 30

An LLM provider's API key goes in LLM_API_KEY (.env under Docker Compose), never on the command line.
"""
    )
    parser.add_argument(
        "command",
        nargs="?",
        help="Natural language workflow command"
    )
    parser.add_argument(
        "--interactive", "-i",
        action="store_true",
        help="Run in interactive mode"
    )
    parser.add_argument(
        "--llm-provider",
        default=os.getenv("LLM_PROVIDER") or NO_LLM_PROVIDER,
        help=f"LLM provider name: {', '.join(LLM_PROVIDERS)}, or none (default: LLM_PROVIDER, else none)"
    )
    parser.add_argument(
        "--llm-endpoint",
        default=os.getenv("LLM_ENDPOINT", "http://localhost:11434"),
        help="LLM API endpoint URL (default: LLM_ENDPOINT, else http://localhost:11434)"
    )
    parser.add_argument(
        "--llm-model",
        default=os.getenv("LLM_MODEL", ""),
        help="LLM model name to use (default: LLM_MODEL)"
    )
    parser.add_argument(
        "--llm-api-key",
        help="Deprecated: other users can read it in the process list. Export the key as LLM_API_KEY instead."
    )
    parser.add_argument(
        "--llm-base-url",
        default=os.getenv("LLM_BASE_URL"),
        help="Base URL for openai_compatible servers (e.g. http://localhost:1234/v1 for LM Studio) or to override metacentrum's default gateway URL"
    )
    parser.add_argument(
        "--output-dir",
        default="./orchestrator_output",
        help="Base directory for workflow outputs (default: ./orchestrator_output)"
    )
    parser.add_argument(
        "--protein-file",
        help="Path to a local protein .pdb/.cif/.mmcif file to use instead of downloading from RCSB"
    )
    parser.add_argument(
        "--ligand-files",
        action="append",
        help="Path to a local ligand file (.sdf/.mol/.mol2/.pdbqt) to use instead of downloading from RCSB. "
             "Repeat the flag for multiple ligands (e.g. --ligand-files a.sdf --ligand-files b.sdf)."
    )
    parser.add_argument(
        "--ligand-folder",
        help="Path to a directory of local ligand files (.sdf/.mol/.mol2/.pdbqt, scanned recursively) "
             "to dock against, instead of --ligand-files or ligand IDs in the command."
    )
    parser.add_argument(
        "--check-health",
        action="store_true",
        help="Check health of all services and exit"
    )
    parser.add_argument(
        "--list-models",
        action="store_true",
        help="List available models from selected LLM provider and exit"
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging"
    )
    parser.add_argument(
        "--verbose",
        choices=["low", "normal", "mcp_demo"],
        default="low",
        help="Verbosity level: 'low' (minimal, step summaries only), 'normal' (show service logs), 'mcp_demo' (every Tool call and its full result)"
    )
    parser.add_argument(
        "--clarification-mode",
        choices=list(CLARIFICATION_MODES),
        default=os.getenv("CLARIFICATION_MODE", CLARIFICATION_MODE_HYBRID),
        help="Missing-parameter clarification mode: 'hybrid' (default, LLM + deterministic checks) or 'legacy' (deterministic-only)."
    )

    args = parser.parse_args()
    if args.llm_api_key is not None:
        print("Warning: --llm-api-key is deprecated. Export the key as LLM_API_KEY instead.", file=sys.stderr)
    else:
        args.llm_api_key = os.getenv("LLM_API_KEY")

    # argparse checks --clarification-mode, but not a default taken from
    # the environment: an unknown value would silently become hybrid.
    env_mode = os.getenv("CLARIFICATION_MODE")
    if env_mode is not None and env_mode not in CLARIFICATION_MODES:
        parser.error(
            f"CLARIFICATION_MODE={env_mode!r} is not a clarification mode; use one of {', '.join(CLARIFICATION_MODES)}"
        )

    # A bad local-file flag would only surface later as a clarification
    # question no answer can fix; report it before any LLM call or prompt.
    problems = _local_input_problems(args.protein_file, args.ligand_files, args.ligand_folder)
    if problems:
        for problem in problems:
            print(problem)
        return 1

    # Set verbosity level
    global current_verbosity
    if args.verbose == "low":
        current_verbosity = VERBOSITY_LOW
    elif args.verbose == "normal":
        current_verbosity = VERBOSITY_NORMAL
    elif args.verbose == "mcp_demo":
        current_verbosity = VERBOSITY_MCP_DEMO
        # Don't set DEBUG level - we'll use custom output instead
    
    if args.debug:
        configure_cli_logging(debug=True)

    llm_client = None
    if is_llm_configured(args.llm_provider):
        llm_client = create_llm_client(
            provider=args.llm_provider,
            endpoint=args.llm_endpoint,
            model=args.llm_model,
            api_key=args.llm_api_key,
            base_url=args.llm_base_url,
        )
    try:  # the CLI's composition root: the tool-call adapter, from MCP_*_URL and MCP_SHARED_SECRET
        settings = load_tool_service_settings()
    except ConfigError as exc:
        print(f"❌ {exc}")
        return 1
    tools = HttpToolServices(settings.urls, settings.secret)
    orchestrator = WorkflowOrchestrator(output_base=args.output_dir, tools=tools, verbosity=current_verbosity,
                                        ligand_folder_roots=(*load_ligand_folder_roots(args.output_dir), Path.cwd()))
    parser_obj = WorkflowParser()
    # Handle special commands
    if args.check_health:
        return _check_health(llm_client, args, orchestrator)

    if llm_client is None and (args.list_models or args.interactive or args.command):
        print(NO_LLM_MESSAGE)
        return 1
    if not args.llm_model and (args.interactive or args.command):
        print(NO_MODEL_MESSAGE.format(provider=args.llm_provider))
        return 1
    if args.ligand_folder and args.ligand_files and (args.interactive or args.command):
        print("❌ --ligand-folder and --ligand-files cannot be used together; give one of them.")
        return 1

    if args.list_models:
        print(f"Available models for provider '{args.llm_provider}':")
        models = llm_client.list_models()
        if models:
            for model in models:
                print(f"  - {model}")
        else:
            print("  No models found or provider endpoint not accessible")
        return 0
    
    # Interactive mode
    if args.interactive:
        return _run_interactive_loop(
            llm_client=llm_client,
            orchestrator=orchestrator,
            parser_obj=parser_obj,
            clarification_mode=args.clarification_mode,
            protein_file=args.protein_file,
            ligand_files=args.ligand_files,
            ligand_folder=args.ligand_folder,
        )

    # Single command mode
    if args.command:
        return process_workflow(
            args.command,
            llm_client,
            orchestrator,
            parser_obj,
            clarification_mode=args.clarification_mode,
            protein_file=args.protein_file,
            ligand_files=args.ligand_files,
            ligand_folder=args.ligand_folder,
        )
    else:
        parser.print_help()
        return 1


#: The CLI flag that gives each local input Parameter.
_INPUT_FLAGS = {"protein_file": "--protein-file", "ligand_files": "--ligand-files", "ligand_folder": "--ligand-folder"}


def _local_input_problems(
    protein_file: Optional[str], ligand_files: Optional[List[str]], ligand_folder: Optional[str]
) -> List[str]:
    """One line per local-file flag that names no usable input, with the flag
    and its path (the Session's precheck, ``local_input_problems``)."""
    problems = local_input_problems(
        {"protein_file": protein_file, "ligand_files": ligand_files, "ligand_folder": ligand_folder})
    return [f"❌ {_INPUT_FLAGS[p.key]} {p.path}: {p.reason}" for p in problems]


def _check_health(llm_client: Optional[BaseLLMClient], args: argparse.Namespace, orchestrator: WorkflowOrchestrator) -> int:
    """`--check-health`: 0 when every MCP service is healthy and the LLM, if
    one is configured, answers. No LLM is information, not a failure: the
    GUI's forms dock without one."""
    print("Checking service health...")
    print("\nLLM Provider:")
    if llm_client is None:
        llm_ok = True
        print("  ➖ not configured (only natural-language commands need one; see --llm-provider)")
    else:
        llm_ok = llm_client.check_health()
        print(f"  {'✅' if llm_ok else '❌'} {args.llm_provider} ({llm_client.endpoint})")

    print("\nMCP Services:")
    health = orchestrator.check_services_health()
    for service, ok in health.items():
        print(f"  {'✅' if ok else '❌'} {service}")

    if llm_ok and all(health.values()):
        print("\n✅ All services are healthy!")
        return 0
    print("\n❌ Some services are not healthy. Please start them first.")
    return 1


def _ask_yes_no(question: str, default_yes: bool = True) -> bool:
    """Ask a yes/no question and return True for yes, False for no."""
    while True:
        response = input(question).strip().lower()
        if not response:
            return default_yes
        if response in ["y", "yes"]:
            return True
        if response in ["n", "no"]:
            return False
        print("Please answer with 'y' or 'n'.")


def _parse_coordinate_triplet(value: str) -> Optional[List[float]]:
    """Parse coordinates from formats like '10,20,30', '(10, 20, 30)' or a bracketed list."""
    normalized = value.strip().strip("[]()").replace(" ", "")
    if not normalized:
        return None

    parts = normalized.split(",")
    if len(parts) != 3:
        return None

    try:
        return [float(p) for p in parts]
    except ValueError:
        return None


def _print_clarification_state(parser_obj: WorkflowParser) -> None:
    """Print current workflow parameters while clarification is in progress."""
    workflow = parser_obj.parsed_workflow or {"parameters": {}, "missing_required": []}
    params = workflow.get("parameters", {})
    missing = parser_obj.get_missing_parameters() if parser_obj.has_missing_parameters() else []

    print("\nCurrent clarification state:")
    print(f"  parameters: {params}")
    print(f"  missing_required: {missing}\n")


def _collect_missing_parameters_hybrid(
    parser_obj: WorkflowParser,
    llm_client: BaseLLMClient,
    max_turns: int = 8,
) -> None:
    """Hybrid clarification: deterministic branching + LLM wording/intent extraction."""
    prompt_order = ["protein_id", "ligand_ids", "center", "box_size"]
    turn = 0

    while parser_obj.has_missing_parameters() and turn < max_turns:
        turn += 1
        missing = parser_obj.get_missing_parameters()
        current_param = next((p for p in prompt_order if p in missing), missing[0])

        question = generate_llm_follow_up_question(llm_client, parser_obj, current_param)
        user_answer = input(f"{question.rstrip(':')} ").strip()

        if user_answer.lower() in {"state", "show state"}:
            _print_clarification_state(parser_obj)
            turn -= 1
            continue

        updates = extract_updates_with_llm(
            llm_client=llm_client,
            parser_obj=parser_obj,
            user_answer=user_answer,
            target_param=current_param,
        )
        # Only what this answer is about: the Parameter the loop asked for, plus any other the
        # answer names itself. The reader is shared by four callers and hands back every table
        # key its reply holds, so this loop -- the only place that knows which Parameter was
        # asked about -- is where an answer about one Parameter stops setting another.
        updates = {
            key: value for key, value in updates.items()
            if key == current_param or names_parameter(user_answer, key)
        }

        if updates:
            try:
                parser_obj.update_parameters(updates)
            except SourceError as exc:
                print(f"❌ {exc}")
        else:
            print("I could not extract a valid value from that answer. Please try again.")

        parser_obj.validate_workflow(
            {
                "services": parser_obj.parsed_workflow["services"],
                "parameters": parser_obj.parsed_workflow["parameters"],
            }
        )


def _docking_box_offer(parameters: Dict[str, Any]) -> tuple:
    """The Docking box the legacy clarification offers: ``(centre, size)``.

    With a readable local PDB (``protein_file``), its centre and a box
    covering it (``read_protein_geometry``). Otherwise no centre
    (none is meaningful before the protein is known) and the checked-in
    ``DEFAULT_BOX_SIZE``.
    """
    path = parameters.get("protein_file")
    if isinstance(path, str) and Path(path).suffix.lower() == ".pdb":
        try:
            return read_protein_geometry(path)
        except (OSError, ValueError):
            pass
    return None, list(workflow_definition.DEFAULT_BOX_SIZE)


def _collect_missing_parameters(parser_obj: WorkflowParser) -> None:
    """Collect missing or invalid required fields in short step-by-step prompts."""
    prompt_order = ["protein_id", "ligand_ids", "center", "box_size"]

    while parser_obj.has_missing_parameters():
        missing = parser_obj.get_missing_parameters()
        current_param = next((p for p in prompt_order if p in missing), missing[0])

        if current_param == "protein_id":
            issue = parser_obj.get_parameter_issue("protein_id")
            while True:
                if issue == "invalid":
                    prompt = "The protein PDB ID looks invalid. Please enter a valid 4-character ID (e.g., 6lu7): "
                else:
                    prompt = "I am missing the protein PDB ID. Please enter it (e.g., 6lu7): "

                value = input(prompt).strip()
                if parser_obj.validate_protein_id(value):
                    parser_obj.update_parameters({"protein_id": value})
                    break
                print("That protein ID looks invalid. It should be 4 alphanumeric characters.")

        elif current_param == "ligand_ids":
            while True:
                value = input("I am missing ligand IDs. Please provide comma-separated IDs (e.g., ATP,HEM): ").strip()
                ligands = [x.strip() for x in value.split(",") if x.strip()]
                if not ligands:
                    print("I need at least one ligand ID.")
                    continue
                try:
                    parser_obj.update_parameters({"ligand_ids": ligands})
                    break
                except SourceError as exc:
                    print(f"❌ {exc}")

        elif current_param == "center":
            center_offer, _ = _docking_box_offer(parser_obj.parsed_workflow["parameters"])
            if center_offer is not None and _ask_yes_no(
                f"I am missing docking box center. Use the protein's center {center_offer}? [Y/n]: "
            ):
                parser_obj.update_parameters({"center": center_offer})
            else:
                while True:
                    value = input("Please enter docking box center as x,y,z (e.g., 10,20,30): ").strip()
                    coords = _parse_coordinate_triplet(value)
                    if coords and parser_obj.validate_coordinates(coords):
                        parser_obj.update_parameters({"center": coords})
                        break
                    print("Center format is invalid. Please use exactly 3 numbers, for example: 10,20,30")

        elif current_param == "box_size":
            _, size_offer = _docking_box_offer(parser_obj.parsed_workflow["parameters"])
            if _ask_yes_no(f"I am missing docking box size. Use {size_offer}? [Y/n]: "):
                parser_obj.update_parameters({"box_size": size_offer})
            else:
                while True:
                    value = input("Please enter docking box size as x,y,z (e.g., 25,30,35): ").strip()
                    sizes = _parse_coordinate_triplet(value)
                    if sizes and parser_obj.validate_box_size(sizes):
                        parser_obj.update_parameters({"box_size": sizes})
                        break
                    print("Box size format is invalid. Please use exactly 3 numbers greater than 0, for example: 25,30,35")

        elif parser_obj.get_parameter_issue(current_param) == "out_of_range":
            bounds = load_bounds()
            low, high = bounds.low(current_param), bounds.high(current_param)
            while True:
                value = input(
                    f"{current_param} must be between {low} and {high}. Please enter a value: "
                ).strip()
                try:
                    number = float(value)
                except ValueError:
                    print(f"{value!r} is not a number.")
                    continue
                if bounds.issue(current_param, number) is None:
                    parser_obj.update_parameters({current_param: number})
                    break
                print(f"{current_param} must be between {low} and {high}.")

        elif current_param == "docking_algorithm":
            while True:
                value = normalize_docking_algorithm(
                    input("Which docking algorithm: 'moldina' (PSO) or 'vina' (Monte Carlo)? ").strip()
                )
                if value:
                    parser_obj.update_parameters({"docking_algorithm": value})
                    break
                print("Please answer 'moldina' or 'vina'.")

        # Re-run validation so missing/invalid fields are always refreshed.
        parser_obj.validate_workflow(
            {
                "services": parser_obj.parsed_workflow["services"],
                "parameters": parser_obj.parsed_workflow["parameters"],
            }
        )


def _end_unstarted_new(session: Optional[InteractiveSession], new_job: Optional[NewJob]) -> None:
    """A `new` that failed before its run started: remove the Job folder it
    made and leave the session on no Job."""
    if session is not None and session.has_active_job():
        print("No active job now: start one with 'new <request>'.")
    if new_job is not None:
        new_job.discard(session)
    elif session is not None:
        session.clear()


def process_workflow(
    user_input: str,
    llm_client: BaseLLMClient,
    orchestrator: WorkflowOrchestrator,
    parser_obj: WorkflowParser,
    clarification_mode: str = CLARIFICATION_MODE_HYBRID,
    session: Optional[InteractiveSession] = None,
    protein_file: Optional[str] = None,
    ligand_files: Optional[List[str]] = None,
    ligand_folder: Optional[str] = None,
) -> int:
    """
    Process a workflow from natural language input.

    Returns:
        Exit code (0 for success, 1 for failure)

    With a *session*, a `new` ends on its own Job or on none, never on the
    Job that was active before: a completed run, a run that started and
    failed (or was stopped), and a cancel at the confirmation activate the
    new Job; a failure before the run started clears the session and
    removes the new Job folder, which holds nothing but its Parameters.
    """
    if clarification_mode not in CLARIFICATION_MODES:
        raise ValueError(f"unknown clarification mode {clarification_mode!r}")
    new_job: Optional[NewJob] = None
    # The new Job stays when its run started or the user declined it at the
    # confirmation; on any other way out -- a refusal, an exception or Ctrl+C
    # -- the finally below removes its folder and leaves no Job active.
    started = False
    kept = False
    try:
        print("\n" + "="*80)
        print("Processing workflow request...")
        print("="*80)
        print(f"\n📝 Input: {user_input}\n")

        # Parse with LLM
        print("🤖 Parsing with LLM...")
        parsed = parse_workflow_with_llm(llm_client, user_input)

        # Add the CLI flags' local files: each replaces the LLM's path for the
        # same key, and one that contradicts another source (run_sources) is
        # refused by the validation below.
        if protein_file or ligand_files or ligand_folder:
            parsed.setdefault("parameters", {})
            if protein_file:
                parsed["parameters"]["protein_file"] = protein_file
                print(f"📁 Using local protein file: {protein_file}")
            if ligand_folder:
                parsed["parameters"]["ligand_folder"] = ligand_folder
                print(f"📁 Using local ligand folder: {ligand_folder}")
            if ligand_files:
                parsed["parameters"]["ligand_files"] = ligand_files
                print(f"📁 Using local ligand file(s): {', '.join(ligand_files)}")

        # A new Job runs every Step, whatever Step list the LLM gave, as the
        # GUI's Run Docking does: a Rerun plans from what the Job ran.
        parsed["services"] = list(WORKFLOW_STEPS)

        # Validate and enrich
        print("✅ Validating workflow...")
        workflow = parser_obj.validate_workflow(parsed)

        if not _auto_resolve_named_ligands_for_workflow(orchestrator, workflow):
            return 1
        parser_obj.validate_workflow(workflow)

        # Persist workflow parameters immediately after parsing/validation.
        new_job = start_job(orchestrator.output_base, workflow.get("parameters", {}))
        state_manager = new_job.state_manager
        
        # Show summary
        print("\n" + parser_obj.get_workflow_summary())
        

        # Check for missing parameters
        if parser_obj.has_missing_parameters():
            print("\n⚠️  I need a bit more information before running this workflow.")
            print(parser_obj.format_missing_prompt())

            # Ask only for missing/invalid fields, one short question at a time.
            if clarification_mode == CLARIFICATION_MODE_HYBRID:
                _collect_missing_parameters_hybrid(parser_obj, llm_client=llm_client)
            else:
                _collect_missing_parameters(parser_obj)

            if parser_obj.has_missing_parameters():
                print("\n❌ Could not resolve all required parameters.")
                print(parser_obj.format_missing_prompt())
                print("Try clarifying your request or run with --clarification-mode legacy.")
                return 1

            workflow = parser_obj.parsed_workflow
            # The answers are one Revision: the run reads the latest one.
            new_job.save_parameters(workflow["parameters"], source="user_clarification")
            # Ligand names typed during clarification get the same search
            # and choice as names in the request (IDs are left as they are).
            ligands_before = list(workflow["parameters"].get("ligand_ids") or [])
            if not _auto_resolve_named_ligands_for_workflow(orchestrator, workflow):
                return 1
            if workflow["parameters"].get("ligand_ids") != ligands_before:
                # The resolved IDs are a Revision of their own.
                parser_obj.update_parameters({"ligand_ids": workflow["parameters"]["ligand_ids"]})
                new_job.save_parameters(parser_obj.parsed_workflow["parameters"], source="ligand_search")
            
            print("\n" + parser_obj.get_workflow_summary())
        
        # Confirm execution
        print("\n" + "="*80)
        confirm = input("Execute this workflow? [Y/n]: ").strip().lower()
        if confirm and confirm not in ['y', 'yes']:
            print("Workflow cancelled.")
            kept = True
            # Activate session so parameter-update commands retain context.
            # Nothing ran, so a later rerun plans every Step.
            if session is not None:
                new_job.activate_declined(session)
            return 0
        
        # Execute workflow
        print("\n" + "="*80)
        print("Executing workflow...")
        print("="*80 + "\n")
        
        latest_parameters = state_manager.load_latest_parameters()
        if isinstance(latest_parameters, dict):
            workflow["parameters"] = latest_parameters

        started = True
        results = orchestrator.execute_workflow(
            workflow,
            job_id=new_job.job_id,
            state_manager=state_manager,
        )
        # The run started: whatever its ending, the session moves to this
        # Job, so a later set/rerun/save acts on it and not on the previous.
        if session is not None:
            # A rerun after a failed or stopped run also runs the Steps it
            # never reached: the run record holds what it was asked for.
            new_job.activate_ran(session, results)
        
        # Show results
        print("\n" + "="*80)
        print("WORKFLOW RESULTS")
        print("="*80)
        print(f"\nJob ID: {results['job_id']}")
        print(f"Status: {results.get('status')}")
        print(f"Services Executed: {', '.join(results['services_executed'])}")
        if not _print_run_outcome(results, "Workflow", spaced=True):
            return 1
        print(f"\nResults saved to: {orchestrator.output_base / results['job_id']}")
        return 0
        
    except Exception as e:
        # What the provider, its model or the request got wrong is not a bug: no traceback.
        expected = isinstance(e, (LLMError, LLMReplyError, SourceError))
        logger.error(f"Failed to process workflow: {e}", exc_info=not expected)
        print(f"\n❌ Failed to process workflow: {e}")
        if started and new_job is not None and session is not None:
            # What the run left in the Job folder is the last result.
            on_disk = read_results(new_job.state_manager.job_dir, strict=False)
            new_job.activate_ran(session, dict(on_disk.raw) if on_disk else None)
        return 1
    finally:
        if not (started or kept):
            _end_unstarted_new(session, new_job)


if __name__ == "__main__":
    sys.exit(main())
