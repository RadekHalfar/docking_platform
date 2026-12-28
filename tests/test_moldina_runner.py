"""
Tests for Moldina Runner

Tests the Moldina runner functionality including:
- WSL detection and configuration
- Path conversion (Windows <-> WSL)
- Config file generation
- Moldina execution (mocked)
- Results parsing
"""
import json
import os
import platform
import pytest
import tempfile
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess as real_subprocess
from unittest.mock import Mock, patch, MagicMock, mock_open

from common.config import ServerSettings
from services.moldina_runner import (
    CoDockBudgetError,
    CoDockLimitError,
    MoldinaRunner,
    _build_docking_command,
    _clamp_docking_params,
    _detect_effective_cpu_count,
    _DockSettings,
    _DockUnit,
    _ProcessResult,
)
from services.moldina_runner.pose_table import parse_mode_table


# Skip all tests if running on CI without WSL
pytestmark = pytest.mark.skipif(
    platform.system() == "Windows" and os.environ.get("CI") == "true",
    reason="WSL not available in CI environment"
)


def _only(output_dir, pattern):
    """The one per-run file matching *pattern* in *output_dir*."""
    matches = sorted(Path(output_dir).glob(pattern))
    assert len(matches) == 1, (pattern, sorted(p.name for p in Path(output_dir).iterdir()))
    return str(matches[0])


@pytest.fixture
def temp_dir():
    """Create temporary directory for tests"""
    tmpdir = tempfile.mkdtemp()
    yield tmpdir
    shutil.rmtree(tmpdir, ignore_errors=True)


class _FinishedProc:
    """Popen stand-in for an already-finished process, built from a
    subprocess.run-style result (returncode/stdout/stderr)."""

    def __init__(self, run_result):
        self.returncode = run_result.returncode
        self._stdout = run_result.stdout
        self._stderr = run_result.stderr

    def communicate(self, timeout=None):
        return self._stdout, self._stderr

    def terminate(self):
        pass

    def kill(self):
        pass


MODE_TABLE = (
    "mode |   affinity | dist from best mode\n"
    "     | (kcal/mol) | rmsd l.b.| rmsd u.b.\n"
    "-----+------------+----------+----------\n"
    "   1       -6.100          0          0\n"
    "   2       -5.100      12.27      13.64\n"
)
POSE_PDBQT = "MODEL 1\nREMARK VINA RESULT:    -6.100      0.000      0.000\nENDMDL\n"


def _as_docked(cmd, run_result):
    """A run result for a Moldina call that really docked.

    Most tests here fake Moldina as "exit 0" without caring about its output.
    A run only counts as docked when it printed a mode table and wrote a
    non-empty output PDBQT, so an exit-0 result without a table gets both
    (the table is appended to whatever stdout the test chose). Tests about
    runs that produce no poses build their Popen stand-in directly.
    """
    stdout = run_result.stdout if isinstance(run_result.stdout, str) else ""
    if run_result.returncode != 0 or "mode |" in stdout or "--out" not in cmd:
        return run_result
    out = cmd[cmd.index("--out") + 1]
    if Path(out).exists():
        return run_result  # the test wrote its own output
    Path(out).write_text(POSE_PDBQT)
    return Mock(returncode=0, stdout=(stdout + "\n" + MODE_TABLE), stderr=run_result.stderr)


@pytest.fixture
def mock_subprocess():
    """Mock subprocess for WSL commands.

    Docking runs Moldina through subprocess.Popen (so a stop request can
    kill it, see _run_cancellable); Popen calls are routed through
    ``mock_sub.run`` so tests keep configuring and asserting on ``.run``
    exactly as for the WSL/availability checks that still use it. An exit-0
    docking result is completed into a real docking (``_as_docked``).
    """
    with patch('services.moldina_runner.subprocess') as mock_sub:
        mock_sub.Popen.side_effect = lambda cmd, **kwargs: _FinishedProc(_as_docked(cmd, mock_sub.run(cmd)))
        mock_sub.TimeoutExpired = real_subprocess.TimeoutExpired
        mock_sub.SubprocessError = real_subprocess.SubprocessError
        yield mock_sub


@pytest.fixture
def mock_platform_windows():
    """Mock platform to simulate Windows"""
    with patch('services.moldina_runner.platform.system', return_value='Windows'):
        yield


@pytest.fixture
def mock_platform_linux():
    """Mock platform to simulate Linux"""
    with patch('services.moldina_runner.platform.system', return_value='Linux'):
        yield


class TestMoldinaRunnerInit:
    """Test Moldina runner initialization"""
    
    def test_init_with_custom_cache(self, temp_dir, mock_platform_linux):
        """Test initialization with custom cache directory"""
        with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
            runner = MoldinaRunner(cache_dir=temp_dir)
            assert runner.cache_dir == Path(temp_dir)
            assert runner.is_windows is False
    
    def test_init_default_cache(self, mock_platform_linux):
        """Test initialization with default cache directory"""
        with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
            runner = MoldinaRunner()
            expected_cache = Path.home() / ".docking_cache" / "moldina"
            assert runner.cache_dir == expected_cache
    
    def test_init_windows_no_wsl(self, mock_platform_windows, mock_subprocess):
        """Test initialization fails on Windows without WSL"""
        mock_subprocess.run.return_value = Mock(returncode=1)
        
        with pytest.raises(RuntimeError, match="WSL not found"):
            MoldinaRunner()
    
    def test_init_windows_with_wsl(self, mock_platform_windows, mock_subprocess):
        """Test initialization succeeds on Windows with WSL"""
        # Mock WSL check
        mock_subprocess.run.side_effect = [
            Mock(returncode=0),  # WSL check
            Mock(returncode=0, stdout='exists\n')  # Moldina check
        ]
        
        runner = MoldinaRunner()
        assert runner.is_windows is True
        assert runner.wsl_distro == "Ubuntu"
    
    def test_init_no_moldina(self, mock_platform_linux, mock_subprocess):
        """Test initialization fails without Moldina"""
        with patch('services.moldina_runner.shutil.which', return_value=None):
            with pytest.raises(RuntimeError, match="Moldina not found"):
                MoldinaRunner()


class TestWSLFunctionality:
    """Test WSL-related functionality"""
    
    def test_check_wsl_success(self, mock_platform_windows, mock_subprocess):
        """Test WSL check succeeds"""
        # Set return value instead of side_effect for repeated calls
        mock_subprocess.run.return_value = Mock(returncode=0, stdout='exists\n')
        
        runner = MoldinaRunner()
        # Reset to test _check_wsl independently
        mock_subprocess.run.return_value = Mock(returncode=0)
        assert runner._check_wsl() is True
    
    def test_check_wsl_failure(self, mock_platform_windows, mock_subprocess):
        """Test WSL check fails"""
        mock_subprocess.run.return_value = Mock(returncode=1)
        
        with pytest.raises(RuntimeError):
            MoldinaRunner()
    
    def test_windows_path_to_wsl(self, mock_platform_windows, mock_subprocess):
        """Test Windows to WSL path conversion"""
        mock_subprocess.run.side_effect = [
            Mock(returncode=0),  # WSL check
            Mock(returncode=0, stdout='exists\n')  # Moldina check
        ]
        
        runner = MoldinaRunner()
        
        # Test various Windows paths
        assert runner._windows_path_to_wsl(r"C:\Users\test\file.pdbqt") == "/mnt/c/Users/test/file.pdbqt"
        assert runner._windows_path_to_wsl(r"D:\Data\protein.pdb") == "/mnt/d/Data/protein.pdb"
    
    def test_run_wsl_command(self, mock_platform_windows, mock_subprocess):
        """Test running WSL command"""
        mock_subprocess.run.side_effect = [
            Mock(returncode=0),  # WSL check
            Mock(returncode=0, stdout='exists\n'),  # Moldina check
            Mock(returncode=0, stdout='test output', stderr='')  # Actual command
        ]
        
        runner = MoldinaRunner()
        result = runner._run_wsl_command(['ls', '-l'])
        
        assert result.returncode == 0
        assert result.stdout == 'test output'


