# Service Selection and Dependencies

## Overview

The CLI and the GUI chat can use an LLM to turn a natural-language command into a set of services and parameters. No LLM is configured by default, and the GUI's **Run Docking** always runs all five steps, so the LLM selection described in Part 1 applies only to natural-language commands. This document explains:

1. **How the LLM selects services** - what triggers each service
2. **Input/output requirements** - what each service needs and produces
3. **Service dependencies** - order and data flow between services
4. **Required parameters** - what must be asked from the user

Canonical source of workflow metadata:
- The Steps as they run (their order, the Steps each reads from, and their work) are the rows of `DEFAULT_STEPS` in [services/llm_orchestrator/step_table.py](../services/llm_orchestrator/step_table.py).
- Step names, defaults, required parameters and the Rerun invalidation map are in [services/llm_orchestrator/workflow_definition.py](../services/llm_orchestrator/workflow_definition.py), which the parser and the rerun planner read.

---

## Part 1: Service Selection (LLM Decision Making)

### The Selection Logic

The LLM parser in [services/llm_orchestrator/workflow_llm_parser.py](../services/llm_orchestrator/workflow_llm_parser.py) uses the `SYSTEM_PROMPT` to determine which services to include based on user keywords:

#### Service Selection Rules

| Service | Selected When | Required Parameters |
|---------|---------------|-------------------|
| **get_input_files** | Protein/ligand IDs are mentioned (downloads from RCSB, or uses local files) | `protein_id` |
| **prepare_ligands** | User wants to prepare OR dock | `ligand_ids` |
| **prepare_protein** | User wants to prepare OR dock | `protein_id` |
| **dock** | User explicitly requests docking | `protein_id`, `ligand_ids`, `center`, `box_size` |
| **visualize** | User mentions: visualize, render, image, picture, photo; view or display (not of parameters, settings, state, status or history); show or see results or poses | `protein_id`, `ligand_ids` |

### Example Service Selections

```
User: "Download 6lu7 and ATP, prepare and dock"
→ Services: ["get_input_files", "prepare_ligands", "prepare_protein", "dock"]
→ Missing: center, box_size

User: "Dock 5ogo with WWO and render image"
→ Services: ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"]
→ Missing: center, box_size

User: "Just download 1ABC"
→ Services: ["get_input_files"]
→ Missing: none (only get_input_files is needed)

User: "Show results of docking"
→ Services: ["visualize"]
→ Missing: None (if previous results exist)
```

---

## Part 2: Input/Output Requirements for Each Service

### 1. GET_INPUT_FILES Service (`rcsb_downloader`)

