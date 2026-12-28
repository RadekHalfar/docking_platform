# Moldina Molecular Docking Guide

## Overview

Moldina is an advanced molecular docking tool that uses Particle Swarm Optimization (PSO) for improved binding pose prediction. The same binary also runs AutoDock Vina's own Monte Carlo search, selected per run with `docking_algorithm` (see [Vina mode](#vina-mode)). This guide covers using Moldina through the MCP server interface.

## What is Moldina?

Moldina builds on AutoDock Vina but replaces the iterated local search algorithm with Particle Swarm Optimization (PSO), which can:
- Find better binding poses through swarm intelligence
- Handle complex binding sites more effectively
- Provide more diverse binding mode ensembles
- Use population-based optimization for better global search

### Moldina vs Vina

| Feature | AutoDock Vina | Moldina |
|---------|--------------|---------|
| Algorithm | Iterated Local Search | Particle Swarm Optimization |
| Speed | Faster | Slower (more thorough) |
| Binding Affinity | Good | Often better |
| Pose Diversity | Limited | More diverse |
| Best For | High-throughput screening | Accurate binding prediction |

The table above is the general literature view. What this platform's
committed binary actually measured on 6lu7/ATP is in [Vina mode](#vina-mode)
below, and it doesn't match every row.

## Vina mode

`run_docking` takes `docking_algorithm`: `"moldina"` (default) or `"vina"`.
Both run the committed `moldina` binary, in the same container, with the
same `center_<run_id>.txt` (center/size only) and the same shared flags. The only
difference is on the command line (`_build_docking_command()` in
`services/moldina_runner/__init__.py`):

- `"moldina"` adds `--population N --search_alg_PSO`; the log header says
  `Search Algorithm: Particle Swarm Optimization (Moldina)`.
- `"vina"` omits both, and the binary runs its own Vina search; the log
  header says `Search Algorithm: Monte Carlo (Vina Default)`.

**Which Vina this is.** The binary reports `AutoDock Vina aea4fd5-mod` and
offers AutoDock Vina **1.2.x** options (`--scoring vina|vinardo|ad4`,
`--batch`, `--autobox`, `--max_evals`, `--min_rmsd`), and its Vina-mode
output uses 1.2.x formatting (`Performing docking (random seed: …)`,
3-decimal affinities). So "Vina" here is Vina 1.2.x's Monte Carlo search
inside this Moldina fork — not Vina 1.1.2, and not an unmodified upstream
Vina release. The fork's exact source commit is unknown
([Moldina/README.md](../Moldina/README.md#provenance-of-the-committed-binary)).
Vina-only options such as `--scoring` aren't exposed. `--seed` is not
Vina-only: both searches honour it, `moldina-runner` passes one on every run
and reports it back (`seed` in the tool's parameters and in its result).

**Which parameters apply** — measured on the committed binary (2026-10-05; 6lu7 receptor, ATP, center `[-10.8, 12.5, 68.9]`, box 22 Å,
`num_modes=15`, `energy_range=100`, one ligand at a time, `moldina-runner`
limited to 10 CPUs):

| Mode | exhaustiveness | cpu | Wall time | Best affinity (kcal/mol) |
|------|---------------:|----:|----------:|-------------------------:|
| PSO  | 1  | 1 | 3.4 s | -4.2 |
| PSO  | 8  | 1 | 2.5 s | -4.3 |
| PSO  | 16 | 1 | 2.7 s | -4.0 |
| PSO  | 8  | 4 | 2.9 s | -4.8 |
| Vina | 2  | 1 | 33.7 s | -5.49 |
| Vina | 8  | 1 | 106.1 s | -5.80 |
| Vina | 8  | 4 | 33.7 s | -5.79 |

- PSO ignores `exhaustiveness` and `cpu`: run time stays flat between 1 and 16,
  and between 1 and 4 CPUs. The PSO log header doesn't print
  `Exhaustiveness` either. The best-affinity spread (-4.0 to -4.8) is PSO's
  run-to-run variation, not a trend. `population` is the PSO knob.
- Vina honours both: run time scales with `exhaustiveness` (2 → 8: ×3.1)
  and drops with `cpu` (1 → 4: ×3.1 faster at the same result).
- In this comparison Vina found clearly better poses (-5.8 vs. about -4.3)
  at about 40× the per-ligand time with `cpu=1`. One ligand and one target
  isn't a general verdict. Benchmark your own system before choosing.
- Because Vina really uses `cpu` cores per ligand, the server clamps
  parallel workers to `CPU budget // cpu` in Vina mode (PSO counts as 1 CPU
  per ligand, whatever `cpu` says)
  ([DOCKING_PARAMETERS.md](DOCKING_PARAMETERS.md#docking_algorithm---search-algorithm)).

Both modes write the same `<ligand>_out.pdbqt` and
`<ligand>_moldina_output.log`. The result dict and `parameters_<run_id>.txt`
record `docking_algorithm`. `parameters_<run_id>.txt` lists
`population`/`search_alg_PSO` only for PSO runs.

## Co-docking (`co_dock`)

Moldina's point as a fork of Vina is docking several ligands **simultaneously**: given more than
one path on `--ligand`, it docks them together in one box and reports one affinity for the
assembly. `run_docking` uses that only when asked: with `co_dock: true` every path in
`ligand_paths` goes on one `--ligand` flag of one invocation, and a repeated path is one more
copy (`["ATP.pdbqt", "ATP.pdbqt"]` is two ATP). Without it — the default — each ligand is its own
invocation, as above.

The result is one entry for the **assembly**, named `complex_2xATP` (each distinct ligand in
first-appearance order, a repeated one written `<n>x<ligand>`), with `affinity_scope:
"assembly"`, `ligand_ids` listing the copies and one pose file whose every `MODEL` holds one
placement per copy. Its affinity is the assembly's, **not** a per-copy affinity, and not
comparable with a single-ligand run: the Results view labels the row "ATP ×2, co-docked" and a
Comparison including such a job carries a warning line. The binary needs `--out` for a
multi-ligand call, which the runner always passes.

Measured on the committed binary on 2026-12-09 (6lu7 receptor and the ATP this platform prepares,
center `[-30.2105, 6.383, 34.547]`, box 24 Å, `num_modes 5`, inside `mcp-moldina-runner:latest`):

| Search | Copies of ATP | Wall time | Best affinity (kcal/mol) |
|--------|--------------:|----------:|-------------------------:|
| PSO (`population 50`) | 1 | 3 s | -4.1 |
| PSO (`population 50`) | 2 | 7 s | -4.5 / -4.0 (two runs) |
| PSO (`population 50`) | 4 | 28 s | -0.1 |
| Vina (`exhaustiveness 8`, `cpu 4`) | 1 | 33.7 s | (table above) |
| Vina (`exhaustiveness 8`, `cpu 4`) | 2 | 1008 s | -8.547 |

- The cost grows faster than the count: about ×n² for PSO and ×n³ for Vina (the second Vina copy
  cost a factor of 30).
- Four copies of a 15-torsion ligand already overflow a 24 Å box (-0.1 kcal/mol, still exit 0):
  the copies must fit the box. The service bounds their number (`MAX_CO_DOCK_LIGANDS`, default 4,
  bounds 2–16) but does not judge the geometry.

**Time budget.** A co-dock call is one invocation, so it gets no parallelism credit. Its budget is
`common/docking_budget.co_dock_seconds`: `max(300, per_ligand × n²)` for PSO and
`max(300, per_ligand × n³)` for Vina, where `per_ligand` is 120 s for PSO and 30 s per
`exhaustiveness` unit for Vina (never below 120 s). The orchestrator's HTTP timeout for the call is
that number, and `moldina-runner` refuses a co-dock call whose budget is past its own
`MAX_JOB_RUNTIME_SECONDS` (default 3600) before writing any file, rather than discovering the
limit as a timeout mid-run. At the defaults that allows four PSO copies (1920 s, against 28 s
measured) and two Vina copies (1920 s, against 1008 s measured), and refuses a three-copy Vina
co-dock (6480 s). Raising `MAX_JOB_RUNTIME_SECONDS` is the operator's decision. No automated check
runs a Vina co-dock; the two Vina numbers above are the evidence for that mode.

## Installation

**Docker users don't need any of this** — a prebuilt binary is already
committed at `Moldina/moldina` and copied into the `moldina-runner` image
by `docker/moldina_runner.Dockerfile`. See
[Moldina/README.md](../Moldina/README.md) for that binary's provenance and
how to update it. The steps below are only for building your own copy from
source (e.g. to update it, or to run Moldina outside Docker).

### Linux (Native)

```bash
# Clone Moldina repository
git clone https://github.com/It4innovations/moldina-multiple-ligand-molecular-docking-over-autodock-vina.git Moldina
cd Moldina

# Build Moldina
mkdir -p build/linux/release
cd build/linux/release
cmake ../../..
make

# Moldina executable is at: build/linux/release/Moldina
```

### Windows (WSL Required)

Moldina is Linux-only, so on Windows we use WSL (Windows Subsystem for Linux):

```powershell
# Install WSL Ubuntu (if not already installed)
wsl --install Ubuntu

# In WSL Ubuntu terminal:
git clone https://github.com/It4innovations/moldina-multiple-ligand-molecular-docking-over-autodock-vina.git Moldina
cd Moldina
mkdir -p build/linux/release
cd build/linux/release
cmake ../../..
make
```

## Usage

### Python API

```python
from services.moldina_runner import MoldinaRunner

# Initialize runner (auto-detects Moldina and WSL)
runner = MoldinaRunner()

# Run docking
results = runner.run_moldina_docking(
    receptor_path="protein.pdbqt",
    ligand_paths=["ligand1.pdbqt", "ligand2.pdbqt"],
    output_dir="./docking_results",
    center=(10.5, 20.3, -5.2),  # Search box center
    box_size=(25, 30, 35),      # Search box dimensions
    cpu=1,                       # Number of CPUs
    population=500,              # PSO population size
    exhaustiveness=8,            # Search exhaustiveness
    num_modes=15,                # Max binding modes
    energy_range=100.0,          # Energy range (kcal/mol)
    docking_algorithm="moldina", # "moldina" (PSO) or "vina" (Monte Carlo)
)

# Results structure
{
    "status": "ok",          # "partial" when some ligand failed; "stopped" after a stop request
    "run_id": "3f9c0a1b2c4d",  # the Docking run id naming the per-run files
    "seed": 1739284051,      # the random seed this run docked with
    "docking_algorithm": "moldina",  # which search produced these results
    "stopped": False,        # True when the run was stopped (see below)
    "skipped": 0,            # ligands never docked because of the stop
    "workers": 1,            # ligands docked concurrently (after the CPU clamp)
    "receptor": "protein.pdbqt",
    "total": 2,
    "successful": 2,
    "failed": 0,             # ligands whose Moldina run failed (not stopped ones)
    "errors": [],            # one "<ligand_id>: <reason>" per failed ligand
    "failed_ligands": [],    # one {"ligand_id", "ligand_path", "error"} per failed ligand
    "applied": {             # the search numbers this dock ran with, after clamping
        "exhaustiveness": 8, "population": 500, "num_modes": 15, "energy_range": 100.0,
    },
    "config_file": "docking_results/center_3f9c0a1b2c4d.txt",
    "parameters_file": "docking_results/parameters_3f9c0a1b2c4d.txt",
    "progress_file": "docking_results/docking_progress_3f9c0a1b2c4d.json",
    "output_dir": "docking_results",
    "results": [
        {
            "ligand_id": "ligand1",
            "ligand_path": "ligand1.pdbqt",
            "output_path": "docking_results/ligand1_out.pdbqt",
            "log_path": None,       # None for a ligand, the assembly's _moldina_output.log for a co-dock; see Output Files
            "best_affinity": -8.5,  # kcal/mol
            "num_modes_found": 15,
            "checksum": "a1b2c3...",
            "modes": [
                {
                    "mode": 1,
                    "affinity": -8.5,
                    "rmsd_lb": 0.0,
                    "rmsd_ub": 0.0
                },
                ...
            ]
        },
        ...
    ]
}
```

### Stopping a run

A batch can be stopped while it runs by creating its own stop flag,
`STOP_REQUESTED_<run_id>`, in its `output_dir` (`common/docking_stop.py` — the
GUI's **Stop** button does this through `OrchestratorBridge.request_stop()`,
which finds the run through `current_docking_run.json`). The runner checks for it
before each ligand and every 0.5 s while a ligand is docking:

- no further ligands start;
- a running Moldina process is terminated (SIGTERM, then SIGKILL after 5 s)
  and its ligand counts as `skipped`, not `failed`;
- the response has `"status": "stopped"`, `"stopped": true`, and
  `docking_progress_<run_id>.json` ends with `"status": "stopped"`. A stopped
  run never raises "failed for all ligands", even if nothing was docked.

Nobody deletes a flag: every run has a new run id, so a flag left by an
earlier run never stops a later one. A `run_docking` call that hits the
server's tool timeout stops its own run, and so does the orchestrator when its
own call fails, so an abandoned run frees its slot. While a run is live in an
`output_dir`, a second call into it is refused. On
Windows/WSL (dev mode) terminating `wsl.exe` may not stop the Linux-side
process; the Docker deployment runs Moldina directly and isn't affected.

### MCP Server

```python
import os

import requests

# Run docking via MCP
response = requests.post(
    "http://localhost:8004/mcp",
    headers={"Authorization": f"Bearer {os.environ['MCP_SHARED_SECRET']}"},
    json={
        "jsonrpc": "2.0",
        "id": "1",
        "method": "tool_call",
        "params": {
            "name": "run_docking",
            "arguments": {
                "receptor_path": "/app/orchestrator_output/my_job/protein.pdbqt",
                "ligand_paths": ["/app/orchestrator_output/my_job/ligand1.pdbqt", "/app/orchestrator_output/my_job/ligand2.pdbqt"],
                "output_dir": "/app/orchestrator_output/my_job/results",
                "center": [10.5, 20.3, -5.2],
                "box_size": [25, 30, 35],
                "cpu": 1,
                "population": 500,
                "exhaustiveness": 8,
                "num_modes": 15,
                "energy_range": 100.0,
                "docking_algorithm": "moldina"  # or "vina"
            }
        }
    }
)

result = response.json()
```

## Configuration Parameters

`run_docking` takes `receptor_path`, `ligand_paths`, `output_dir`, `center`,
`box_size` (required) and `docking_algorithm`, `cpu`, `population`,
`exhaustiveness`, `num_modes`, `energy_range`, `seed`, `parallel`, `max_workers`,
`run_id`, `co_dock` (optional; see [Co-docking](#co-docking-co_dock)). For the full parameter
table — types, defaults, ranges, tuning guidance, and the `cpu` vs.
`parallel`/`max_workers` distinction — see
[DOCKING_PARAMETERS.md § Step 4: Molecular Docking](DOCKING_PARAMETERS.md#step-4-molecular-docking).

## Search Box Configuration

### Finding the Search Box Center

```python
from rdkit import Chem
from rdkit.Chem import AllChem

# Load protein and ligand
protein = Chem.MolFromPDBFile("protein.pdb")
ligand = Chem.MolFromMolFile("reference_ligand.sdf")

# Get ligand center of mass
conf = ligand.GetConformer()
pos = conf.GetPositions()
center = pos.mean(axis=0)

print(f"Center: {center}")  # [x, y, z]
```

### Determining Box Size

```python
import numpy as np

# Calculate bounding box
pos = conf.GetPositions()
min_coords = pos.min(axis=0)
max_coords = pos.max(axis=0)

# Add buffer (e.g., 10 Angstroms)
buffer = 10.0
box_size = max_coords - min_coords + 2 * buffer

print(f"Box size: {box_size}")
```

## WSL Path Handling

The runner automatically handles Windows ↔ WSL path conversion:

```python
# Windows paths are automatically converted
runner.run_moldina_docking(
    receptor_path=r"C:\Users\you\protein.pdbqt",  # Becomes /mnt/c/Users/you/protein.pdbqt
    ligand_paths=[r"C:\Users\you\ligand.pdbqt"],
    output_dir=r"C:\Users\you\results"
)
```

## Output Files

### Generated Files

For each ligand:

1. **{ligand}_out.pdbqt** - Docked poses in PDBQT format (one `MODEL` per pose)
2. **{ligand}_moldina_output.log** - Moldina's stdout and stderr for that
   ligand, with the affinity table the runner parses

The table is read from the stdout of that ligand's own invocation by
`services/moldina_runner/pose_table.py::parse_mode_table`, the one place where
a mode line becomes an Affinity; no other file is read for scores. A table that
stops early (a row cut inside its numbers, or a row whose fields are not
numbers) keeps the rows above the cut and logs a warning; with at least one mode
the ligand still docks, with none it fails `no poses produced (no mode table in
Moldina's output)`.

The runner doesn't pass Moldina a `--log` file, so there is no
`{ligand}_out.log`, and each ligand's `log_path` is `None`; a co-docked
assembly's `log_path` is its `{id}_moldina_output.log`.

Once per run, in the output directory:

3. **center_<run_id>.txt** - The box center and size passed to Moldina
4. **parameters_<run_id>.txt** - The search parameters used (run id, algorithm,
   population, exhaustiveness, modes, energy range, seed, and `cpu` in Vina
   mode, the mode that uses it)
5. **docking_progress_<run_id>.json** - Live per-ligand progress (read by the
   GUI); it always ends `completed`, `failed` or `stopped`
6. **current_docking_run.json** - Written by the orchestrator before each
   call: which run id is current in this folder

Job folders from before run ids have the fixed names `center.txt`,
`parameters.txt`, `docking_progress.json` and `STOP_REQUESTED`; the readers
fall back to them.

### Log File Format

`{ligand}_moldina_output.log` from a PSO run (6lu7 + ATP, abridged):

```
=== STDOUT ===
AutoDock Vina aea4fd5-mod
Scoring function : vina
Rigid receptor: /app/orchestrator_output/job_.../prepared/6LU7.pdbqt
Ligand: /app/orchestrator_output/job_.../prepared/ATP.pdbqt
Grid center: X -27.49 Y 19.848 Z 56.642
Grid size  : X 25 Y 30 Z 35
Grid space : 0.375
Search Algorithm: Particle Swarm Optimization (Moldina)
PSO Population: 500
CPU: 1
Verbosity: 1

Computing Vina grid ... done.
Performing search ...

mode |   affinity | dist from best mode
     | (kcal/mol) | rmsd l.b.| rmsd u.b.
-----+------------+----------+----------
   1         -4.5      0.000      0.000
   2         -4.1      4.944      7.141
   3         -4.0     18.804     20.638
...

=== STDERR ===
```

## Performance Tuning

### Fast Screening (High Throughput)

```python
results = runner.run_moldina_docking(
    receptor_path=receptor,
    ligand_paths=ligands,
    output_dir=output_dir,
    center=center,
    box_size=box_size,
    population=200,        # Smaller PSO swarm (PSO ignores cpu/exhaustiveness)
    num_modes=5,           # Fewer modes
    energy_range=3.0       # Only best modes
)
```

### Accurate Binding (Detailed Study)

```python
results = runner.run_moldina_docking(
    receptor_path=receptor,
    ligand_paths=ligands,
    output_dir=output_dir,
    center=center,
    box_size=box_size,
    docking_algorithm="vina",
    cpu=8,                 # Vina uses cpu cores per ligand
    exhaustiveness=32,     # High exhaustiveness (Vina only)
    num_modes=20,          # More modes
    energy_range=100.0     # All modes
)
```

### Batch Processing

```python
import glob

# Get all ligands
ligands = glob.glob("ligands/*.pdbqt")

# Process in batches of 100
batch_size = 100
for i in range(0, len(ligands), batch_size):
    batch = ligands[i:i+batch_size]
    
    results = runner.run_moldina_docking(
        receptor_path="protein.pdbqt",
        ligand_paths=batch,
        output_dir=f"./batch_{i//batch_size}",
        center=center,
        box_size=box_size,
        parallel=True,     # dock several ligands at once
        max_workers=4,     # clamped server-side to the CPU budget
    )
    
    # Process results...
```

## Interpreting Results

### Binding Affinity

- **More negative = stronger binding**
- Typical ranges:
  - Strong binders: < -10 kcal/mol
  - Moderate binders: -10 to -7 kcal/mol
  - Weak binders: -7 to -5 kcal/mol
  - Non-binders: > -5 kcal/mol

### RMSD Values

- **rmsd_lb** (lower bound): RMSD to best mode
- **rmsd_ub** (upper bound): RMSD to best mode (different calculation)
- Low RMSD (~0-2 Å): Similar poses
- High RMSD (>5 Å): Different binding modes

### Ranking Ligands

```python
# Sort by best affinity
sorted_results = sorted(
    results["results"],
    key=lambda x: x["best_affinity"]
)

# Top 10 binders
top_10 = sorted_results[:10]
for i, res in enumerate(top_10, 1):
    print(f"{i}. {res['ligand_id']}: {res['best_affinity']} kcal/mol")
```

## Troubleshooting

### WSL Issues

**Problem**: "WSL not found"
```powershell
# Install WSL
wsl --install Ubuntu

# Verify installation
wsl --list --verbose
```

**Problem**: "Moldina not found"
```bash
# In WSL, check Moldina path
which moldina

# Or build Moldina
cd ~/Moldina
mkdir -p build/linux/release
cd build/linux/release
cmake ../../..
make
```

### Docking Failures

Each failed ligand is reported as `<ligand id>: <reason>` in the tool's `errors`.

**Problem**: "no poses produced (…)"
- Check PDBQT files are valid
- Verify search box parameters
- Ensure population ≥ 5
- Increase population size (PSO) or exhaustiveness (Vina)
- Enlarge search box
- Check ligand is dockable (rotatable bonds)

**Problem**: "docking timed out (>1 hour)"
- Lower the population, iterations or exhaustiveness
- Shrink the search box

### Performance Issues

**Problem**: Docking very slow
- PSO: reduce population size
- Vina: reduce exhaustiveness, or raise `cpu` (it runs that many cores per ligand)
- Switch to PSO (`docking_algorithm="moldina"`): about 40× faster per ligand in the
  measurement above
- Process ligands in smaller batches, or dock them in parallel

## Best Practices

1. **Pick the Search per Task**
   - PSO (default) is far faster per ligand: good for screening many ligands
   - Vina found better poses in the measurement above at ~40× the time: use it
     to refine the most promising ligands
   - Benchmark your own system before choosing

2. **Validate Search Box**
   - Always verify center and size
   - Include known binding site
   - Add buffer around ligand

3. **Tune Population Size**
   - Start with population = 100 × rotatable_bonds
   - Increase for complex ligands
   - Decrease for simple ligands

4. **Check Multiple Modes**
   - Don't rely only on best mode
   - Review top 3-5 modes
   - Look for consensus binding patterns

5. **Compare with Vina**
   - Run both Vina and Moldina
   - Compare binding affinities
   - Look for agreement in binding modes

## Complete Example

```python
from services.protein_preparer import ProteinPreparer
from services.ligand_preparer import LigandPreparer
from services.moldina_runner import MoldinaRunner

# 1. Prepare protein
protein_prep = ProteinPreparer()
protein_result = protein_prep.prepare_proteins(
    protein_paths=["6lu7.pdb"],
    output_dir="./prepared_proteins",
    remove_waters=True,
    add_hydrogens=True
)
receptor = protein_result["prepared_proteins"][0]["pdbqt_path"]

# 2. Prepare ligands
ligand_prep = LigandPreparer()
ligand_result = ligand_prep.prepare_ligands(
    ligand_paths=["ligand1.sdf", "ligand2.sdf"],
    output_dir="./prepared_ligands"
)
ligands = [r["pdbqt_path"] for r in ligand_result["prepared_ligands"]]

# 3. Run Moldina docking
runner = MoldinaRunner()
docking_results = runner.run_moldina_docking(
    receptor_path=receptor,
    ligand_paths=ligands,
    output_dir="./moldina_results",
    center=(10.5, 20.3, -5.2),
    box_size=(25, 30, 35),
    population=500         # PSO (default); cpu/exhaustiveness apply to Vina mode
)

# 4. Analyze results
for result in docking_results["results"]:
    print(f"{result['ligand_id']}: {result['best_affinity']} kcal/mol")
```

## References

- Moldina GitHub: https://github.com/It4innovations/moldina-multiple-ligand-molecular-docking-over-autodock-vina
- PSO Algorithm: Kennedy & Eberhart (1995)
- AutoDock Vina: Trott & Olson (2010)
- WSL Documentation: https://docs.microsoft.com/en-us/windows/wsl/