class TestMoldinaExecution:
    """Test Moldina docking execution"""
    
    @pytest.fixture
    def runner_linux(self, temp_dir, mock_platform_linux):
        """Create runner for Linux"""
        with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
            return MoldinaRunner(cache_dir=temp_dir)
    
    @pytest.fixture
    def runner_windows(self, temp_dir, mock_platform_windows, mock_subprocess):
        """Create runner for Windows"""
        mock_subprocess.run.side_effect = [
            Mock(returncode=0),  # WSL check
            Mock(returncode=0, stdout='exists\n')  # Moldina check
        ]
        return MoldinaRunner(cache_dir=temp_dir)
    
    def test_run_moldina_config_generation(self, runner_linux, temp_dir, mock_subprocess):
        """Test Moldina config file generation"""
        # Create dummy input files
        receptor_path = os.path.join(temp_dir, "receptor.pdbqt")
        ligand_path = os.path.join(temp_dir, "ligand.pdbqt")
        output_dir = os.path.join(temp_dir, "output")
        
        Path(receptor_path).touch()
        Path(ligand_path).touch()
        
        # Mock subprocess for Moldina execution
        mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')
        
        runner_linux.run_moldina_docking(
            receptor_path=receptor_path,
            ligand_paths=[ligand_path],
            output_dir=output_dir,
            center=(0, 0, 0),
            box_size=(20, 20, 20),
            cpu=2,
            population=100,
            exhaustiveness=4
        )
        
        # Check center/box config file
        center_path = _only(output_dir, "center_*.txt")
        assert os.path.exists(center_path)
        with open(center_path, 'r') as f:
            center_content = f.read()
        assert 'center_x = 0' in center_content
        assert 'size_x = 20' in center_content

        # Check parameters summary file
        params_path = _only(output_dir, "parameters_*.txt")
        assert os.path.exists(params_path)
        with open(params_path, 'r') as f:
            params_content = f.read()
        assert 'receptor = ' in params_content
        assert 'search_alg_PSO' in params_content
    
    def test_run_moldina_docking_clamps_out_of_range_params(self, runner_linux, temp_dir, mock_subprocess):
        """run_docking's numeric parameters are clamped to sane bounds before
        being passed to the Moldina CLI -- e.g. a caller-supplied
        population=0 or exhaustiveness=999 must not reach the subprocess
        call unmodified."""
        receptor_path = os.path.join(temp_dir, "receptor.pdbqt")
        ligand_path = os.path.join(temp_dir, "ligand.pdbqt")
        output_dir = os.path.join(temp_dir, "output")
        Path(receptor_path).touch()
        Path(ligand_path).touch()

        mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')

        with patch(
            'services.moldina_runner._detect_effective_cpu_count', return_value=4,
        ):
            runner_linux.run_moldina_docking(
                receptor_path=receptor_path,
                ligand_paths=[ligand_path],
                output_dir=output_dir,
                center=(0, 0, 0),
                box_size=(20, 20, 20),
                cpu=999,           # clamp to detected CPU count (4)
                population=0,      # clamp up to minimum (5)
                exhaustiveness=999,  # clamp down to maximum (64)
                num_modes=0,       # clamp up to minimum (1)
                energy_range=-5.0,  # clamp up to minimum (0.1)
            )

        moldina_cmd = mock_subprocess.run.call_args[0][0]
        assert moldina_cmd[moldina_cmd.index('--cpu') + 1] == '4'
        assert moldina_cmd[moldina_cmd.index('--population') + 1] == '5'
        assert moldina_cmd[moldina_cmd.index('--exhaustiveness') + 1] == '64'
        assert moldina_cmd[moldina_cmd.index('--num_modes') + 1] == '1'
        assert moldina_cmd[moldina_cmd.index('--energy_range') + 1] == '0.1'

        params_content = Path(_only(output_dir, "parameters_*.txt")).read_text()
        assert "population = 5" in params_content
        assert "exhaustiveness = 64" in params_content

    def test_run_moldina_docking_leaves_in_range_params_untouched(self, runner_linux, temp_dir, mock_subprocess):
        receptor_path = os.path.join(temp_dir, "receptor.pdbqt")
        ligand_path = os.path.join(temp_dir, "ligand.pdbqt")
        output_dir = os.path.join(temp_dir, "output")
        Path(receptor_path).touch()
        Path(ligand_path).touch()

        mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')

        with patch('services.moldina_runner._detect_effective_cpu_count', return_value=8):
            runner_linux.run_moldina_docking(
                receptor_path=receptor_path,
                ligand_paths=[ligand_path],
                output_dir=output_dir,
                center=(0, 0, 0),
                box_size=(20, 20, 20),
                cpu=2,
                population=500,
                exhaustiveness=8,
                num_modes=15,
                energy_range=100.0,
            )

        moldina_cmd = mock_subprocess.run.call_args[0][0]
        assert moldina_cmd[moldina_cmd.index('--cpu') + 1] == '2'
        assert moldina_cmd[moldina_cmd.index('--population') + 1] == '500'
        assert moldina_cmd[moldina_cmd.index('--exhaustiveness') + 1] == '8'
        assert moldina_cmd[moldina_cmd.index('--num_modes') + 1] == '15'
        assert moldina_cmd[moldina_cmd.index('--energy_range') + 1] == '100.0'

    def test_run_moldina_ligands_list(self, runner_linux, temp_dir, mock_subprocess):
        """Ligands are docked one at a time: each gets its own subprocess.run call
        containing only that ligand's path (not batched into a single invocation,
        which previously caused OOM kills on larger batches)."""
        receptor_path = os.path.join(temp_dir, "receptor.pdbqt")
        ligand1 = os.path.join(temp_dir, "ligand1.pdbqt")
        ligand2 = os.path.join(temp_dir, "ligand2.pdbqt")
        output_dir = os.path.join(temp_dir, "output")

        for path in [receptor_path, ligand1, ligand2]:
            Path(path).touch()

        mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')

        runner_linux.run_moldina_docking(
            receptor_path=receptor_path,
            ligand_paths=[ligand1, ligand2],
            output_dir=output_dir,
            center=(0, 0, 0),
            box_size=(20, 20, 20)
        )

        # One subprocess.run call per ligand
        assert mock_subprocess.run.call_count == 2
        call1_args = mock_subprocess.run.call_args_list[0][0][0]
        call2_args = mock_subprocess.run.call_args_list[1][0][0]
        assert ligand1 in call1_args and ligand2 not in call1_args
        assert ligand2 in call2_args and ligand1 not in call2_args

    def test_run_moldina_command_construction(self, runner_linux, temp_dir, mock_subprocess):
        """Test Moldina command is correctly constructed"""
        receptor_path = os.path.join(temp_dir, "receptor.pdbqt")
        ligand_path = os.path.join(temp_dir, "ligand.pdbqt")
        output_dir = os.path.join(temp_dir, "output")

        for path in [receptor_path, ligand_path]:
            Path(path).touch()

        mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')

        # cpu is clamped to the machine's CPUs; pin them so a 2-CPU CI
        # runner doesn't turn the requested 4 into 2.
        with patch('services.moldina_runner._detect_effective_cpu_count', return_value=8):
            runner_linux.run_moldina_docking(
                receptor_path=receptor_path,
                ligand_paths=[ligand_path],
                output_dir=output_dir,
                center=(10.5, 20.3, -5.2),
                box_size=(25, 30, 35),
                cpu=4,
                population=200
            )

        # Check that subprocess.run was called
        assert mock_subprocess.run.called
        call_args = mock_subprocess.run.call_args[0][0]

        # Verify command structure
        assert runner_linux.moldina_path in call_args
        assert '--config' in call_args
        assert '--cpu' in call_args
        assert '4' in call_args
        assert '--population' in call_args
        assert '200' in call_args


class TestAffinitySort:
    """run_moldina_docking ranks its results (M3 fix: None-safe comparison)."""

    def test_best_score_first_zero_after_negative_and_no_table_is_a_failure(self, temp_dir, mock_platform_linux, mock_subprocess):
        with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
            runner = MoldinaRunner(cache_dir=temp_dir)
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        Path(receptor).touch()
        output_dir = os.path.join(temp_dir, "output")
        tables = {
            "none": "no results table",
            "zero": "mode |   affinity\n   1          0.0      0.000      0.000\n",
            "weak": "mode |   affinity\n   1         -7.5      0.000      0.000\n",
            "strong": "mode |   affinity\n   1         -8.0      0.000      0.000\n",
        }
        ligand_paths = []
        for ligand_id in tables:
            ligand_paths.append(os.path.join(temp_dir, f"{ligand_id}.pdbqt"))
            Path(ligand_paths[-1]).touch()

        def mock_moldina_run(cmd, *args, **kwargs):
            ligand_id = Path(cmd[cmd.index('--ligand') + 1]).stem
            Path(output_dir, f"{ligand_id}_out.pdbqt").write_text("MODEL 1\nENDMDL\n")
            return Mock(returncode=0, stdout=tables[ligand_id], stderr='')

        mock_subprocess.run.side_effect = mock_moldina_run

        results = runner.run_moldina_docking(
            receptor_path=receptor,
            ligand_paths=ligand_paths,
            output_dir=output_dir,
            center=(0, 0, 0),
            box_size=(20, 20, 20),
        )

        assert [r["ligand_id"] for r in results["results"]] == ["strong", "weak", "zero"]
        assert results["status"] == "partial"
        assert results["errors"] == ["none: no poses produced (no mode table in Moldina's output)"]


# Recorded from the real binary ("AutoDock Vina aea4fd5-mod", 2026-11-06). Each
# search prints its own column widths. tests/test_real_docking.py runs the binary.
MOLDINA_PSO_STDOUT = """AutoDock Vina aea4fd5-mod
Scoring function : vina
Rigid receptor: /tmp/p/mini_protein.pdbqt
Ligand: /tmp/p/benzene.pdbqt
Grid center: X 3.99065 Y 7.96565 Z 8.35306
Grid size  : X 20 Y 20 Z 20
Grid space : 0.375
Search Algorithm: Particle Swarm Optimization (Moldina)
PSO Population: 20
CPU: 2
Verbosity: 1

Computing Vina grid ... done.
Performing search ...

mode |   affinity | dist from best mode
     | (kcal/mol) | rmsd l.b.| rmsd u.b.
-----+------------+----------+----------
   1         -0.4      0.000      0.000
   2         -0.4      7.009      7.376
   3         -0.4      6.970      7.329

"""

MOLDINA_VINA_STDOUT = """AutoDock Vina aea4fd5-mod
Scoring function : vina
Rigid receptor: /tmp/p/mini_protein.pdbqt
Ligand: /tmp/p/benzene.pdbqt
Grid center: X 3.99065 Y 7.96565 Z 8.35306
Grid size  : X 20 Y 20 Z 20
Grid space : 0.375
Search Algorithm: Monte Carlo (Vina Default)
Exhaustiveness: 1
CPU: 2
Verbosity: 1

Computing Vina grid ... done.
Performing docking (random seed: 751700106) ...
0%   10   20   30   40   50   60   70   80   90   100%
|----|----|----|----|----|----|----|----|----|----|
***************************************************

mode |   affinity | dist from best mode
     | (kcal/mol) | rmsd l.b.| rmsd u.b.
-----+------------+----------+----------
   1       -0.458          0          0
   2      -0.4457      1.599       2.47

"""