**Purpose:** Obtain protein and ligand structures — either downloaded from RCSB Protein Data Bank, or copied in from local files (see [Local File Input](LLM_ORCHESTRATION.md#local-file-input))

**Input Parameters:**
```json
{
  "protein_id": "6lu7",           // 4-char PDB ID (optional: omit with a local protein file)
  "ligand_ids": ["ATP", "HEM"],   // Ligand codes or names (optional)
  "enable_name_resolution": false, // Resolve names via RCSB search (optional)
  "formats": {                    // Optional
    "protein": "pdb",            // or "cif" ("mmcif" is accepted); prepare_protein reads both
    "ligand": "sdf"              // or "mol"
  },
  "save_dir": "/app/orchestrator_output/job_6lu7/downloads"    // Output directory
}
```

**Outputs:**
```json
{
  "protein_path": "/app/orchestrator_output/job_6lu7/downloads/6lu7.pdb",
  "ligand_paths": [
    "/app/orchestrator_output/job_6lu7/downloads/ATP.sdf",
    "/app/orchestrator_output/job_6lu7/downloads/HEM.sdf"
  ],
  "sources": {...},
  "checksums": {...},
  "failed_ligands": [],           // {"ligand_id", "error"} per ligand not downloaded
  "name_resolutions": [],         // {"query", "component_id", "via"} per name resolved by search
  "status": "ok"
}
```

**Data Flow:** Files are saved to the downloads directory

---

### 2. PREPARE_LIGANDS Service (`ligand_preparer`)

**Purpose:** Convert ligand SDF files to PDBQT format with proper protonation and charges

**Input Parameters:**
```json
{
  "ligand_paths": [                    // From get_input_files service
    "/app/orchestrator_output/job_6lu7/downloads/ATP.sdf",
    "/app/orchestrator_output/job_6lu7/downloads/HEM.sdf"
  ],
  "output_dir": "/app/orchestrator_output/job_6lu7/prepared",       // Where to save prepared files
  "ph": 7.4,                           // Protonation pH (default)
  "add_hydrogens": true,               // Add explicit hydrogens
  "generate_3d": true,                 // Generate 3D conformer
  "optimize": true                     // Optimize geometry
}
```

**Outputs:**
```json
{
  "prepared_ligands": [
    {
      "id": "ATP",
      "input_path": "/app/orchestrator_output/job_6lu7/downloads/ATP.sdf",
      "pdb_path": "/app/orchestrator_output/job_6lu7/prepared/ATP_prepared.pdb",
      "pdbqt_path": "/app/orchestrator_output/job_6lu7/prepared/ATP.pdbqt",
      "rotatable_bonds": 5,              // the written PDBQT's TORSDOF; null if it has none
      "conversion_method": "meeko",      // or "openbabel" (labelled fallback), "provided"
      "preparation_version": 2,
      "charges": "gasteiger",            // or "unknown" for a caller-supplied PDBQT
      "ph_applied": true,                // false when add_hydrogens is false
      "ph_method": "dimorphite-dl",      // null when no method ran
      "repairs": [],                     // e.g. ["metal_ligated_charge"] for a cofactor
      ...
    },
    ...
  ],
  "total": 2,
  "total_ligands": 2,
  "successful": 2,
  "failed": 0,
  "errors": [],                          // {ligand, error, tool} per refused ligand
  "status": "ok",                        // "partial" if any ligand failed or fell back
  "preparation_version": 2
}
```

**Data Flow:** Consumes ligand files from get_input_files → produces PDBQT files for docking

---

### 3. PREPARE_PROTEIN Service (`protein_preparer`)

**Purpose:** Convert protein PDB file to PDBQT format with protonation and AutoDock atom types

**Input Parameters:**
```json
{
  "protein_paths": [                   // From get_input_files service
    "/app/orchestrator_output/job_6lu7/downloads/6lu7.pdb"
  ],
  "output_dir": "/app/orchestrator_output/job_6lu7/prepared/receptor", // The orchestrator keeps the receptor apart from the ligands
  "ph": 7.4,                           // Protonation pH
  "add_hydrogens": true,               // Add explicit hydrogens
  "remove_waters": true                // Remove water molecules
}
```

**Outputs:**
```json
{
  "prepared_proteins": [
    {
      "id": "6lu7",
      "input_path": "/app/orchestrator_output/job_6lu7/downloads/6lu7.pdb",
      "pdb_path": "/app/orchestrator_output/job_6lu7/prepared/receptor/6lu7_prepared.pdb",
      "pdbqt_path": "/app/orchestrator_output/job_6lu7/prepared/receptor/6lu7.pdbqt",
      "initial_atoms": 2367,
      "final_atoms": 4897,
      "conversion_method": "meeko_polymer",
      ...
    }
  ],
  "status": "ok"
}
```

**Data Flow:** Consumes protein from get_input_files → produces PDBQT file for docking

---

### 4. MOLDINA_RUNNER Service (Docking)

**Purpose:** Run molecular docking with Moldina, using its PSO search (`docking_algorithm: "moldina"`, default) or the classic Vina search (`"vina"`)

**Input Parameters:**
```json
{
  "receptor_path": "/app/orchestrator_output/job_6lu7/prepared/receptor/6lu7.pdbqt", // From protein preparation
  "ligand_paths": [                                // From ligand preparation
    "/app/orchestrator_output/job_6lu7/prepared/ATP.pdbqt",
    "/app/orchestrator_output/job_6lu7/prepared/HEM.pdbqt"
  ],
  "output_dir": "/app/orchestrator_output/job_6lu7/docking_results",
  "center": [12.3, 34.5, -5.6],                   // Search box center [x,y,z] (REQUIRED)
  "box_size": [20.0, 20.0, 20.0],                 // Search box size [x,y,z] (REQUIRED)
  "docking_algorithm": "moldina",                  // "moldina" (PSO) or "vina"
  "cpu": 1,                                        // CPUs per ligand (Vina only)
  "population": 500,                               // PSO population size (PSO only)
  "exhaustiveness": 8,                             // Search exhaustiveness (Vina only)
  "num_modes": 15,                                 // Number of binding modes
  "energy_range": 100.0,                           // Energy range for clustering
  "parallel": false,                               // Dock several ligands at once
  "max_workers": 1                                 // Concurrent ligands when parallel
}
```

**Outputs:**
```json
{
  "status": "ok",
  "docking_algorithm": "moldina",
  "workers": 1,
  "stopped": false,
  "total": 2,
  "successful": 2,
  "failed": 0,
  "results": [
    {
      "ligand_id": "ATP",
      "output_path": "/app/orchestrator_output/job_6lu7/docking_results/ATP_out.pdbqt",
      "log_path": null,              // Moldina's log is ATP_moldina_output.log
      "best_affinity": -8.5,
      "num_modes_found": 15,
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
    {
      "ligand_id": "HEM",
      "output_path": "/app/orchestrator_output/job_6lu7/docking_results/HEM_out.pdbqt",
      "best_affinity": -7.2,
      "num_modes_found": 15,
      ...
    }
  ]
}
```

**Data Flow:** Consumes prepared protein and ligands → produces docked poses with binding affinities

---

### 5. Visualization: `convert_docked_poses` on LIGAND_PREPARER Service

**Purpose:** Convert each ligand's docked-pose PDBQT into PDBQT/PDB/SDF/MOL2
files for the GUI's in-browser 3Dmol.js viewer and download picker (see
[GUI_GUIDE.md](GUI_GUIDE.md)). No server-side rendering — PDBQT is native
(no conversion needed), PDB/SDF/MOL2 come from a single Meeko PDBQT→RDKit
parse per ligand, restoring proper bond orders.

**Input Parameters:**
```json
{
  "pose_results": [                                // From docking (run_docking's results)
    {
      "ligand_id": "ATP",
      "output_path": "/app/orchestrator_output/job_6lu7/docking_results/ATP_out.pdbqt",
      "modes": [{"mode": 1, "affinity": -8.5, "rmsd_lb": 0.0, "rmsd_ub": 0.0}]
    }
  ],
  "output_dir": "/app/visualization",
  "formats": ["sdf", "pdb", "mol2"]                // Optional, this is the default
}
```

**Outputs:**
```json
{
  "converted": [
    {
      "ligand_id": "ATP",
      "num_poses": 1,
      "conversion_method": "meeko",
      "sdf_path": "/app/visualization/ATP_poses.sdf",
      "pdb_path": "/app/visualization/ATP_poses.pdb",
      "mol2_path": "/app/visualization/ATP_poses.mol2"
    }
  ],
  "errors": [],                          // {ligand_id, error} per pose file it could not read
  "status": "ok"                         // "partial" when some ligand's poses were lost
}
```

**Data Flow:** Consumes docked ligands (and the already-prepared receptor
PDB, referenced as-is) → produces per-format pose files for the viewer/downloads

---

## Part 3: Service Dependencies and Execution Order

### Dependency Graph

```
User Input
    ↓
LLM Parser → determines which services
    ↓
Workflow Validator → checks for missing parameters
    ↓
Orchestrator executes in this ORDER:

1. GET_INPUT_FILES (if needed)
   ├─ Input: protein_id, ligand_ids (or protein_file, ligand_files for local input)
   ├─ Output: protein_path, ligand_paths
   └─ State saved: workflow_state["protein_file"], workflow_state["ligand_files"]

2. PREPARE_LIGANDS (depends on GET_INPUT_FILES)
   ├─ Input: ligand_files from state
   ├─ Output: prepared_ligands PDBQT paths
   └─ State saved: workflow_state["prepared_ligands"]

3. PREPARE_PROTEIN (depends on GET_INPUT_FILES)
   ├─ Input: protein_file from state
   ├─ Output: prepared_protein PDBQT path
   └─ State saved: workflow_state["prepared_protein"]

4. DOCK (depends on PREPARE_LIGANDS and PREPARE_PROTEIN)
   ├─ Input: prepared_protein, prepared_ligands, center, box_size
   ├─ Output: docking_results with poses and affinities
   └─ State saved: workflow_state["docking_results"]

5. VISUALIZE (depends on DOCK and PREPARE_PROTEIN)
   ├─ Input: prepared_protein_pdb, docked ligand poses (from DOCK); with no
   │  docked poses the conversion is skipped (status "skipped")
   ├─ Output: per-ligand PDB/SDF/MOL2 pose files (convert_docked_poses on LIGAND_PREPARER)
   └─ Complete!
```

### Critical Dependencies

**CANNOT RUN WITHOUT:**
- `prepare_ligands` requires output from `get_input_files`
- `prepare_protein` requires output from `get_input_files`
- `dock` requires output from both `prepare_ligands` AND `prepare_protein`
- `visualize` requires output from `dock` (its poses) and `prepare_protein` (the receptor PDB it references)

### Data Flow Through Services

```
get_input_files → preparation → docking → visualization
   ↓                  ↓           ↓              ↓
 Input:          Consumes:   Consumes:     Consumes:
protein_id        ligand     prepared      docking
ligand_ids        files      molecules     results
                   protein    + params
                   files      (center,
                              box_size)
```

---

## Part 4: Required Parameters and Clarification

### Automatically Provided (from workflow parser)

These come from parsing the user's natural language command:

```json
"parameters": {
  "protein_id": "6lu7",           // Extracted from user input
  "ligand_ids": ["ATP", "HEM"],   // Extracted from user input
  "ph": 7.4,                      // Default
  "docking_algorithm": "moldina", // Default (PSO)
  "exhaustiveness": 8,            // Default (Vina only)
  "cpu": 1,                       // Default (Vina only)
  "population": 500,              // Default (PSO only)
  "num_modes": 15,                // Default
  "energy_range": 100.0,          // Default
  "parallel": false,              // Default
  "max_workers": 1,               // Default
  "add_hydrogens": true,          // Default
  "remove_waters": true,          // Default
  "formats": {...}                // Defaults
}
```

### Must Ask User For

These are **CRITICAL** and determine if docking can proceed:

| Parameter | Service | Type | Example | When Missing |
|-----------|---------|------|---------|--------------|
| `center` | moldina | [x, y, z] floats | [12.3, 34.5, -5.6] | "Please provide docking box center coordinates [x, y, z] (e.g., '10, 20, 30')." |
| `box_size` | moldina | [x, y, z] floats | [20.0, 20.0, 20.0] | "Please provide docking box size [x, y, z] in Angstroms (e.g., '25, 30, 35')." |
| `protein_id` | get_input_files, prepare_protein, dock, visualize | 4-char string | "6lu7" | "Please provide the protein PDB ID (e.g., '6lu7') or a local protein file." |
| `ligand_ids` | prepare_ligands, dock, visualize | list of strings | ["ATP", "HEM"] | "Please provide ligand IDs (e.g., 'ATP, HEM'), local ligand files, or a ligand folder." |

The prompts come from `format_missing_prompt()` in
[workflow_parser.py](../services/llm_orchestrator/workflow_parser.py), which also words the
invalid cases (a bad PDB ID, a local file or folder that is not found, a box that does not parse).

### Optional Parameters (Can Override Defaults)

| Parameter | Default | Range | Impact |
|-----------|---------|-------|--------|
| `ph` | 7.4 | 0-14 | Affects protonation state |
| `docking_algorithm` | `moldina` | `moldina` (PSO) / `vina` | Search algorithm |
| `exhaustiveness` | 8 | 1-64 | Vina only: higher = slower but more thorough |
| `cpu` | 1 | 1-max | Vina only: CPUs per ligand |
| `population` | 500 | 5-5000 | PSO only: swarm particles |
| `num_modes` | 15 | 1-50 | Number of binding poses |
| `energy_range` | 100.0 | 0.1-1000 | kcal/mol window above the best pose |

---

## Part 5: Code References

### Service Selection
- **File:** [workflow_llm_parser.py](../services/llm_orchestrator/workflow_llm_parser.py)
- **Key:** `SYSTEM_PROMPT` - Contains service selection rules
- **Function:** `parse_workflow_with_llm()`

### Validation
- **File:** [workflow_definition.py](../services/llm_orchestrator/workflow_definition.py)
- **Key:** `REQUIRED_PARAMETERS_BY_STEP` dict - Defines required parameters per service
  (imported into [workflow_parser.py](../services/llm_orchestrator/workflow_parser.py), which uses it in `validate_workflow()`)
- **Function:** `validate_workflow()`

### Orchestration
- **File:** [orchestrator.py](../services/llm_orchestrator/orchestrator.py)
- **Key:** `execute_workflow()` - Runs the listed Steps in table order, through one loop
- **File:** [step_table.py](../services/llm_orchestrator/step_table.py)
- **Key:** `DEFAULT_STEPS` - the five Steps' rows (name, the Steps whose results each consumes, its
  work); `check_services_list()` - refuses a services list that would leave an earlier result stale
