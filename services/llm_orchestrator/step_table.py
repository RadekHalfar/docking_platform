"""The Workflow's step table: each Step's name, the Steps whose results it consumes, and its work.

``WorkflowOrchestrator.execute_workflow`` runs the table's rows in order through one loop, which
applies the Stop guard, the reload, the header, the report, the job-log line, the checkpoint and
the recording to every row alike. A row's work only does the Step: it calls its Tool through the
context, records what later Steps need in ``context.state`` and returns the Step's result.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Collection, Dict, List, Mapping, Optional, Sequence, Tuple

from common.docking_budget import co_dock_seconds, screening_seconds
from common.docking_seed import new_seed
from common.docking_stop import (
    new_run_id,
    read_current_run,
    request_docking_stop,
    run_file_path,
    write_current_run,
)
from common.file_utils import DEFAULT_MAX_LIGAND_FILES, refuse_files_outside_roots, scan_ligand_folder
from common.tool_port import ToolServices
from common.utils import ensure_shared_directory
from services.llm_orchestrator.ligand_inputs import (
    allocate_ligand_inputs,
    distinct_ligand_ids,
    downloaded_per_copy,
    input_renames,
)
from services.llm_orchestrator.llm_policy import policy
from services.llm_orchestrator.run_sources import resolve_sources
from services.llm_orchestrator.step_outcome import dock_entry_label, interpret_step
from services.llm_orchestrator.workflow_definition import with_default_parameters
from services.llm_orchestrator.workflow_parser import LOCAL_FILE_EXTENSIONS

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# The table's types
# ---------------------------------------------------------------------------

@dataclass
class StepContext:
    """What a Step's work receives.

    ``parameters`` are reloaded before the Step; ``results`` are this run's Step results so far, by
    Step name; ``state`` is the run's state (what later Steps read), saved in each checkpoint.
    ``scratch`` lives for one run and carries values from a row's ``before_guard`` to its work.
    The callables are the orchestrator's: ``call_tool`` logs and records each Tool call,
    ``container_path`` maps a host path to the path the services see, ``say`` sends a step-level
    message. ``summarise`` sets the Step's closing line (and the job-log detail).
    """

    job_dir: Path
    parameters: Mapping[str, Any]
    results: Mapping[str, Mapping[str, Any]]
    tools: ToolServices
    state: Dict[str, Any] = field(default_factory=dict)
    scratch: Dict[str, Any] = field(default_factory=dict)
    call_tool: Callable[..., Dict[str, Any]] = lambda *a, **k: {}
    container_path: Callable[[Any], str] = str
    copy_local_input: Callable[[str, Path], str] = lambda source, dest: source
    copy_allocated: Callable[[Sequence[Any]], List[str]] = lambda allocations: []
    say: Callable[[str], None] = lambda message: None
    # Where a Ligand folder may lie, and how many ligand files it may hold.
    ligand_folder_roots: Sequence[Path] = ()
    max_ligand_files: int = DEFAULT_MAX_LIGAND_FILES
    log_details: bool = True
    summary: Optional[str] = None
    log_detail: Optional[str] = None

    def summarise(self, summary: str, log_detail: Optional[str] = None) -> None:
        self.summary = summary
        self.log_detail = log_detail


class StepIncomplete(Exception):
    """A Step's work ended without completing, with a *result* to keep on record.

    ``stopped``: the Step was stopped on request; the run is cancelled, the result is kept but the
    Step is neither executed nor checkpointed. Otherwise the run fails with *message*.
    """

    def __init__(self, message: str, result: Mapping[str, Any], *, stopped: bool = False,
                 log_detail: Optional[str] = None):
        super().__init__(message)
        self.message = message
        self.result = dict(result)
        self.stopped = stopped
        self.log_detail = log_detail or message


@dataclass(frozen=True)
class Step:
    """One row of the step table.

    ``upstream`` names the Steps whose earlier result this Step's work consumes; a Step rerun
    without its dependents would leave their results describing inputs that are gone, which
    :func:`check_services_list` refuses. ``rerun_keeps_dependents`` marks a Step whose rerun
    leaves its dependents' inputs valid: a re-download keeps the files of the input kind that did
    not change. ``title`` is the Step's header line; ``before_guard`` runs when the row is listed
    and the run is not yet cancelled, before the Stop check.
    """

    name: str
    run: Callable[[StepContext], Mapping[str, Any]]
    upstream: frozenset = frozenset()
    rerun_keeps_dependents: bool = False
    title: Optional[str] = None
    before_guard: Optional[Callable[[StepContext], None]] = None


class ServicesListError(ValueError):
    """A services list the step table cannot run as asked: a name it does not hold, or a list that
    would leave an earlier result of a later Step stale."""

    def __init__(self, services: Sequence[str], stale: Sequence[str] = (), unknown: Sequence[str] = ()):
        self.services: Tuple[str, ...] = tuple(services)
        self.stale: Tuple[str, ...] = tuple(stale)
        if unknown:
            message = f"services {list(self.services)} name no Step of the Workflow: {', '.join(map(repr, unknown))}"
        else:
            message = (f"services {list(self.services)} would leave the earlier results of "
                       f"{', '.join(self.stale)} stale; list them too")
        super().__init__(message)


def _dependents(steps: Sequence[Step]) -> Dict[str, List[str]]:
    """For each Step, the Steps that consume its result, directly or through others, in table order."""
    direct: Dict[str, set] = {row.name: set() for row in steps}
    for row in steps:
        for name in row.upstream & direct.keys():
            direct[name].add(row.name)
    closure: Dict[str, List[str]] = {}
    for row in steps:
        seen: set = set()
        todo = list(direct[row.name])
        while todo:
            name = todo.pop()
            if name not in seen:
                seen.add(name)
                todo.extend(direct[name])
        closure[row.name] = [other.name for other in steps if other.name in seen]
    return closure


# ---------------------------------------------------------------------------
# Helpers of the rows' work
# ---------------------------------------------------------------------------

def docking_timeout_seconds(
    num_ligands: int, workers: int, algorithm: str, exhaustiveness: int, co_dock: bool = False
) -> int:
    """HTTP timeout for one run_docking call (``common/docking_budget``).

    Screening docks one ligand per invocation (or up to *workers* at once), so the timeout
    scales with batch size / parallelism -- a flat 300 s cap silently fails any sequential
    batch of more than a couple of ligands.

    A co_dock call with two or more ligands is one invocation holding every ligand, so it gets
    ``co_dock_seconds``: no parallelism credit, and growth with the count as measured (n^2 for
    PSO, n^3 for Vina; two Vina copies took 1008 s where one took 33.7 s). moldina-runner
    refuses a co-dock call past its own runtime limit with the same estimate.
    """
    if co_dock and num_ligands > 1:
        return co_dock_seconds(num_ligands, algorithm, exhaustiveness)
    return screening_seconds(num_ligands, workers, algorithm, exhaustiveness)


def _after_failed_dock_call(docking_dir: Path, run_id: Optional[str], previous_run_id: Optional[str]) -> None:
    """Clean up after the dock step's run_docking call raised.

    A call that timed out on our side, or failed in transit, may have left
    its run docking in moldina-runner: stop it, so it frees its slot and
    cannot write into this folder behind a retry (harmless when the run is
    no longer live). A run that never started -- refused because another run
    is live in the folder, or rejected before its first file -- gives the
    pointer back to the run it named before, so the GUI's Stop and progress
    still reach the live run.

    I/O failures and an invalid run id are logged, never raised: the caller
    re-raises the dock error, which is the one the user needs to see. Any
    other error is a bug and propagates.
    """
    try:
        request_docking_stop(docking_dir, run_id)
    except (OSError, ValueError) as exc:
        logger.warning(f"Could not write the stop flag of docking run {run_id}: {exc}")
    if run_id is None or previous_run_id is None or run_file_path(docking_dir, "center", run_id).exists():
        return
    try:
        write_current_run(docking_dir, previous_run_id)
    except (OSError, ValueError) as exc:
        logger.warning(f"Could not point {docking_dir} back at docking run {previous_run_id}: {exc}")


def prepared_per_copy(ligand_files: Sequence[str], prepared_entries: Sequence[Mapping[str, Any]]) -> List[str]:
    """The prepared PDBQT paths to dock: for each entry of *ligand_files* (one per copy), the
    paths its input was prepared into. A repeated input is prepared once and docked once per
    copy; an input that failed to prepare docks no copy. Entries that do not name their
    ``input_path`` are docked as the preparer listed them."""
    entries = [entry for entry in prepared_entries if entry.get("pdbqt_path")]
    if not all(entry.get("input_path") for entry in entries):
        return [entry["pdbqt_path"] for entry in entries]
    by_input: Dict[str, List[str]] = {}
    for entry in entries:
        by_input.setdefault(entry["input_path"], []).append(entry["pdbqt_path"])
    return [path for ligand_file in ligand_files for path in by_input.get(ligand_file, [])]


def dock_summary(docking_result: Mapping[str, Any]) -> str:
    """The dock Step's closing line; a co-docked run names its assembly by its copies."""
    summary = f"Docking completed: {docking_result.get('successful', 0)} successful"
    if docking_result.get("co_dock"):
        labels = [dock_entry_label(entry) for entry in docking_result.get("results") or []
                  if isinstance(entry, Mapping)]
        if labels:
            summary += f" ({'; '.join(labels)})"
    return summary