class TestResultsParsing:
    """Test parsing of Moldina results"""

    @pytest.fixture
    def runner(self, temp_dir, mock_platform_linux):
        """Create runner"""
        with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
            return MoldinaRunner(cache_dir=temp_dir)

    def test_parse_real_pso_stdout(self):
        results = parse_mode_table(MOLDINA_PSO_STDOUT).as_result()

        assert results["best_affinity"] == -0.4
        assert results["num_modes_found"] == 3
        assert results["modes"][2] == {"mode": 3, "affinity": -0.4, "rmsd_lb": 6.970, "rmsd_ub": 7.329}

    def test_parse_real_vina_stdout(self):
        results = parse_mode_table(MOLDINA_VINA_STDOUT).as_result()

        assert results["best_affinity"] == -0.458
        assert results["modes"] == [
            {"mode": 1, "affinity": -0.458, "rmsd_lb": 0.0, "rmsd_ub": 0.0},
            {"mode": 2, "affinity": -0.4457, "rmsd_lb": 1.599, "rmsd_ub": 2.47},
        ]

    def test_parse_stdout_ignores_numbers_outside_the_table(self):
        results = parse_mode_table("Grid size  : X 20 Y 20 Z 20\n   1    2    3    4\n").as_result()

        assert results == {"modes": [], "best_affinity": None, "num_modes_found": 0}

    def test_a_stray_out_log_is_not_a_second_source_of_modes(self, runner, temp_dir):
        Path(temp_dir, "lig_out.log").write_text(
            "mode |   affinity\n-----+------\n   1       -9.9      0.000      0.000\n"
        )

        with_table = runner._build_unit_result(_DockUnit("lig", ("lig.pdbqt",)), temp_dir, MOLDINA_PSO_STDOUT)
        without_table = runner._build_unit_result(_DockUnit("lig", ("lig.pdbqt",)), temp_dir, "")

        assert with_table["best_affinity"] == -0.4
        assert without_table["modes"] == [] and without_table["best_affinity"] is None

    def test_a_unit_entry_names_the_files_that_exist(self, runner, temp_dir):
        lig = _DockUnit("lig", ("lig.pdbqt",))
        bare = runner._build_unit_result(lig, temp_dir, MOLDINA_PSO_STDOUT)
        Path(temp_dir, "lig_out.pdbqt").write_text("MODEL 1\nENDMDL\n")
        Path(temp_dir, "lig_out.log").write_text("")
        Path(temp_dir, "lig_moldina_output.log").write_text("")

        named = runner._build_unit_result(lig, temp_dir, MOLDINA_PSO_STDOUT)

        assert (bare["output_path"], bare["log_path"], bare["checksum"]) == (None, None, None)
        assert named["output_path"] == os.path.join(temp_dir, "lig_out.pdbqt")
        assert named["log_path"] == os.path.join(temp_dir, "lig_out.log")
        assert named["checksum"] is not None
        assert (named["co_dock"], named["affinity_scope"], named["ligand_path"]) == (False, "ligand", "lig.pdbqt")

    def test_an_assembly_entry_names_its_runner_log(self, runner, temp_dir):
        assembly = _DockUnit("pair", ("a.pdbqt", "b.pdbqt"))
        without_log = runner._build_unit_result(assembly, temp_dir, MOLDINA_PSO_STDOUT)
        Path(temp_dir, "pair_moldina_output.log").write_text("")

        with_log = runner._build_unit_result(assembly, temp_dir, MOLDINA_PSO_STDOUT)

        assert without_log["log_path"] is None
        assert with_log["log_path"] == os.path.join(temp_dir, "pair_moldina_output.log")
        assert (with_log["co_dock"], with_log["affinity_scope"]) == (True, "assembly")
        assert with_log["ligand_ids"] == ["a", "b"]

    def test_an_assembly_entry_prefers_an_out_log(self, runner, temp_dir):
        Path(temp_dir, "pair_out.log").write_text("")
        Path(temp_dir, "pair_moldina_output.log").write_text("")

        entry = runner._build_unit_result(_DockUnit("pair", ("a.pdbqt", "b.pdbqt")), temp_dir, "")

        assert entry["log_path"] == os.path.join(temp_dir, "pair_out.log")
        assert (entry["modes"], entry["best_affinity"], entry["num_modes_found"]) == ([], None, 0)

    def test_a_truncated_table_keeps_its_rows_and_logs_a_warning(self, runner, temp_dir, caplog):
        cut = MOLDINA_PSO_STDOUT.rstrip("\n") + "\n   4         -0.3      7.1"

        with caplog.at_level("WARNING", logger="services.moldina_runner"):
            result = runner._build_unit_result(_DockUnit("lig", ("lig.pdbqt",)), temp_dir, cut)

        assert result["num_modes_found"] == 3
        [record] = [r for r in caplog.records if r.levelname == "WARNING"]
        assert "lig" in record.getMessage() and "cut off" in record.getMessage()

    def test_a_complete_table_logs_no_warning(self, runner, temp_dir, caplog):
        with caplog.at_level("WARNING", logger="services.moldina_runner"):
            runner._build_unit_result(_DockUnit("lig", ("lig.pdbqt",)), temp_dir, MOLDINA_PSO_STDOUT)

        assert [r for r in caplog.records if r.levelname == "WARNING"] == []
    
class TestMoldinaRunnerIntegration:
    """Integration tests for full docking workflow"""
    
    @pytest.fixture
    def runner(self, temp_dir, mock_platform_linux):
        """Create runner"""
        with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
            return MoldinaRunner(cache_dir=temp_dir)
    
    def test_full_docking_workflow(self, runner, temp_dir, mock_subprocess):
        """Test complete docking workflow"""
        # Setup
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        ligand = os.path.join(temp_dir, "ligand.pdbqt")
        output_dir = os.path.join(temp_dir, "output")
        
        Path(receptor).touch()
        Path(ligand).touch()
        
        # Mock Moldina execution
        def mock_moldina_run(*args, **kwargs):
            # Create output files
            os.makedirs(output_dir, exist_ok=True)
            out_file = os.path.join(output_dir, "ligand_out.pdbqt")
            
            Path(out_file).write_text("MODEL 1\nREMARK VINA RESULT: -8.5\nENDMDL\n")
            return Mock(returncode=0, stdout="""mode |   affinity | dist from best mode
     | (kcal/mol) | rmsd l.b.| rmsd u.b.
-----+------------+----------+----------
   1       -8.5      0.000      0.000
""", stderr='')
        
        mock_subprocess.run.side_effect = mock_moldina_run
        
        # Run docking
        results = runner.run_moldina_docking(
            receptor_path=receptor,
            ligand_paths=[ligand],
            output_dir=output_dir,
            center=(0, 0, 0),
            box_size=(20, 20, 20)
        )
        
        # Verify results
        assert results["status"] == "ok"
        assert results["total"] == 1
        assert results["successful"] == 1
        assert len(results["results"]) == 1
        assert results["results"][0]["best_affinity"] == -8.5

    def test_one_bad_ligand_does_not_kill_whole_batch(self, runner, temp_dir, mock_subprocess):
        """A single failing ligand (e.g. OOM-killed, exit -9) is recorded as an error
        but does not abort docking for the other ligands in the batch."""
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        good_ligand = os.path.join(temp_dir, "good.pdbqt")
        bad_ligand = os.path.join(temp_dir, "bad.pdbqt")
        output_dir = os.path.join(temp_dir, "output")

        Path(receptor).touch()
        Path(good_ligand).touch()
        Path(bad_ligand).touch()

        def mock_moldina_run(cmd, *args, **kwargs):
            os.makedirs(output_dir, exist_ok=True)
            if "bad" in cmd[cmd.index('--ligand') + 1]:
                return Mock(returncode=-9, stdout='', stderr='')
            out_file = os.path.join(output_dir, "good_out.pdbqt")
            Path(out_file).write_text("MODEL 1\nREMARK VINA RESULT: -8.5\nENDMDL\n")
            return Mock(returncode=0, stdout="""mode |   affinity | dist from best mode
     | (kcal/mol) | rmsd l.b.| rmsd u.b.
-----+------------+----------+----------
   1       -8.5      0.000      0.000
""", stderr='')

        mock_subprocess.run.side_effect = mock_moldina_run

        results = runner.run_moldina_docking(
            receptor_path=receptor,
            ligand_paths=[good_ligand, bad_ligand],
            output_dir=output_dir,
            center=(0, 0, 0),
            box_size=(20, 20, 20)
        )

        assert results["status"] == "partial"
        assert results["total"] == 2
        assert results["successful"] == 1
        assert results["failed"] == 1
        assert len(results["results"]) == 1
        assert results["results"][0]["ligand_id"] == "good"
        assert len(results["errors"]) == 1
        assert "bad" in results["errors"][0]

    def test_all_ligands_failing_raises_runtime_error(self, runner, temp_dir, mock_subprocess):
        """If every ligand fails, the whole docking call still raises (no false 'ok' status)."""
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        ligand = os.path.join(temp_dir, "ligand.pdbqt")
        output_dir = os.path.join(temp_dir, "output")

        Path(receptor).touch()
        Path(ligand).touch()

        mock_subprocess.run.return_value = Mock(returncode=-9, stdout='', stderr='')

        with pytest.raises(RuntimeError, match="failed for all ligands"):
            runner.run_moldina_docking(
                receptor_path=receptor,
                ligand_paths=[ligand],
                output_dir=output_dir,
                center=(0, 0, 0),
                box_size=(20, 20, 20)
            )


class TestClampDockingParams:
    """Unit tests for the bounds-clamping helper itself, independent of the
    subprocess plumbing exercised in TestMoldinaExecution."""

    def test_in_range_values_pass_through_unchanged(self):
        with patch('services.moldina_runner._detect_effective_cpu_count', return_value=8):
            result = _clamp_docking_params(
                cpu=2, population=500, exhaustiveness=8, num_modes=15, energy_range=100.0,
            )
        assert result == (2, 500, 8, 15, 100.0)

    def test_out_of_range_values_are_clamped(self):
        with patch('services.moldina_runner._detect_effective_cpu_count', return_value=4):
            result = _clamp_docking_params(
                cpu=999, population=0, exhaustiveness=999, num_modes=0, energy_range=-5.0,
            )
        assert result == (4, 5, 64, 1, 0.1)

    def test_cpu_clamped_to_zero_or_negative_becomes_one(self):
        with patch('services.moldina_runner._detect_effective_cpu_count', return_value=4):
            result = _clamp_docking_params(
                cpu=0, population=500, exhaustiveness=8, num_modes=15, energy_range=100.0,
            )
        assert result[0] == 1