- **Function:** `call_tool()` - Calls individual services through the injected `ToolServices` port

### Workflow definition
- **File:** [workflow_definition.py](../services/llm_orchestrator/workflow_definition.py)
- **Key:** `WORKFLOW_STEPS`, `DEFAULT_PARAMETERS`, `PARAM_INVALIDATION_MAP` - the
  canonical step list, defaults and rerun rules

---

## Part 6: Partial Rerun Invalidation Matrix

When a parameter changes in an interactive session, only the directly affected
steps are re-executed. The rerun planner lives in
[rerun_planner.py](../services/llm_orchestrator/rerun_planner.py).

### Parameter → invalidated steps

| Changed Parameter | get_input_files | prepare_ligands | prepare_protein | dock | visualize |
|---|---|---|---|---|---|
| `protein_id` | ✅ | | ✅ | ✅ | ✅ |
| `protein_file` (local input) | ✅ | | ✅ | ✅ | ✅ |
| `ligand_ids` | ✅ | ✅ | | ✅ | ✅ |
| `ligand_files` (local input) | ✅ | ✅ | | ✅ | ✅ |
| `ligand_folder` (batch input) | ✅ | ✅ | | ✅ | ✅ |
| `center` | | | | ✅ | ✅ |
| `box_size` | | | | ✅ | ✅ |
| `ph` | | ✅ | ✅ | ✅ | ✅ |
| `exhaustiveness` | | | | ✅ | ✅ |
| `cpu` | | | | ✅ | ✅ |
| `population` | | | | ✅ | ✅ |
| `num_modes` | | | | ✅ | ✅ |
| `energy_range` | | | | ✅ | ✅ |
| `parallel` | | | | ✅ | ✅ |
| `max_workers` | | | | ✅ | ✅ |
| `docking_algorithm` | | | | ✅ | ✅ |
| `co_dock` | | | | ✅ | ✅ |
| `add_hydrogens` | | ✅ | ✅ | ✅ | ✅ |
| `remove_waters` | | | ✅ | ✅ | ✅ |
| `generate_3d` | | ✅ | | ✅ | ✅ |
| `optimize` | | ✅ | | ✅ | ✅ |
| `formats` | ✅ | ✅ | ✅ | ✅ | ✅ |

