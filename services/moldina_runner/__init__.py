"""
Moldina Runner Service

This service runs Moldina for molecular docking calculations using WSL on Windows.
Moldina is an advanced molecular docking tool using Particle Swarm Optimization (PSO)
built on top of AutoDock Vina. The same binary also runs the classic Vina
(1.1.2-era) Monte Carlo search when the PSO flags are omitted -- selected
with ``docking_algorithm`` (see ``common/docking_algorithm.py``).

On Windows: Uses WSL (Windows Subsystem for Linux) to run Moldina
On Linux: Runs Moldina directly

Tool: run_docking
- Performs molecular docking with Moldina (PSO, default) or Vina (Monte Carlo)
- Requires prepared PDBQT files for receptor and ligands
- Returns docking results with binding affinities and poses
"""
from __future__ import annotations
import os
import shlex
import platform
import subprocess
import logging
import shutil
import tempfile
import threading
import time
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Callable, Dict, Iterator, List, Optional, Any, Sequence, Tuple, Union

from common.docking_algorithm import (
    DEFAULT_DOCKING_ALGORITHM,
    DOCKING_ALGORITHMS,
    cpus_per_ligand,
    normalize_docking_algorithm,
)
from common.docking_stop import (
    docking_stop_requested,
    new_run_id,
    request_docking_stop,
    run_file_path,
    validate_run_id,
)
from common import batch_status as rule
from common.config import ServerSettings, load_server_settings
from common.docking_budget import co_dock_seconds
from common.docking_bounds import APPLIED_PARAMS, load_bounds
from common.docking_box import box_holds_any, require_docking_box
from common.docking_seed import new_seed, validate_seed
from common.file_io import atomic_write_json
from common.receptor_files import receptor_atoms
from common.tool_errors import MCPToolError
from common.utils import ensure_directory, compute_file_checksum, sanitize_filename

from .pose_table import parse_mode_table

logger = logging.getLogger(__name__)


def _read_cgroup_cpu_quota() -> Optional[int]:
    """Read the configured cgroup CPU quota (v2 first, then v1) as a whole
    number of cores, or None if no quota is enforced / the files aren't
    readable (e.g. running outside a container)."""
    # cgroup v2: single file "<quota> <period>" in microseconds, or
    # "max <period>" if no quota is enforced.
    try:
        with open("/sys/fs/cgroup/cpu.max") as f:
            quota_str, period_str = f.read().split()
        if quota_str != "max":
            quota, period = int(quota_str), int(period_str)
            if quota > 0 and period > 0:
                return quota // period
    except (OSError, ValueError):
        pass

    # cgroup v1: separate quota/period files; quota is -1 when unlimited.
    try:
        with open("/sys/fs/cgroup/cpu/cpu.cfs_quota_us") as f:
            quota = int(f.read().strip())
        with open("/sys/fs/cgroup/cpu/cpu.cfs_period_us") as f:
            period = int(f.read().strip())
        if quota > 0 and period > 0:
            return quota // period
    except (OSError, ValueError):
        pass

    return None


def _detect_effective_cpu_count() -> int:
    """Best-effort count of CPUs actually schedulable by this process/container.

    os.cpu_count() reports how many logical CPUs the OS exposes, but a
    Docker Compose `deploy.resources.limits.cpus` limit is enforced via a
    cgroup CFS bandwidth quota, not a CPU affinity mask — os.cpu_count()
    does not reflect it at all (confirmed in practice: a container limited
    to cpus: '4' still reports the host's full core count).

    Conversely, the configured quota alone isn't trustworthy either: the
    same compose file might be deployed on smaller hardware than the quota
    assumes (e.g. cpus: '10' run on a 4-core machine), where the quota
    simply can't bind and the physical/logical core count is the real
    ceiling. So this takes whichever of the two is smaller — never trusting
    either number alone — and falls back to os.cpu_count() outright when no
    quota is configured at all.
    """
    os_count = os.cpu_count() or 1
    quota = _read_cgroup_cpu_quota()
    if quota is None:
        return os_count
    return max(1, min(quota, os_count))


# The search numbers are clamped rather than rejected -- an LLM-parsed or slightly
# out-of-range request shouldn't hard-fail a whole job, it should just not be allowed to
# request pathological resource use or nonsensical Moldina CLI arguments -- and the reply
# reports what was applied. The bounds themselves live in common/docking_bounds.json, which
# the GUI form and the CLI read too, so a front end refuses what this would silently change.

def _clamp_docking_params(
    cpu: int,
    population: int,
    exhaustiveness: int,
    num_modes: int,
    energy_range: float,
) -> Tuple[int, int, int, int, float]:
    """Clamp run_docking's numeric parameters to sane bounds.

    cpu is clamped to this container's real schedulable CPU budget (see
    _detect_effective_cpu_count()) the same way max_workers already is --
    requesting more than that just contends with itself for no benefit.
    """
    bounds = load_bounds()
    clamped_cpu = max(1, min(int(cpu), _detect_effective_cpu_count()))
    clamped_population = bounds.clamp("population", population)
    clamped_exhaustiveness = bounds.clamp("exhaustiveness", exhaustiveness)
    clamped_num_modes = bounds.clamp("num_modes", num_modes)
    clamped_energy_range = bounds.clamp("energy_range", energy_range)

    clamped = (clamped_cpu, clamped_population, clamped_exhaustiveness, clamped_num_modes, clamped_energy_range)
    requested = (cpu, population, exhaustiveness, num_modes, energy_range)
    if clamped != requested:
        logger.warning(
            "run_docking parameters clamped: requested cpu=%s population=%s exhaustiveness=%s "
            "num_modes=%s energy_range=%s -> using cpu=%s population=%s exhaustiveness=%s "
            "num_modes=%s energy_range=%s",
            *requested, *clamped,
        )
    return clamped


