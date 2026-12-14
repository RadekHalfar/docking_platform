"""
Job Result Comparison

Reads workflow_results.json from completed job directories and compares
binding affinities across them in a ligand x job table.
"""
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common.docking_algorithm import docking_algorithm_of
from services.llm_orchestrator.step_outcome import copies_text
from services.llm_orchestrator.workflow_results import read_results

logger = logging.getLogger(__name__)


def _load_results(job_dir: str) -> Dict[str, Any]:
    """Read a job directory's workflow_results.json (UTF-8, a JSON object).

    Raises FileNotFoundError when there is none, and ``JsonFileError`` (an
    OSError or ValueError) naming the file when it is damaged.
    """
    results = read_results(job_dir, strict=True)
    if results is None:
        raise FileNotFoundError(f"No results found in {job_dir}")
    return dict(results.raw)


def _steps(data: Dict[str, Any]) -> Dict[str, Any]:
    """The results file's per-step results; ``{}`` when absent, null or not an object."""
    steps = data.get("results")
    return steps if isinstance(steps, dict) else {}


def _dock_step(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    dock = _steps(data).get("dock")
    return dock if isinstance(dock, dict) else None


def _dock_entries(data: Dict[str, Any]) -> List[Any]:
    dock = _dock_step(data)
    entries = dock.get("results") if dock is not None else None
    return entries if isinstance(entries, list) else []


def _is_affinity(value: Any) -> bool:
    return value is None or (isinstance(value, (int, float)) and not isinstance(value, bool))


def load_job_affinities(job_dir: str) -> Dict[str, Optional[float]]:
    """Read workflow_results.json from a job directory; return {ligand_id: best_affinity}."""
    return _affinities(_load_results(job_dir), job_dir, [])


def _affinities(data: Dict[str, Any], label: str, warnings: List[str]) -> Dict[str, Optional[float]]:
    """{ligand_id: best_affinity} from a workflow_results.json dict.

    A job can dock the same ligand_id more than once (e.g. "two WWO ligands"),
    producing multiple dock-result entries with an identical ligand_id. Each
    occurrence after the first is disambiguated as "WWO #2", "WWO #3", etc. (in
    dock-result order) so no result is silently dropped.

    An entry that is not an object, has no string ``ligand_id`` or a
    ``best_affinity`` that is not a number is left out; each one is logged and
    described in *warnings*, naming *label*.
    """
    affinities: Dict[str, Optional[float]] = {}
    seen_counts: Dict[str, int] = {}
    for index, r in enumerate(_dock_entries(data), start=1):
        if not isinstance(r, dict) or not isinstance(r.get("ligand_id"), str):
            problem = f"{label}: dock result {index} has no ligand_id, left out"
        elif not _is_affinity(r.get("best_affinity")):
            problem = (
                f"{label}: ligand {r['ligand_id']} has a best_affinity that is not a number "
                f"({r.get('best_affinity')!r}), left out"
            )
        else:
            problem = None
        if problem:
            logger.warning("Comparison: %s", problem)
            warnings.append(problem)
            continue
        ligand_id = r["ligand_id"]
        seen_counts[ligand_id] = seen_counts.get(ligand_id, 0) + 1
        occurrence = seen_counts[ligand_id]
        key = ligand_id if occurrence == 1 else f"{ligand_id} #{occurrence}"
        affinities[key] = r.get("best_affinity")

    return affinities


def _value_of(values: List[Any]) -> Any:
    """What a Job's entries say about one field: their value when they agree,
    else their distinct values as text, sorted and joined with " + "."""
    if not values:
        return None
    if all(value == values[0] for value in values):
        return values[0]
    return " + ".join(sorted({"none" if value is None else str(value) for value in values}))


def _ph_of(entry: Dict[str, Any]) -> Any:
    """The pH a prepared entry was protonated at; None when none was applied."""
    params = entry.get("preparation_params")
    if entry.get("ph_applied") is not True or not isinstance(params, dict):
        return None
    ph = params.get("ph")
    return float(ph) if isinstance(ph, int) else ph


def _side_of(step: Any, entries_key: str, fields: Dict[str, str]) -> Dict[str, Any]:
    """One preparation step's identity: its version, the *fields* (name: entry
    key) of all its prepared entries, and the pH, left out when none was applied.

    Read from the step result rather than the run's timestamp, because
    `workflow_results.json` merges steps across runs and can hold a `prepare_protein` or
    `prepare_ligands` block older than its `dock` block.

    Every lookup tolerates absence: a run that predates versioning carries no
    `preparation_version` key, and a results file need not hold the step at all.
    """
    if not isinstance(step, dict):
        step = {}
    listed = step.get(entries_key)
    entries = [e for e in listed if isinstance(e, dict)] if isinstance(listed, list) else []
    version = _value_of([e.get("preparation_version") for e in entries])
    side = {"version": step.get("preparation_version", version)}
    for name, key in fields.items():
        side[name] = _value_of([e.get(key) for e in entries])
    ph = _value_of([_ph_of(e) for e in entries])
    if ph is not None:
        side["ph"] = ph
    return side


def _preparation_of(data: Dict[str, Any]) -> Dict[str, Any]:
    """Which preparation -- receptor and ligand -- produced this job's results.

    Two runs prepared by different pipelines are not comparable, and the Comparison view
    has to be able to say so, naming the side that differs.

    The receptor's keys sit at the top level and the ligand's under `"ligand"`; readers
    use `.get()` for both, since a comparison dict may carry no ligand key at all.
    """
    steps = _steps(data)
    fields = {"method": "conversion_method", "charges": "charges"}
    receptor = _side_of(steps.get("prepare_protein"), "prepared_proteins", fields)
    # The ligand side carries its pH method: a ligand protonated by a different method is
    # a different molecule to the docking engine.
    ligand = _side_of(
        steps.get("prepare_ligands"), "prepared_ligands", {**fields, "ph_method": "ph_method"}
    )
    return {**receptor, "ligand": ligand}


def preparation_of_job(job_dir: Any) -> Optional[Dict[str, Any]]:
    """The receptor and ligand preparation that produced a job's results, or None.

    The same shape as one entry of `compare_jobs`' ``"preparation"``. None when the job has
    no readable results file: a caller saving a bundle records that rather than failing.
    """
    try:
        data = _load_results(str(job_dir))
    except (OSError, ValueError):
        return None
    return _preparation_of(data)


def _describe_preparation(side: Any) -> str:
    """One side of one job's preparation, in words."""
    side = side if isinstance(side, dict) else {}
    version = side.get("version")
    parts = [side.get("method") or "unknown method", side.get("charges") or "no charges"]
    if side.get("ph_method"):
        parts.append(str(side["ph_method"]))
    if side.get("ph") is not None:
        parts.append(f"pH {side['ph']}")
    label = f"version {version}" if version else "before versioning"
    return f"{label} ({', '.join(map(str, parts))})"


def _receptor_side(entry: Any) -> Any:
    """The receptor's keys, which live at the top of the entry."""
    if not isinstance(entry, dict):
        return entry
    return {key: entry.get(key) for key in ("version", "method", "charges", "ph")}


def _ligand_side(entry: Any) -> Any:
    """The ligand's keys, nested under `"ligand"`; absent from a comparison built without
    ligand preparation data."""
    if not isinstance(entry, dict):
        return None
    side = entry.get("ligand")
    return side if isinstance(side, dict) else None


#: The two sides a comparison can differ on, each named as the warning names it.
_PREPARATION_SIDES = (("receptor", _receptor_side), ("ligand", _ligand_side))


def preparation_warning(comparison: Dict[str, Any]) -> Optional[str]:
    """The caveat for a comparison whose jobs were not prepared the same way, or None.

    Each preparation version changes every affinity the pipeline produces, so runs
    prepared by different versions or methods are not comparable even though both are
    kcal/mol. The warning names the side that
    differs, because "the ligands were protonated differently" and "the receptor was
    built differently" send a reader to different places.

    Two runs of the same pipeline give identical sides and are not warned about, and a
    comparison built without preparation data at all is left alone.

    Returns plain text: a front end that shows it as HTML escapes it itself.
    """
    preparation = comparison.get("preparation")
    if not preparation or len(preparation) < 2:
        return None

    differing = []
    for name, read in _PREPARATION_SIDES:
        sides = [read(entry) for entry in preparation]
        if any(side != sides[0] for side in sides[1:]):
            differing.append((name, sides))
    if not differing:
        return None

    jobs = comparison.get("jobs") or [f"job {index + 1}" for index in range(len(preparation))]
    described = "; ".join(
        f"{job} — "
        + ", ".join(f"{name} {_describe_preparation(sides[index])}"
                    for name, sides in differing)
        for index, job in enumerate(jobs)
    )
    names = " and ".join(name for name, _ in differing)
    return (
        f"⚠ These runs used different {names} preparations, so their affinities are "
        f"not comparable: {described}."
    )


def _affinity_scope_of(data: Dict[str, Any]) -> str:
    """Whether a job's affinities are per ligand, for co-docked assemblies, or both
    (``"assembly, ligand"``). An entry without ``affinity_scope`` -- every run before
    co-docking -- is per ligand."""
    scopes = {
        "assembly" if entry.get("affinity_scope") == "assembly" else "ligand"
        for entry in _dock_entries(data) if isinstance(entry, dict)
    }
    return ", ".join(sorted(scopes)) if scopes else "ligand"


def _assemblies_of(data: Dict[str, Any]) -> Dict[str, List[str]]:
    """A job's co-docked assemblies: ``{assembly id: [ligand ids]}``, from the entries' own
    ``ligand_ids``."""
    return {
        str(entry.get("ligand_id")): [str(ligand) for ligand in entry["ligand_ids"]]
        for entry in _dock_entries(data)
        if isinstance(entry, dict) and entry.get("affinity_scope") == "assembly"
        and isinstance(entry.get("ligand_ids"), list)
    }


def scope_warning(comparison: Dict[str, Any]) -> Optional[str]:
    """One plain-text warning line naming every job of *comparison* whose affinities are for a
    co-docked assembly, or None when no job has one.

    An assembly's affinity is the engine's estimate for all its copies at once, so it is not
    comparable with a per-ligand affinity -- the same shape of warning as
    :func:`preparation_warning`."""
    assemblies = comparison.get("assemblies") or []
    jobs = comparison.get("jobs") or []
    named = [
        (jobs[index] if index < len(jobs) else f"job {index + 1}",
         "; ".join(filter(None, (copies_text(ids) for ids in held.values()))))
        for index, held in enumerate(assemblies) if held
    ]
    if not named:
        return None
    if len(named) == 1:
        [(job, copies)] = named
        subject = f"{job} reports"
        copies_note = f" ({copies})"
    else:
        subject = " and ".join(f"{job} ({copies})" for job, copies in named) + " report"
        copies_note = ""
    return (
        f"⚠ {subject} one affinity for a co-docked assembly{copies_note}, which is not "
        "comparable with per-ligand affinities."
    )


def compare_jobs(job_dirs: List[str]) -> Dict[str, Any]:
    """
    Compare binding affinities across multiple completed job runs.

    Returns:
        {
          "ligands": sorted list of all ligand IDs across all jobs,
          "jobs": list of job display names (user-supplied job_name, falling
                   back to the job directory basename when unnamed; a name
                   shared by several jobs gets each one's directory
                   basename appended, so every column is distinct),
          "algorithms": docking_algorithm per job, aligned with "jobs",
          "preparation": per job, aligned with "jobs": the receptor's
                   {version, method, charges, ph} with the ligand's
                   {version, method, charges, ph_method, ph} under "ligand"
                   ("ph" only where a pH was applied; a field the job's
                   entries disagree on joins their values). A run
                   from before either fix reads as version None on that side,
                   so a cross-version comparison is visible whichever side
                   changed,
          "affinity_scope": per job, aligned with "jobs": "ligand",
                   "assembly" (a co-docked run), or "assembly, ligand",
          "assemblies": per job, aligned with "jobs": {assembly id: [ligand
                   ids]} of its co-docked assemblies ({} for none),
          "affinities": list-of-lists [ligand_idx][job_idx] = float|None,
          "best_per_ligand": {ligand_id: (job_name, affinity)},
          "warnings": one line per job or dock result left out because it
                   could not be read (empty when everything was)
        }

    A job directory without a readable results file, and a dock result
    without a usable ligand_id or affinity, are left out rather than failing
    the whole Comparison; each is logged. Raises ValueError when no job
    directory could be read at all.
    """
    if not job_dirs:
        raise ValueError("At least one job directory is required")

    warnings: List[str] = []
    readable: List[Tuple[str, Dict[str, Any]]] = []
    for d in job_dirs:
        try:
            readable.append((d, _load_results(d)))
        except (OSError, ValueError) as exc:
            problem = f"{d}: results could not be read, left out ({exc})"
            logger.warning("Comparison: %s", problem)
            warnings.append(problem)
    if not readable:
        raise ValueError("No readable results in any of: " + ", ".join(map(str, job_dirs)))
    job_dirs = [d for d, _ in readable]
    per_job_data = [data for _, data in readable]

    def _name(d: str, data: Dict[str, Any]) -> str:
        name = data.get("job_name")
        return name if isinstance(name, str) and name else Path(d).name

    job_names = [_name(d, data) for d, data in zip(job_dirs, per_job_data)]
    # Two sessions named alike would share a column label: the GUI's table
    # then read a pair of values as one cell and failed, and the best job
    # per ligand couldn't say which of them it was.
    shared = {name for name in job_names if job_names.count(name) > 1}
    job_names = [
        f"{name} ({Path(d).name})" if name in shared else name for name, d in zip(job_names, job_dirs)
    ]
    algorithms = [docking_algorithm_of(_dock_step(data)) for data in per_job_data]
    preparation = [_preparation_of(data) for data in per_job_data]
    affinity_scope = [_affinity_scope_of(data) for data in per_job_data]
    assemblies = [_assemblies_of(data) for data in per_job_data]
    per_job_affinities = [
        _affinities(data, f"{name} ({Path(d).name})", warnings)
        for name, d, data in zip(job_names, job_dirs, per_job_data)
    ]

    ligands = sorted({ligand_id for affinities in per_job_affinities for ligand_id in affinities})

    affinity_table: List[List[Optional[float]]] = []
    best_per_ligand: Dict[str, Tuple[str, float]] = {}

    for ligand_id in ligands:
        row = [affinities.get(ligand_id) for affinities in per_job_affinities]
        affinity_table.append(row)

        candidates = [(job_names[i], val) for i, val in enumerate(row) if val is not None]
        if candidates:
            # Most negative kcal/mol = strongest predicted binding.
            best_per_ligand[ligand_id] = min(candidates, key=lambda pair: pair[1])

    return {
        "ligands": ligands,
        "jobs": job_names,
        "algorithms": algorithms,
        "preparation": preparation,
        "affinity_scope": affinity_scope,
        "assemblies": assemblies,
        "affinities": affinity_table,
        "best_per_ligand": best_per_ligand,
        "warnings": warnings,
    }