Before a rerun starts, the planner checks that each planned step's required
parameters are present (`missing_required_params()`). A local-file input
satisfies its ID counterpart there, exactly as in first-run validation:
`protein_file` stands in for `protein_id`, and `ligand_files` or
`ligand_folder` for `ligand_ids` (`REQUIRED_PARAMETER_ALTERNATIVES` in
`workflow_definition.py`).

### Examples

- **Change ligand**: reruns get_input_files → prepare_ligands → dock → visualize (protein preparation reused)
- **Change center/box_size**: reruns dock → visualize only (prepared molecules reused)
- **Change exhaustiveness**: reruns dock → visualize only

The planned steps are additionally intersected with the services from the
original workflow, so a step the user never requested will not be included.

---

## Part 7: Example Workflow

### Example: User says "Download 6lu7 and ATP, prepare, dock at 10,20,30 with box 25,30,35, and show results"

#### Step 1: LLM Parsing
```json
{
  "services": ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"],
  "parameters": {
    "protein_id": "6lu7",
    "ligand_ids": ["ATP"],
    "center": [10.0, 20.0, 30.0],
    "box_size": [25.0, 30.0, 35.0],
    "ph": 7.4,
    ...defaults...
  },
  "missing_required": []
}
```

#### Step 2: Workflow Validation
- All required parameters present ✓
- All services can be executed ✓

