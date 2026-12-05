"""
Job Result Comparison

Reads workflow_results.json from completed job directories and compares
binding affinities across them in a ligand x job table.
"""
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common.docking_algorithm import docking_algorithm_of
from common.file_io import load_json_dict

logger = logging.getLogger(__name__)


def _load_results(job_dir: str) -> Dict[str, Any]:
    """Read a job directory's workflow_results.json (UTF-8, a JSON object).

    Raises FileNotFoundError when there is none, and ``JsonFileError`` (an
    OSError or ValueError) naming the file when it is damaged.
    """
    data = load_json_dict(Path(job_dir) / "workflow_results.json")
    if data is None:
        raise FileNotFoundError(f"No results found in {job_dir}")
    return data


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


def _side_of(
    step: Dict[str, Any], entries_key: str, *, with_ph: bool = False
) -> Dict[str, Any]:
    """One preparation step's identity: its version, converter, charge model and pH method.

    Read from the step result rather than the run's timestamp, because
    `workflow_results.json` merges steps across runs and can hold a `prepare_protein` or
    `prepare_ligands` block older than its `dock` block.

    Every lookup tolerates absence: a run that predates versioning carries no
    `preparation_version` key, and a results file need not hold the step at all.
    """
    if not isinstance(step, dict):
        step = {}
    entries = step.get(entries_key)
    first = entries[0] if isinstance(entries, list) and entries and isinstance(entries[0], dict) else {}
    side = {
        "version": step.get("preparation_version", first.get("preparation_version")),
        "method": first.get("conversion_method"),
        "charges": first.get("charges"),
    }
    if with_ph:
        side["ph_method"] = first.get("ph_method")
    return side


def _preparation_of(data: Dict[str, Any]) -> Dict[str, Any]:
    """Which preparation -- receptor and ligand -- produced this job's results.

    Two runs prepared by different pipelines are not comparable, and the Comparison view
    has to be able to say so, naming the side that differs.

    The receptor's keys sit at the top level and the ligand's under `"ligand"`; readers
    use `.get()` for both, since a comparison dict may carry no ligand key at all.
    """
    steps = _steps(data)
    receptor = _side_of(steps.get("prepare_protein") or {}, "prepared_proteins")
    # The ligand side carries its pH method: a ligand protonated by a different method is
    # a different molecule to the docking engine.
    ligand = _side_of(
        steps.get("prepare_ligands") or {}, "prepared_ligands", with_ph=True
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
                   {version, method, charges} with the ligand's
                   {version, method, charges, ph_method} under "ligand". A run
                   from before either fix reads as version None on that side,
                   so a cross-version comparison is visible whichever side
                   changed,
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
        "affinities": affinity_table,
        "best_per_ligand": best_per_ligand,
        "warnings": warnings,
    }