class TestDetectEffectiveCpuCount:
    """Tests for the cgroup-aware CPU budget detection used to clamp
    max_workers. os.cpu_count() does not reflect a Docker Compose
    `deploy.resources.limits.cpus` quota (confirmed in practice: a
    container limited to cpus: '4' still reports the host's full core
    count via os.cpu_count()), so this reads the cgroup files directly."""

    @staticmethod
    def _opener_for(paths: dict):
        """paths: {file_path: content}. Any other path raises FileNotFoundError,
        matching what happens when a given cgroup v1/v2 file doesn't exist."""
        def _open(path, *args, **kwargs):
            if path not in paths:
                raise FileNotFoundError(path)
            return mock_open(read_data=paths[path])(*args, **kwargs)
        return _open

    def test_cgroup_v2_quota_present(self):
        """cgroup v2 cpu.max with a real quota lower than os.cpu_count() returns
        the effective (quota-limited) core count."""
        opener = self._opener_for({"/sys/fs/cgroup/cpu.max": "400000 100000\n"})
        with patch('builtins.open', side_effect=opener), \
                patch('services.moldina_runner.os.cpu_count', return_value=20):
            assert _detect_effective_cpu_count() == 4

    def test_cgroup_v2_fractional_quota_rounds_down(self):
        """A quota that doesn't divide evenly rounds down — never claim more
        schedulable CPU than is actually guaranteed."""
        opener = self._opener_for({"/sys/fs/cgroup/cpu.max": "350000 100000\n"})
        with patch('builtins.open', side_effect=opener), \
                patch('services.moldina_runner.os.cpu_count', return_value=20):
            assert _detect_effective_cpu_count() == 3

    def test_cgroup_v2_unlimited_falls_back_to_os_cpu_count(self):
        """cgroup v2 'max' quota means no limit enforced — fall back to os.cpu_count()."""
        opener = self._opener_for({"/sys/fs/cgroup/cpu.max": "max 100000\n"})
        with patch('builtins.open', side_effect=opener), \
                patch('services.moldina_runner.os.cpu_count', return_value=16):
            assert _detect_effective_cpu_count() == 16

    def test_cgroup_v1_quota_present(self):
        """Falls back to cgroup v1 quota/period files when v2's cpu.max is absent."""
        opener = self._opener_for({
            "/sys/fs/cgroup/cpu/cpu.cfs_quota_us": "200000\n",
            "/sys/fs/cgroup/cpu/cpu.cfs_period_us": "100000\n",
        })
        with patch('builtins.open', side_effect=opener), \
                patch('services.moldina_runner.os.cpu_count', return_value=20):
            assert _detect_effective_cpu_count() == 2

    def test_cgroup_v1_unlimited_falls_back_to_os_cpu_count(self):
        """cgroup v1 quota of -1 means unlimited — fall back to os.cpu_count()."""
        opener = self._opener_for({
            "/sys/fs/cgroup/cpu/cpu.cfs_quota_us": "-1\n",
            "/sys/fs/cgroup/cpu/cpu.cfs_period_us": "100000\n",
        })
        with patch('builtins.open', side_effect=opener), \
                patch('services.moldina_runner.os.cpu_count', return_value=8):
            assert _detect_effective_cpu_count() == 8

    def test_no_cgroup_files_falls_back_to_os_cpu_count(self):
        """Neither cgroup v1 nor v2 files exist (e.g. not running in a container) —
        fall back to os.cpu_count()."""
        with patch('builtins.open', side_effect=FileNotFoundError), \
                patch('services.moldina_runner.os.cpu_count', return_value=12):
            assert _detect_effective_cpu_count() == 12

    def test_quota_higher_than_real_hardware_clamps_to_os_cpu_count(self):
        """If the configured quota assumes more cores than this machine actually
        has (e.g. `cpus: '10'` in docker-compose.yml, deployed on a 4-core box),
        the real hardware limit wins — the quota alone is never trusted blindly."""
        opener = self._opener_for({"/sys/fs/cgroup/cpu.max": "1000000 100000\n"})  # quota = 10
        with patch('builtins.open', side_effect=opener), \
                patch('services.moldina_runner.os.cpu_count', return_value=4):
            assert _detect_effective_cpu_count() == 4


class TestMoldinaRunnerParallel:
    """Tests for optional concurrent (parallel=True) ligand docking."""

    @pytest.fixture
    def runner(self, temp_dir, mock_platform_linux):
        """Create runner"""
        with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
            return MoldinaRunner(cache_dir=temp_dir)

    @staticmethod
    def _write_success_outputs(output_dir, ligand_id, affinity=-8.5):
        """Write one pose and return the mode table Moldina prints for it."""
        out_file = os.path.join(output_dir, f"{ligand_id}_out.pdbqt")
        Path(out_file).write_text("MODEL 1\nREMARK VINA RESULT: -8.5\nENDMDL\n")
        return (
            "mode |   affinity | dist from best mode\n"
            "     | (kcal/mol) | rmsd l.b.| rmsd u.b.\n"
            "-----+------------+----------+----------\n"
            f"   1       {affinity}      0.000      0.000\n"
        )

    def test_parallel_false_stays_sequential(self, runner, temp_dir, mock_subprocess):
        """parallel defaults to False — behavior is unchanged from before this feature."""
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        ligand1 = os.path.join(temp_dir, "ligand1.pdbqt")
        ligand2 = os.path.join(temp_dir, "ligand2.pdbqt")
        output_dir = os.path.join(temp_dir, "output")
        for path in [receptor, ligand1, ligand2]:
            Path(path).touch()

        with patch('services.moldina_runner.ThreadPoolExecutor') as mock_pool:
            mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')
            runner.run_moldina_docking(
                receptor_path=receptor,
                ligand_paths=[ligand1, ligand2],
                output_dir=output_dir,
                center=(0, 0, 0),
                box_size=(20, 20, 20),
            )

        mock_pool.assert_not_called()
        assert mock_subprocess.run.call_count == 2

    def test_parallel_all_ligands_docked(self, runner, temp_dir, mock_subprocess):
        """With parallel=True, every ligand still gets docked and results are complete."""
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        ligand_paths = []
        for i in range(3):
            p = os.path.join(temp_dir, f"ligand{i}.pdbqt")
            Path(p).touch()
            ligand_paths.append(p)
        Path(receptor).touch()
        output_dir = os.path.join(temp_dir, "output")
        os.makedirs(output_dir, exist_ok=True)

        def mock_moldina_run(cmd, *args, **kwargs):
            ligand_arg = cmd[cmd.index('--ligand') + 1]
            ligand_id = Path(ligand_arg).stem
            table = self._write_success_outputs(output_dir, ligand_id)
            return Mock(returncode=0, stdout=table, stderr='')

        mock_subprocess.run.side_effect = mock_moldina_run

        with patch('services.moldina_runner.os.cpu_count', return_value=4):
            results = runner.run_moldina_docking(
                receptor_path=receptor,
                ligand_paths=ligand_paths,
                output_dir=output_dir,
                center=(0, 0, 0),
                box_size=(20, 20, 20),
                parallel=True,
                max_workers=3,
            )

        assert results["status"] == "ok"
        assert results["total"] == 3
        assert results["successful"] == 3
        assert results["failed"] == 0
        assert {r["ligand_id"] for r in results["results"]} == {"ligand0", "ligand1", "ligand2"}
        # Every ligand's own PDBQT/log survived — none overwrote another's.
        for i in range(3):
            assert os.path.exists(os.path.join(output_dir, f"ligand{i}_out.pdbqt"))

    def test_parallel_one_bad_ligand_does_not_kill_batch(self, runner, temp_dir, mock_subprocess):
        """Same resilience guarantee as sequential mode: one failing ligand doesn't
        abort the rest of a concurrent batch."""
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        good_ligand = os.path.join(temp_dir, "good.pdbqt")
        bad_ligand = os.path.join(temp_dir, "bad.pdbqt")
        output_dir = os.path.join(temp_dir, "output")

        Path(receptor).touch()
        Path(good_ligand).touch()
        Path(bad_ligand).touch()
        os.makedirs(output_dir, exist_ok=True)

        def mock_moldina_run(cmd, *args, **kwargs):
            ligand_arg = cmd[cmd.index('--ligand') + 1]
            if "bad" in ligand_arg:
                return Mock(returncode=-9, stdout='', stderr='')
            table = self._write_success_outputs(output_dir, "good")
            return Mock(returncode=0, stdout=table, stderr='')

        mock_subprocess.run.side_effect = mock_moldina_run

        with patch('services.moldina_runner.os.cpu_count', return_value=4):
            results = runner.run_moldina_docking(
                receptor_path=receptor,
                ligand_paths=[good_ligand, bad_ligand],
                output_dir=output_dir,
                center=(0, 0, 0),
                box_size=(20, 20, 20),
                parallel=True,
                max_workers=2,
            )

        assert results["status"] == "partial"
        assert results["successful"] == 1
        assert results["failed"] == 1
        assert results["results"][0]["ligand_id"] == "good"
        assert any("bad" in err for err in results["errors"])

    def test_parallel_workers_clamped_to_ligand_count(self, runner, temp_dir, mock_subprocess):
        """Requesting more workers than ligands doesn't over-provision the thread pool."""
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        ligand1 = os.path.join(temp_dir, "ligand1.pdbqt")
        ligand2 = os.path.join(temp_dir, "ligand2.pdbqt")
        output_dir = os.path.join(temp_dir, "output")
        for path in [receptor, ligand1, ligand2]:
            Path(path).touch()

        mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')

        with patch('services.moldina_runner.ThreadPoolExecutor', wraps=ThreadPoolExecutor) as mock_pool, \
                patch('services.moldina_runner.os.cpu_count', return_value=8):
            runner.run_moldina_docking(
                receptor_path=receptor,
                ligand_paths=[ligand1, ligand2],
                output_dir=output_dir,
                center=(0, 0, 0),
                box_size=(20, 20, 20),
                parallel=True,
                max_workers=10,
            )

        mock_pool.assert_called_once_with(max_workers=2)

    def test_parallel_workers_clamped_to_cpu_count(self, runner, temp_dir, mock_subprocess):
        """Requesting more workers than the container's real CPU budget clamps to
        whatever _detect_effective_cpu_count() reports, regardless of what the
        caller asked for. Patches the detector directly rather than os.cpu_count()
        so this stays correct even when run inside a real cgroup-limited container
        (where cgroup files would otherwise take precedence over an os.cpu_count()
        mock — see TestDetectEffectiveCpuCount for that logic in isolation)."""
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        output_dir = os.path.join(temp_dir, "output")
        ligand_paths = []
        for i in range(5):
            p = os.path.join(temp_dir, f"ligand{i}.pdbqt")
            Path(p).touch()
            ligand_paths.append(p)
        Path(receptor).touch()

        mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')

        with patch('services.moldina_runner.ThreadPoolExecutor', wraps=ThreadPoolExecutor) as mock_pool, \
                patch('services.moldina_runner._detect_effective_cpu_count', return_value=2):
            runner.run_moldina_docking(
                receptor_path=receptor,
                ligand_paths=ligand_paths,
                output_dir=output_dir,
                center=(0, 0, 0),
                box_size=(20, 20, 20),
                parallel=True,
                max_workers=10,
            )

        mock_pool.assert_called_once_with(max_workers=2)

    def test_parallel_ligands_genuinely_overlap(self, runner, temp_dir, mock_subprocess):
        """Two ligands are actually in flight at the same time under parallel=True —
        proven by reading docking_progress.json while both invocations are still
        blocked mid-flight, rather than relying on timing/sleep."""
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        ligand1 = os.path.join(temp_dir, "ligand1.pdbqt")
        ligand2 = os.path.join(temp_dir, "ligand2.pdbqt")
        output_dir = os.path.join(temp_dir, "output")
        for path in [receptor, ligand1, ligand2]:
            Path(path).touch()
        os.makedirs(output_dir, exist_ok=True)

        both_started = threading.Event()
        seen_lock = threading.Lock()
        seen = set()
        progress_path = os.path.join(output_dir, "docking_progress_overlap.json")
        in_progress_snapshot = []

        def mock_moldina_run(cmd, *args, **kwargs):
            ligand_arg = cmd[cmd.index('--ligand') + 1]
            with seen_lock:
                seen.add(ligand_arg)
                if len(seen) == 2:
                    with open(progress_path) as f:
                        payload = json.load(f)
                    in_progress_snapshot.append(len(payload["in_progress"]))
                    both_started.set()
            # Neither call proceeds to "finish" until both have started, so
            # completion can never race ahead of the overlap check above.
            both_started.wait(timeout=5)

            ligand_id = Path(ligand_arg).stem
            table = self._write_success_outputs(output_dir, ligand_id)
            return Mock(returncode=0, stdout=table, stderr='')

        mock_subprocess.run.side_effect = mock_moldina_run

        with patch('services.moldina_runner.os.cpu_count', return_value=4):
            results = runner.run_moldina_docking(
                receptor_path=receptor,
                ligand_paths=[ligand1, ligand2],
                output_dir=output_dir,
                center=(0, 0, 0),
                box_size=(20, 20, 20),
                parallel=True,
                max_workers=2,
                run_id="overlap",
            )

        assert both_started.is_set(), "both ligands should have started concurrently"
        assert in_progress_snapshot == [2]
        assert results["successful"] == 2

    def test_docking_progress_schema_has_in_progress_list(self, runner, temp_dir, mock_subprocess):
        """docking_progress.json uses the list-based in_progress schema for both
        sequential and parallel runs, ending in a 'completed' status with an empty list."""
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        ligand = os.path.join(temp_dir, "ligand.pdbqt")
        output_dir = os.path.join(temp_dir, "output")
        Path(receptor).touch()
        Path(ligand).touch()
        os.makedirs(output_dir, exist_ok=True)

        def mock_moldina_run(cmd, *args, **kwargs):
            table = self._write_success_outputs(output_dir, "ligand")
            return Mock(returncode=0, stdout=table, stderr='')

        mock_subprocess.run.side_effect = mock_moldina_run

        runner.run_moldina_docking(
            receptor_path=receptor,
            ligand_paths=[ligand],
            output_dir=output_dir,
            center=(0, 0, 0),
            box_size=(20, 20, 20),
        )

        with open(_only(output_dir, "docking_progress_*.json")) as f:
            payload = json.load(f)

        assert payload["status"] == "completed"
        assert payload["total"] == 1
        assert payload["completed"] == 1
        assert payload["in_progress"] == []