#### Step 3: Orchestrator Execution

```
1️⃣ GET_INPUT_FILES
  Input: protein_id="6lu7", ligand_ids=["ATP"]
  Output: 6lu7.pdb, ATP.sdf
  State: workflow_state["protein_file"] = ".../6lu7.pdb"
         workflow_state["ligand_files"] = [".../ATP.sdf"]

2️⃣ PREPARE_LIGANDS
  Input: workflow_state["ligand_files"]
  Output: ATP.pdbqt
  State: workflow_state["prepared_ligands"] = [".../ATP.pdbqt"]

3️⃣ PREPARE_PROTEIN
  Input: workflow_state["protein_file"]
  Output: 6lu7.pdbqt
  State: workflow_state["prepared_protein"] = ".../6lu7.pdbqt"

4️⃣ DOCK
  Input: receptor=6lu7.pdbqt, ligands=[ATP.pdbqt], center, box_size
  Output: ATP_out.pdbqt with affinity=-8.5
  State: workflow_state["docking_results"] = {...}

5️⃣ VISUALIZE
  Input: receptor=6lu7_prepared.pdb, poses=[ATP_out.pdbqt], affinities=[-8.5]
  Output: ATP_poses.sdf, ATP_poses.pdb, ATP_poses.mol2 (convert_docked_poses,
          read by the GUI's in-browser 3Dmol.js viewer)
  Complete! ✅
```

