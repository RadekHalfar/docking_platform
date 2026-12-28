# Docking Process Parameters Reference

Complete overview of all parameters used in the molecular docking workflow across all stages.

---

## Table of Contents

1. [Step 1: Structure Download (RCSB Downloader)](#step-1-structure-download)
2. [Step 2: Ligand Preparation](#step-2-ligand-preparation)
3. [Step 3: Protein Preparation](#step-3-protein-preparation)
4. [Step 4: Molecular Docking (Moldina)](#step-4-molecular-docking)
5. [Step 5: Visualization](#step-5-visualization)
6. [Quick Reference Table](#quick-reference-table)

---

## Step 1: Structure Download

**Service:** RCSB Downloader (port 8001)  
**Tool:** `download_structures`

### Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `protein_id` | string | No | - | PDB identifier (4 characters, e.g., '6lu7'); omit with a local protein file |
| `ligand_ids` | array | No | `[]` | List of ligand identifiers or names (e.g., `['ATP', 'HEM']`) |
| `enable_name_resolution` | boolean | No | `false` | Resolve ligand names to chem_comp IDs via RCSB search |
| `formats` | object | No | `{'protein': 'pdb', 'ligand': 'sdf'}` | File formats for download |
| `save_dir` | string | **Yes** | - | Directory to save downloaded files (absolute, inside one work folder) |

### Format Options

**Protein formats:**
- `pdb` - Protein Data Bank format (recommended)
- `cif` - Crystallographic Information File (mmCIF); protein preparation
  reads it as well (converted to PDB with gemmi)

**Ligand formats:**
- `sdf` - Structure Data File (recommended)
- `mol` - Molecular structure file

### Example

```json
{
  "protein_id": "6lu7",
  "ligand_ids": ["ATP", "HEM"],
  "formats": {
    "protein": "pdb",
    "ligand": "sdf"
  },
  "save_dir": "/app/orchestrator_output/job_001/downloads"
}
```

### Impact on Docking

- **protein_id**: Determines the target structure for docking
- **ligand_ids**: Defines which small molecules to dock
- **formats**: PDB format is preferred for compatibility with preparation tools

---

## Step 2: Ligand Preparation

**Service:** Ligand Preparer (port 8002)  
**Tool:** `prepare_ligands`

### Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `ligand_paths` | array | **Yes** | - | List of paths to ligand files (SDF, MOL, MOL2, or an already-prepared PDBQT, used as-is — see [LIGAND_PREPARATION.md](LIGAND_PREPARATION.md#already-prepared-pdbqt-ligands)) |
| `output_dir` | string | **Yes** | - | Directory to save prepared PDBQT files (absolute, in the same work folder as `ligand_paths`) |
| `ph` | number | No | `7.4` | pH for protonation state (physiological pH) |
| `add_hydrogens` | boolean | No | `true` | Add explicit hydrogen atoms |
| `generate_3d` | boolean | No | `true` | Generate 3D coordinates if missing |
| `optimize` | boolean | No | `true` | Optimize ligand geometry |

### Parameter Details

#### `ph` (pH Value)
- **Range:** 0.0 - 14.0
- **Physiological:** 7.4 (blood pH)
- Applied by **dimorphite-dl**, which enumerates each ionisable group's protonation states
  from its pKa and keeps the one this pH selects. It changes the **molecule that is docked**,
  not only its charges: ibuprofen's carboxylic acid is neutral at pH 2.0 and an anion at
  pH 7.4, and haem's two propionic acid groups ionise at physiological pH, which removes two
  `HD` hydrogens and drops `TORSDOF` from 10 to 8
- Only the bonding and the charges change. Heavy-atom coordinates of an input that already
  carries 3D coordinates are preserved, so a docked pose stays comparable with the input
  geometry
- **Common values:**
  - 2.0 - Strongly acidic; carboxylic acids stay neutral
  - 5.0 - Acidic environment (e.g., stomach)
  - 7.4 - Physiological (most common)
  - 9.0 - Basic environment
- Two runs at different pH values are **not comparable**: they docked different molecules.
  The result reports `ph_applied` and `ph_method`, and the Comparison view warns when the
  runs it shows were not prepared alike
- Should match the receptor pH for consistency

#### `add_hydrogens`
- **true:** Adds polar hydrogens for accurate docking
- **false:** Uses existing hydrogens only, and **suppresses the pH step** -- there is nothing
  to protonate. The result then reports `ph_applied: false`, `ph_method: null` and a warning
  saying `ph` was accepted and not applied
- **Impact:** Critical for hydrogen bonding calculations

#### `generate_3d`
- **true:** Creates 3D structure from 2D or 1D representation
- **false:** Uses existing 3D coordinates
- **Impact:** Required if ligand file lacks 3D coordinates

#### `optimize`
- **true:** Minimizes energy, improves geometry
- **false:** Uses coordinates as-is
- **Impact:** Better starting conformations can improve docking results

### Example

```json
{
  "ligand_paths": [
    "/app/orchestrator_output/job_001/downloads/ATP.sdf",
    "/app/orchestrator_output/job_001/downloads/HEM.sdf"
  ],
  "output_dir": "/app/orchestrator_output/job_001/prepared",
  "ph": 7.4,
  "add_hydrogens": true,
  "generate_3d": true,
  "optimize": true
}
```

### Impact on Docking

- **ph**: Decides the protonation state, so it decides which molecule is docked -- a changed
  formal charge changes the atom types and the torsion count, both of which the scoring
  function reads
- **add_hydrogens**: Essential for accurate scoring, and the switch that enables the pH step
- **optimize**: Better conformations may lead to better binding poses

---

## Step 3: Protein Preparation

**Service:** Protein Preparer (port 8003)  
**Tool:** `prepare_proteins`

### Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `protein_paths` | array | **Yes** | - | List of paths to protein `.pdb`, `.cif` or `.mmcif` files |
| `output_dir` | string | **Yes** | - | Directory to save prepared PDBQT files |
| `ph` | number | No | `7.4` | pH for protonation state |
| `add_hydrogens` | boolean | No | `true` | Add explicit hydrogen atoms |
| `remove_waters` | boolean | No | `true` | Remove water molecules |
| `remove_heteroatoms` | boolean | No | `false` | Remove non-protein atoms (ligands, ions, etc.). Non-standard residues are dropped either way -- see below |
| `keep_residues` | array | No | `null` | Residue names to keep (e.g., `['HEM', 'NAD']`). **Not honoured** by the receptor path -- see below |

### Parameter Details

#### `ph` (pH Value)
- Applied by **pdb2pqr** with **PROPKA**, which predicts each titratable residue's
  pKa from its local environment and protonates accordingly. The ligand's `ph` is applied by
  **dimorphite-dl** from each ionisable group's own pKa, so both sides really change their
  structure; they differ in the method, not in whether anything happens
- Measurable effect: on 6LU7, His172 of the S1 pocket carries `HE2` at pH 5.0 and
  not at pH 8.0; the prepared structure holds 2345 hydrogens against 2339
- Should match the ligand pH for consistency
- Only the standard path is covered: alternate protonation states, metal sites and
  non-standard residues needing Meeko templates are out of scope
- The result reports `ph_applied` and `ph_method`; on the hand-written fallback they
  are `false` and `null`, because there `ph` is accepted and not applied

#### `remove_heteroatoms` and `keep_residues`
pdb2pqr has no force-field parameters for a non-standard residue, so **every** ligand,
cofactor and ion is dropped from the receptor whatever these ask for. The dropped names
are listed in the result's `dropped_residues` and named in a warning: a non-empty
`keep_residues` says it was not honoured, and otherwise, unless `remove_heteroatoms` is
true, the warning says which cofactors or ions the receptor lost. Dropping them is what redocking a native ligand
needs; keeping a cofactor would need a Meeko residue template for it.

#### `add_hydrogens`
- **true (default):** the receptor carries all its hydrogens, placed by pdb2pqr at `ph`
- **false:** not honoured on the trustworthy path, which always protonates at `ph`; the
  result carries a warning saying so. Only the hand-written fallback keeps the input's
  hydrogens as they are

#### `remove_waters`
- **true:** Removes crystallographic waters (recommended)
- **false:** Keeps all water molecules
- **Impact:** Waters can interfere with docking; remove unless specifically relevant

### Example

```json
{
  "protein_paths": ["/app/orchestrator_output/job_001/downloads/6lu7.pdb"],
  "output_dir": "/app/orchestrator_output/job_001/prepared",
  "ph": 7.4,
  "add_hydrogens": true,
  "remove_waters": true,
  "remove_heteroatoms": false,
  "keep_residues": null
}
```

### Impact on Docking

- **remove_waters**: Clean protein structure for better docking
- **remove_heteroatoms**: Be careful not to remove important cofactors
- **keep_residues**: Essential for metalloproteins or enzymes with cofactors

---

## Step 4: Molecular Docking

**Service:** Moldina Runner (port 8004)  
**Tool:** `run_docking`

### Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `receptor_path` | string | **Yes** | - | Path to receptor PDBQT file |
| `ligand_paths` | array | **Yes** | - | List of paths to ligand PDBQT files |
| `output_dir` | string | **Yes** | - | Directory for docking output files |
| `center` | array | **Yes** | - | Search box center `[x, y, z]` in Angstroms: three finite numbers, no bools |
| `box_size` | array | **Yes** | - | Search box dimensions `[x, y, z]` in Angstroms: three finite numbers greater than 0, no bools (the parser and the runner refuse anything else before writing) |
| `docking_algorithm` | string | No | `"moldina"` | Search algorithm: `"moldina"` (PSO) or `"vina"` (Monte Carlo) — see below |
| `cpu` | integer | No | `1` | Number of CPU cores to use per ligand (Vina mode only — PSO ignores it) |
| `population` | integer | No | `500` | PSO population size (min: 5; Moldina mode only) |
| `exhaustiveness` | integer | No | `8` | Search exhaustiveness (Vina mode only — PSO ignores it) |
| `num_modes` | integer | No | `15` | Maximum number of binding modes |
| `energy_range` | number | No | `100.0` | Max energy difference for modes (kcal/mol) |
| `seed` | integer | No | a freshly minted seed | Random seed both searches honour, so the same inputs with the same seed give the same poses — see below |
| `parallel` | boolean | No | `false` | Dock up to `max_workers` ligands concurrently instead of one at a time |
| `max_workers` | integer | No | `1` | Max ligands docked concurrently when `parallel` is true |
| `co_dock` | boolean | No | `false` | Dock every ligand together in one box, in one invocation; a repeated ligand is one more copy. One affinity for the assembly, not comparable with a per-ligand one; ignores `parallel`/`max_workers`; at most `MAX_CO_DOCK_LIGANDS` (default 4) — see [MOLDINA_DOCKING.md § Co-docking](MOLDINA_DOCKING.md#co-docking-co_dock) |

### Critical Parameters

#### `center` - Search Box Center (Critical)
- **Format:** `[x, y, z]` coordinates in Angstroms
- **Purpose:** Defines where docking algorithm searches
- **How to determine:**
  1. Open protein in PyMOL or molecular viewer
  2. Identify binding site/active site
  3. Note center coordinates
  4. Use those values
- **Example:** `[10.5, 20.3, -5.2]`
- **Impact:** Wrong center = docking in wrong location!

#### `box_size` - Search Box Dimensions (Critical)
- **Format:** `[x, y, z]` dimensions in Angstroms
- **Purpose:** Defines size of search space
- **Guidelines:**
  - Small binding site: 20-25 Å per dimension
  - Medium binding site: 25-30 Å per dimension
  - Large binding site: 30-40 Å per dimension
  - Add 5-10 Å margin for ligand flexibility
- **Example:** `[25.0, 30.0, 35.0]`
- **Impact:** 
  - Too small: May miss optimal binding pose
  - Too large: Slower computation, less focused search

#### `docking_algorithm` - Search Algorithm
- **Values:** `"moldina"` (default) or `"vina"`. Aliases are accepted and
  normalised (`pso`, `Moldina (PSO)` → `moldina`; `autodock vina`,
  `monte carlo`, `Vina (Monte Carlo)` → `vina`, case-insensitive); anything
  else is rejected — by the workflow parser's clarification prompt, and by
  `run_docking` itself with a `ValueError`.
- **What changes:** both modes run the same committed `moldina` binary with
  the same `center_<run_id>.txt`. `"moldina"` adds `--population N --search_alg_PSO`
  (Particle Swarm Optimization); `"vina"` omits both, so the binary runs
  AutoDock Vina's own Monte Carlo search. See
  [MOLDINA_DOCKING.md § Vina mode](MOLDINA_DOCKING.md#vina-mode) for exactly
  which Vina that is.
- **Which parameters apply:** `population` is PSO-only. `exhaustiveness` and
  `cpu` are Vina-only: measured on the committed binary, PSO's run time and
  search are unaffected by them (see the same section).
- **Recorded:** in the dock result (`docking_algorithm` key) and in
  `parameters_<run_id>.txt`. Changing it reruns dock and visualize only.
- **GUI:** the **Docking algorithm** selector at the top of the Advanced
  expander ("Moldina (PSO)" / "Vina (Monte Carlo)"); "use vina" / "switch to
  PSO" in chat moves it too. Switching resets "Max parallel workers" to the
  new algorithm's benchmarked best. The Current parameters summary, the
  results panel ("Docked with …") and the Compare Jobs table (an
  Algorithm row) show which algorithm applies; results saved without an
  algorithm setting read as Moldina (PSO), the default they ran with.
- **Choosing:** PSO is far faster per ligand (seconds vs. ~1.8 minutes, 106 s,
  for 6lu7/ATP at the defaults) but in that comparison scored worse
  (-4.3 vs. -5.8 kcal/mol); Vina's search is the more thorough one here.

### Performance Parameters

#### `cpu` - CPU Cores
- **Default:** `1`.
- **GUI:** the **CPUs per ligand** field in the Advanced expander, shown only
  in Vina mode. In Moldina (PSO) mode the GUI always sends `cpu=1`, whatever
  the hidden field holds, so a value left over from Vina mode can't cut the
  worker count.
- **Range:** 1 - number of available cores
- **Impact:** Vina mode only — more cores speed up a single ligand's own
  Monte Carlo search. PSO ignores it.
- **Interaction with `max_workers`:** each parallel worker runs a process
  using `cpu` cores, so in Vina mode the server clamps workers to
  `CPU budget // cpu` (see below). PSO uses one core per ligand whatever
  `cpu` says, so `cpu` doesn't cut its workers.

#### `parallel` / `max_workers` - Concurrent Ligands
- **Default:** `parallel=false` (sequential — one ligand docked at a time)
- **Purpose:** Dock up to `max_workers` *different* ligands at the same time
  (each still its own independent Moldina process, not batched into one
  invocation; PSO uses one core per process, Vina uses `cpu` cores)
- **GUI:** "Parallel ligand docking" checkbox + "Max parallel workers" number
  input in the Advanced expander, capped at `moldina-runner`'s
  configured `deploy.resources.limits.cpus` in `docker-compose.yml` (parsed
  directly by `ui/worker_cap.py::detect_moldina_worker_cap()`, since it's
  bind-mounted into the `ui` container) — falls back to the `ui` container's
  own `os.cpu_count()` only if the compose file can't be found/parsed, and
  then shows a warning with the reason. Either way this is a convenience
  suggestion only, not authoritative (see below). In Vina mode the cap is
  divided by CPUs per ligand, matching the server's clamp below. Its default
  is the selected algorithm's benchmarked best worker count
  (`ui/worker_cap.py::MEASURED_BEST_WORKERS`, measured at `cpus: '10'`/`8G`),
  never above that cap — see
  [BATCH_DOCKING.md's benchmark baselines](BATCH_DOCKING.md#benchmark-baseline-2026-10-05)
- **Server-side safety clamp:** `max_workers` is capped to the number of
  ligands in the batch and to `moldina-runner`'s real, schedulable CPU
  budget — `min(cgroup CPU quota, os.cpu_count())`, via
  `_detect_effective_cpu_count()` — divided by the CPUs each ligand really
  uses (`cpu` in Vina mode, 1 in PSO mode; `common/docking_algorithm.py::cpus_per_ligand()`),
  so workers × CPUs never exceeds it (e.g. a 10-CPU budget with Vina and
  `cpu=4` allows 2 workers; PSO with `cpu=4` still allows 10). The result's
  `workers` key reports the count actually used. Neither number is trusted alone: Docker
  Compose's `deploy.resources.limits.cpus` is a scheduling quota, not a CPU
  mask, so `os.cpu_count()` doesn't reflect it and can report far more
  cores than are actually schedulable — but the configured quota isn't
  trustworthy alone either, since deploying the same `cpus:` value on
  smaller hardware than it assumes (e.g. `cpus: '10'` on a 4-core machine)
  would let the quota claim more workers than physically exist if taken at
  face value.
- **Risk:** requesting more workers than the real CPU budget doesn't just
  fail to help — benchmarking on this project showed wall-clock time getting
  *worse* than sequential once concurrent workers meaningfully exceed the
  quota (severe scheduling contention), not just a smaller-than-expected
  speedup. Memory is a secondary, unquantified risk on top of that — start
  modest and watch for failures on large batches.

#### `population` - PSO Population Size
- **Moldina (PSO) mode only** — not passed to the binary in Vina mode.
- **Range:** 5 - 5000 (clamped)
- **Default:** 500
- **Impact:** 
  - Larger = better exploration, slower
  - Smaller = faster, may miss optimal solution
- **Guidelines:**
  - Quick test: 100-200
  - Standard: 500-1000
  - Thorough: 1000-2000

#### `exhaustiveness` - Search Thoroughness
- **Vina mode only** — measured on the committed binary, PSO's run time and
  result don't change between 1 and 16 (it isn't even printed in the PSO
  log header). It is still passed in both modes.
- **Range:** 1 - 64 (clamped)
- **Default:** 8
- **Impact:**
  - Higher = more thorough search, slower
  - Lower = faster, less reliable
- **Guidelines:**
  - Quick test: 4-8
  - Standard: 8-16
  - Publication quality: 16-32

#### `num_modes` - Binding Modes
- **Range:** 1 - 50 (clamped)
- **Default:** 15
- **Purpose:** Number of top-scoring poses to return
- **Impact:** More modes = more output, longer runtime

#### `energy_range` - Energy Window
- **Range:** 0.1 - 1000.0 kcal/mol (clamped)
- **Default:** 100.0
- **Purpose:** Keep poses within this energy of best pose
- **Typical:** 3-5 kcal/mol for publication
- **High value (100):** Keeps all poses for analysis

#### `seed` - Random Seed

- **Range:** a whole number from 0 to 2147483647, the binary's signed 32-bit seed; a minted
  seed is 1 to 2147483647 (`common/docking_seed.py`). A seed outside that range, or one
  that is not a whole number, is refused rather than docked with
- **Default:** a seed minted for the run
- **Purpose:** Both searches honour `--seed`, so the same inputs with the same
  seed give the same poses. The binary never reports the seed it picked
  itself, so a request that names no seed — or names `0`, the binary's own
  "choose one" fallback — is given a minted one instead.
- **Where it is recorded:** the run's result (`seed`), `docking_progress.json`,
  `parameters_<run_id>.txt` and a saved bundle's `metadata.seed`, so a bundle
  can be re-docked from its metadata. The orchestrator mints one seed per
  docking run and sends it with the request, so every ligand of one run shares
  it.

#### Where the ranges live

The ranges of `ph`, `exhaustiveness`, `population`, `num_modes` and
`energy_range` are checked-in config: `common/docking_bounds.json`, read by the
docking runner, the GUI form and the CLI alike.

- The **runner** brings a value outside its range back into it and reports what
  it actually ran with in its result's `applied` object (`exhaustiveness`,
  `population`, `num_modes`, `energy_range`), which the saved bundle records as
  its `parameters`, so a bundle never claims a number the dock did not use.
- The **GUI form** refuses an out-of-range pH or exhaustiveness (the two it
  offers) and names both ends of the range, rather than letting the runner
  clamp it afterwards.
- The **CLI** refuses any of the five when it is out of range, and asks for a
  value in the range before the workflow runs.

### Example

```json
{
  "receptor_path": "/app/orchestrator_output/job_001/prepared/6lu7.pdbqt",
  "ligand_paths": [
    "/app/orchestrator_output/job_001/prepared/ATP.pdbqt",
    "/app/orchestrator_output/job_001/prepared/HEM.pdbqt"
  ],
  "output_dir": "/app/orchestrator_output/job_001/docking_results",
  "center": [10.5, 20.3, -5.2],
  "box_size": [25.0, 30.0, 35.0],
  "cpu": 1,
  "population": 500,
  "exhaustiveness": 16,
  "num_modes": 15,
  "energy_range": 100.0
}
```

### Impact on Docking Quality

**Critical for Success:**
- `center` and `box_size` - Must encompass binding site
- `exhaustiveness` - Higher = more reliable results
- `population` - Adequate size for good sampling

**Performance Trade-offs:**
- More CPU = faster
- Higher exhaustiveness = slower but better
- Larger population = slower but more thorough

---

## Step 5: Visualization

**Service:** Ligand Preparer (port 8002)
**Tool:** `convert_docked_poses`

This stage renders no server-side image. It converts each ligand's
docked-pose PDBQT (all modes, in one multi-model file) into one multi-pose
file per output format, which the GUI's in-browser 3Dmol.js viewer reads
directly and offers as PDBQT/PDB/SDF/MOL2 downloads (see
[GUI_GUIDE.md](GUI_GUIDE.md)).

### Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `pose_results` | array | **Yes** | - | Per-ligand docking result dicts from `run_docking` (`ligand_id`, `output_path`, `modes`) |
| `output_dir` | string | **Yes** | - | Directory for output files |
| `formats` | array | No | `["sdf", "pdb", "mol2"]` | Which formats to write (PDBQT is never generated here — it's already the native `run_docking` output). A format it cannot write is reported as an error entry, never swapped for another |

### How It Works

1. **Parse once per ligand:** the docked-pose PDBQT is parsed with Meeko
   (`PDBQTMolecule` + `RDKitMolCreate`), restoring proper bond
   orders/aromaticity from the `REMARK SMILES` Meeko embedded when the
   ligand was originally prepared.
2. **Write every requested format from that one parse:** SDF and PDB are
   written directly (one record/MODEL per pose); MOL2 is derived from the
   SDF via OpenBabel, so it also gets the restored bond orders rather than
   OpenBabel's own (weaker) geometry-based guess.
3. **Fallback:** if the Meeko round trip fails for a ligand (e.g. it wasn't
   originally prepared by Meeko), each requested format is converted
   independently straight from the PDBQT via OpenBabel — still usable, just
   without per-pose affinity/RMSD metadata.

### `formats` — Output Formats
- **Values:** any of `"sdf"`, `"pdb"`, `"mol2"`
- **Purpose:** each becomes a download option in the GUI's format picker,
  alongside the always-available native PDBQT
- **Example:** `["sdf", "pdb"]` skips MOL2 generation for that job

### Example

```json
{
  "pose_results": [
    {
      "ligand_id": "ATP",
      "output_path": "/app/orchestrator_output/job_001/docking_results/ATP_out.pdbqt",
      "modes": [
        {"mode": 1, "affinity": -8.5, "rmsd_lb": 0.0, "rmsd_ub": 0.0},
        {"mode": 2, "affinity": -7.2, "rmsd_lb": 1.9, "rmsd_ub": 2.7}
      ]
    }
  ],
  "output_dir": "/app/orchestrator_output/job_001/visualization"
}
```

### Impact on Visualization

- **formats**: Controls which download formats are generated; SDF also
  carries the per-pose affinity/RMSD metadata the 3Dmol.js pose selector
  reads
- **Meeko round trip**: Restores real bond orders (not just atom positions),
  which a raw PDBQT alone doesn't carry

---

## Quick Reference Table

### Essential Parameters by Stage

| Stage | Critical Parameters | Default | Notes |
|-------|-------------------|---------|-------|
| **Get Input Files** | `protein_id` | - | Must be valid PDB ID (or `protein_file` for local input) |
| | `ligand_ids` | `[]` | Can download without ligands |
| **Ligand Prep** | `ligand_paths` | - | List of input files |
| | `ph` | `7.4` | Match protein pH |
| | `add_hydrogens` | `true` | Required for docking |
| **Protein Prep** | `protein_paths` | - | List of input files |
| | `ph` | `7.4` | Match ligand pH |
| | `remove_waters` | `true` | Clean structure |
| **Docking** | `receptor_path` | - | Prepared PDBQT |
| | `ligand_paths` | - | Prepared PDBQT list |
| | **`center`** | - | Must determine from structure |
| | **`box_size`** | - | Must encompass binding site |
| | `docking_algorithm` | `"moldina"` | `"moldina"` (PSO) or `"vina"` (Monte Carlo) |
| | `exhaustiveness` | `8` | Higher = better quality (Vina mode only) |
| | `population` | `500` | PSO parameter (Moldina mode only) |
| **Visualization** | `pose_results` | - | Docking output (`run_docking` results) |
| | `output_dir` | - | Where to write converted pose files |
| | `formats` | `["sdf", "pdb", "mol2"]` | PDBQT is always available too (native, no conversion) |

### Parameter Consistency Requirements

1. **pH Values**: Use same pH for ligand and protein preparation
2. **File Formats**: 
   - Input: PDB (protein), SDF/MOL (ligands)
   - Prepared: PDBQT (both)
   - Output: PDBQT (docked poses)
3. **Paths**: Must be accessible to Docker containers (use volume mounts)

### Performance Optimization

The `cpu` values below only matter in Vina mode (PSO ignores them). The GUI offers them
as **CPUs per ligand** in Vina mode, next to `parallel`/`max_workers` (dock several
ligands concurrently); workers × `cpu` never exceeds the docking service's CPU limit. See
[Optional parallel docking](BATCH_DOCKING.md#optional-parallel-docking).

Measured times are in [MOLDINA_DOCKING.md](MOLDINA_DOCKING.md) (6lu7 + ATP,
box 22 Å); scale them for your own system.

**Fast screening (PSO, default):**
```json
{
  "docking_algorithm": "moldina",
  "population": 500
}
```
⏱️ Time: a few seconds per ligand (2.5 s measured). Raise `population` for a
more thorough swarm.

**Classic Vina search:**
```json
{
  "docking_algorithm": "vina",
  "exhaustiveness": 8,
  "cpu": 4
}
```
⏱️ Time: about 34 s per ligand measured (106 s with `cpu: 1`); run time grows
with `exhaustiveness` and drops with `cpu`.

**Thorough (Vina):**
```json
{
  "docking_algorithm": "vina",
  "exhaustiveness": 32,
  "cpu": 4
}
```
⏱️ Time: roughly 4× the `exhaustiveness: 8` run.

---

## Determining Docking Box Parameters

### Method 0: GUI's Visual Box Picker (Easiest)

The GUI's **Pick Docking Box Visually** control does this for you
in-browser, no desktop viewer required: load the receptor, click an atom to set the
center (a box outline shows the resulting region), and grow/shrink it with
the X/Y/Z − / + buttons (1 Å per click) or by typing in the Docking Box
fields until the box covers the binding site. See
[GUI_GUIDE.md](GUI_GUIDE.md#picking-the-docking-box-visually).

### Method 0b: Chat Command (Auto-Fill from Protein Geometry)

Once a protein is loaded, two chat commands compute the box (GUI chat with
or without an LLM; the CLI's `--interactive` needs a configured LLM to start) straight from the protein's own atom coordinates —
no clicking, no manual numbers:

- **"set up box center as protein center"** sets `center` to the
  geometric midpoint of the protein's bounding box (`(min+max)/2` per
  axis) — the point that guarantees a bounding-box-sized box is
  actually centered on the whole structure, not just a rough middle.
- **"look across all protein"** sets `box_size` to the protein's
  bounding box extent per axis, **+10%** margin, guaranteeing the box
  covers the entire structure.

This is effectively **blind docking** — searching the whole protein
instead of one focused binding site — which is slower and less targeted
than a small, hand-picked box (see "Do not... Dock in entire protein" in
Best Practices below). It's the right tool when the binding site is
genuinely unknown and a broad first-pass search is wanted, not a
replacement for a focused box when the site is already known. See
[GUI_GUIDE.md](GUI_GUIDE.md#auto-filling-the-docking-box-from-the-protein).

### Method 1: Using a desktop viewer (PyMOL shown)

```python
# 1. Load your protein
load 6lu7.pdb

# 2. Show as cartoon
hide everything
show cartoon

# 3. Identify binding site (known ligand, active site, etc.)
# If co-crystallized ligand exists:
select binding_site, resn LIG around 5

# 4. Get center of binding site
get_extent binding_site
# Returns: [[x_min, y_min, z_min], [x_max, y_max, z_max]]

# 5. Calculate center:
# center_x = (x_min + x_max) / 2
# center_y = (y_min + y_max) / 2
# center_z = (z_min + z_max) / 2

# 6. Calculate box size:
# size_x = (x_max - x_min) + 10  # Add 10 Å margin
# size_y = (y_max - y_min) + 10
# size_z = (z_max - z_min) + 10
```

### Method 2: Using Literature

- Check publication for binding site residues
- Use known active site coordinates
- Copy from similar proteins

### Method 3: Visual Inspection

1. Open protein in viewer
2. Rotate to view binding pocket
3. Enable coordinate display
4. Note coordinates of pocket center
5. Estimate pocket dimensions

---

## Common Parameter Combinations

### Drug Discovery Screening

```json
{
  "ph": 7.4,
  "exhaustiveness": 8,
  "population": 500,
  "num_modes": 1,
  "energy_range": 3.0
}
```
Purpose: Fast screening, top pose only

### Binding Mode Analysis

```json
{
  "ph": 7.4,
  "exhaustiveness": 16,
  "population": 1000,
  "num_modes": 20,
  "energy_range": 5.0
}
```
Purpose: Explore multiple binding modes

### pH Sensitivity Study

```json
[
  {"ph": 5.0, "exhaustiveness": 16},
  {"ph": 7.4, "exhaustiveness": 16},
  {"ph": 9.0, "exhaustiveness": 16}
]
```
Purpose: Compare binding at different pH

---

## Troubleshooting

### Poor Docking Results

**Check these parameters:**
1. `center` - Is it actually at the binding site?
2. `box_size` - Is it large enough to encompass the pocket?
3. `exhaustiveness` - Try increasing to 16 or 32
4. `population` - Try 1000 or higher
5. `ph` - Are ligand and protein at same pH?
6. `remove_waters` - Did you clean the protein?

### Long Runtime

**Optimize these:**
1. Decrease `exhaustiveness` (8 instead of 32)
2. Decrease `population` (200-300 instead of 1000+)
3. Decrease `num_modes` (5 instead of 20)
4. Increase `cpu` (use more cores)
5. Reduce number of ligands per batch

### Memory Issues

**Solutions:**
1. Reduce `population` size
2. Reduce `box_size` if too large (>40 Å is rarely needed)
3. Process fewer ligands simultaneously
4. Increase Docker memory limit

---

## Best Practices

**Do:**
- Match pH between ligand and protein preparation
- Verify binding site location before docking
- Use adequate exhaustiveness (≥8 for real work)
- Remove crystallographic waters
- Keep important cofactors

**Do not:**
- Use pH 7.4 blindly (check protein's functional pH)
- Guess binding site coordinates
- Use exhaustiveness < 4 (unreliable)
- Remove all heteroatoms without checking
- Dock in entire protein (too slow, inaccurate)

---

## Parameter Validation Checklist

Before running docking, verify:

- [ ] Protein PDB ID is valid
- [ ] Ligands downloaded successfully  
- [ ] pH values match between stages
- [ ] Hydrogens added to both protein and ligands
- [ ] Waters removed from protein
- [ ] Binding site center is correct (visualize!)
- [ ] Box size encompasses binding site
- [ ] Output directories exist and are writable
- [ ] Sufficient CPU/memory allocated
- [ ] Docker volumes mounted correctly

---

## Additional Resources

- **RCSB PDB:** https://www.rcsb.org/ - Protein structures
- **PubChem:** https://pubchem.ncbi.nlm.nih.gov/ - Ligand structures
- **PyMOL Documentation:** https://pymol.org/ - Visualization
- **AutoDock Vina:** http://vina.scripps.edu/ - Docking methodology
- **RDKit:** https://www.rdkit.org/ - Cheminformatics

---

*Last updated: November 9, 2026*