# ---------------------------------------------------------------------------
# Stop on request -- a STOP_REQUESTED flag file in
# output_dir halts the batch: no further ligands start, running Moldina
# processes are killed. These use real subprocess.TimeoutExpired (only Popen
# is replaced), so _run_cancellable's poll/terminate path really runs.
# ---------------------------------------------------------------------------

from common.docking_stop import request_docking_stop

STOP_RUN = "stoprun"
from services.moldina_runner import _run_cancellable


class _DoneProc:
    """Moldina process that has already finished, having docked its ligand."""

    returncode = 0

    def __init__(self, cmd):
        Path(cmd[cmd.index("--out") + 1]).write_text(POSE_PDBQT)

    def communicate(self, timeout=None):
        return MODE_TABLE, ""

    def terminate(self):
        pass

    def kill(self):
        pass


class _HangingProc:
    """Moldina process that never finishes on its own; optionally requests
    a stop (writes the flag) the first time it's polled, i.e. mid-docking."""

    def __init__(self, stop_dir=None):
        self.returncode = None
        self.terminated = False
        self.killed = False
        self._stop_dir = stop_dir

    def communicate(self, timeout=None):
        if self.terminated or self.killed:
            self.returncode = -15
            return "", ""
        if self._stop_dir is not None:
            request_docking_stop(self._stop_dir, STOP_RUN)
        raise real_subprocess.TimeoutExpired("moldina", timeout)

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True


class TestDockingStop:

    @pytest.fixture
    def runner(self, temp_dir, mock_platform_linux):
        with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
            return MoldinaRunner(cache_dir=temp_dir)

    @staticmethod
    def _inputs(temp_dir, n):
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        Path(receptor).touch()
        ligands = []
        for i in range(1, n + 1):
            path = os.path.join(temp_dir, f"ligand{i}.pdbqt")
            Path(path).touch()
            ligands.append(path)
        output_dir = os.path.join(temp_dir, "output")
        os.makedirs(output_dir, exist_ok=True)
        return receptor, ligands, output_dir

    @staticmethod
    def _dock(runner, receptor, ligands, output_dir, **kwargs):
        return runner.run_moldina_docking(
            receptor_path=receptor,
            ligand_paths=ligands,
            output_dir=output_dir,
            center=(0, 0, 0),
            box_size=(20, 20, 20),
            run_id=STOP_RUN,
            **kwargs,
        )

    @staticmethod
    def _progress(output_dir):
        with open(_only(output_dir, "docking_progress_*.json")) as f:
            return json.load(f)

    def test_stop_before_start_docks_nothing_and_does_not_raise(self, runner, temp_dir):
        receptor, ligands, output_dir = self._inputs(temp_dir, 3)
        request_docking_stop(output_dir, STOP_RUN)

        with patch('services.moldina_runner.subprocess.Popen') as popen:
            result = self._dock(runner, receptor, ligands, output_dir)

        popen.assert_not_called()
        assert result["status"] == "stopped"
        assert result["stopped"] is True
        assert result["successful"] == 0
        assert result["failed"] == 0
        assert result["skipped"] == 3
        assert result["errors"] == []
        assert self._progress(output_dir)["status"] == "stopped"

    def test_stop_between_ligands_skips_the_rest(self, runner, temp_dir):
        receptor, ligands, output_dir = self._inputs(temp_dir, 3)

        def first_ligand_then_stop(cmd, **kwargs):
            # The user clicks Stop while ligand 1 is finishing.
            request_docking_stop(output_dir, STOP_RUN)
            return _DoneProc(cmd)

        with patch('services.moldina_runner.subprocess.Popen', side_effect=first_ligand_then_stop) as popen:
            result = self._dock(runner, receptor, ligands, output_dir)

        assert popen.call_count == 1
        assert result["stopped"] is True
        assert result["successful"] == 1
        assert result["skipped"] == 2
        assert [r["ligand_id"] for r in result["results"]] == ["ligand1"]

    def test_stop_mid_ligand_kills_the_running_process(self, runner, temp_dir):
        receptor, ligands, output_dir = self._inputs(temp_dir, 2)
        proc = _HangingProc(stop_dir=output_dir)

        with patch('services.moldina_runner.subprocess.Popen', return_value=proc) as popen:
            result = self._dock(runner, receptor, ligands, output_dir)

        assert proc.terminated is True
        assert popen.call_count == 1  # ligand 2 never started
        assert result["stopped"] is True
        assert result["successful"] == 0
        assert result["failed"] == 0  # a killed ligand is not an error
        assert result["skipped"] == 2
        progress = self._progress(output_dir)
        assert progress["status"] == "stopped"
        assert progress["completed"] == 0
        assert progress["in_progress"] == []

    def test_stop_mid_run_in_parallel_mode(self, runner, temp_dir):
        receptor, ligands, output_dir = self._inputs(temp_dir, 6)
        procs = []

        def hanging(cmd, **kwargs):
            proc = _HangingProc(stop_dir=output_dir)
            procs.append(proc)
            return proc

        with patch('services.moldina_runner._detect_effective_cpu_count', return_value=4), \
                patch('services.moldina_runner.subprocess.Popen', side_effect=hanging):
            result = self._dock(runner, receptor, ligands, output_dir, parallel=True, max_workers=2)

        assert 1 <= len(procs) <= 2  # only ligands already in flight were started
        assert all(p.terminated for p in procs)
        assert result["stopped"] is True
        assert result["successful"] == 0
        assert result["skipped"] == 6

    def test_no_stop_flag_keeps_normal_status(self, runner, temp_dir):
        receptor, ligands, output_dir = self._inputs(temp_dir, 2)

        with patch('services.moldina_runner.subprocess.Popen', side_effect=lambda cmd, **kw: _DoneProc(cmd)):
            result = self._dock(runner, receptor, ligands, output_dir)

        assert result["status"] == "ok"
        assert result["stopped"] is False
        assert result["skipped"] == 0
        assert result["successful"] == 2
        assert not os.path.exists(os.path.join(output_dir, "STOP_REQUESTED_" + STOP_RUN))


