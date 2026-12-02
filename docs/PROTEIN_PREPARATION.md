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
    same way as a `.pdb`, so waters, heteroatoms and `keep_residues` work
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

### Keeping Specific Residues

```python
# Keep important cofactors/ligands while removing waters
result = preparer.prepare_protein_file(
    protein_path="protein_with_heme.pdb",
    output_path="prepared.pdbqt",
    remove_waters=True,
    remove_heteroatoms=True,
    keep_residues=['HEM', 'NAD', 'FAD']  # Keep heme and cofactors
)
```

## Parameters

Two Python entry points share the same parameter names — the difference is
single-file vs. batch:

- `prepare_protein_file(protein_path, output_path, ph=7.4, add_hydrogens=True, remove_waters=True, remove_heteroatoms=False, keep_residues=None)`
- `prepare_proteins(protein_paths, output_dir, ...)` — same optional
  parameters, but takes a list of input paths and an output directory
  instead of one input/output path pair (this is what the `prepare_proteins`
  MCP tool wraps — see [API.md](API.md#3-protein-preparer-service))

For what each parameter means, its valid range, and how it affects docking,
see [DOCKING_PARAMETERS.md § Stage 3: Protein Preparation](DOCKING_PARAMETERS.md#stage-3-protein-preparation)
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
- **Available but not used**: OpenBabel can convert PDB to PDBQT
- **Issues**: Creates non-standard PDBQT with UNL residues and formatting problems
- **Status**: Code exists but is not reached by the receptor path

**Note**: Meeko's ligand path (`MoleculePreparation`) handles flexible molecules with
rotatable bonds and is used by the Ligand Preparer service; the receptor path above uses
Meeko's separate `Polymer` API, which is built for macromolecules.

## MCP Server Usage

Start the MCP server:

```bash
python -m services.protein_preparer.server --port 8003
```

### MCP Tool: prepare_proteins

**Parameters:**
```json
{
    "protein_paths": ["1crn.pdb", "3hb5.pdb"],
    "output_dir": "./prepared",
    "ph": 7.4,
    "add_hydrogens": true,
    "remove_waters": true,
    "remove_heteroatoms": false,
    "keep_residues": ["HEM", "NAD"]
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
# Standard preparation for docking
result = preparer.prepare_protein_file(
    protein_path="receptor.pdb",
    output_path="receptor.pdbqt",
    remove_waters=True,
    remove_heteroatoms=False  # Keep cofactors
)
```

### 2. Clean Protein Only
```python
# Remove everything except protein
result = preparer.prepare_protein_file(
    protein_path="complex.pdb",
    output_path="clean_protein.pdbqt",
    remove_waters=True,
    remove_heteroatoms=True  # Remove all non-protein
)
```

### 3. Protein with Cofactor
```python
# Keep essential cofactors
result = preparer.prepare_protein_file(
    protein_path="enzyme.pdb",
    output_path="enzyme_prepared.pdbqt",
    remove_waters=True,
    remove_heteroatoms=True,
    keep_residues=['HEM', 'NAD', 'FAD', 'MG']
)
```

### 4. High-Throughput Preparation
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

print(f"Prepared {result['successful']} proteins")
```

## Troubleshooting

### Issue: "Unsupported file format"
**Problem**: File is neither PDB nor mmCIF
**Solution**: Use a `.pdb`, `.cif` or `.mmcif` file. Download from RCSB PDB, or convert other formats (e.g. with OpenBabel).

### Issue: "Failed to read mmCIF"
**Problem**: gemmi couldn't parse the `.cif` file
**Solution**: Check it is a coordinate mmCIF (an `_atom_site` table), not a ligand definition or a truncated download.

### Issue: "No molecule found"
**Problem**: PDB file is empty or invalid
**Solution**: Verify PDB file has ATOM or HETATM records. Check file wasn't truncated during download.

### Issue: "All atoms removed"
**Problem**: Protein only had water/heteroatoms that were removed
**Solution**: Check `remove_heteroatoms` setting. Verify input is actually a protein, not a ligand.

### Issue: "Hydrogens not added"
**Problem**: `add_hydrogens=False` was set
**Solution**: Set `add_hydrogens=True` (default). Docking requires all hydrogens.

### Issue: Conversion method "manual_rigid" used
**Info**: This is the default and recommended method for rigid receptors
**No action needed**: The manual rigid converter creates clean, compatible PDBQT files

## Best Practices

1. **Always remove waters** unless specifically needed
2. **Keep cofactors** that are part of binding site
3. **Use pH 7.4** for physiological conditions
4. **Verify output** visually in PyMOL before docking
5. **Use manual_rigid** method for receptors (automatic default)
6. **Batch process** multiple proteins for efficiency

## Technical Details

### Hydrogen Addition
- Uses RDKit's `AddHs()` function
- Adds hydrogens at specified pH (default 7.4)
- Note: pH-specific protonation is approximate

### Charge Assignment (Rigid Receptors)
- Zero charges assigned to all atoms
- Rigid receptors don't require detailed charge distributions
- Docking calculations use receptor as static grid

### Atom Type Assignment
- AutoDock atom type mapping
- Based on element: H→HD, C→C, N→NA, O→OA, S→SA, etc.
- Necessary for grid calculations and force field

### Water Removal
- Identifies HOH residues
- Removes all water molecules by default
- Can be kept if needed for binding site

### Heteroatom Handling
- Heteroatoms = non-protein atoms (ligands, ions, etc.)
- `keep_residues` allows selective retention
- Common kept residues: HEM, NAD, FAD, MG, ZN

## Dependencies

Required:
- `rdkit` (2023.9.1+) - Core chemistry operations for structure manipulation
- `gemmi` (0.6.0+) - Reads mmCIF input (already required by Meeko)

Optional:
- `openbabel-wheel` (3.1.1+) - Alternative conversion (not recommended for rigid receptors)

**Note**: For ligand preparation (flexible molecules with rotatable bonds), use the Ligand Preparer service which requires `meeko`.

Install all:
```bash
pip install rdkit openbabel-wheel
```

## See Also

- [Ligand Preparation](LIGAND_PREPARATION.md) - Prepare small molecules (uses Meeko)
- [API Documentation](API.md) - Complete API reference
- [Docking Parameters](DOCKING_PARAMETERS.md) - Full parameter reference across all stages
- [Quick Start](../QUICK_START.md) - Getting started guide
