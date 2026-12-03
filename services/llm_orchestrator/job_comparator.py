"""
Job Result Comparison

Reads workflow_results.json from completed job directories and compares
binding affinities across them in a ligand x job table.
"""
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common.docking_algorithm import docking_algorithm_of


def _load_results(job_dir: str) -> Dict[str, Any]:
    """Read a job directory's workflow_results.json."""
    results_file = Path(job_dir) / "workflow_results.json"
    if not results_file.exists():
        raise FileNotFoundError(f"No results found in {job_dir}")
    return json.loads(results_file.read_text())


def load_job_affinities(job_dir: str) -> Dict[str, Optional[float]]:
    """Read workflow_results.json from a job directory; return {ligand_id: best_affinity}."""
    return _affinities(_load_results(job_dir))


def _affinities(data: Dict[str, Any]) -> Dict[str, Optional[float]]:
    """{ligand_id: best_affinity} from a workflow_results.json dict.

    A job can dock the same ligand_id more than once (e.g. "two WWO ligands"),
    producing multiple dock-result entries with an identical ligand_id. Each
    occurrence after the first is disambiguated as "WWO #2", "WWO #3", etc. (in
    dock-result order) so no result is silently dropped.
    """
    dock_results = data.get("results", {}).get("dock", {}).get("results", [])

    affinities: Dict[str, Optional[float]] = {}
    seen_counts: Dict[str, int] = {}
    for r in dock_results:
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

    Every lookup tolerates absence: a run from before the fix carries no
    `preparation_version` key, and a results file need not hold the step at all.
    """
    if not isinstance(step, dict):
        step = {}
    entries = step.get(entries_key) or []
    first = entries[0] if entries and isinstance(entries[0], dict) else {}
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

    Both fixes changed every affinity the platform produces, so two runs prepared by
    different pipelines are not comparable and the Comparison view has to be able to say
    so, naming the side that differs.

    The receptor's keys stay at the top level, where this function has always put them,
    and the ligand's sit under `"ligand"`: comparison dicts built by hand carry the flat
    receptor keys and no ligand key at all, and the view reads both with `.get()`.
    """
    steps = data.get("results")
    if not isinstance(steps, dict):
        steps = {}
    receptor = _side_of(steps.get("prepare_protein") or {}, "prepared_proteins")
    # The ligand side carries its pH method because this stage made it a real choice:
    # the same ligand at pH 2.0 and pH 7.4 docks as two different molecules.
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
    if not isinstance(data, dict):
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
          "best_per_ligand": {ligand_id: (job_name, affinity)}
        }
    """
    if not job_dirs:
        raise ValueError("At least one job directory is required")

    per_job_data = [_load_results(d) for d in job_dirs]
    job_names = [data.get("job_name") or Path(d).name for d, data in zip(job_dirs, per_job_data)]
    # Two sessions named alike would share a column label: the GUI's table
    # then read a pair of values as one cell and failed, and the best job
    # per ligand couldn't say which of them it was.
    shared = {name for name in job_names if job_names.count(name) > 1}
    job_names = [
        f"{name} ({Path(d).name})" if name in shared else name for name, d in zip(job_names, job_dirs)
    ]
    algorithms = [docking_algorithm_of(data.get("results", {}).get("dock")) for data in per_job_data]
    preparation = [_preparation_of(data) for data in per_job_data]
    per_job_affinities = [_affinities(data) for data in per_job_data]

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
    }
