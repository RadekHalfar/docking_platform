# Protein Preparation Documentation

## Overview

The Protein Preparer service prepares protein receptor structures for
molecular docking. It handles cleaning, protonation, charge assignment, and
conversion to PDBQT format — the format [Moldina](MOLDINA_DOCKING.md) (this
platform's docking engine) shares with AutoDock Vina, the tool that
originally defined it.

## Workflow Overview

The service performs several key steps to prepare proteins:

1. **Read Protein Structure**: Loads protein from a PDB or mmCIF file (the first model only)
2. **Protonate at the requested pH**: pdb2pqr with PROPKA, which predicts each titratable
   residue's pKa from its local environment; waters are dropped here on request
3. **Assign AutoDock types and charges**: Meeko builds a `Polymer` against its residue
   templates, giving real AutoDock atom types and AMBER partial charges
4. **Convert to PDBQT**: Writes the rigid-receptor PDBQT, plus the matching all-hydrogen
   PDB the viewer and the Docking Box picker read, compatible with both Moldina and
   AutoDock Vina
5. **Batch Processing**: Handles multiple proteins in one operation

Non-standard residues (ligands, cofactors, ions) are always dropped: pdb2pqr has no
parameters for them. If any step fails, the receptor falls back to the hand-written rigid
writer and the result says so -- `conversion_method: "manual_rigid"`, `charges: "none"`,
`ph_applied: false` -- and the batch reports `status: "partial"` rather than `"ok"`.

## Why Prepare Proteins?

Raw protein structures from PDB often contain:
- Water molecules that may interfere with docking
- Co-crystallized ligands that should be removed
- Missing hydrogen atoms (X-ray structures don't show H atoms)
- Incomplete charge information

Docking (Moldina/Vina) requires:
- Clean protein structure with only receptor atoms
- All hydrogen atoms present
- PDBQT file format with AutoDock atom types (Vina-style scoring ignores the
  charge column)

## Input Requirements

### Supported Formats
- **PDB (Protein Data Bank)**: `.pdb` files
  - Standard format from RCSB PDB database
  - Contains 3D coordinates of protein atoms
  - May include waters, ligands, and other heteroatoms
- **mmCIF**: `.cif` or `.mmcif` files (RCSB's primary format, and the only
  one for structures too large for PDB)
  - Converted to PDB text with gemmi (`cif_to_pdb_text()`), then read the
    same way as a `.pdb`, so waters and heteroatoms are handled
    identically. On 6LU7 the two formats give the same molecule (2,500
    atoms, 113 heteroatoms, 84 waters).
  - Chain names longer than one character (large complexes) are shortened
    to fit PDB.

**Multi-model files** (NMR entries, either format): only the first model is
docked. Each model reads as a separate conformer, and all of them used to
be written out, stacking every model's atoms in the receptor PDBQT.

### File Types
**Proteins** (receptors):
- Biomolecules that bind to small molecules
- Typically 100-10,000+ atoms
- Example: Kinases, proteases, GPCRs
- Source: RCSB PDB (e.g., 1CRN, 3HB5, 4EK3)

**Not Ligands** (use Ligand Preparer for those):
- Small molecules that bind to proteins
- Typically 10-100 atoms
- Example: Drugs, metabolites, inhibitors
- Source: PubChem, ZINC, ChEMBL

## Output Files

### 1. Intermediate PDB File
- **Extension**: `.pdb`
- **Purpose**: Cleaned protein with hydrogens added
- **Contains**: ATOM/HETATM records with 3D coordinates
- **Use**: Verification, alternative workflows

### 2. Final PDBQT File
- **Extension**: `.pdbqt`
- **Purpose**: Docking input file (`--receptor` for Moldina, this platform's engine)
- **Contains**: ATOM records + Charges (Q) + atom Types (T)
- **Use**: Direct input to `moldina`/`vina`-compatible docking commands

### What is PDBQT?

**PDBQT** = **PDB** + **Q** (Charges) + **T** (atom Types)

Example PDBQT line:
```
ATOM      1  N   SER A   1     -32.073   9.085  33.695  1.00  0.00    -0.351 N
```

Components:
- Standard PDB columns (atom name, residue, coordinates)
- Charge column: the atom's AMBER partial charge from pdb2pqr (`-0.351` above). On the
  hand-written **fallback** path only, this column is written as `+0.000` and carries no
  information, which the result declares as `charges: "none"`
- Atom type: `N` (AutoDock atom type for docking calculations). Note `N` is the
  non-accepting amide nitrogen and `NA` an H-bond-accepting one; aromatic carbons are `A`
  and aliphatic `C`. These types, not the charges, are what Vina's scoring function reads

### Why Two Files?

| File Type | Purpose | When to Use |
|-----------|---------|-------------|
| **PDB** | Human-readable intermediate | Inspection, verification, PyMOL visualization |
| **PDBQT** | Machine-readable for docking | Input to Moldina's (and AutoDock Vina's) `--receptor` flag |

**Bottom line**: Use the **PDBQT file** for docking. The PDB file is just a checkpoint.

## Usage

### Basic Example

```python
from services.protein_preparer import ProteinPreparer

# Initialize preparer
preparer = ProteinPreparer(cache_dir="./cache")

# Prepare single protein
result = preparer.prepare_protein_file(
    protein_path="1crn.pdb",
    output_path="1crn_prepared.pdbqt",
    ph=7.4,
    add_hydrogens=True,
    remove_waters=True,
    remove_heteroatoms=False
)

print(f"Prepared: {result['pdbqt_path']}")
print(f"Atoms: {result['initial_atoms']} → {result['final_atoms']}")
print(f"Method: {result['conversion_method']}")
```

### Batch Processing

```python
# Prepare multiple proteins
result = preparer.prepare_proteins(
    protein_paths=["1crn.pdb", "3hb5.pdb", "4ek3.pdb"],
    output_dir="./prepared_proteins",
    ph=7.4,
    add_hydrogens=True,
    remove_waters=True
)

print(f"Successful: {result['successful']}/{result['total']}")
for protein in result['prepared_proteins']:
    print(f"  {protein['id']}: {protein['pdbqt_path']}")
```

### Cofactors, ions and ligands are dropped

pdb2pqr has no force-field parameters for a non-standard residue, so the receptor path drops
every one of them -- ligands, cofactors (HEM, NAD, FAD) and metal ions (ZN, MG) alike --
whatever `remove_heteroatoms` and `keep_residues` ask. The result names them in
`dropped_residues` and in a warning. Dropping them is what redocking a native ligand needs;
a receptor whose binding site depends on a cofactor or metal cannot be prepared with it yet
(keeping one needs a Meeko residue template per cofactor).

```python
result = preparer.prepare_protein_file("enzyme.pdb", "enzyme.pdbqt")
print(result["dropped_residues"])     # e.g. ['HEM', 'ZN'] -- the names
print(result["dropped_residue_ids"])  # e.g. [{'chain': 'B', 'number': '400', 'name': 'HEM'}]
print(result["warnings"])             # names what the receptor lost
```

`dropped_residues` compares residue *names*, so a residue dropped from one chain while a
same-named one survives in another does not appear there; `dropped_residue_ids` reports the same
loss by the identity the deposited file gives each residue -- chain, residue-number field
(insertion code included, so a string) and name -- which is the field to read for a multi-chain
receptor.

### A deposited insertion code is renumbered

Chymotrypsin-numbered structures (trypsin and the other serine proteases, PDB 3PTB among them)
carry residues such as `184A`, `188A` and `221A`. pdb2pqr writes that field into the PQR as it
stands and Meeko reads it with `int()`, so the whole family used to reach only the labelled
fallback. The pipeline now gives each coded residue the next number free in its own chain,
between pdb2pqr and Meeko, and reports the way back:

```python
print(result["renumbered_residues"])  # 3PTB: {'A/184A': 246, 'A/188A': 247, 'A/221A': 248}
```

The prepared PDBQT and PDB therefore carry numbers the deposited file does not, for those
residues only; `renumbered_residues` is `{}` for every structure whose residue-number fields are all plain integers, whose
prepared files are byte-identical to what they were before.

## Parameters

Two Python entry points share the same parameter names — the difference is
single-file vs. batch:

- `prepare_protein_file(protein_path, output_path, ph=7.4, add_hydrogens=True, remove_waters=True, remove_heteroatoms=False, keep_residues=None)`
- `prepare_proteins(protein_paths, output_dir, ...)` — same optional
  parameters, but takes a list of input paths and an output directory
  instead of one input/output path pair (this is what the `prepare_proteins`
  MCP tool wraps — see [API.md](API.md#3-protein-preparer-service))

For what each parameter means, its valid range, and how it affects docking,
see [DOCKING_PARAMETERS.md § Step 3: Protein Preparation](DOCKING_PARAMETERS.md#step-3-protein-preparation)
— that table is the canonical reference; this page describes the
preparation *pipeline*, not a second copy of the parameter definitions.

## Return Format

### Single Protein Result

```json
{
    "id": "1crn",
    "input_path": "/path/to/1crn.pdb",
    "pdb_path": "/path/to/prepared/1crn_prepared.pdb",
    "pdbqt_path": "/path/to/prepared/1crn.pdbqt",
    "initial_atoms": 327,
    "final_atoms": 318,
    "atoms_removed": 9,
    "conversion_method": "meeko_polymer",
    "charges": "amber",
    "ph_applied": true,
    "ph_method": "propka",
    "preparation_version": 2,
    "dropped_residues": [],
    "dropped_residue_ids": [],
    "renumbered_residues": {},
    "warnings": [],
    "checksum": "a1b2c3d4e5f6..."
}
```

The three atom counts have no arithmetic relation to each other: the pipeline removes
residues, adds hydrogens, and then merges the non-polar ones into their carbons.

### Batch Result

```json
{
    "status": "ok",
    "preparation_version": 2,
    "total": 3,
    "successful": 3,
    "failed": 0,
    "prepared_proteins": [
        { "id": "1crn", ... },
        { "id": "3hb5", ... },
        { "id": "4ek3", ... }
    ],
    "errors": []
}
```

## Conversion Methods

The result's `conversion_method` says which of these produced a given receptor.

### Meeko `Polymer` (default)
- **Purpose**: a receptor whose atom types and charges a Vina-family engine can trust
- **Method**: `pdb2pqr --ff=AMBER --titration-state-method=propka --with-ph=<ph>` writes a
  protonated PQR, which `Polymer.from_pqr_string` reads against Meeko's residue templates;
  `PDBQTWriterLegacy` exports the PDBQT and `Polymer.to_pdb` the matching all-hydrogen PDB
- **Features**:
  - Real AutoDock atom types, including aromatic `A` and the `N`/`NA` distinction
  - Real AMBER partial charges, per atom
  - `ph` really applied, by residue-specific pKa prediction
  - Non-polar hydrogens merged into their carbons, as Vina expects
- **Strict**: a residue Meeko has no template for is a named failure, not a silent drop
- **Reports**: `charges: "amber"`, `ph_applied: true`, `ph_method: "propka"`

### Manual Rigid Receptor (labelled fallback)
- **Purpose**: still return something when the path above cannot run
- **Method**: Parses PDB ATOM lines and converts to PDBQT format
- **Limitations**, which the result declares rather than hides:
  - Maps elements to AutoDock atom types by element alone (H→HD, C→C, N→NA, O→OA, S→SA),
    so it cannot distinguish an aromatic carbon or an accepting nitrogen
  - Writes zero charges
  - `ph` is not applied
- **Reports**: `charges: "none"`, `ph_applied: false`, `ph_method: null`, a
  `fallback_reason`, and it makes the batch `status: "partial"`
- **Compatibility**: Works with Moldina (this platform's engine), AutoDock Vina, and AutoDock

### Alternative: OpenBabel (Not Recommended)
- **Not used**: OpenBabel can convert PDB to PDBQT, but it creates non-standard PDBQT with UNL
  residues and formatting problems
- **Status**: the receptor path has no OpenBabel code, and the protein-preparer image does not
  install it (only the ligand preparer's `obabel` fallback uses it)

**Note**: Meeko's ligand path (`MoleculePreparation`) handles flexible molecules with
rotatable bonds and is used by the Ligand Preparer service; the receptor path above uses
Meeko's separate `Polymer` API, which is built for macromolecules.

## MCP Server Usage

Start the MCP server (it reads the shared secret from the environment):

```bash
export MCP_SHARED_SECRET=<the value in .env>     # Windows: $env:MCP_SHARED_SECRET = "..."
python -m services.protein_preparer.server --port 8003
```

### MCP Tool: prepare_proteins

**Parameters:**
```json
{
    "protein_paths": ["/app/orchestrator_output/my_job/1crn.pdb", "/app/orchestrator_output/my_job/3hb5.pdb"],
    "output_dir": "/app/orchestrator_output/my_job/prepared",
    "ph": 7.4,
    "add_hydrogens": true,
    "remove_waters": true,
    "remove_heteroatoms": false,
    "keep_residues": []
}
```

**Response:**
```json
{
    "status": "ok",
    "total": 2,
    "successful": 2,
    "failed": 0,
    "prepared_proteins": [...],
    "errors": []
}
```

## Common Workflows

### 1. Basic Receptor Preparation
```python
# Standard preparation for docking: waters removed, protonated at pH 7.4
result = preparer.prepare_protein_file(
    protein_path="receptor.pdb",
    output_path="receptor.pdbqt",
)
assert result["conversion_method"] == "meeko_polymer", result.get("fallback_reason")
```

### 2. A Different pH
```python
# PROPKA predicts each titratable residue's state at this pH
result = preparer.prepare_protein_file("receptor.pdb", "receptor_ph5.pdbqt", ph=5.0)
```

### 3. High-Throughput Preparation
```python
import glob

# Find all PDB files
pdb_files = glob.glob("./downloaded/*.pdb")

# Prepare all at once
result = preparer.prepare_proteins(
    protein_paths=pdb_files,
    output_dir="./prepared_proteins",
    remove_waters=True
)

print(f"Prepared {result['successful']} proteins, status {result['status']}")
```

## Troubleshooting

### Issue: "Unsupported file format"
**Problem**: File is neither PDB nor mmCIF
**Solution**: Use a `.pdb`, `.cif` or `.mmcif` file. Download from RCSB PDB, or convert other formats (e.g. with OpenBabel).

### Issue: "Failed to read mmCIF"
**Problem**: gemmi couldn't parse the `.cif` file
**Solution**: Check it is a coordinate mmCIF (an `_atom_site` table), not a ligand definition or a truncated download.

### Issue: "Failed to read protein from …"
**Problem**: The PDB file is empty, invalid or has no models
**Solution**: Verify the file has ATOM or HETATM records. Check it wasn't truncated during download.

### Issue: "Meeko could not build a receptor Polymer: …"
**Problem**: Meeko could not template the residues (often a protein left with only
water or heteroatoms, or a non-standard residue)
**Solution**: Check the `remove_heteroatoms` setting. Verify the input is a protein, not a ligand.

### Issue: `add_hydrogens=False` had no effect
**Problem**: The receptor path protonates at `ph` with pdb2pqr whatever `add_hydrogens` says
**What you see**: a warning saying `add_hydrogens=false was not honoured`

### Issue: Conversion method "manual_rigid" used
**Problem**: The trustworthy path (pdb2pqr + Meeko `Polymer`) failed, and the labelled
fallback ran instead: element-only atom types, zero charges, no applied pH
**What to do**: read `fallback_reason`. The batch is `partial`, and affinities against
this receptor are indicative only. Common causes are a residue Meeko has no template for,
or a structure pdb2pqr refuses (missing backbone atoms, an unusual residue name)

## Best Practices

1. **Always remove waters** unless specifically needed
2. **Check `dropped_residues`**: a cofactor or ion in the binding site is not in the receptor
3. **Use pH 7.4** for physiological conditions, or the pH the experiment ran at. A Comparison
   (GUI or CLI) warns when its runs applied different pH values to the receptor
4. **Verify output** visually in PyMOL before docking
5. **Check `conversion_method`**: `meeko_polymer` is the trustworthy path; `manual_rigid` is
   the labelled fallback (see Troubleshooting)
6. **Batch process** multiple proteins for efficiency

## Technical Details

### Protonation and charges (`meeko_polymer`)
- pdb2pqr with the AMBER force field protonates the structure; PROPKA predicts each
  titratable residue's pKa from its local environment at the requested `ph`
- Each atom carries its AMBER partial charge (`charges: "amber"`)
- Meeko's `Polymer` assigns AutoDock atom types against its residue templates (aromatic `A`,
  the `N`/`NA` distinction) and merges non-polar hydrogens into their carbons

### The fallback (`manual_rigid`)
- RDKit reads the structure and adds hydrogens without regard to pH
- Atom types are mapped by element alone (H→HD, C→C, N→NA, O→OA, S→SA)
- Every charge is zero (`charges: "none"`), and `ph_applied` is false
- With `remove_heteroatoms=true` it removes every `HETATM` residue not in `keep_residues`, and
  `dropped_residues` names them; with the default it keeps them

### Water Removal
- Residues `HOH`, `WAT`, `H2O` and `DOD` are water
- Removed by default (pdb2pqr's `--drop-water`); kept with `remove_waters=false`

## Dependencies

The protein-preparer image installs them from the hashed lock
`requirements/protein-preparer.txt` (on top of `requirements/base.txt`):
- `pdb2pqr` and `propka` -- protonation at `ph`, AMBER charges
- `meeko` -- the receptor `Polymer`, its atom types and the PDBQT writer
- `rdkit` -- the fallback writer's structure handling
- `gemmi` -- reads mmCIF input

Install them outside the image with the locks, as [install.md](install.md) shows:
```bash
pip install --require-hashes -r requirements/base.txt -r requirements/protein-preparer.txt
```

## See Also

- [Ligand Preparation](LIGAND_PREPARATION.md) - Prepare small molecules (uses Meeko)
- [API Documentation](API.md) - Complete API reference
- [Docking Parameters](DOCKING_PARAMETERS.md) - Full parameter reference across all stages
- [Quick Start](../QUICK_START.md) - Getting started guide