class TestDockingTimeout:
    """A ligand whose Moldina run outlives the timeout is killed and reported
    as failed; the other ligands still dock."""

    runner = TestDockingStop.runner
    _inputs = staticmethod(TestDockingStop._inputs)
    _dock = staticmethod(TestDockingStop._dock)
    _progress = staticmethod(TestDockingStop._progress)

    @staticmethod
    def _hang_for(*hanging_ligands):
        """Popen: a never-ending process for the named ligands, a finished one
        for the rest; plus the real _run_cancellable with a zero timeout."""
        procs = {}

        def popen(cmd, **kwargs):
            ligand = next((l for l in hanging_ligands if any(f"{l}.pdbqt" in a for a in cmd)), None)
            proc = _HangingProc() if ligand else _DoneProc(cmd)
            procs[ligand or f"done{len(procs)}"] = proc
            return proc

        def no_time_to_finish(cmd, stop_check, timeout=3600):
            return _run_cancellable(cmd, stop_check, timeout=0)

        return procs, popen, no_time_to_finish

    def test_a_timed_out_ligand_is_killed_and_reported_and_the_rest_dock(self, runner, temp_dir):
        receptor, ligands, output_dir = self._inputs(temp_dir, 2)
        procs, popen, run = self._hang_for("ligand1")

        with patch('services.moldina_runner.subprocess.Popen', side_effect=popen), \
                patch('services.moldina_runner._run_cancellable', side_effect=run):
            result = self._dock(runner, receptor, ligands, output_dir)

        assert procs["ligand1"].killed is True
        assert result["status"] == "partial"
        assert result["stopped"] is False
        assert result["successful"] == 1
        assert result["failed"] == 1
        assert result["errors"] == ["ligand1: docking timed out (>1 hour)"]
        assert [r["ligand_id"] for r in result["results"]] == ["ligand2"]
        # No log for the killed run; the finished one has its log.
        assert not os.path.exists(os.path.join(output_dir, "ligand1_moldina_output.log"))
        assert os.path.exists(os.path.join(output_dir, "ligand2_moldina_output.log"))
        progress = self._progress(output_dir)
        assert progress["status"] == "completed"
        assert progress["completed"] == 2
        assert progress["failed"] == 1
        assert progress["in_progress"] == []

    def test_every_ligand_timing_out_fails_the_docking(self, runner, temp_dir):
        receptor, ligands, output_dir = self._inputs(temp_dir, 2)
        procs, popen, run = self._hang_for("ligand1", "ligand2")

        with patch('services.moldina_runner.subprocess.Popen', side_effect=popen), \
                patch('services.moldina_runner._run_cancellable', side_effect=run):
            with pytest.raises(RuntimeError, match=r"failed for all ligands: "
                               r"ligand1: docking timed out \(>1 hour\); "
                               r"ligand2: docking timed out \(>1 hour\)"):
                self._dock(runner, receptor, ligands, output_dir)

        assert procs["ligand1"].killed and procs["ligand2"].killed
        progress = self._progress(output_dir)
        assert progress["status"] == "failed"
        assert progress["in_progress"] == []

    def test_a_timed_out_ligand_in_parallel_mode_is_reported(self, runner, temp_dir):
        receptor, ligands, output_dir = self._inputs(temp_dir, 3)
        procs, popen, run = self._hang_for("ligand2")

        with patch('services.moldina_runner._detect_effective_cpu_count', return_value=4), \
                patch('services.moldina_runner.subprocess.Popen', side_effect=popen), \
                patch('services.moldina_runner._run_cancellable', side_effect=run):
            result = self._dock(runner, receptor, ligands, output_dir, parallel=True, max_workers=2)

        assert procs["ligand2"].killed is True
        assert result["successful"] == 2
        assert result["errors"] == ["ligand2: docking timed out (>1 hour)"]
        assert sorted(r["ligand_id"] for r in result["results"]) == ["ligand1", "ligand3"]


class TestRunCancellable:

    def test_timeout_kills_and_raises(self):
        proc = _HangingProc()
        with patch('services.moldina_runner.subprocess.Popen', return_value=proc):
            with pytest.raises(real_subprocess.TimeoutExpired):
                _run_cancellable(["moldina"], stop_check=lambda: False, timeout=0)
        assert proc.killed is True

    def test_stop_escalates_to_kill_when_terminate_is_ignored(self):
        class _StubbornProc(_HangingProc):
            def terminate(self):
                self.terminated_requested = True  # ignored -- keeps running

            def communicate(self, timeout=None):
                if self.killed:
                    return "", ""
                raise real_subprocess.TimeoutExpired("moldina", timeout)

        proc = _StubbornProc()
        with patch('services.moldina_runner.subprocess.Popen', return_value=proc), \
                patch('services.moldina_runner._STOP_KILL_GRACE', 0):
            assert _run_cancellable(["moldina"], stop_check=lambda: True) is None
        assert proc.terminated_requested is True
        assert proc.killed is True


class _PipesHeldProc(_HangingProc):
    """A killed process whose pipes a surviving descendant still holds (the
    Windows/WSL wrapper case): communicate() never returns on its own."""

    def terminate(self):
        pass

    def communicate(self, timeout=None):
        if timeout is None:
            raise AssertionError("communicate() waited without a timeout")
        raise real_subprocess.TimeoutExpired("moldina", timeout)


class TestRunCancellableBounded:

    def test_a_stop_returns_although_a_descendant_holds_the_pipes(self):
        proc = _PipesHeldProc()
        with patch('services.moldina_runner.subprocess.Popen', return_value=proc),                 patch('services.moldina_runner._STOP_KILL_GRACE', 0):
            assert _run_cancellable(["moldina"], stop_check=lambda: True) is None
        assert proc.killed is True

    def test_a_timeout_raises_although_a_descendant_holds_the_pipes(self):
        proc = _PipesHeldProc()
        with patch('services.moldina_runner.subprocess.Popen', return_value=proc),                 patch('services.moldina_runner._STOP_KILL_GRACE', 0):
            with pytest.raises(real_subprocess.TimeoutExpired):
                _run_cancellable(["moldina"], stop_check=lambda: False, timeout=0)
        assert proc.killed is True


class TestDockingAlgorithm:
    """docking_algorithm selects PSO ("moldina") or Monte Carlo ("vina")."""

    _SHARED = dict(cpu=2, population=300, exhaustiveness=8, num_modes=9, energy_range=3.0)

    @pytest.fixture
    def runner(self, temp_dir, mock_platform_linux):
        with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
            return MoldinaRunner(cache_dir=temp_dir)

    @staticmethod
    def _files(temp_dir, n_ligands=1):
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        Path(receptor).touch()
        ligands = []
        for i in range(n_ligands):
            p = os.path.join(temp_dir, f"ligand{i}.pdbqt")
            Path(p).touch()
            ligands.append(p)
        return receptor, ligands, os.path.join(temp_dir, "output")

    def test_pso_command_has_population_and_pso_flag(self):
        cmd = _build_docking_command("m", "r", "l", "c", "o", algorithm="moldina", **self._SHARED)
        assert cmd[-3:] == ['--population', '300', '--search_alg_PSO']

    def test_vina_command_omits_pso_flags(self):
        cmd = _build_docking_command("m", "r", "l", "c", "o", algorithm="vina", **self._SHARED)
        assert '--search_alg_PSO' not in cmd
        assert '--population' not in cmd

    def test_shared_flags_identical_in_both_modes(self):
        pso = _build_docking_command("m", "r", "l", "c", "o", algorithm="moldina", **self._SHARED)
        vina = _build_docking_command("m", "r", "l", "c", "o", algorithm="vina", **self._SHARED)
        assert pso[:len(vina)] == vina
        for flag, value in [('--cpu', '2'), ('--exhaustiveness', '8'), ('--num_modes', '9'),
                            ('--energy_range', '3.0'), ('--config', 'c'), ('--out', 'o')]:
            assert vina[vina.index(flag) + 1] == value

    def test_default_is_pso(self, runner, temp_dir, mock_subprocess):
        receptor, ligands, output_dir = self._files(temp_dir)
        mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')

        result = runner.run_moldina_docking(receptor, ligands, output_dir, (0, 0, 0), (20, 20, 20))

        assert '--search_alg_PSO' in mock_subprocess.run.call_args[0][0]
        assert result["docking_algorithm"] == "moldina"
        params = Path(_only(output_dir, "parameters_*.txt")).read_text()
        assert "docking_algorithm = moldina" in params
        assert "population = 500" in params
        assert "search_alg_PSO" in params

    def test_vina_mode_end_to_end(self, runner, temp_dir, mock_subprocess):
        receptor, ligands, output_dir = self._files(temp_dir)
        mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')

        result = runner.run_moldina_docking(
            receptor, ligands, output_dir, (0, 0, 0), (20, 20, 20), docking_algorithm="vina",
        )

        cmd = mock_subprocess.run.call_args[0][0]
        assert '--search_alg_PSO' not in cmd and '--population' not in cmd
        assert result["docking_algorithm"] == "vina"
        params = Path(_only(output_dir, "parameters_*.txt")).read_text()
        assert "docking_algorithm = vina" in params
        assert "population" not in params
        assert "search_alg_PSO" not in params

    def test_alias_is_normalised(self, runner, temp_dir, mock_subprocess):
        receptor, ligands, output_dir = self._files(temp_dir)
        mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')

        result = runner.run_moldina_docking(
            receptor, ligands, output_dir, (0, 0, 0), (20, 20, 20), docking_algorithm="AutoDock Vina",
        )

        assert result["docking_algorithm"] == "vina"

    def test_unknown_algorithm_raises_before_anything_runs(self, runner, temp_dir, mock_subprocess):
        receptor, ligands, output_dir = self._files(temp_dir)

        with pytest.raises(ValueError, match="Unknown docking_algorithm 'gnina'"):
            runner.run_moldina_docking(
                receptor, ligands, output_dir, (0, 0, 0), (20, 20, 20), docking_algorithm="gnina",
            )

        assert not mock_subprocess.run.called
        assert not os.path.exists(output_dir)

    @pytest.mark.parametrize("algorithm,cpu,expected_workers", [
        ("vina", 1, 8), ("vina", 2, 4), ("vina", 4, 2), ("vina", 8, 1),
        # PSO ignores --cpu, so cpu must not cut its
        # workers.
        ("moldina", 4, 8), ("moldina", 8, 8),
    ])
    def test_workers_clamped_to_quota_divided_by_cpus_per_ligand(self, runner, temp_dir, mock_subprocess,
                                                                 algorithm, cpu, expected_workers):
        """workers × CPUs per ligand never exceeds the container's CPU budget."""
        receptor, ligands, output_dir = self._files(temp_dir, n_ligands=10)
        mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')

        with patch('services.moldina_runner.ThreadPoolExecutor', wraps=ThreadPoolExecutor) as mock_pool, \
                patch('services.moldina_runner._detect_effective_cpu_count', return_value=8):
            result = runner.run_moldina_docking(
                receptor, ligands, output_dir, (0, 0, 0), (20, 20, 20),
                cpu=cpu, parallel=True, max_workers=8, docking_algorithm=algorithm,
            )

        # Reported, so the benchmark labels its rows with what ran (correctness #7).
        assert result["workers"] == expected_workers
        if expected_workers > 1:
            mock_pool.assert_called_once_with(max_workers=expected_workers)
        else:
            mock_pool.assert_not_called()  # one worker runs the sequential loop