# ---------------------------------------------------------------------------
# The five Steps' work
# ---------------------------------------------------------------------------

def _refuse_non_structure_files(paths: Sequence[str]) -> None:
    """Refuse a local input whose extension no structure reader takes (a
    settings file, /proc/.../environ), before anything is copied: every route
    reaches Step 1, the parser checks only its own, and a copy in the Job
    folder is served to the GUI. Any protein or ligand extension passes here;
    the parser's per-kind check stays the stricter one."""
    allowed = LOCAL_FILE_EXTENSIONS["protein"] | LOCAL_FILE_EXTENSIONS["ligand"]
    for path in paths:
        if Path(path).suffix.lower() not in allowed:
            raise ValueError(
                f"Local input file {path} is not a {'/'.join(sorted(allowed))} file; it was not copied"
            )


def get_input_files(context: StepContext) -> Dict[str, Any]:
    """Step 1: the protein and ligands, downloaded from RCSB and/or copied from local files.

    RCSB downloads and local copies live apart, and the protein apart from the ligands, so no
    input can overwrite another on the way in.
    """
    params = with_default_parameters(context.parameters)
    job_dir = context.job_dir
    sources = resolve_sources(params)
    download_dir = job_dir / "downloads"
    ensure_shared_directory(download_dir)

    local_protein_file = sources.protein_file
    if not local_protein_file and not sources.protein_id:
        raise RuntimeError(
            "No protein given: set protein_id (an RCSB PDB ID) or protein_file (a local file)"
        )

    ligand_folder = sources.ligand_folder
    if ligand_folder:
        # Every matching file in the folder is docked.
        local_ligand_files = scan_ligand_folder(
            ligand_folder, roots=context.ligand_folder_roots, max_files=context.max_ligand_files
        )
        if not local_ligand_files:
            raise ValueError(f"No ligand files found in {ligand_folder}")
        context.say(f"   \U0001f4c1 Found {len(local_ligand_files)} ligand file(s) in {ligand_folder}")
    else:
        local_ligand_files = sources.ligand_files
        _refuse_non_structure_files(local_ligand_files)
        refuse_files_outside_roots(local_ligand_files, context.ligand_folder_roots)
    if local_protein_file:
        _refuse_non_structure_files([local_protein_file])
        refuse_files_outside_roots([local_protein_file], context.ligand_folder_roots)
    remote_ligand_ids = sources.ligand_ids

    needs_remote_protein = not local_protein_file
    needs_remote_ligands = bool(remote_ligand_ids)

    download_result: Dict[str, Any] = {}
    protein_path = None
    downloaded_ligand_paths: List[str] = []

    # Local ligand files and RCSB ligand IDs can be combined: each side is fetched
    # independently and the resulting paths are merged below.
    if needs_remote_protein or needs_remote_ligands:
        download_result = context.call_tool(
            "rcsb_downloader",
            "download_structures",
            {
                "protein_id": sources.protein_id,
                # A copy is fetched once (its repeats are refused unless co-docked).
                "ligand_ids": distinct_ligand_ids(remote_ligand_ids) if needs_remote_ligands else [],
                "enable_name_resolution": False,
                "formats": params["formats"],
                "save_dir": context.container_path(download_dir),
            },
        )
        if needs_remote_protein:
            protein_path = download_result.get("protein_path")
        if needs_remote_ligands:
            downloaded_ligand_paths = downloaded_per_copy(
                download_result.get("ligand_paths", []), remote_ligand_ids
            )
    skipped = [
        note.removesuffix(" -- not docked")
        for note in interpret_step(
            "get_input_files", {"failed_ligands": download_result.get("failed_ligands")}
        ).notes
    ] if needs_remote_ligands else []

    if local_protein_file:
        local_protein_dir = ensure_shared_directory(job_dir / "local" / "protein")
        protein_path = context.copy_local_input(local_protein_file, local_protein_dir)
    if not protein_path:
        raise RuntimeError(
            f"The download returned no protein for protein_id {sources.protein_id!r}; "
            "check the PDB ID or give protein_file instead"
        )

    local_ligand_dir = job_dir / "local" / "ligands"
    if local_ligand_files:
        ensure_shared_directory(local_ligand_dir)
    allocations = allocate_ligand_inputs(downloaded_ligand_paths, local_ligand_files, local_ligand_dir)
    ligand_paths = context.copy_allocated(allocations)
    if skipped and not ligand_paths:
        raise RuntimeError("No ligand could be downloaded from RCSB: " + "; ".join(skipped))

    context.state["protein_file"] = protein_path
    context.state["ligand_files"] = ligand_paths

    protein_source = "local file" if local_protein_file else "RCSB download"
    if local_ligand_files and remote_ligand_ids:
        ligand_source = "local files + RCSB download"
    elif local_ligand_files:
        ligand_source = "local files"
    else:
        ligand_source = "RCSB download"
    context.summarise(
        f"Got protein ({protein_source}) and {len(ligand_paths)} ligand(s) ({ligand_source})",
        f"got protein ({protein_source}) and {len(ligand_paths)} ligand(s) ({ligand_source})",
    )
    return {
        **download_result,
        "protein_path": protein_path,
        "ligand_paths": ligand_paths,
        "input_renames": input_renames(allocations),
        "status": download_result.get("status", "ok"),
    }