---

## Part 8: Troubleshooting

### "Required parameters needing clarification:"

**Problem:** User didn't provide enough information

**Solution:** Check [workflow_parser.py](../services/llm_orchestrator/workflow_parser.py) `get_missing_parameters()`; `format_missing_prompt()` asks for each missing one under
"Required parameters needing clarification:":
- `protein_id` - "Please provide the protein PDB ID (e.g., '6lu7') or a local protein file."
- `ligand_ids` - "Please provide ligand IDs (e.g., 'ATP, HEM'), local ligand files, or a ligand folder."
- `center` - "Please provide docking box center coordinates [x, y, z] (e.g., '10, 20, 30')."
- `box_size` - "Please provide docking box size [x, y, z] in Angstroms (e.g., '25, 30, 35')."

### Service fails

**Problem:** One service in the chain fails

**Solution:** Check the error in the previous step's output. Each service depends on the prior ones:
- If `get_input_files` fails → nothing else can run. A ligand ID that RCSB can't serve (a 404, a timeout) is skipped, not an error: the rest are downloaded and docked, and the skipped ones are named with their reason in the step output, `job.log`, the CLI summary ("Warnings:"), the GUI's completion message and its Results tab, all read through `services/llm_orchestrator/step_outcome.outcome_notes`. If every ligand is skipped, the job fails at `get_input_files` with "No ligand could be downloaded from RCSB: …"
- If `prepare_ligands` fails → docking can't proceed
- If `prepare_protein` returns no receptor → the job fails at that step with "Protein preparation returned no prepared receptor", followed by the service's reason when it gives one
- If the docking box is missing → the job fails at `dock` with "No docking box (center and box_size) set for docking"
- If `dock` fails for every ligand → the workflow fails (a batch where some ligands dock keeps going, with the failures listed in `errors`). A ligand still running after an hour is killed and listed as "docking timed out (>1 hour)"

### No options for input/output specification

**Problem:** User asks "What inputs does prepare_ligands need?"

**Solution:** Direct them to the `REQUIRED_PARAMETERS_BY_STEP` dict in [workflow_definition.py](../services/llm_orchestrator/workflow_definition.py) (line ~50), or check this document's Part 2.

---

## Summary Table

| Service | Depends On | Required Input | Outputs | When Used |
|---------|-----------|----------------|---------|-----------|
| **get_input_files** | None | protein_id, ligand_ids | protein_path, ligand_paths | Always (if IDs or local files given) |
| **prepare_ligands** | get_input_files | ligand_paths | prepared_ligands (PDBQT) | When preparing or docking |
| **prepare_protein** | get_input_files | protein_path | prepared_protein (PDBQT) | When preparing or docking |
| **dock** | prepare_ligands, prepare_protein | receptor, ligands, center, box_size | docking_results | When docking requested |
| **visualize** | dock, prepare_protein | receptor PDB, docked poses | per-ligand `<id>_poses.{sdf,pdb,mol2}` + `receptor_pdb` | When visualization requested (always from the GUI) |