class TestTheSeedOnTheCommandLine:
    """`--seed` is a global option of the binary, so one run's seed goes to both searches.

    It is inserted before `--energy_range` rather than appended: the tails the Vina and the PSO
    command end with are read by name elsewhere.
    """

    _SHARED = dict(cpu=2, population=300, exhaustiveness=8, num_modes=9, energy_range=3.0)

    @pytest.mark.parametrize("algorithm", ["moldina", "vina"])
    def test_the_command_carries_the_seed_it_is_given(self, algorithm):
        cmd = _build_docking_command("m", "r", "l", "c", "o", algorithm=algorithm, seed=4242,
                                     **self._SHARED)

        assert cmd[cmd.index("--seed") + 1] == "4242"

    def test_the_energy_range_stays_the_last_flag_in_vina_mode(self):
        cmd = _build_docking_command("m", "r", "l", "c", "o", algorithm="vina", seed=4242,
                                     **self._SHARED)

        assert cmd[-2:] == ["--energy_range", "3.0"]

    def test_the_pso_flags_stay_the_last_two_in_pso_mode(self):
        cmd = _build_docking_command("m", "r", "l", "c", "o", algorithm="moldina", seed=4242,
                                     **self._SHARED)

        assert cmd[-3:] == ["--population", "300", "--search_alg_PSO"]

    def test_a_command_built_without_a_seed_names_none(self):
        """`--seed 0` is the binary's "choose one", which is not reproducible, so a command
        with no seed to pass carries no flag at all rather than a zero."""
        cmd = _build_docking_command("m", "r", "l", "c", "o", algorithm="moldina", **self._SHARED)

        assert "--seed" not in cmd

    def test_a_runs_settings_carry_the_seed_the_invocations_are_given(self):
        """The seed travels with the run's other settings, so every invocation of one run is
        given the same number (`_run_claimed` builds each command from the settings)."""
        settings = _DockSettings(cpu=1, population=500, exhaustiveness=8, num_modes=15,
                                 energy_range=100.0, parallel=False, max_workers=1,
                                 algorithm="moldina", run_id="r1", co_dock=False, seed=4242)

        assert settings.seed == 4242


class TestTheSeedARunRecords:
    """A run settles on one seed, passes it to the binary and records it in the three files a
    reader of a finished run has: the result, the progress snapshot and the parameter summary."""

    @pytest.fixture
    def runner(self, temp_dir, mock_platform_linux):
        with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
            return MoldinaRunner(cache_dir=temp_dir)

    @staticmethod
    def _files(temp_dir, name="output"):
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        Path(receptor).touch()
        ligand = os.path.join(temp_dir, "ligand0.pdbqt")
        Path(ligand).touch()
        return receptor, [ligand], os.path.join(temp_dir, name)

    def _dock(self, runner, temp_dir, mock_subprocess, *, name="output", **extra):
        receptor, ligands, output_dir = self._files(temp_dir, name)
        mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')
        return runner.run_moldina_docking(receptor, ligands, output_dir, (0, 0, 0), (20, 20, 20),
                                          **extra)

    def test_a_named_seed_is_the_one_used_and_recorded(self, runner, temp_dir, mock_subprocess):
        result = self._dock(runner, temp_dir, mock_subprocess, seed=4242)

        cmd = mock_subprocess.run.call_args[0][0]
        assert cmd[cmd.index("--seed") + 1] == "4242"
        assert result["seed"] == 4242
        assert "seed = 4242" in Path(result["parameters_file"]).read_text()
        assert json.loads(Path(result["progress_file"]).read_text())["seed"] == 4242

    def test_a_run_that_names_no_seed_mints_one(self, runner, temp_dir, mock_subprocess):
        result = self._dock(runner, temp_dir, mock_subprocess)

        minted = result["seed"]
        assert isinstance(minted, int) and minted >= 1
        cmd = mock_subprocess.run.call_args[0][0]
        assert cmd[cmd.index("--seed") + 1] == str(minted)

    def test_a_seed_of_zero_is_minted_over(self, runner, temp_dir, mock_subprocess):
        """0 is what the binary falls back to and means "choose one", which is not
        reproducible, so it is never the seed a run runs with."""
        result = self._dock(runner, temp_dir, mock_subprocess, seed=0)

        assert result["seed"] >= 1
        assert mock_subprocess.run.call_args[0][0][-1] != "0"

    def test_two_runs_that_name_no_seed_are_minted_different_ones(self, runner, temp_dir,
                                                                  mock_subprocess):
        first = self._dock(runner, temp_dir, mock_subprocess, name="first")
        second = self._dock(runner, temp_dir, mock_subprocess, name="second")

        assert first["seed"] != second["seed"]

    def test_the_seed_is_recorded_beside_the_applied_values(self, runner, temp_dir, mock_subprocess):
        """`applied` is the search numbers the dock clamped to; the seed is not one of them."""
        result = self._dock(runner, temp_dir, mock_subprocess, seed=4242)

        assert "seed" not in result["applied"]

    def test_the_box_file_carries_no_seed(self, runner, temp_dir, mock_subprocess):
        result = self._dock(runner, temp_dir, mock_subprocess, seed=4242)

        assert "seed" not in Path(result["config_file"]).read_text()

    @pytest.mark.parametrize("algorithm,expected", [("vina", True), ("moldina", False)])
    def test_the_parameter_summary_names_cpu_only_where_it_is_used(self, runner, temp_dir,
                                                                   mock_subprocess, algorithm,
                                                                   expected):
        """PSO ignores `--cpu`, so the summary of a PSO run no longer claims a CPU count it did
        not use, as it already leaves out the Vina-irrelevant PSO lines."""
        result = self._dock(runner, temp_dir, mock_subprocess, docking_algorithm=algorithm)

        assert ("cpu = " in Path(result["parameters_file"]).read_text()) is expected


class TestTheSeedTheToolDeclares:
    """What `tools/list` tells a caller about the seed. The names of a Tool's `returns` map are
    checked against its contract in `tests/acceptance/14`; the types it claims are checked here."""

    def test_run_docking_says_the_seed_it_gives_back_is_a_number(self, tmp_path):
        from tests import harness

        server = harness.stubbed_tool_server("moldina_runner", tmp_path)
        reply = server.app.test_client().post(
            "/mcp", json={"jsonrpc": "2.0", "id": "l", "method": "tools/list"},
            headers=harness.auth_headers(),
        )

        assert reply.status_code == 200, reply.get_data(as_text=True)
        served = {tool["name"]: tool for tool in reply.get_json()["result"]["tools"]}
        assert served["run_docking"]["returns"]["seed"] == "number"


class TestProgressWrite:
    """The progress snapshot survives a reader holding the file open."""

    def test_a_replace_refused_for_a_moment_is_retried(self, tmp_path):
        from services.moldina_runner import _write_docking_progress

        path = str(tmp_path / "docking_progress_r.json")
        real_replace = os.replace
        refusals = []

        def flaky_replace(src, dst):
            if len(refusals) < 3:
                refusals.append(dst)
                raise PermissionError(13, "file in use")
            return real_replace(src, dst)

        with patch("services.moldina_runner.os.replace", side_effect=flaky_replace):
            assert _write_docking_progress(path, {"status": "completed"}) is True

        assert json.loads(Path(path).read_text()) == {"status": "completed"}
        assert len(refusals) == 3

    def test_a_write_that_keeps_failing_reports_false_and_leaves_no_temp(self, tmp_path):
        from services.moldina_runner import _write_docking_progress

        from common import file_io

        path = str(tmp_path / "docking_progress_r.json")
        retry = file_io.retry_while_busy
        with patch("services.moldina_runner.os.replace", side_effect=PermissionError(13, "in use")), \
                patch.object(file_io, "retry_while_busy", lambda action, _seconds=None: retry(action, 0.01)):
            assert _write_docking_progress(path, {"status": "completed"}) is False

        assert list(tmp_path.iterdir()) == []


class TestRunGuards:
    """Unit checks of the duplicate-stem refusal, the live-run registry and the snapshot."""

    def test_duplicate_stems_name_each_stem_and_its_paths(self):
        from services.moldina_runner import DuplicateLigandStemError, _check_unique_stems

        with pytest.raises(DuplicateLigandStemError) as excinfo:
            _check_unique_stems(["/a/x.pdbqt", "/b/x.pdbqt", "/c/y.pdbqt", "/d/y.pdbqt", "/e/z.pdbqt"])

        assert str(excinfo.value) == (
            "duplicate ligand stem 'x': /a/x.pdbqt, /b/x.pdbqt; "
            "duplicate ligand stem 'y': /c/y.pdbqt, /d/y.pdbqt"
        )

    def test_three_ligands_sharing_a_stem_are_refused_too(self):
        from services.moldina_runner import DuplicateLigandStemError, _check_unique_stems

        with pytest.raises(DuplicateLigandStemError):
            _check_unique_stems(["/a/x.pdbqt", "/b/x.pdbqt", "/c/x.pdbqt"])
        _check_unique_stems(["/a/x.pdbqt", "/a/y.pdbqt"])  # distinct stems pass

    def test_the_registry_refuses_a_live_folder_and_frees_it_on_release(self, tmp_path):
        from services.moldina_runner import (
            DockingRunInProgressError,
            _claim_output_dir,
            _live_run_id,
            _release_output_dir,
        )

        folder = str(tmp_path / "out")
        key = _claim_output_dir(folder, "first")
        try:
            assert key == os.path.realpath(folder)
            assert _live_run_id(folder) == "first"
            with pytest.raises(DockingRunInProgressError) as excinfo:
                _claim_output_dir(folder, "second")
            assert str(excinfo.value) == f"a docking run is already live in {folder} (run first)"
            other = _claim_output_dir(str(tmp_path / "other"), "third")
            _release_output_dir(other)
        finally:
            _release_output_dir(key)
        assert _live_run_id(folder) is None
        _release_output_dir(_claim_output_dir(folder, "again"))

    def test_a_failed_snapshot_carries_the_error_and_ends_the_tracker(self, tmp_path):
        from services.moldina_runner import _DockingProgress

        path = tmp_path / "docking_progress_r.json"
        progress = _DockingProgress(str(path), "r", total=2)
        assert "error" not in json.loads(path.read_text())
        progress.start("lig_a", 1)
        assert json.loads(path.read_text())["in_progress"][0]["ligand"] == "lig_a"
        progress.failed("RuntimeError: boom")
        snapshot = json.loads(path.read_text())
        assert snapshot["status"] == "failed"
        assert snapshot["error"] == "RuntimeError: boom"
        assert snapshot["run_id"] == "r"
        assert snapshot["in_progress"] == []
        progress.finish("lig_b")  # a late worker cannot reopen a terminal snapshot
        assert json.loads(path.read_text()) == snapshot

    @pytest.mark.parametrize("result,reason", [
        ({"modes": [], "output_path": "x"}, "no mode table in Moldina's output"),
        ({"modes": [{"mode": 1}], "output_path": None}, "no output file"),
    ])
    def test_missing_poses_reasons(self, result, reason):
        from services.moldina_runner import _missing_poses_reason

        assert _missing_poses_reason(result) == reason

    def test_a_one_byte_output_file_counts_as_poses(self, tmp_path):
        from services.moldina_runner import _missing_poses_reason

        out = tmp_path / "x_out.pdbqt"
        out.write_text("M")
        assert _missing_poses_reason({"modes": [{"mode": 1}], "output_path": str(out)}) is None
        out.write_text("")
        assert _missing_poses_reason({"modes": [{"mode": 1}], "output_path": str(out)}) == "empty output file"