def prepare_ligands(context: StepContext) -> Mapping[str, Any]:
    """Step 2: each distinct ligand input prepared once; the prepared paths kept one per copy."""
    params = with_default_parameters(context.parameters)
    prepared_dir = ensure_shared_directory(context.job_dir / "prepared")
    if not context.state.get("ligand_files"):
        raise RuntimeError("No ligand files available for preparation")

    result = context.call_tool(
        "ligand_preparer",
        "prepare_ligands",
        {
            "ligand_paths": list(dict.fromkeys(context.state["ligand_files"])),  # already container paths
            "output_dir": context.container_path(prepared_dir),
            "ph": params["ph"],
            "add_hydrogens": params["add_hydrogens"],
            "generate_3d": params["generate_3d"],
            "optimize": params["optimize"],
        },
    )
    prepared_ligands = prepared_per_copy(context.state["ligand_files"], result.get("prepared_ligands", []))
    context.state["prepared_ligands"] = prepared_ligands
    context.summarise(f"Prepared {len(prepared_ligands)} ligand(s)",
                      f"prepared {len(prepared_ligands)} ligand(s)")
    return result


def prepare_protein(context: StepContext) -> Mapping[str, Any]:
    """Step 3: the receptor, prepared in its own folder (a receptor sharing a stem with a ligand
    would otherwise replace that ligand's ``prepared/<stem>.pdbqt``)."""
    params = with_default_parameters(context.parameters)
    if not context.state.get("protein_file"):
        raise RuntimeError("No protein file available for preparation")

    receptor_dir = ensure_shared_directory(context.job_dir / "prepared" / "receptor")
    result = context.call_tool(
        "protein_preparer",
        "prepare_proteins",
        {
            "protein_paths": [context.state["protein_file"]],  # already a container path
            "output_dir": context.container_path(receptor_dir),
            "ph": params["ph"],
            "add_hydrogens": params["add_hydrogens"],
            "remove_waters": params["remove_waters"],
        },
    )
    proteins = result.get("prepared_proteins", [])
    if not (proteins and proteins[0].get("pdbqt_path")):
        reasons = [str(e["error"]) for e in result.get("errors", []) if isinstance(e, dict) and e.get("error")]
        message = "Protein preparation returned no prepared receptor"
        raise StepIncomplete(f"{message}: {'; '.join(reasons)}" if reasons else message, result)

    context.state["prepared_protein"] = proteins[0].get("pdbqt_path")
    context.state["prepared_protein_pdb"] = proteins[0].get("pdb_path")
    context.summarise("Protein prepared", f"{context.state['prepared_protein']}")
    return result