def _build_docking_command(
    moldina_path: str,
    receptor: str,
    ligands: Union[str, Sequence[str]],
    config: str,
    out: str,
    *,
    algorithm: str,
    cpu: int,
    population: int,
    exhaustiveness: int,
    num_modes: int,
    energy_range: float,
    seed: Optional[int] = None,
) -> List[str]:
    """Build one invocation's Moldina command line.

    *ligands* is one path, or the paths of a co-dock call: all of them follow the one
    ``--ligand`` flag, and the binary docks them together in one box (it needs ``--out``
    for that, which this command always has).

    ``algorithm`` is a canonical name from ``DOCKING_ALGORITHMS``. PSO
    ("moldina") adds ``--population`` and ``--search_alg_PSO``; without
    them the binary runs Vina's Monte Carlo search ("vina"). The remaining
    flags are shared by both modes.

    ``seed`` is the random seed both searches honour, so two invocations of
    the same inputs with one seed produce the same poses. No seed means no
    flag: ``--seed 0``, which is what the binary falls back to, means "choose
    one" and is not reproducible.
    """
    cmd = [
        moldina_path,
        '--receptor', receptor,
        '--ligand', *([ligands] if isinstance(ligands, str) else ligands),
        '--config', config,
        '--out', out,
        '--cpu', str(cpu),
        '--exhaustiveness', str(exhaustiveness),
        '--num_modes', str(num_modes),
    ]
    if seed is not None:
        cmd += ['--seed', str(seed)]
    cmd += ['--energy_range', str(energy_range)]
    if algorithm == "moldina":
        cmd += ['--population', str(population), '--search_alg_PSO']
    return cmd


class DuplicateLigandStemError(ValueError):
    """Two ligand paths share a stem, so their poses and logs would share file names."""


class BoxMissesReceptorError(ValueError):
    """The Docking box holds no atom of the receptor, so a dock in it would score empty space."""


class CoDockLimitError(ValueError):
    """A co-dock call holds more ligands than ``MAX_CO_DOCK_LIGANDS`` allows."""


class CoDockBudgetError(ValueError):
    """A co-dock call's time estimate is past this service's own tool-runtime limit."""


# Longest assembly id; a longer one is written as a count (``complex_<N>ligands``).
_ASSEMBLY_ID_MAX = 64


def assembly_ligand_id(ligand_paths: Sequence[str]) -> str:
    """The id of a co-docked assembly: ``complex_`` and each distinct stem in first-appearance
    order joined with ``_``, a stem given n times written ``<n>x<stem>``; ``complex_2xATP``,
    ``complex_2xATP_HEM``. Longer than 64 characters it is ``complex_<N>ligands``."""
    counts = Counter(sanitize_filename(Path(path).stem) for path in ligand_paths)
    parts = [stem if n == 1 else f"{n}x{stem}" for stem, n in counts.items()]
    assembly = "complex_" + "_".join(parts)
    if len(assembly) > _ASSEMBLY_ID_MAX:
        return f"complex_{len(ligand_paths)}ligands"
    return assembly


def _check_co_dock(count: int, algorithm: str, exhaustiveness: int, settings: ServerSettings) -> None:
    """Refuse a co-dock call of *count* ligands that breaks the cap, then one whose time
    estimate is past this service's tool-runtime limit (the cap names the operator's own
    number, so it answers first). Both limits come from *settings*."""
    cap = settings.co_dock_ligands
    if count > cap:
        raise CoDockLimitError(
            f"co_dock asked for {count} ligands; at most {cap} fit one box (MAX_CO_DOCK_LIGANDS)"
        )
    estimate = co_dock_seconds(count, algorithm, exhaustiveness)
    limit = settings.tool_runtime_seconds
    if estimate > limit:
        advice = "co-dock fewer ligands, use the moldina search, or raise the limit" if (
            algorithm == "vina") else "co-dock fewer ligands, or raise the limit"
        raise CoDockBudgetError(
            f"co-docking {count} ligands with the {algorithm} search needs about {estimate} s, "
            f"past this service's MAX_JOB_RUNTIME_SECONDS of {limit}; {advice}"
        )


@dataclass(frozen=True)
class _DockUnit:
    """What one Moldina invocation docks: one ligand, or a co-docked assembly."""

    ligand_id: str
    paths: Tuple[str, ...]

    @property
    def co_dock(self) -> bool:
        return len(self.paths) > 1


@dataclass(frozen=True)
class _DockSettings:
    """The checked settings of one docking run."""

    cpu: int
    population: int
    exhaustiveness: int
    num_modes: int
    energy_range: float
    parallel: bool
    max_workers: int
    algorithm: str
    run_id: str
    co_dock: bool
    #: The random seed every invocation of this run is given, so the run is reproducible.
    seed: Optional[int] = None


class DockingRunInProgressError(MCPToolError):
    """A docking run is already live in the requested output folder."""


# One live run per output folder, keyed by realpath -> run id. Per process:
# one moldina-runner process owns the folders it docks into, and a lock file
# would outlive a crashed container and refuse every later run.
_LIVE_RUNS: Dict[str, str] = {}
_LIVE_RUNS_LOCK = threading.Lock()


def _claim_output_dir(output_dir: str, run_id: str) -> str:
    """Register *run_id* as the live run of *output_dir*; refuse if one is live."""
    key = os.path.realpath(output_dir)
    with _LIVE_RUNS_LOCK:
        live = _LIVE_RUNS.get(key)
        if live is not None:
            raise DockingRunInProgressError(
                f"a docking run is already live in {output_dir} (run {live})"
            )
        _LIVE_RUNS[key] = run_id
    return key


def _release_output_dir(key: str) -> None:
    with _LIVE_RUNS_LOCK:
        _LIVE_RUNS.pop(key, None)


@contextmanager
def _claimed_output_dir(output_dir: str, run_id: str) -> Iterator[None]:
    """*output_dir* claimed for *run_id* for the length of the block."""
    key = _claim_output_dir(output_dir, run_id)
    try:
        yield
    finally:
        _release_output_dir(key)


