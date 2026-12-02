"""Regenerate the Stage 3 golden set from the committed real input.

Run inside mcp-ligand-preparer with /workspace the repo and /golden writable.

Unlike Stage 2's receptor golden, this set is **invariant-based** and holds no PDBQT: the
ligand pipeline runs an MMFF geometry optimisation whose last floating-point digits are not
a promise this stage makes. What is recorded is what decides docking -- the atom-type
histogram, `TORSDOF`, the metal's type and the applied repairs -- at both pH values the
stage's exit criterion pins.
"""
import collections
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "/workspace")

from services.ligand_preparer import LigandPreparer, _tool_versions  # noqa: E402

GOLDEN = Path("/golden")
SOURCE = Path("/workspace/tests/golden/3/HEM_ideal.sdf")
#: The two states the exit criterion pins: the default pH, and the acidic one where haem's
#: two propionic acid groups keep their hydroxyl hydrogens.
CASES = {"default_ph_7.4": {}, "ph_2.0": {"ph": 2.0}}


def measured(**kwargs) -> dict:
    work = Path(tempfile.mkdtemp(prefix="golden3_"))
    result = LigandPreparer().prepare_ligands([str(SOURCE)], str(work), **kwargs)
    assert result["status"] == "ok", result
    entry = result["prepared_ligands"][0]

    text = Path(entry["pdbqt_path"]).read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if line.startswith(("ATOM", "HETATM"))]
    torsdof = next(
        (int(line.split()[1]) for line in text.splitlines() if line.startswith("TORSDOF")),
        None,
    )
    return {
        "atoms": len(lines),
        "atom_types": dict(sorted(collections.Counter(
            line[77:].strip() for line in lines
        ).items())),
        "torsdof": torsdof,
        "rotatable_bonds": entry["rotatable_bonds"],
        "conversion_method": entry["conversion_method"],
        "charges": entry["charges"],
        "ph_applied": entry["ph_applied"],
        "ph_method": entry["ph_method"],
        "repairs": entry["repairs"],
        "warnings": entry["warnings"],
        "preparation_version": entry["preparation_version"],
    }


summary = {name: measured(**kwargs) for name, kwargs in CASES.items()}
versions = _tool_versions()

(GOLDEN / "versions.json").write_text(
    json.dumps(versions, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
)
(GOLDEN / "summary.json").write_text(
    json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
)
print(json.dumps({"versions": versions, "summary": summary}, indent=2, sort_keys=True))