def mint_docking_run(context: StepContext) -> None:
    """Before the dock Step's Stop check (``common/docking_stop.py``): create the docking folder,
    mint this run's id and its search seed, and point ``current_docking_run.json`` at it. A stop arriving after this
    point is either seen by the Stop check or writes this run's own flag, which moldina-runner
    picks up mid-run; a flag left by an earlier run has another id."""
    docking_dir = ensure_shared_directory(context.job_dir / "docking_results")
    context.scratch["previous_run_id"] = read_current_run(docking_dir)
    context.scratch["docking_run_id"] = new_run_id()
    # Per run, not per Job: two runs of one Job dock the same inputs, and the seed each recorded
    # is what tells their results apart and makes either one repeatable.
    context.scratch["docking_seed"] = new_seed()
    write_current_run(docking_dir, context.scratch["docking_run_id"])


def dock(context: StepContext) -> Mapping[str, Any]:
    """Step 4: dock every prepared ligand copy into the docking box.

    A run stopped mid-docking (the flag file) keeps its partial result on record but is not
    executed or checkpointed -- a later Redock must dock everything again -- and cancels the run.
    """
    params = with_default_parameters(context.parameters)
    state = context.state
    docking_dir = context.job_dir / "docking_results"
    if not state.get("prepared_protein"):
        raise RuntimeError("No prepared protein available for docking")
    if not state.get("prepared_ligands"):
        raise RuntimeError("No prepared ligands available for docking")
    if params.get("center") is None or params.get("box_size") is None:
        raise RuntimeError("No docking box (center and box_size) set for docking")

    algorithm = params["docking_algorithm"]
    if context.log_details:
        logger.info("Docking parameters:")
        logger.info(f"  Algorithm: {algorithm}")
        logger.info(f"  Center: {params['center']}")
        logger.info(f"  Box Size: {params['box_size']}")
        logger.info(f"  Exhaustiveness: {params['exhaustiveness']}")
        logger.info(f"  Population: {params['population']}")

    parallel = bool(params["parallel"])
    max_workers = max(1, int(params["max_workers"]))
    co_dock = params.get("co_dock") is True
    timeout = docking_timeout_seconds(
        len(state["prepared_ligands"]), max_workers if parallel else 1, algorithm,
        params["exhaustiveness"], co_dock=co_dock,
    )
    run_id = context.scratch.get("docking_run_id")
    try:
        result = context.call_tool(
            "moldina_runner",
            "run_docking",
            {
                "receptor_path": state["prepared_protein"],  # already container paths
                "ligand_paths": state["prepared_ligands"],
                "output_dir": context.container_path(docking_dir),
                "center": params["center"],
                "box_size": params["box_size"],
                "cpu": params["cpu"],
                "population": params["population"],
                "exhaustiveness": params["exhaustiveness"],
                "num_modes": params["num_modes"],
                "energy_range": params["energy_range"],
                "parallel": parallel,
                "max_workers": max_workers,
                "docking_algorithm": algorithm,
                "run_id": run_id,
                "co_dock": co_dock,
                "seed": context.scratch.get("docking_seed"),
            },
            timeout=timeout,
        )
    except Exception:
        _after_failed_dock_call(docking_dir, run_id, context.scratch.get("previous_run_id"))
        raise

    counts = f"{result.get('successful', 0)} docked, {result.get('skipped', 0)} not docked"
    if result.get("stopped"):
        raise StepIncomplete(f"   ⏹ Docking stopped: {counts}", result, stopped=True,
                             log_detail=f"stopped on request -- {counts}")
    state["docking_results"] = result
    context.summarise(
        dock_summary(result),
        f"{result.get('successful', 0)} successful. "
        f"Per-ligand docking logs: {docking_dir}/<ligand_id>_moldina_output.log",
    )
    return result