def test_the_box_file_keeps_each_axis(temp_dir, mock_platform_linux, mock_subprocess):
    with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
        runner = MoldinaRunner(cache_dir=temp_dir)
    ligand = os.path.join(temp_dir, "lig.pdbqt")
    Path(ligand).touch()
    mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')

    result = runner.run_moldina_docking(
        receptor_path=ligand, ligand_paths=[ligand], output_dir=os.path.join(temp_dir, "out"),
        center=(1.5, -2.5, 3.25), box_size=(20.0, 22.0, 24.0), run_id="axes",
    )

    assert Path(result["config_file"]).read_text() == (
        "center_x = 1.5\ncenter_y = -2.5\ncenter_z = 3.25\n"
        "size_x = 20.0\nsize_y = 22.0\nsize_z = 24.0\n"
    )


class TestCoDock:
    """A co_dock call: every ligand in one invocation, reported as one assembly."""

    @pytest.fixture
    def runner(self, temp_dir, mock_platform_linux):
        with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
            return MoldinaRunner(cache_dir=temp_dir)

    @staticmethod
    def _files(temp_dir, *stems):
        receptor = os.path.join(temp_dir, "receptor.pdbqt")
        Path(receptor).touch()
        ligands = []
        for stem in stems:
            p = os.path.join(temp_dir, f"{stem}.pdbqt")
            Path(p).touch()
            ligands.append(p)
        return receptor, ligands, os.path.join(temp_dir, "output")

    def _given(self, temp_dir, settings):
        with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
            return MoldinaRunner(cache_dir=temp_dir, settings=settings)

    def test_the_cap_comes_from_the_settings_the_runner_is_given(self, temp_dir, mock_platform_linux,
                                                                 mock_subprocess, monkeypatch):
        monkeypatch.setenv("MAX_CO_DOCK_LIGANDS", "8")
        runner = self._given(temp_dir, ServerSettings(co_dock_ligands=2))
        receptor, ligands, output_dir = self._files(temp_dir, "a", "b", "c")

        with pytest.raises(CoDockLimitError, match="at most 2"):
            runner.run_moldina_docking(receptor, ligands, output_dir, (0, 0, 0), (20, 20, 20), co_dock=True)

    def test_the_runtime_limit_comes_from_the_settings_the_runner_is_given(self, temp_dir, mock_platform_linux,
                                                                           mock_subprocess, monkeypatch):
        monkeypatch.setenv("MAX_JOB_RUNTIME_SECONDS", "36000")
        runner = self._given(temp_dir, ServerSettings(tool_runtime_seconds=300))
        receptor, ligands, output_dir = self._files(temp_dir, "a", "b")

        with pytest.raises(CoDockBudgetError, match="needs about 480 s, past this service's MAX_JOB_RUNTIME_SECONDS of 300"):
            runner.run_moldina_docking(receptor, ligands, output_dir, (0, 0, 0), (20, 20, 20), co_dock=True)

    def test_the_command_builder_puts_every_ligand_on_one_flag(self):
        cmd = _build_docking_command(
            "m", "r", ["a", "a", "b"], "c", "o", algorithm="vina",
            cpu=1, population=5, exhaustiveness=8, num_modes=9, energy_range=3.0,
        )
        assert cmd[:8] == ["m", "--receptor", "r", "--ligand", "a", "a", "b", "--config"]

    def test_the_command_builder_still_takes_one_path_as_a_string(self):
        cmd = _build_docking_command(
            "m", "r", "lig.pdbqt", "c", "o", algorithm="vina",
            cpu=1, population=5, exhaustiveness=8, num_modes=9, energy_range=3.0,
        )
        assert cmd[3:6] == ["--ligand", "lig.pdbqt", "--config"]

    def test_the_parameters_file_records_the_co_dock(self, runner, temp_dir, mock_subprocess):
        receptor, ligands, output_dir = self._files(temp_dir, "ATP", "ATP")
        mock_subprocess.run.return_value = Mock(returncode=0, stdout='', stderr='')

        runner.run_moldina_docking(receptor, ligands, output_dir, (0, 0, 0), (20, 20, 20), co_dock=True)

        text = Path(_only(output_dir, "parameters*.txt")).read_text()
        assert "co_dock = true" in text and text.count("ligand = ") == 2

    def test_progress_names_the_assembly_while_it_runs(self, runner, temp_dir, mock_subprocess):
        receptor, ligands, output_dir = self._files(temp_dir, "ATP", "ATP")
        seen = []

        def run(cmd):
            snapshot = json.loads(Path(_only(output_dir, "docking_progress*.json")).read_text())
            seen.append([entry["ligand"] for entry in snapshot["in_progress"]])
            return Mock(returncode=0, stdout='', stderr='')

        mock_subprocess.run.side_effect = run
        runner.run_moldina_docking(receptor, ligands, output_dir, (0, 0, 0), (20, 20, 20), co_dock=True)

        assert seen == [["complex_2xATP"]]

    def test_a_failed_co_dock_names_every_copy(self, runner, temp_dir, mock_subprocess):
        receptor, ligands, output_dir = self._files(temp_dir, "ATP", "HEM")
        mock_subprocess.run.return_value = Mock(returncode=1, stdout='', stderr='bad')

        with pytest.raises(RuntimeError, match="complex_ATP_HEM: exit 1"):
            runner.run_moldina_docking(receptor, ligands, output_dir, (0, 0, 0), (20, 20, 20), co_dock=True)

    def test_a_stop_before_the_co_dock_skips_every_copy(self, runner, temp_dir, mock_subprocess):
        receptor, ligands, output_dir = self._files(temp_dir, "ATP", "ATP")
        with patch('services.moldina_runner.docking_stop_requested', return_value=True):
            result = runner.run_moldina_docking(
                receptor, ligands, output_dir, (0, 0, 0), (20, 20, 20), co_dock=True)

        assert result["status"] == "stopped" and result["skipped"] == 1 and result["total"] == 1
        mock_subprocess.Popen.assert_not_called()


class TestProcessSeam:
    """Every Moldina invocation goes through `_run_process(cmd, stop_check)`, so a runner whose
    process step is replaced docks without the binary."""

    def test_docking_runs_each_command_through_run_process(self, temp_dir, mock_platform_linux):
        commands = []

        class ScriptedRunner(MoldinaRunner):
            def _run_process(self, cmd, stop_check):
                commands.append(cmd)
                Path(cmd[cmd.index("--out") + 1]).write_text(POSE_PDBQT)
                return _ProcessResult(0, MODE_TABLE, "")

        with patch.object(MoldinaRunner, '_find_moldina_executable', return_value='/usr/bin/Moldina'):
            runner = ScriptedRunner(cache_dir=temp_dir)
        for name in ("receptor.pdbqt", "lig.pdbqt"):
            Path(temp_dir, name).touch()

        with patch('services.moldina_runner.subprocess.Popen', side_effect=AssertionError("Popen used")):
            result = runner.run_moldina_docking(
                receptor_path=os.path.join(temp_dir, "receptor.pdbqt"),
                ligand_paths=[os.path.join(temp_dir, "lig.pdbqt")],
                output_dir=os.path.join(temp_dir, "out"), center=(0, 0, 0), box_size=(20, 20, 20))

        assert [cmd[0] for cmd in commands] == ['/usr/bin/Moldina']
        assert result["status"] == "ok", result
        assert result["results"][0]["best_affinity"] == -6.1


class TestAMissingBinaryReachesTheCaller:
    """A service built without Moldina (or without WSL) must say so in its reply: the envelope
    keeps an `MCPToolError`'s message and answers anything else with an opaque reference."""

    def test_the_reply_names_the_missing_binary(self, tmp_path):
        from common.tool_errors import MCPToolError
        from services.moldina_runner.server import MoldinaRunnerServer

        server = MoldinaRunnerServer(port=0, host="127.0.0.1", cache_dir=str(tmp_path),
                                     settings=ServerSettings(), shared_secret="s" * 32)
        server.setup_tools()
        handler = server.tools["run_docking"].handler

        with patch("services.moldina_runner.server.MoldinaRunner",
                   side_effect=RuntimeError("Moldina not found. Please install Moldina in WSL/Linux.")):
            with pytest.raises(MCPToolError, match="Moldina not found"):
                handler(receptor_path=str(tmp_path / "r.pdbqt"),
                        ligand_paths=[str(tmp_path / "l.pdbqt")],
                        output_dir=str(tmp_path / "out"),
                        center=[0.0, 0.0, 0.0], box_size=[20.0, 20.0, 20.0])


def test_a_progress_snapshot_without_a_seed_leaves_the_key_out(tmp_path):
    """The job folder's schema declares `seed` an integer and says it is absent from a run
    recorded before the seed was, so a writer with no seed omits the key rather than writing
    null, which that schema refuses."""
    from services.moldina_runner import _DockingProgress

    progress = _DockingProgress(str(tmp_path / "progress.json"), "abc123", 1)

    snapshot = json.loads((tmp_path / "progress.json").read_text(encoding="utf-8"))
    assert "seed" not in snapshot, snapshot
    assert progress is not None
