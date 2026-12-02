"""Regenerate the Stage 2 golden set from the committed real input.

Run inside mcp-protein-preparer with /workspace the repo and /golden writable.
"""
import collections
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "/workspace")

from services.protein_preparer import ProteinPreparer  # noqa: E402
from services.protein_preparer.receptor import tool_versions  # noqa: E402

GOLDEN = Path("/golden")
SOURCE = Path("/workspace/tests/golden/2/6LU7.cif")

work = Path(tempfile.mkdtemp(prefix="golden_"))
result = ProteinPreparer().prepare_proteins([str(SOURCE)], str(work))
assert result["status"] == "ok", result
entry = result["prepared_proteins"][0]

receptor = Path(entry["pdbqt_path"]).read_text(encoding="utf-8")
lines = [line for line in receptor.splitlines() if line.startswith(("ATOM", "HETATM"))]
types = collections.Counter(line[77:].strip() for line in lines)
charges = [float(line[70:76]) for line in lines]

shutil.copyfile(entry["pdbqt_path"], GOLDEN / "6LU7.receptor.pdbqt")

versions = tool_versions()
(GOLDEN / "versions.json").write_text(
    json.dumps(versions, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
)

summary = {
    "atoms": len(lines),
    "atom_types": dict(sorted(types.items())),
    "distinct_charges": len(set(charges)),
    "charge_min": round(min(charges), 3),
    "charge_max": round(max(charges), 3),
    "bytes": len(receptor.encode("utf-8")),
    "conversion_method": entry["conversion_method"],
    "charges": entry["charges"],
    "ph_applied": entry["ph_applied"],
    "ph_method": entry["ph_method"],
    "preparation_version": entry["preparation_version"],
    "dropped_residues": entry["dropped_residues"],
    "initial_atoms": entry["initial_atoms"],
    "final_atoms": entry["final_atoms"],
    "atoms_removed": entry["atoms_removed"],
}
(GOLDEN / "summary.json").write_text(
    json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
)
print(json.dumps({"versions": versions, "summary": summary}, indent=2, sort_keys=True))