def visualize(context: StepContext) -> Dict[str, Any]:
    """Step 5: the docked poses converted to SDF for client-side (3Dmol.js) viewing; the receptor
    needs no conversion, the already-prepared PDB is used as it is."""
    state = context.state
    if not state.get("prepared_protein_pdb"):
        raise RuntimeError("No prepared protein available for visualization")

    pose_results = []
    if state.get("docking_results"):
        pose_results = [r for r in state["docking_results"].get("results", []) if r.get("output_path")]

    viz_dir = ensure_shared_directory(context.job_dir / "visualization")
    if pose_results:
        # ligand-preparer converts poses one ligand at a time (Meeko round-trip, up to 3 formats
        # each), so like the dock timeout, a flat 300 s fails large batches.
        result = dict(context.call_tool(
            "ligand_preparer",
            "convert_docked_poses",
            {"pose_results": pose_results, "output_dir": context.container_path(viz_dir)},
            timeout=policy().pose_conversion_timeout(len(pose_results)),
        ))
    else:
        if context.log_details:
            logger.warning("No docked ligand poses found, skipping pose conversion")
        result = {"converted": [], "errors": [], "status": "skipped"}

    result["receptor_pdb"] = state["prepared_protein_pdb"]
    converted = len(result.get("converted", []))
    context.summarise(f"Visualization prepared: {converted} ligand(s)", f"{converted} ligand(s)")
    return result


