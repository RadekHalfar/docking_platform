# MCP Docking System API Documentation

## Overview

This document describes the JSON-RPC 2.0 API for all MCP servers in the docking system.

All communication uses JSON-RPC 2.0 protocol over HTTP POST to `/mcp` endpoint.

### Authentication
Every `/mcp` request (`tools/list` and `tool_call`) carries the shared secret:

```
Authorization: Bearer <MCP_SHARED_SECRET>
```

A request without it, or with another value, is answered HTTP 401 with error -32004 and `id`
null, and runs nothing; `/health` needs no secret. The secret is `MCP_SHARED_SECRET` in `.env`
(the installer writes a generated one, at least 32 characters); a service refuses to start
without a usable one.

### Host rule
First after the body-size limit (413, below), on `/mcp` and `/health` alike, a service refuses a request whose `Host`
header is missing or names no allowed host: HTTP 400, error -32600 `Invalid Request: Host not
allowed (add the name to DOCKING_ALLOWED_HOSTS)`, `id` null, nothing run. The allowed hosts are
`localhost`, `127.0.0.1`, `::1`, the service's Compose name (`rcsb-downloader`, `ligand-preparer`,
`protein-preparer`, `moldina-runner`) and the comma-separated names in `DOCKING_ALLOWED_HOSTS`
(a `*` in it is a configuration error at startup); the port and case are ignored. A web page that reaches a 127.0.0.1 port through a rebound DNS name
sends its own host name, so it is refused.

### Request rules
A service checks a `/mcp` request in this order and answers the first rule it breaks:
the Host rule (400, -32600); the secret (401, -32004); the body is JSON (400, -32700); the body is an object (400, -32600);
`jsonrpc` is `"2.0"` and `method` a string (400, -32600); the method is `tools/list` or
`tool_call` (404, -32601); `params` is an object (-32602); a `tool_call` names a Tool and the
name is a string (-32602); its `arguments` are an object (-32602); the Tool exists (-32601); every
required argument is there and every argument name is one the Tool declares (-32602); every
argument has its declared type, `any` taking every value and a `null` skipping the check (-32602;
a required argument sent as `null` counts as present and reaches the Tool); every path
argument lies in the call's one work folder (-32602, "Paths" below). Errors from the rules after
the method answer HTTP 200. A body larger than `MCP_MAX_REQUEST_BODY_BYTES` (default 8 MiB) is
answered 413 by the server before any of these rules, without being read.

### Paths
A Tool's path arguments (`save_dir`, `output_dir`, `receptor_path`, `ligand_paths`,
`protein_paths`, `pose_results[].output_path`) must be absolute and lie, with symbolic links
followed and `..` collapsed, in one *work folder*: a first-level folder under the service's path
roots (`/app/orchestrator_output`, `/app/demo_output`, `/app/cache/validation`, or the
`os.pathsep`-separated folders in `MCP_PATH_ROOTS`). Every path of one call must lie in the same
work folder, which may itself be the `output_dir`. A path that does not exist yet is judged by
where it would be. Otherwise the call is answered -32602 naming the argument, before the Tool runs.
The orchestrator uses the Job folder (`/app/orchestrator_output/<job_id>`) as each call's work
folder.

## Common Endpoints

All services implement these standard endpoints:

Implementation note:
Service MCP tool declarations are built with shared helpers in `common/mcp_tooling.py`, which keep the parameter schemas consistent across services.

### Health Check
```
GET /health
```

Response:
```json
{
  "status": "ok",
  "service": "service_name"
}
```

### List Tools
```json
{
  "jsonrpc": "2.0",
  "id": "request_id",
  "method": "tools/list"
}
```

Response:
```json
{
  "jsonrpc": "2.0",
  "id": "request_id",
  "result": {
    "tools": [
      {
        "name": "tool_name",
        "description": "Tool description",
        "parameters": [...],
        "returns": {...}
      }
    ]
  }
}
```

## 1. RCSB Downloader Service

**Port:** 8001  
**Base URL:** `http://localhost:8001`

### Tool: download_structures

Downloads protein structures and ligand molecules from RCSB PDB.

**Parameters:**