def _live_run_id(output_dir: str) -> Optional[str]:
    with _LIVE_RUNS_LOCK:
        return _LIVE_RUNS.get(os.path.realpath(output_dir))


def _check_box_holds_receptor(receptor_path: str, center: Tuple[float, float, float],
                              box_size: Tuple[float, float, float]) -> None:
    """Refuse a box that holds no ATOM of the receptor (its prepared PDB, else the PDBQT). A
    receptor whose atoms cannot be read is let through: that is the preparer's business."""
    atoms = receptor_atoms(receptor_path)
    if atoms and not box_holds_any(center, box_size, atoms):
        raise BoxMissesReceptorError(
            f"the Docking box (center {list(center)}, size {list(box_size)}) holds no atom of "
            f"the receptor {receptor_path}"
        )


def _check_unique_stems(ligand_paths: List[str]) -> None:
    """Refuse ligands whose stems collide: they would write the same pose and log files."""
    by_stem: Dict[str, List[str]] = {}
    for path in ligand_paths:
        by_stem.setdefault(Path(path).stem, []).append(str(path))
    duplicates = {stem: paths for stem, paths in by_stem.items() if len(paths) > 1}
    if duplicates:
        raise DuplicateLigandStemError("; ".join(
            f"duplicate ligand stem {stem!r}: {', '.join(paths)}"
            for stem, paths in duplicates.items()
        ))


def _write_docking_progress(path: str, payload: Dict[str, Any]) -> bool:
    """Atomically write a progress snapshot so readers never see a partial write.

    Returns False when the snapshot could not be written (logged).
    """
    try:
        atomic_write_json(path, payload, indent=None)
        return True
    except OSError as e:
        logger.warning(f"Failed to write docking progress file {path}: {e}")
        return False


@dataclass
class _ProcessResult:
    """Outcome of one finished Moldina process (the fields of subprocess.run's result)."""

    returncode: int
    stdout: str
    stderr: str


# How often a running Moldina process checks for a stop request (seconds).
_STOP_POLL_INTERVAL = 0.5
# Grace period between SIGTERM and SIGKILL when stopping a process (seconds).
_STOP_KILL_GRACE = 5


def _run_cancellable(
    cmd: List[str],
    stop_check: Callable[[], bool],
    timeout: float = 3600,
) -> Optional[_ProcessResult]:
    """Run *cmd* to completion, unless *stop_check()* turns true first.

    Polls every ``_STOP_POLL_INTERVAL`` seconds. On a stop request the
    process is terminated (then killed after ``_STOP_KILL_GRACE`` seconds)
    and ``None`` is returned. Raises ``subprocess.TimeoutExpired`` after
    *timeout* seconds, like ``subprocess.run(timeout=...)`` did.
    """
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + timeout
    while True:
        try:
            stdout, stderr = proc.communicate(timeout=_STOP_POLL_INTERVAL)
            return _ProcessResult(proc.returncode, stdout, stderr)
        except subprocess.TimeoutExpired:
            pass
        if stop_check():
            proc.terminate()
            try:
                proc.communicate(timeout=_STOP_KILL_GRACE)
            except subprocess.TimeoutExpired:
                _kill_and_reap(proc)
            return None
        if time.monotonic() >= deadline:
            _kill_and_reap(proc)
            raise subprocess.TimeoutExpired(cmd, timeout)


def _kill_and_reap(proc: "subprocess.Popen[str]") -> None:
    """Kill *proc* and collect it, waiting at most ``_STOP_KILL_GRACE``.

    A descendant that outlives the kill (the Windows/WSL wrapper starts one)
    keeps the pipes open, and an unbounded ``communicate()`` would then wait
    for the dock to finish on its own.
    """
    proc.kill()
    try:
        proc.communicate(timeout=_STOP_KILL_GRACE)
    except subprocess.TimeoutExpired:
        logger.warning("Moldina was killed, but a process it started still holds its output; not waiting for it")


class _DockingProgress:
    """Thread-safe tracker for docking_progress.json.

    Supports any number of ligands in flight at once (sequential docking is
    just the special case where at most one is ever "in progress"), guarding
    the shared in-memory state and the on-disk snapshot with one lock so
    concurrent starts/finishes from multiple worker threads never race or
    clobber each other.
    """

    def __init__(self, path: str, run_id: str, total: int, seed: Optional[int] = None):
        self._path = path
        self._run_id = run_id
        self._total = total
        self._seed = seed
        self._completed = 0
        self._failed = 0
        self._in_progress: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._terminal = False
        self._write_snapshot("running")

    def _write_snapshot(self, status: str, error: Optional[str] = None) -> None:
        if self._terminal:
            return  # a terminal snapshot is final
        payload: Dict[str, Any] = {
            "run_id": self._run_id,
            "total": self._total,
            "completed": self._completed,
            "failed": self._failed,
            "status": status,
            "in_progress": [
                {"ligand": ligand_id, **info}
                for ligand_id, info in self._in_progress.items()
            ],
        }
        if self._seed is not None:
            # The schema declares an integer and says the key is absent from a run recorded
            # before the seed was, so a run without one leaves it out rather than writing null.
            payload["seed"] = self._seed
        if error is not None:
            payload["error"] = error
        if _write_docking_progress(self._path, payload):
            self._terminal = status != "running"

    def start(self, ligand_id: str, index: int) -> None:
        with self._lock:
            self._in_progress[ligand_id] = {
                "index": index,
                "started_at": datetime.now(timezone.utc).isoformat(),
            }
            self._write_snapshot("running")

    def finish(self, ligand_id: str, failed: bool = False) -> None:
        with self._lock:
            self._in_progress.pop(ligand_id, None)
            self._completed += 1
            if failed:
                self._failed += 1
            self._write_snapshot("running")

    def abandon(self, ligand_id: str) -> None:
        """Drop a ligand that was stopped mid-docking (not counted as completed)."""
        with self._lock:
            self._in_progress.pop(ligand_id, None)
            self._write_snapshot("running")

    def completed(self) -> None:
        with self._lock:
            self._in_progress.clear()
            self._write_snapshot("completed")

    def failed(self, error: Optional[str] = None) -> None:
        with self._lock:
            self._in_progress.clear()
            self._write_snapshot("failed", error)

    def stopped(self) -> None:
        with self._lock:
            self._in_progress.clear()
            self._write_snapshot("stopped")