#: The Workflow's five Steps, in order.
DEFAULT_STEPS: Tuple[Step, ...] = (
    Step("get_input_files", get_input_files, rerun_keeps_dependents=True,
         title="\U0001f4e5 STEP 1: Getting input files"),
    Step("prepare_ligands", prepare_ligands, frozenset({"get_input_files"}),
         title="\U0001f9ea STEP 2: Preparing ligands"),
    Step("prepare_protein", prepare_protein, frozenset({"get_input_files"}),
         title="\U0001f9ec STEP 3: Preparing protein"),
    Step("dock", dock, frozenset({"prepare_ligands", "prepare_protein"}),
         title="⛛️  STEP 4: Running molecular docking", before_guard=mint_docking_run),
    Step("visualize", visualize, frozenset({"dock", "prepare_protein"}),
         title="\U0001f3a8 STEP 5: Generating visualization"),
)


def check_services_list(services: Sequence[str], earlier: Collection[str],
                        steps: Sequence[Step] = DEFAULT_STEPS) -> None:
    """Refuse a services list the table cannot run without leaving a result stale.

    *earlier* names the Steps with a result already in the Job. A name not in *steps* is refused
    whatever the Job holds. A listed Step's dependents (``upstream``, transitively) must be listed
    too when they hold an earlier result, unless the Step's rerun keeps them valid.

    Raises :class:`ServicesListError`.
    """
    names = [row.name for row in steps]
    unknown = [name for name in services if name not in names]
    if unknown:
        raise ServicesListError(services, unknown=unknown)
    listed = set(services)
    dependents = _dependents(steps)
    keeps = {row.name for row in steps if row.rerun_keeps_dependents}
    stale = {
        name
        for step in listed - keeps
        for name in dependents[step]
        if name not in listed and name in earlier
    }
    if stale:
        raise ServicesListError(services, stale=[name for name in names if name in stale])