| Name | Type | Required | Description |
|------|------|----------|-------------|
| `protein_id` | string | No | PDB identifier (4 characters, e.g., '1ABC'). Omit to skip the protein download (e.g. with a local protein file) |
| `ligand_ids` | array | No | List of ligand identifiers or names (e.g., ['ATP', 'HEM', 'aspirin']) |
| `enable_name_resolution` | boolean | No | Resolve ligand names to chem_comp IDs via RCSB search, including an ID-shaped name RCSB does not have, such as "urea" (default: false; the interactive flow uses `search_ligands` plus a user choice instead) |
| `formats` | object | No | File formats: `{"protein": "pdb"\|"cif", "ligand": "sdf"\|"mol"}` |
| `save_dir` | string | Yes | Directory to save files: absolute, inside one work folder (see [Paths](#paths)) |

**Request Example:**
```json
{
  "jsonrpc": "2.0",
  "id": "job_001_step_1",
  "method": "tool_call",
  "params": {
    "name": "download_structures",
    "arguments": {
      "protein_id": "1ABC",
      "ligand_ids": ["ATP", "HEM"],
      "formats": {
        "protein": "pdb",
        "ligand": "sdf"
      },
      "save_dir": "/app/orchestrator_output/job_001/raw"
    }
  }
}
```

**Response Example:**
```json
{
  "jsonrpc": "2.0",
  "id": "job_001_step_1",
  "result": {
    "protein_path": "/app/orchestrator_output/job_001/raw/1ABC.pdb",
    "ligand_paths": [
      "/app/orchestrator_output/job_001/raw/ATP.sdf",
      "/app/orchestrator_output/job_001/raw/HEM.sdf"
    ],
    "sources": {
      "protein": "https://files.rcsb.org/download/1ABC.pdb",
      "ligands": [
        "https://files.rcsb.org/ligands/view/ATP_ideal.sdf",
        "https://files.rcsb.org/ligands/view/HEM_ideal.sdf"
      ]
    },
    "checksums": {
      "protein": "3f2a9c1e7b4d8a6052c1e9f7a3b5d0c4",
      "ligands": ["9b1e4c7a2d5f8e03b6a9c2d1e4f7a0b3", "c5d8e1f4a7b0c3d6e9f2a5b8c1d4e7f0"]
    },
    "failed_ligands": [],
    "name_resolutions": [],
    "status": "ok"
  }
}
```

**Error Response:**
```json
{
  "jsonrpc": "2.0",
  "id": "job_001_step_1",
  "error": {
    "code": -32000,
    "message": "Tool execution failed: Invalid PDB ID: INVALID"
  }
}
```

An invalid protein ID fails the whole call. A ligand that can't be
downloaded doesn't: it is left out of `ligand_paths` and listed in
`failed_ligands` with the reason, e.g.
`{"ligand_id": "ATPP", "error": "Ligand ATPP not found on RCSB"}`.
`failed_ligands` is always present (empty when every ligand was downloaded).
A request with neither a `protein_id` nor a ligand is `failed` with one `tool: "request"`
entry naming both inputs, and writes no metadata file.
With name resolution off, a not-found ligand's error adds
`; name resolution is off (enable_name_resolution or search_ligands)`.

`name_resolutions` is always present too: one
`{"query", "component_id", "via"}` per ligand name resolved through the RCSB
search, where `via` is `"search"` for a name resolved before downloading and
`"search_after_not_found"` for an ID-shaped token RCSB did not have, which is
then searched as a name (only with `enable_name_resolution`). For example,
`"urea"` is not the component `UREA`, so it is downloaded as `URE`:
`{"query": "urea", "component_id": "URE", "via": "search_after_not_found"}`.

A body that is not a whole structure file is a download failure and is never
saved or cached: an empty body, an HTML page, an SDF without its `M  END` line, a
PDB without coordinates or its final `END` record, or an mmCIF that does not
start with `data_` or end with `#`. Files are written through a temporary
file, so a reader never sees a partial one, and a cached file that fails the
same check is downloaded again. See
[contracts/rcsb-downloader.md](contracts/rcsb-downloader.md).

### Tool: search_ligands

Searches the names in RCSB's chemical component dictionary (`chem_comp.name`,
usually the systematic name) and returns ranked component-ID candidates (used
by the CLI's ligand search, see
[LLM_ORCHESTRATION.md](LLM_ORCHESTRATION.md#search-a-ligand-by-name);
the GUI doesn't call it).

**Parameters:**

| Name | Type | Required | Description |
|------|------|----------|-------------|
| `name` | string | Yes | Ligand search text (e.g., 'adenosine') |
| `max_results` | number | No | Maximum number of candidates, 1–50 (default: 10). A float or numeric string is truncated to an integer; anything else is an error |

No match gives an empty `candidates` list. An identical call is answered from
the service's in-memory cache with the same candidates.

**Response Example:**
```json
{
  "jsonrpc": "2.0",
  "id": "search_1",
  "result": {
    "query": "adenosine",
    "candidates": [
      {"component_id": "A1II9", "name": "A1II9", "score": 1.0},
      {"component_id": "ADN", "name": "ADN", "score": 0.959},
      {"component_id": "AMP", "name": "AMP", "score": 0.917}
    ]
  }
}
```

---

## 2. Ligand Preparer Service

**Port:** 8002  
**Base URL:** `http://localhost:8002`

### Tool: prepare_ligands

Prepares ligand molecules for molecular docking by converting them to PDBQT format with proper charges, hydrogens, and rotatable bonds. Compatible with Moldina and AutoDock Vina.

**Preparation Steps:**
1. Read ligand from SDF/MOL/MOL2 file
2. Repair metal-coordinated charges, if the molecule carries them (reported in `repairs`)
3. Apply the requested pH with dimorphite-dl, which picks each ionisable group's protonation
   state from its pKa; heavy-atom coordinates are left alone
4. Add explicit hydrogens
5. Generate 3D coordinates if missing
6. Optimize geometry with MMFF force field
7. Assign Gasteiger partial charges
8. Convert to PDBQT format with Meeko, which assigns AutoDock atom types and the torsion tree

A step that cannot do its work produces an error entry naming the tool that refused the
ligand, never a prepared entry with a default in place of the answer.

**Parameters:**

| Name | Type | Required | Description |
|------|------|----------|-------------|
| `ligand_paths` | array | Yes | List of paths to ligand files (SDF, MOL, MOL2, or an already-prepared PDBQT, used as-is with `"conversion_method": "provided"`) |
| `output_dir` | string | Yes | Directory to save prepared ligands, in the same work folder as `ligand_paths` (see [Paths](#paths)) |
| `ph` | number | No | pH for protonation state (default: 7.4). Applied by **dimorphite-dl**: it selects each ionisable group's protonation state, so the molecule that gets docked depends on this value — ibuprofen's carboxylic acid is neutral at pH 2.0 and an anion at pH 7.4. Ignored when `add_hydrogens` is false, and the result then reports `ph_applied: false` with a warning |
| `add_hydrogens` | boolean | No | Add explicit hydrogens (default: true). False also suppresses the pH step, since there is nothing to protonate |
| `generate_3d` | boolean | No | Generate 3D coordinates if missing (default: true) |
| `optimize` | boolean | No | Optimize 3D structure with force field (default: true) |

**Request Example:**
```json
{
  "jsonrpc": "2.0",
  "id": "job_001_step_2",
  "method": "tool_call",
  "params": {
    "name": "prepare_ligands",
    "arguments": {
      "ligand_paths": [
        "/app/orchestrator_output/job_001/raw/ATP.sdf",
        "/app/orchestrator_output/job_001/raw/HEM.sdf"
      ],
      "output_dir": "/app/orchestrator_output/job_001/prepared",
      "ph": 7.4,
      "add_hydrogens": true,
      "optimize": true
    }
  }
}
```

**Response Example:**
```json
{
  "jsonrpc": "2.0",
  "id": "job_001_step_2",
  "result": {
    "prepared_ligands": [
      {
        "id": "ATP",
        "input_path": "/app/orchestrator_output/job_001/raw/ATP.sdf",
        "pdb_path": "/app/orchestrator_output/job_001/prepared/ATP_prepared.pdb",
        "pdbqt_path": "/app/orchestrator_output/job_001/prepared/ATP.pdbqt",
        "checksum": "a1b2c3d4e5f6...",
        "rotatable_bonds": 8,
        "conversion_method": "meeko",
        "preparation_version": 2,
        "charges": "gasteiger",
        "ph_applied": true,
        "ph_method": "dimorphite-dl",
        "repairs": [],
        "warnings": [],
        "tool_versions": {
          "rdkit": "2026.09.1",
          "meeko": "0.8.0",
          "dimorphite-dl": "2.1.0"
        },
        "preparation_params": {
          "ph": 7.4,
          "add_hydrogens": true,
          "generate_3d": true,
          "optimize": true
        }
      },
      {
        "id": "HEM",
        "input_path": "/app/orchestrator_output/job_001/raw/HEM.sdf",
        "pdb_path": "/app/orchestrator_output/job_001/prepared/HEM_prepared.pdb",
        "pdbqt_path": "/app/orchestrator_output/job_001/prepared/HEM.pdbqt",
        "checksum": "g7h8i9j0k1l2...",
        "rotatable_bonds": 8,
        "conversion_method": "meeko",
        "preparation_version": 2,
        "charges": "gasteiger",
        "ph_applied": true,
        "ph_method": "dimorphite-dl",
        "repairs": ["metal_ligated_charge"],
        "warnings": [],
        "preparation_params": {
          "ph": 7.4,
          "add_hydrogens": true,
          "generate_3d": true,
          "optimize": true
        }
      }
    ],
    "total": 2,
    "total_ligands": 2,
    "successful": 2,
    "failed": 0,
    "errors": [],
    "status": "ok",
    "preparation_version": 2
  }
}
```

`total` counts input files; `total_ligands` counts prepared molecules (a
multi-molecule SDF file yields several).

`charges`, `ph_applied`, `ph_method` and `repairs` report what was really **done**, while
`preparation_params` echoes what was **asked for**; the two differ whenever a parameter could
not be honoured. HEM above carries `repairs: ["metal_ligated_charge"]` because RCSB writes its
Fe-coordinated pyrrole nitrogens with a negative formal charge that RDKit's valence model
rejects. Its `rotatable_bonds` is 8 and not 10 because at pH 7.4 both propionic acid groups
ionise, which removes their two O-H torsions.

`status` is `ok` only when every ligand came through Meeko or was supplied already prepared;
it is `partial` when any ligand failed or took the Open Babel fallback, and `failed` when
none succeeded. `rotatable_bonds` is `null`, never 0, when the written PDBQT carries no
`TORSDOF` line — a rigid ligand really reports 0, so the two are different answers.

**Error Response Example** (abridged: the whole shape, with every required field, is
`contracts/ligand-preparer/examples/prepare_ligands.partial.json`):
```json
{
  "jsonrpc": "2.0",
  "id": "job_001_step_2",
  "result": {
    "prepared_ligands": [
      {
        "id": "ATP",
        "pdbqt_path": "/app/orchestrator_output/job_001/prepared/ATP.pdbqt",
        "rotatable_bonds": 8
      }
    ],
    "total": 2,
    "successful": 1,
    "failed": 1,
    "errors": [
      {
        "ligand": "/app/orchestrator_output/job_001/raw/INVALID.sdf",
        "error": "Failed to read molecule from /app/orchestrator_output/job_001/raw/INVALID.sdf",
        "tool": "rdkit"
      }
    ],
    "status": "partial"
  }
}
```

A batch that lost a ligand reports `partial`, and the lost ligand is in `errors` with the
`tool` that refused it, so a caller knows whether to fix the molecule, the request or the
installation.

**Notes:**
- Requires RDKit, which the ligand-preparer image carries; natively, install the locked set: `pip install --require-hashes -r requirements.txt -r requirements/ligand-preparer.txt`
- Uses Meeko for PDBQT conversion, and Open Babel as a labelled fallback when Meeko is not
  installed (`conversion_method: "openbabel"` with a `fallback_reason`). With neither
  available the ligand fails: there is no third converter
- An already-prepared PDBQT given as input is used as-is, with
  `conversion_method: "provided"`, `charges: "unknown"` and `ph_applied: false` — this
  service did not compute that file's chemistry and does not claim to know it
- PDBQT files include TORSDOF (torsional degrees of freedom) for Moldina/Vina
- See [DOCKING_PARAMETERS.md § Step 2](DOCKING_PARAMETERS.md#step-2-ligand-preparation) for tuning guidance on `ph`/`add_hydrogens`/`optimize`

### Tool: convert_docked_poses

Converts each ligand's docked-pose PDBQT (every Vina/Moldina mode, as one
multi-model file) into one multi-pose file per requested format, for the
GUI's in-browser 3Dmol.js viewer and its per-format download picker. This is
the tool behind the `visualize` workflow step — see [GUI_GUIDE.md](GUI_GUIDE.md).

**Conversion:**
1. Parse the docked-pose PDBQT with Meeko (`PDBQTMolecule` + `RDKitMolCreate`), restoring proper bond orders/aromaticity from the `REMARK SMILES` Meeko embedded when the ligand was originally prepared — a single parse is reused for every requested format.
2. Write SDF/PDB directly from that RDKit molecule (one record/MODEL per pose, tagged in the SDF with that pose's `mode_index`/`affinity`/`rmsd_lb`/`rmsd_ub`).
3. Derive MOL2 from the SDF just written via OpenBabel (so it inherits the restored bond orders instead of OpenBabel re-guessing them from raw PDBQT geometry).
4. If the Meeko round trip fails for a ligand (e.g. it wasn't originally prepared by Meeko), fall back to converting each requested format independently straight from the PDBQT via OpenBabel — still usable, but without per-pose affinity/RMSD metadata.

PDBQT itself is never produced by this tool — it's already the native,
unconverted file `run_docking` wrote.

**Parameters:**

| Name | Type | Required | Description |
|------|------|----------|-------------|
| `pose_results` | array | Yes | Per-ligand docking result dicts as produced by `run_docking` (`ligand_id`, `output_path` pointing at the multi-model docked-pose PDBQT, `modes`) |
| `output_dir` | string | Yes | Directory to write `<ligand_id>_poses.<format>` files to |
| `formats` | array | No | Which formats to write: any of `"sdf"`, `"pdb"`, `"mol2"` (default: all three). Any other name (`"pdbqt"`, an unknown format) is **not** written and is reported as an `errors` entry naming it |

**Request Example:**
```json
{
  "jsonrpc": "2.0",
  "id": "job_001_step_5",
  "method": "tool_call",
  "params": {
    "name": "convert_docked_poses",
    "arguments": {
      "pose_results": [
        {
          "ligand_id": "ATP",
          "output_path": "/app/orchestrator_output/job_001/docking_results/ATP_out.pdbqt",
          "modes": [
            {"mode": 1, "affinity": -8.5, "rmsd_lb": 0.0, "rmsd_ub": 0.0},
            {"mode": 2, "affinity": -7.9, "rmsd_lb": 1.8, "rmsd_ub": 2.6}
          ]
        }
      ],
      "output_dir": "/app/orchestrator_output/job_001/visualization"
    }
  }
}
```

**Response Example:**
```json
{
  "jsonrpc": "2.0",
  "id": "job_001_step_5",
  "result": {
    "converted": [
      {
        "ligand_id": "ATP",
        "num_poses": 2,
        "conversion_method": "meeko",
        "sdf_path": "/app/orchestrator_output/job_001/visualization/ATP_poses.sdf",
        "pdb_path": "/app/orchestrator_output/job_001/visualization/ATP_poses.pdb",
        "mol2_path": "/app/orchestrator_output/job_001/visualization/ATP_poses.mol2"
      }
    ],
    "errors": [],
    "status": "ok"
  }
}
```

**Notes:**
- Requires RDKit + Meeko for the primary path; OpenBabel for the MOL2 derivation step and the fallback path
- A ligand's entry only carries `<format>_path` keys for formats that were actually written — check for a key's presence rather than assuming all three exist
- A format this service cannot write is reported, never replaced by the ones it can: the reply carries an `errors` entry (`tool: "convert_docked_poses"`, `format`) and the status is `partial`, or `failed` when nothing could be written
- An empty `pose_results` is `failed` with one `tool: "request"` entry naming the missing input
- `conversion_method` is `"meeko"` (bond orders restored, per-pose metadata included) or `"openbabel"` (fallback, no per-pose metadata)

---

## 3. Protein Preparer Service

**Port:** 8003  
**Base URL:** `http://localhost:8003`

### Tool: prepare_proteins

Prepares protein structures for docking by cleaning, adding hydrogens, and converting to PDBQT format.

**Preparation Steps:**
1. Read protein from a PDB or mmCIF file (`.cif`/`.mmcif` is converted to
   PDB with gemmi; a multi-model file keeps its first model)
2. Protonate at the requested `ph` with **pdb2pqr** (AMBER force field) and
   **PROPKA**, which predicts each titratable residue's pKa from its local
   environment; waters are dropped here when `remove_waters` asks for it
3. Build a Meeko `Polymer` from the protonated structure against Meeko's
   residue templates, which assigns the AutoDock atom types
4. Write the receptor PDBQT with real AutoDock types and real AMBER partial
   charges, plus the matching all-hydrogen PDB (`pdb_path`) that the 3Dmol
   viewer and the Docking Box picker read

Non-standard residues (ligands, cofactors, ions) are **always dropped**: pdb2pqr
has no force-field parameters for them. They are named in `dropped_residues` (names) and in
`dropped_residue_ids` (chain, number and name, the field to read for a multi-chain receptor), and
a `keep_residues` request that could not be honoured is reported in `warnings`.

If any step fails, the receptor falls back to the hand-written rigid writer, and
the result says so: `conversion_method: "manual_rigid"`, `charges: "none"`,
`ph_applied: false` and a `fallback_reason`. A fallback makes the batch
`status: "partial"`, never `"ok"`.

**What the charges affect:** the engine is AutoDock Vina, whose scoring function
has no electrostatic term and ignores the PDBQT charge column; charges are read by
`--scoring ad4`. An affinity changes because of the **atom types** — on 6LU7,
aromatic carbons typed `A` go from 0 to 213 and backbone amide N stops being
mistyped as the acceptor `NA`.

**Parameters:**

| Name | Type | Required | Description |
|------|------|----------|-------------|
| `protein_paths` | array | Yes | List of paths to protein files: `.pdb`, `.cif` or `.mmcif` |
| `output_dir` | string | Yes | Directory to save prepared proteins |
| `ph` | number | No | pH the receptor is protonated at, applied with pdb2pqr/PROPKA titration (default: 7.4) |
| `remove_waters` | boolean | No | Remove water molecules (default: true) |
| `remove_heteroatoms` | boolean | No | Remove all heteroatoms/ligands (default: false). Non-standard residues are dropped either way; see above |
| `keep_residues` | array | No | Residue names to keep when removing heteroatoms (e.g., ['HEM', 'ZN']) |
| `add_hydrogens` | boolean | No | Add explicit hydrogens (default: true) |

**Request Example:**
```json
{
  "jsonrpc": "2.0",
  "id": "job_001_step_2b",
  "method": "tool_call",
  "params": {
    "name": "prepare_proteins",
    "arguments": {
      "protein_paths": ["/app/orchestrator_output/job_001/raw/6lu7.pdb"],
      "output_dir": "/app/orchestrator_output/job_001/prepared",
      "ph": 7.4,
      "remove_waters": true,
      "remove_heteroatoms": false,
      "add_hydrogens": true
    }
  }
}
```

**Response Example:**
```json
{
  "jsonrpc": "2.0",
  "id": "job_001_step_2b",
  "result": {
    "prepared_proteins": [
      {
        "id": "6lu7",
        "input_path": "/app/orchestrator_output/job_001/raw/6lu7.pdb",
        "pdb_path": "/app/orchestrator_output/job_001/prepared/6lu7_prepared.pdb",
        "pdbqt_path": "/app/orchestrator_output/job_001/prepared/6lu7.pdbqt",
        "initial_atoms": 2500,
        "final_atoms": 2918,
        "atoms_removed": 113,
        "conversion_method": "meeko_polymer",
        "charges": "amber",
        "ph_applied": true,
        "ph_method": "propka",
        "preparation_version": 2,
        "dropped_residues": ["010", "02J", "PJE"],
        "dropped_residue_ids": [
          {"chain": "C", "number": "1", "name": "02J"},
          {"chain": "C", "number": "5", "name": "PJE"},
          {"chain": "C", "number": "6", "name": "010"}
        ],
        "renumbered_residues": {},
        "warnings": [],
        "tool_versions": {
          "meeko": "0.8.0",
          "rdkit": "2026.09.1",
          "gemmi": "0.7.5",
          "pdb2pqr": "3.8.0",
          "propka": "3.5.1"
        },
        "checksum": "x1y2z3a4b5c6...",
        "preparation_params": {
          "ph": 7.4,
          "add_hydrogens": true,
          "remove_waters": true,
          "remove_heteroatoms": false,
          "keep_residues": []
        }
      }
    ],
    "total": 1,
    "successful": 1,
    "failed": 0,
    "errors": [],
    "status": "ok",
    "preparation_version": 2
  }
}
```

The three atom counts have no arithmetic relation: the pipeline removes residues,
adds hydrogens, then merges the non-polar ones into their carbons, so `final_atoms`
is not `initial_atoms - atoms_removed`.

**Notes:**
- `status` is `"ok"` only when every receptor came through the Meeko `Polymer` path;
  `"partial"` when one failed or fell back; `"failed"` when none succeeded
- An empty `protein_paths` is `failed` with one `tool: "request"` entry naming the missing input
- `preparation_version` changes when the chemistry changes in a way that makes
  affinities from different versions incomparable; a result without it predates
  versioning. See [contracts/protein-preparer.md](contracts/protein-preparer.md)
- See [DOCKING_PARAMETERS.md § Step 3](DOCKING_PARAMETERS.md#step-3-protein-preparation) for tuning guidance on `ph`/`remove_waters`/`remove_heteroatoms`/`keep_residues`
- See [PROTEIN_PREPARATION.md](PROTEIN_PREPARATION.md) for the preparation pipeline this tool wraps

---

## 4. Moldina Runner Service

**Port:** 8004  
**Base URL:** `http://localhost:8004`

### Tool: run_docking

Performs molecular docking with the Moldina binary via WSL on Windows or natively on Linux, using either Moldina's PSO search (`docking_algorithm="moldina"`, default) or the binary's AutoDock Vina Monte Carlo search (`docking_algorithm="vina"`) — see [MOLDINA_DOCKING.md § Vina mode](MOLDINA_DOCKING.md#vina-mode).

**Docking Process:**
1. Write the search box to `center_<run_id>.txt` and the run's settings to `parameters_<run_id>.txt`
2. Run one Moldina process per ligand (PSO mode adds `--population N --search_alg_PSO`; Vina mode omits both) — or, with `co_dock`, one process for every ligand together in one box, reported as one assembly entry
3. Parse docking results and affinities
4. Return sorted results (best affinity first)

**Parameters:**

| Name | Type | Required | Description |
|------|------|----------|-------------|
| `receptor_path` | string | Yes | Path to receptor PDBQT file |
| `ligand_paths` | array | Yes | List of paths to ligand PDBQT files; an empty list is refused, naming the input |
| `output_dir` | string | Yes | Directory for output files |
| `center` | array | Yes | Search box center coordinates `[x, y, z]` in Angstroms: three finite numbers (no bools) |
| `box_size` | array | Yes | Search box dimensions `[x, y, z]` in Angstroms: three finite numbers greater than 0 (no bools); a request breaking either rule is refused before anything is written |
| `docking_algorithm` | string | No | `"moldina"` (PSO, default) or `"vina"` (Monte Carlo); aliases such as `"pso"`/`"autodock vina"` are normalised, anything else is an error |
| `cpu` | integer | No | Number of CPUs per ligand (default: 1; Vina mode only — PSO ignores it) |
| `population` | integer | No | PSO population size (default: 500, min: 5; Moldina mode only) |
| `exhaustiveness` | integer | No | Search exhaustiveness (default: 8; Vina mode only — PSO ignores it) |
| `num_modes` | integer | No | Maximum binding modes to output (default: 15) |
| `energy_range` | number | No | Max energy difference for modes in kcal/mol (default: 100.0) |
| `parallel` | boolean | No | Dock up to `max_workers` ligands concurrently (default: false) |
| `max_workers` | integer | No | Concurrent ligands when `parallel` is true (default: 1); clamped to the ligand count and to the container's CPU budget divided by `cpu` in Vina mode (PSO uses 1 CPU per ligand); the count actually used is returned as `workers` |
| `seed` | integer | No | Random seed both searches honour, so the same inputs docked again with it give the same poses; a whole number from 0 to 2147483647. A request that names none, or names `0` (the binary's own "choose one", which is not reproducible), is given a minted one, and the run records the seed it ran with either way |
| `run_id` | string | No | The **Docking run id** that names this run's per-run files; 1–64 of `A-Z a-z 0-9 _ -`, generated when omitted. The orchestrator passes its own, so it can stop the run |
| `co_dock` | boolean | No | Dock every path in `ligand_paths` together in one box, in one invocation; a repeated path is one more copy (default: false). One result entry for the assembly (`complex_2xATP`, `affinity_scope: "assembly"`, `ligand_ids`, `ligand_paths`); `parallel` and `max_workers` are ignored; refused past `MAX_CO_DOCK_LIGANDS` (default 4) or when its time estimate is past `MAX_JOB_RUNTIME_SECONDS` — see [MOLDINA_DOCKING.md § Co-docking](MOLDINA_DOCKING.md#co-docking-co_dock) |

**Request Example:**
```json
{
  "jsonrpc": "2.0",
  "id": "job_001_step_3",
  "method": "tool_call",
  "params": {
    "name": "run_docking",
    "arguments": {
      "receptor_path": "/app/orchestrator_output/job_001/prepared/6lu7.pdbqt",
      "ligand_paths": [
        "/app/orchestrator_output/job_001/prepared/ATP.pdbqt",
        "/app/orchestrator_output/job_001/prepared/HEM.pdbqt"
      ],
      "output_dir": "/app/orchestrator_output/job_001/docking",
      "center": [10.5, 20.3, -5.2],
      "box_size": [25.0, 30.0, 35.0],
      "docking_algorithm": "moldina",
      "cpu": 1,
      "population": 500,
      "exhaustiveness": 16,
      "num_modes": 15,
      "energy_range": 100.0
    }
  }
}
```

**Response Example:**
```json
{
  "jsonrpc": "2.0",
  "id": "job_001_step_3",
  "result": {
    "status": "ok",
    "stopped": false,
    "run_id": "3f9c0a1b2c4d",
    "seed": 1739284051,
    "docking_algorithm": "moldina",
    "co_dock": false,
    "workers": 1,
    "skipped": 0,
    "receptor": "/app/orchestrator_output/job_001/prepared/6lu7.pdbqt",
    "total": 2,
    "successful": 2,
    "failed": 0,
    "errors": [],
    "failed_ligands": [],
    "applied": {"exhaustiveness": 8, "population": 500, "num_modes": 15, "energy_range": 100.0},
    "config_file": "/app/orchestrator_output/job_001/docking/center_3f9c0a1b2c4d.txt",
    "parameters_file": "/app/orchestrator_output/job_001/docking/parameters_3f9c0a1b2c4d.txt",
    "progress_file": "/app/orchestrator_output/job_001/docking/docking_progress_3f9c0a1b2c4d.json",
    "output_dir": "/app/orchestrator_output/job_001/docking",
    "results": [
      {
        "ligand_id": "ATP",
        "ligand_path": "/app/orchestrator_output/job_001/prepared/ATP.pdbqt",
        "co_dock": false,
        "affinity_scope": "ligand",
        "output_path": "/app/orchestrator_output/job_001/docking/ATP_out.pdbqt",
        "log_path": null,
        "best_affinity": -8.5,
        "num_modes_found": 2,
        "checksum": "6f1c2d3e4a5b60718293a4b5c6d7e8f9",
        "modes": [
          {
            "mode": 1,
            "affinity": -8.5,
            "rmsd_lb": 0.0,
            "rmsd_ub": 0.0
          },
          {
            "mode": 2,
            "affinity": -8.2,
            "rmsd_lb": 1.234,
            "rmsd_ub": 3.456
          }
        ]
      },
      {
        "ligand_id": "HEM",
        "ligand_path": "/app/orchestrator_output/job_001/prepared/HEM.pdbqt",
        "co_dock": false,
        "affinity_scope": "ligand",
        "output_path": "/app/orchestrator_output/job_001/docking/HEM_out.pdbqt",
        "log_path": null,
        "best_affinity": -7.2,
        "num_modes_found": 1,
        "checksum": "a1b2c3d4e5f60718293a4b5c6d7e8f90",
        "modes": [
          {
            "mode": 1,
            "affinity": -7.2,
            "rmsd_lb": 0.0,
            "rmsd_ub": 0.0
          }
        ]
      }
    ]
  }
}
```

**Notes:**
- Moldina is a Linux binary. In Docker nothing more is needed; running the service natively on Windows needs WSL
- `docking_algorithm` picks the search: Particle Swarm Optimization (`moldina`, default) or the classic Vina Monte Carlo search (`vina`), both in the same binary
- Results are sorted by best_affinity (most negative = best binding)
- Each ligand's Moldina stdout/stderr is in `<ligand_id>_moldina_output.log`
  in `output_dir`. `log_path` names a `<ligand_id>_out.log` only if one
  exists, and the runner doesn't ask Moldina to write one, so it is `null`
  (a co-docked assembly's `log_path` is its `<id>_moldina_output.log`)
- `status` is `"ok"` when every ligand docked, `"partial"` when some ligand
  failed (the rest are in `results`), and `"stopped"` after a stop request.
  When every ligand fails, the call fails with each ligand's error listed.
- A ligand fails, without stopping the others, when Moldina cannot be run
  (e.g. a missing binary), its log cannot be written, Moldina exits non-zero,
  or it exits 0 but produces no poses (`no poses produced (<reason>)`: no mode
  table in its output, no output file, or an empty one). `modes`,
  `best_affinity` and `num_modes_found` come from the mode table in that
  ligand's own stdout only. `errors` holds one
  `"<ligand_id>: <reason>"` per failure and `failed_ligands` one
  `{"ligand_id", "ligand_path", "error"}`.
- Two ligand paths with the same file stem (from two folders, or one path
  twice) are refused before anything is written, because their pose and log
  files would share names.
- A box that holds no atom of the receptor is refused before anything is
  written, naming the box and the receptor: the dock would have searched empty
  space. The atoms are read from the receptor's prepared PDB beside the PDBQT,
  else from the PDBQT itself; a receptor whose atoms cannot be read is let
  through.
- The result's `applied` object (`exhaustiveness`, `population`, `num_modes`,
  `energy_range`) names the search numbers this dock ran with, after the
  ranges in `common/docking_bounds.json` were applied — see
  [DOCKING_PARAMETERS.md § Where the ranges live](DOCKING_PARAMETERS.md#where-the-ranges-live).
- The result's `seed` is the random seed this run docked with, minted when the
  request named none or named `0`, so the same inputs can be docked again with
  it and give the same poses. One seed covers the whole run, every ligand of it
  included.
- One run at a time per `output_dir`: a second call into a folder whose run is
  still live is refused, naming the live run id.
- Per-run files carry the run id: `center_<run_id>.txt` (the Docking box),
  `parameters_<run_id>.txt`, `docking_progress_<run_id>.json` and the stop flag
  `STOP_REQUESTED_<run_id>`. The orchestrator writes
  `current_docking_run.json` (`{"run_id", "started_at"}`) before each call;
  the GUI and `benchmark_docking.py` find the current run through it, and read
  the fixed names (`docking_progress.json`, `center.txt`) in job folders from
  before run ids.
- `docking_progress_<run_id>.json` is
  `{"run_id", "seed"?, "total", "completed", "failed", "status", "in_progress", "error"?}`;
  `seed` is the seed the run docked with, absent from a run recorded before
  the seed was;
  `status` is `running` while docking and always ends `completed` (at least
  one ligand docked), `failed` (none docked, or the run raised; `error` says
  why) or `stopped`. Folders from before run ids may say `done`.
- A run is stopped mid-batch by creating `STOP_REQUESTED_<run_id>` in
  `output_dir` (`common/docking_stop.request_docking_stop`): no further
  ligands start, running Moldina processes are killed, and the response has
  `"status": "stopped"`, `"stopped": true` and `skipped` = ligands never
  docked (see `docs/MOLDINA_DOCKING.md` → "Stopping a run"). A call that hits
  the server's tool timeout stops its own run this way (the `-32003` message
  ends `; stop requested`), and so does the orchestrator when its own
  `run_docking` call fails. See
  [contracts/moldina-runner.md](contracts/moldina-runner.md)
- `workers` is how many ligands were docked at a time after the server's
  clamp; `benchmark_docking.py` labels its rows with it.
- Population size should be ≥ 5; recommended: 100 × rotatable_bonds
- Higher exhaustiveness and population = more thorough but slower
- See `docs/MOLDINA_DOCKING.md` for the engine guide, and
  [DOCKING_PARAMETERS.md § Step 4](DOCKING_PARAMETERS.md#step-4-molecular-docking)
  for tuning guidance and ranges for every parameter above

---

## Error Codes

The codes `common/mcp_base.py` returns, with the HTTP status of each; the contract is
[contracts/mcp-envelope.md](contracts/mcp-envelope.md), whose table this one repeats:

| Code | Message | HTTP status | When |
|---|---|---|---|
| -32600 | Invalid Request: Host not allowed (add the name to DOCKING_ALLOWED_HOSTS) | 400 | On `/mcp` or `/health`, the `Host` header is missing or names no allowed host (`localhost`, `127.0.0.1`, `::1`, the service's Compose name, or a name in `DOCKING_ALLOWED_HOSTS`; port and case ignored); nothing runs |
| -32004 | Unauthorized | 401 | No `Authorization: Bearer <MCP_SHARED_SECRET>` header, or another secret; nothing runs |
| -32700 | Parse error | 400 | The body isn't valid JSON |
| -32600 | Invalid Request | 400 | The body is a JSON array or value rather than an object, `jsonrpc` isn't `"2.0"`, or `method` is missing or not a string |
| -32601 | Method not found / Tool not found | 404, 200 | An unknown method (404), or an unknown Tool name (200) |
| -32602 | Invalid params | 200 | `params` or `arguments` not an object, no Tool `name`, a missing required argument, unknown argument names, an argument that does not have its declared type, or a path argument outside the call's one work folder (all named in the message) |
| -32603 | Internal error | 500 | An unexpected server error; the message is `Internal error (ref <8 hex>)` and the detail stays in the service log under that ref |
| -32000 | Tool execution failed | 200 | The Tool refused (a `ValueError` or `MCPToolError`, for example an invalid PDB ID): the message carries the reason. Any other exception: `Tool execution failed: internal error (ref <8 hex>)`, with the exception and its traceback in the service log under that ref |
| -32003 | Timeout | 200 | The Tool ran past `MAX_JOB_RUNTIME_SECONDS`; a Tool with a stop hook (`run_docking`) is asked to stop |

`JSONRPCErrorCodes` also defines -32001 (validation) and -32002 (resource
not found), but no service returns them.

---

## Client Usage Example (Python)

```python
from common.config import load_tool_service_settings
from common.mcp_client import HttpToolServices

settings = load_tool_service_settings()          # MCP_*_URL and MCP_SHARED_SECRET
tools = HttpToolServices(settings.urls, settings.secret)

# Download protein and ligands
result = tools.call("rcsb_downloader", "download_structures", {
    "protein_id": "1ABC",
    "ligand_ids": ["ATP"],
    "save_dir": "/app/orchestrator_output/my_work/downloads",
})

print(f"Downloaded protein: {result['protein_path']}")
```

A JSON-RPC error raises `common.tool_port.ToolRefusedError` with the service's `code` and
`message` (`ToolAuthError` for -32004); a reply without a usable result raises `ToolReplyError`;
no reply raises `ToolUnreachableError`. Scripts that talk to one URL use the lower-level
`common.mcp_client.call_mcp_tool(url, tool, arguments, secret=...)`.