def _unit_inputs(unit: _DockUnit) -> Dict[str, Any]:
    """The input fields of a unit's entry: ``ligand_path`` for one ligand, ``ligand_ids`` and
    ``ligand_paths`` for an assembly."""
    if unit.co_dock:
        return {"ligand_ids": [Path(path).stem for path in unit.paths], "ligand_paths": list(unit.paths)}
    return {"ligand_path": unit.paths[0]}


def _missing_poses_reason(ligand_result: Dict[str, Any]) -> Optional[str]:
    """Why a ligand that exited 0 has no poses, or None when it has them."""
    if not ligand_result["modes"]:
        return "no mode table in Moldina's output"
    output_path = ligand_result["output_path"]
    if output_path is None:
        return "no output file"
    if os.path.getsize(output_path) == 0:
        return "empty output file"
    return None


class MoldinaRunner:
    """
    Moldina runner for molecular docking with PSO optimization.
    
    Supports:
    - Windows: Uses WSL (Windows Subsystem for Linux) to run Moldina
    - Linux: Runs Moldina directly
    """
    
    def __init__(self, cache_dir: Optional[str] = None, moldina_path: Optional[str] = None, 
                 wsl_distro: str = "Ubuntu", settings: Optional[ServerSettings] = None):
        """
        Initialize Moldina Runner.
        
        Args:
            cache_dir: Directory for caching results
            moldina_path: Path to Moldina executable in WSL/Linux (auto-detected if None)
            wsl_distro: WSL distribution name (default: Ubuntu)
            settings: The service's settings, whose co-dock cap and tool-runtime limit bound a
                co-dock call. The server passes its own; without them each co-dock call reads
                the environment (``load_server_settings``).
        """
        self._settings = settings
        self.cache_dir = Path(cache_dir) if cache_dir else Path.home() / ".docking_cache" / "moldina"
        ensure_directory(str(self.cache_dir))
        
        self.is_windows = platform.system() == "Windows"
        self.wsl_distro = wsl_distro
        
        # Check WSL availability on Windows
        if self.is_windows:
            if not self._check_wsl():
                raise RuntimeError("WSL not found. Please install WSL to use Moldina on Windows.")
            logger.info(f"Using WSL distribution: {self.wsl_distro}")
        
        # Detect Moldina executable
        self.moldina_path = self._find_moldina_executable(moldina_path)
        if not self.moldina_path:
            raise RuntimeError("Moldina not found. Please install Moldina in WSL/Linux.")
        
        logger.info(f"Moldina executable: {self.moldina_path}")
    
    def _check_wsl(self) -> bool:
        """
        Check if WSL is available on Windows.
        
        Returns:
            True if WSL is available, False otherwise
        """
        try:
            result = subprocess.run(['wsl', '--list'], capture_output=True, text=True, timeout=5)
            return result.returncode == 0
        except Exception as e:
            logger.error(f"WSL check failed: {e}")
            return False
    
    def _find_moldina_executable(self, custom_path: Optional[str] = None) -> Optional[str]:
        """
        Find Moldina executable in WSL/Linux.
        
        Args:
            custom_path: Custom path to Moldina executable
            
        Returns:
            Path to Moldina executable (Linux path) or None if not found
        """
        if custom_path:
            return custom_path
        
        # Common Moldina installation paths (Linux paths)
        common_paths = [
            "/home/$USER/Moldina/build/linux/release/Moldina",
            "/home/$USER/Moldina/build/linux/release/moldina",
            "$HOME/Moldina/build/linux/release/Moldina",
            "$HOME/Moldina/build/linux/release/moldina",
            "/usr/local/bin/Moldina",
            "/usr/local/bin/moldina",
            "/usr/bin/Moldina",
            "/usr/bin/moldina",
            "$HOME/.local/bin/Moldina",
            "$HOME/.local/bin/moldina",
        ]
        
        for path in common_paths:
            if self.is_windows:
                # Check if file exists in WSL using bash for env var expansion and &&
                bash_cmd = f"test -f {shlex.quote(path)} && echo exists"
                check_cmd = ['wsl', '-d', self.wsl_distro, '--', 'bash', '-lc', bash_cmd]
                try:
                    result = subprocess.run(check_cmd, capture_output=True, text=True, timeout=5)
                    if result.returncode == 0 and 'exists' in result.stdout:
                        return path
                except Exception:
                    continue
            else:
                # Direct check on Linux
                expanded_path = os.path.expandvars(path).replace('$USER', os.environ.get('USER', 'ubuntu'))
                if os.path.exists(expanded_path):
                    return expanded_path
        
        # Try which command
        if self.is_windows:
            try:
                for candidate in ('Moldina', 'moldina'):
                    result = subprocess.run(['wsl', '-d', self.wsl_distro, '--', 'which', candidate],
                                            capture_output=True, text=True, timeout=5)
                    if result.returncode == 0 and result.stdout.strip():
                        return result.stdout.strip()
            except Exception:
                pass
        else:
            for candidate in ('Moldina', 'moldina'):
                moldina_path = shutil.which(candidate)
                if moldina_path:
                    return moldina_path
        
        logger.warning("Moldina not found. Please install Moldina in WSL/Linux.")
        return None
    
    def _windows_path_to_wsl(self, windows_path: str) -> str:
        """
        Convert Windows path to WSL path.
        
        Args:
            windows_path: Windows path (e.g., C:\\Users\\...)
            
        Returns:
            WSL path (e.g., /mnt/c/Users/...)
        """
        # Use PureWindowsPath so this works correctly on Linux too
        win_path = PureWindowsPath(windows_path)

        # Convert to WSL format: C:\Users\... -> /mnt/c/Users/...
        drive = win_path.drive[0].lower()  # 'C' from 'C:'
        path_without_drive = win_path.as_posix()[len(win_path.drive):]  # strip 'C:'
        wsl_path = f"/mnt/{drive}{path_without_drive}"
        
        return wsl_path
    
    def _run_wsl_command(
        self,
        command: List[str],
        timeout: int = 3600,
        stop_check: Callable[[], bool] = lambda: False,
    ) -> Optional[_ProcessResult]:
        """
        Run command in WSL.

        Args:
            command: Command and arguments to run
            timeout: Timeout in seconds
            stop_check: Polled while running; when it returns True the
                process is stopped (see ``_run_cancellable``)

        Returns:
            The process result, or None if it was stopped. Note that
            terminating ``wsl.exe`` is not guaranteed to stop the Linux-side
            process (Windows/WSL dev mode only; the Docker deployment runs
            Moldina directly).
        """
        wsl_cmd = ['wsl', '-d', self.wsl_distro, '--'] + command
        logger.info(f"Running WSL command: {' '.join(wsl_cmd)}")

        return _run_cancellable(wsl_cmd, stop_check, timeout=timeout)
    
    def _run_process(
        self, cmd: List[str], stop_check: Callable[[], bool]
    ) -> Optional[_ProcessResult]:
        """Run one Moldina command line: through WSL on Windows, directly on Linux.

        Returns the finished process, or None when *stop_check* stopped it; raises
        ``subprocess.TimeoutExpired`` after an hour, and OSError or SubprocessError when the
        process cannot run.
        """
        if self.is_windows:
            command = ' '.join([shlex.quote(arg) for arg in cmd])
            return self._run_wsl_command(['bash', '-lc', command], stop_check=stop_check)
        return _run_cancellable(cmd, stop_check, timeout=3600)

    def _dock_unit(
        self,
        unit: _DockUnit,
        index: int,
        receptor_wsl: str,
        config_wsl: str,
        output_dir: str,
        settings: _DockSettings,
        progress: "_DockingProgress",
        stop_check: Callable[[], bool] = lambda: False,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str], bool]:
        """
        Dock one unit -- a single ligand, or a co-docked assembly -- in one Moldina invocation,
        against the already-prepared receptor/config.

        Safe to call concurrently from multiple threads for different units
        in the same batch — every path this method touches (output PDBQT, log
        file) is uniquely named per unit id, and it shares no mutable state
        with other concurrent calls besides `progress`, which is internally
        locked.

        Returns ``(result, error, stopped)``: ``(result, None, False)`` on
        success, ``(None, error_message, False)`` on failure (the message
        without the unit id; the caller prefixes it), and
        ``(None, None, True)`` when a stop was requested -- before this
        unit started (it is skipped) or while it ran (its Moldina process
        is killed). A stopped unit is neither a result nor an error.
        """
        ligand_id = unit.ligand_id
        if stop_check():
            return None, None, True
        progress.start(ligand_id, index)

        ligands_wsl = [self._linux_path(path) for path in unit.paths]
        output_prefix = os.path.join(output_dir, f"{ligand_id}_out.pdbqt")
        output_prefix_wsl = self._linux_path(output_prefix)

        # An earlier run's poses for this ligand are removed before Moldina starts, so a run
        # that writes no file of its own is a failure instead of reporting the old poses as
        # this run's. Every path here is this unit's own (unique stems), so no concurrent unit
        # of the same run can be reading it.
        try:
            Path(output_prefix).unlink(missing_ok=True)
        except OSError as e:
            logger.error(f"Cannot clear the earlier pose file for {ligand_id}: {e}")
            progress.finish(ligand_id, failed=True)
            return None, f"cannot clear the earlier pose file: {e}", False

        moldina_cmd = _build_docking_command(
            self.moldina_path, receptor_wsl, ligands_wsl, config_wsl, output_prefix_wsl,
            algorithm=settings.algorithm, cpu=settings.cpu, population=settings.population,
            exhaustiveness=settings.exhaustiveness, num_modes=settings.num_modes,
            energy_range=settings.energy_range, seed=settings.seed,
        )

        # The process run and the log write are this unit's I/O boundary:
        # an OSError there (a missing binary, an unwritable log) or a
        # subprocess failure fails this unit only. Anything else propagates
        # and ends the whole run ``failed``.
        try:
            result = self._run_process(moldina_cmd, stop_check)
        except subprocess.TimeoutExpired:
            logger.error(f"Moldina timed out for {ligand_id} (>1 hour)")
            progress.finish(ligand_id, failed=True)
            return None, "docking timed out (>1 hour)", False
        except (OSError, subprocess.SubprocessError) as e:
            logger.error(f"Moldina could not run for {ligand_id}: {e}")
            progress.finish(ligand_id, failed=True)
            return None, f"cannot run Moldina: {e}", False

        if result is None:
            logger.info(f"Moldina stopped for {ligand_id} (stop requested)")
            progress.abandon(ligand_id)
            return None, None, True

        # Save stdout/stderr as a per-unit log file unconditionally, so a
        # failure is still debuggable from disk (the error text is often on
        # stdout, not stderr).
        log_file = os.path.join(output_dir, f"{ligand_id}_moldina_output.log")
        try:
            with open(log_file, 'w') as f:
                f.write("=== STDOUT ===\n")
                f.write(result.stdout)
                f.write("\n\n=== STDERR ===\n")
                f.write(result.stderr)
        except OSError as e:
            logger.error(f"Cannot write the Moldina log for {ligand_id}: {e}")
            progress.finish(ligand_id, failed=True)
            return None, f"cannot write log: {e}", False

        if result.returncode != 0:
            logger.error(
                f"Moldina failed for {ligand_id} (exit {result.returncode}): "
                f"stdout={result.stdout!r} stderr={result.stderr!r}"
            )
            progress.finish(ligand_id, failed=True)
            return None, (
                f"exit {result.returncode}: "
                f"{result.stderr or result.stdout or '(no output captured)'}"
            ), False

        ligand_result = self._build_unit_result(unit, output_dir, result.stdout)
        missing = _missing_poses_reason(ligand_result)
        if missing is not None:
            logger.error(f"Moldina exited 0 for {ligand_id} but produced no poses ({missing})")
            progress.finish(ligand_id, failed=True)
            return None, f"no poses produced ({missing})", False
        progress.finish(ligand_id)
        return ligand_result, None, False

    def _linux_path(self, path: str) -> str:
        """*path* as the binary sees it: through WSL on Windows, absolute on Linux."""
        return self._windows_path_to_wsl(path) if self.is_windows else os.path.abspath(path)

    def stop_live_run(self, output_dir: str) -> Optional[str]:
        """Stop the run that is live in *output_dir*, if any, and return its id."""
        run_id = _live_run_id(output_dir)
        if run_id is None:
            return None
        request_docking_stop(output_dir, run_id)
        logger.info(f"Stop requested for docking run {run_id} in {output_dir}")
        return run_id

    def run_moldina_docking(
        self,
        receptor_path: str,
        ligand_paths: List[str],
        output_dir: str,
        center: Tuple[float, float, float],
        box_size: Tuple[float, float, float],
        cpu: int = 1,
        population: int = 500,
        exhaustiveness: int = 8,
        num_modes: int = 15,
        energy_range: float = 100.0,
        parallel: bool = False,
        max_workers: int = 1,
        docking_algorithm: str = DEFAULT_DOCKING_ALGORITHM,
        run_id: Optional[str] = None,
        co_dock: bool = False,
        seed: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Run Moldina docking.

        Args:
            receptor_path: Path to receptor PDBQT file
            ligand_paths: List of paths to ligand PDBQT files. An empty list is
                refused before anything is written (zero work is not success,
                and this result has no ``failed`` status).
            output_dir: Directory for output files
            center: (x, y, z) coordinates of search box center
            box_size: (x, y, z) dimensions of search box in Angstroms. Both
                must be three finite numbers (no bools), the sizes > 0
                (``common/docking_box``); anything else raises ValueError
                naming the field before any file is written.
            cpu: Number of CPUs to use per ligand
            population: Population size for PSO (minimum 5; unused in Vina mode)
            exhaustiveness: Search exhaustiveness
            num_modes: Maximum number of binding modes
            energy_range: Maximum energy difference for modes (kcal/mol)
            parallel: Dock up to max_workers ligands concurrently instead of
                one at a time (default: False, i.e. sequential)
            max_workers: Maximum number of ligands to dock concurrently when
                parallel is True — clamped to this process's own CPU count
                divided by the CPUs each ligand really uses (``cpu`` in Vina
                mode, 1 in PSO mode, which ignores ``--cpu``; see
                ``cpus_per_ligand``), so workers × CPUs never oversubscribes
                it, and to the number of ligands, whichever is smallest
            docking_algorithm: "moldina" (PSO, default) or "vina" (the
                binary's classic Monte Carlo search); aliases accepted by
                ``normalize_docking_algorithm``. Anything else raises
                ValueError before any file is written.
            run_id: the Docking run id that names this run's per-run files
                (``common/docking_stop.run_file_path``); generated when
                omitted. An id outside ``[A-Za-z0-9_-]{1,64}`` raises
                ValueError before any file is written.
            co_dock: Dock every path in *ligand_paths* together in one box, in
                one invocation (default False: one invocation per ligand).
                A path may then repeat -- each repeat is one more copy. The
                run reports one entry for the assembly, named by
                ``assembly_ligand_id``, whose affinity is the assembly's
                (``affinity_scope: "assembly"``); ``parallel`` and
                ``max_workers`` are ignored. With one ligand it is a no-op.
            seed: the random seed both searches honour, so the same inputs
                with the same seed give the same poses. A run that names
                none, or names 0 (the binary's own "choose one", which is not
                reproducible), is given a minted one; the run records the
                seed it ran with either way.

        Raises:
            DuplicateLigandStemError: two ligand paths share a stem and
                co_dock is off (nothing is written).
            CoDockLimitError: a co-dock call holds more ligands than
                ``MAX_CO_DOCK_LIGANDS`` (nothing is written).
            CoDockBudgetError: a co-dock call's time estimate
                (``common/docking_budget.co_dock_seconds``) is past this
                service's ``MAX_JOB_RUNTIME_SECONDS`` (nothing is written).
            BoxMissesReceptorError: the box holds no ATOM of the receptor,
                read from the prepared ``<base>_prepared.pdb`` beside
                *receptor_path* or else from the PDBQT; a receptor whose atoms
                cannot be read is not refused (nothing is written).
            DockingRunInProgressError: a run is already live in
                *output_dir* (nothing is written).
            RuntimeError: every ligand failed; the message lists each one.

        Returns:
            Dictionary with docking results, including the canonical
            ``docking_algorithm`` that produced them, ``applied`` (the
            search numbers the dock ran with, after clamping to
            ``common/docking_bounds.json``) and ``workers``, the
            number of ligands actually docked at a time after the clamp. ``stopped`` is True when a stop
            was requested mid-run (a ``STOP_REQUESTED`` flag file appeared in
            *output_dir*, see ``common/docking_stop.py``): no further ligands
            were started and running Moldina processes were killed.
            ``status`` is then ``"stopped"`` and ``skipped`` counts the
            ligands that were never docked (not started, or killed).
            Otherwise ``status`` is ``"ok"``, or ``"partial"`` when some
            ligand failed; ``failed_ligands`` names each failure. The run's
            progress file always ends ``completed``, ``failed`` or
            ``stopped``. Every entry carries ``co_dock`` and
            ``affinity_scope`` (``"ligand"`` or ``"assembly"``); a per-ligand
            entry has ``ligand_path``, an assembly entry ``ligand_ids`` and
            ``ligand_paths`` instead.

        Note: ligands are docked one Moldina invocation at a time per worker,
        never batched into a single invocation except when the caller asks to
        co-dock, which is bounded by ``MAX_CO_DOCK_LIGANDS``. This keeps
        per-invocation memory usage flat regardless of batch size and stops
        one bad ligand from killing the whole run — batching all ligands into
        a single process can trigger the Linux OOM killer (SIGKILL / exit -9)
        once the container's memory limit is exceeded. Running several
        single-ligand invocations concurrently (parallel=True) carries a
        similar-but-smaller memory risk, which is why the worker count is
        opt-in and capped rather than unbounded.
        """
        algorithm = normalize_docking_algorithm(docking_algorithm)
        if algorithm is None:
            raise ValueError(
                f"Unknown docking_algorithm {docking_algorithm!r}; expected one of "
                + ", ".join(repr(a) for a in DOCKING_ALGORITHMS)
            )
        if not ligand_paths:
            # Zero work is not success: a dock with no ligand has nothing to report on, and
            # this Tool's status enum has no `failed`, so it refuses before anything is written.
            raise MCPToolError("ligand_paths is empty: nothing to dock")
        center, box_size = require_docking_box(center, box_size)
        run_id = new_run_id() if run_id is None else validate_run_id(run_id)
        co_dock = bool(co_dock) and len(ligand_paths) > 1
        if co_dock:
            _check_co_dock(len(ligand_paths), algorithm, exhaustiveness,
                           self._settings or load_server_settings())
            units = [_DockUnit(assembly_ligand_id(ligand_paths), tuple(ligand_paths))]
        else:
            _check_unique_stems(ligand_paths)
            units = [_DockUnit(Path(path).stem, (path,)) for path in ligand_paths]
        _check_box_holds_receptor(receptor_path, center, box_size)

        cpu, population, exhaustiveness, num_modes, energy_range = _clamp_docking_params(
            cpu, population, exhaustiveness, num_modes, energy_range,
        )
        settings = _DockSettings(
            cpu=cpu, population=population, exhaustiveness=exhaustiveness,
            num_modes=num_modes, energy_range=energy_range, parallel=parallel,
            max_workers=max_workers, algorithm=algorithm, run_id=run_id, co_dock=co_dock,
            # 0 is the binary's fallback and means "choose one", which is not reproducible, so a
            # request that names no seed or names 0 is given one of ours instead; any other seed
            # is the caller's, and is refused here if the Tool does not accept it.
            seed=new_seed() if seed is None or seed == 0 else validate_seed(seed),
        )
        with _claimed_output_dir(output_dir, run_id):
            return self._run_claimed(
                receptor_path, ligand_paths, units, output_dir, center, box_size, settings
            )

    def _run_claimed(
        self,
        receptor_path: str,
        ligand_paths: List[str],
        units: List[_DockUnit],
        output_dir: str,
        center: Tuple[float, float, float],
        box_size: Tuple[float, float, float],
        settings: _DockSettings,
    ) -> Dict[str, Any]:
        """The body of ``run_moldina_docking`` once *output_dir* is claimed for the run."""
        ensure_directory(output_dir)
        algorithm, run_id = settings.algorithm, settings.run_id

        # Convert Windows paths to WSL paths if needed
        if self.is_windows:
            receptor_wsl = self._windows_path_to_wsl(receptor_path)
        else:
            receptor_wsl = os.path.abspath(receptor_path)

        # Config file contains only box/center parameters (new Moldina interface)
        config_path = str(run_file_path(output_dir, "center", run_id))
        config_content = f"""center_x = {center[0]}
center_y = {center[1]}
center_z = {center[2]}
size_x = {box_size[0]}
size_y = {box_size[1]}
size_z = {box_size[2]}
"""

        with open(config_path, 'w') as f:
            f.write(config_content)

        if self.is_windows:
            config_wsl = self._windows_path_to_wsl(config_path)
        else:
            config_wsl = os.path.abspath(config_path)

        # Save parameters summary (informational; one Moldina invocation per unit below)
        params_path = str(run_file_path(output_dir, "parameters", run_id))
        with open(params_path, 'w') as f:
            f.write("# Docking run parameters\n")
            f.write(f"run_id = {run_id}\n")
            f.write(f"docking_algorithm = {algorithm}\n")
            f.write(f"receptor = {receptor_wsl}\n")
            for lig in ligand_paths:
                f.write(f"ligand = {lig}\n")
            f.write(f"config = {config_wsl}\n")
            if settings.co_dock:
                f.write("co_dock = true\n")
            f.write(f"seed = {settings.seed}\n")
            # PSO ignores --cpu, as Vina mode ignores the two PSO lines below.
            if algorithm == "vina":
                f.write(f"cpu = {settings.cpu}\n")
            if algorithm == "moldina":
                f.write(f"population = {settings.population}\n")
            f.write(f"exhaustiveness = {settings.exhaustiveness}\n")
            f.write(f"num_modes = {settings.num_modes}\n")
            f.write(f"energy_range = {settings.energy_range}\n")
            if algorithm == "moldina":
                f.write("search_alg_PSO\n")

        results: List[Dict[str, Any]] = []
        errors: List[str] = []
        failed_ligands: List[Dict[str, str]] = []
        stopped_count = 0
        results_lock = threading.Lock()

        def _stop_check() -> bool:
            return docking_stop_requested(output_dir, run_id)

        def _record(
            unit: _DockUnit,
            ligand_result: Optional[Dict[str, Any]],
            error: Optional[str],
            stopped: bool,
        ) -> None:
            nonlocal stopped_count
            with results_lock:
                if stopped:
                    stopped_count += 1
                elif error is not None:
                    errors.append(f"{unit.ligand_id}: {error}")
                    failed_ligands.append(
                        {"ligand_id": unit.ligand_id, **_unit_inputs(unit), "error": error}
                    )
                else:
                    results.append(ligand_result)

        # Clamped to this container's real, schedulable CPU budget (not
        # whatever the caller guessed, and not os.cpu_count() — see
        # _detect_effective_cpu_count()'s docstring for why that's unsafe)
        # divided by the CPUs each worker's process really uses, so workers
        # × CPUs never oversubscribes it (Vina's Monte Carlo search is
        # multithreaded; PSO ignores --cpu and uses one), and to the number
        # of ligands — no point spinning up more workers than any of these
        # allows.
        workers = (
            max(1, min(
                settings.max_workers,
                _detect_effective_cpu_count() // cpus_per_ligand(algorithm, settings.cpu),
                len(units),
            ))
            if settings.parallel and len(units) > 1
            else 1
        )

        logger.info(
            f"Running {algorithm} docking run {run_id} for {len(ligand_paths)} ligand(s), "
            + ("co-docked in one invocation" if settings.co_dock
               else f"up to {workers} at a time" if workers > 1 else "one at a time")
        )

        progress_path = str(run_file_path(output_dir, "progress", run_id))
        progress = _DockingProgress(progress_path, run_id, total=len(units),
                                    seed=settings.seed)

        def _dock(idx: int, unit: _DockUnit):
            return self._dock_unit(
                unit, idx, receptor_wsl, config_wsl, output_dir, settings, progress, _stop_check,
            )

        try:
            if workers <= 1:
                for idx, unit in enumerate(units, start=1):
                    outcome = _dock(idx, unit)
                    _record(unit, *outcome)
                    if outcome[2]:
                        break
            else:
                # Units still queued when a stop arrives each see the flag on
                # entry to _dock_unit and return at once without starting.
                with ThreadPoolExecutor(max_workers=workers) as executor:
                    futures = {
                        executor.submit(_dock, idx, unit): unit
                        for idx, unit in enumerate(units, start=1)
                    }
                    for future in as_completed(futures):
                        _record(futures[future], *future.result())
        except BaseException as exc:
            # Leaving the executor block above waited for every worker, so no
            # later snapshot can overwrite this one.
            progress.failed(f"{type(exc).__name__}: {exc}")
            raise

        was_stopped = stopped_count > 0
        skipped = len(units) - len(results) - len(errors)
        if was_stopped:
            progress.stopped()
            logger.info(
                f"Moldina docking stopped on request: {len(results)} docked, "
                f"{len(errors)} failed, {skipped} not docked"
            )
        elif not results:
            message = "Moldina execution failed for all ligands: " + "; ".join(errors)
            progress.failed(message)
            raise MCPToolError(message)
        else:
            progress.completed()

        if errors:
            logger.warning(f"Moldina docking had {len(errors)} failure(s): {'; '.join(errors)}")

        # Sort by best affinity (most negative = best)
        results.sort(key=lambda x: x['best_affinity'] if x['best_affinity'] is not None else float('inf'))

        if was_stopped:
            status = "stopped"
        else:
            # Every ligand that docked is trusted; a failure makes the run partial. An empty
            # request never reaches here: it is refused before anything is written.
            status = rule.batch_status(results, errors)
        return {
            "status": status,
            "stopped": was_stopped,
            "run_id": run_id,
            "docking_algorithm": algorithm,
            "co_dock": settings.co_dock,
            "workers": workers,
            "skipped": skipped,
            "receptor": receptor_path,
            "total": len(units),
            "successful": len(results),
            "failed": len(errors),
            "errors": errors,
            "failed_ligands": failed_ligands,
            "results": results,
            "applied": {name: getattr(settings, name) for name in APPLIED_PARAMS},
            # Beside `applied`, not inside it: `applied` is what the search numbers were clamped
            # to, while the seed is what makes this run reproducible.
            "seed": settings.seed,
            "config_file": config_path,
            "parameters_file": params_path,
            "progress_file": progress_path,
            "output_dir": output_dir,
        }

    def _build_unit_result(self, unit: _DockUnit, output_dir: str, stdout: str) -> Dict[str, Any]:
        """
        Build one unit's result dict from its own Moldina invocation.

        Args:
            unit: the ligand, or the co-docked assembly, the invocation docked
            output_dir: Directory containing this unit's output/log files
            stdout: This invocation's own Moldina stdout

        Returns:
            Result dictionary for this unit. A per-ligand entry reports
            ``log_path`` only for a Vina-style ``<id>_out.log``; an assembly
            entry falls back to the ``<id>_moldina_output.log`` the runner
            writes, so the one log of the one invocation is named.
        """
        ligand_id = unit.ligand_id
        output_file = os.path.join(output_dir, f"{ligand_id}_out.pdbqt")
        log_file = os.path.join(output_dir, f"{ligand_id}_out.log")

        table = parse_mode_table(stdout)
        if table.truncated:
            logger.warning("%s: Moldina's mode table is cut off after %d mode(s); kept those",
                           ligand_id, len(table.modes))
        logger.info("Parsed %d binding modes from Moldina output", len(table.modes))
        affinity_data = table.as_result()

        log_path = log_file if os.path.exists(log_file) else None
        if log_path is None and unit.co_dock:
            runner_log = os.path.join(output_dir, f"{ligand_id}_moldina_output.log")
            log_path = runner_log if os.path.exists(runner_log) else None

        return {
            "ligand_id": ligand_id,
            **_unit_inputs(unit),
            "co_dock": unit.co_dock,
            "affinity_scope": "assembly" if unit.co_dock else "ligand",
            "output_path": output_file if os.path.exists(output_file) else None,
            "log_path": log_path,
            "best_affinity": affinity_data["best_affinity"],
            "modes": affinity_data["modes"],
            "num_modes_found": affinity_data["num_modes_found"],
            "checksum": compute_file_checksum(output_file) if os.path.exists(output_file) else None,
        }
