"""Stand-ins for what the four services reach outside themselves, so their real servers and
handlers run on the host: RCSB's HTTP API, the RDKit/Meeko/pdb2pqr chemistry and the Moldina
binary.

Each stand-in replaces the outermost step only: the HTTP client, the preparers' chemistry methods,
the runner's process step. Everything between the envelope and that step is the real code, so a
reply built here has the real shape and carries the real bookkeeping (paths, counts, statuses,
metadata files). `tests.harness.stubbed_tool_server` builds the servers from `collaborators()`.

The stand-in world: protein `1HSG` (served from `fixtures/mini_protein.pdb`), ligand `MK1`
(served from `fixtures/benzene.sdf`), a search that finds MK1 for "indinavir" and nothing for
anything else, and a 404 for every other identifier.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

FIXTURES = Path(__file__).resolve().parent / "fixtures"

#: Identifier -> fixture served for it.
STRUCTURES = {"1HSG.pdb": "mini_protein.pdb", "MK1_ideal.sdf": "benzene.sdf",
              "A1I98_ideal.sdf": "benzene.sdf"}
#: Search text (lower case) -> component ids found.
SEARCHES = {"indinavir": ["MK1"], "taxol": ["MK1"]}

#: The ligand pH method the results name (`services.ligand_preparer.chemistry.PH_METHOD`, whose
#: module needs dimorphite-dl, which the host does not have).
PH_METHOD = "dimorphite-dl"

#: What the stand-in Moldina prints: two modes, best first.
MODE_TABLE = (
    "mode |   affinity | dist from best mode\n"
    "     | (kcal/mol) | rmsd l.b.| rmsd u.b.\n"
    "-----+------------+----------+----------\n"
    "   1       -9.100          0          0\n"
    "   2       -8.400      1.912      3.207\n"
)


# --- RCSB ---------------------------------------------------------------------------------------

def _response(url: str, status: int, content: bytes, reason: str = "OK") -> requests.Response:
    response = requests.Response()
    response.status_code, response._content, response.url, response.reason = status, content, url, reason
    return response


class RcsbHttp:
    """A `requests`-shaped client for RCSB's file and search endpoints."""

    def get(self, url: str, timeout: Optional[float] = None) -> requests.Response:
        fixture = STRUCTURES.get(url.rsplit("/", 1)[-1])
        if fixture is None:
            return _response(url, 404, b"Not Found", "Not Found")
        return _response(url, 200, (FIXTURES / fixture).read_bytes())

    def post(self, url: str, json: Optional[dict] = None, timeout: Optional[float] = None) -> requests.Response:
        text = str(((json or {}).get("query") or {}).get("parameters", {}).get("value", "")).lower()
        found = SEARCHES.get(text, [])
        if not found:
            return _response(url, 204, b"", "No Content")
        hits = [{"identifier": identifier, "score": 1.0} for identifier in found]
        return _response(url, 200, _dumps({"result_set": hits}))


def _dumps(document: Any) -> bytes:
    return json.dumps(document).encode()


# --- Chemistry ----------------------------------------------------------------------------------

class StubMol:
    """One SDF record, standing in for an RDKit molecule."""

    def __init__(self, name: str, atoms: List[Tuple[str, float, float, float]]):
        self.name, self.atoms = name, atoms

    def HasProp(self, key: str) -> bool:  # noqa: N802  (RDKit's name)
        return key == "_Name" and bool(self.name)

    def GetProp(self, key: str) -> str:  # noqa: N802
        return self.name


def _sdf_records(path: str) -> List[Optional[StubMol]]:
    """One entry per `$$$$`-delimited record, `None` where the record cannot be read -- the
    same list RDKit's `SDMolSupplier` yields."""
    mols: List[Optional[StubMol]] = []
    for block in Path(path).read_text(encoding="utf-8").split("$$$$"):
        lines = block.strip("\n").splitlines()
        if len(lines) < 4:
            continue
        try:
            count = int(lines[3][:3])
            atoms = []
            for line in lines[4:4 + count]:
                x, y, z, element = line.split()[:4]
                atoms.append((element, float(x), float(y), float(z)))
            if len(atoms) != count:
                raise ValueError(f"{len(atoms)} atom lines for a counts line of {count}")
        except (IndexError, ValueError):
            mols.append(None)
            continue
        mols.append(StubMol(lines[0].strip(), atoms))
    return mols


def _atom_line(record: str, index: int, element: str, x: float, y: float, z: float, tail: str = "") -> str:
    return f"{record:<6}{index:>5} {element:<4} UNL     1    {x:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00{tail}"


def _write(path: str, text: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8", newline="\n")


def stub_ligand_preparer(cache_dir: str) -> Any:
    """A `LigandPreparer` whose reading, protonation, PDB writing, Meeko conversion and pose
    conversion are stand-ins; its batch logic, naming, checksums and metadata are the real ones."""
    from services.ligand_preparer import CHARGE_METHOD, LigandPreparer

    class StubLigandPreparer(LigandPreparer):
        def __init__(self, cache_dir: Optional[str] = None):
            self.cache_dir = cache_dir
            #: The `modes` list each pose conversion was handed, in call order.
            self.tagged_modes: List[List[Dict[str, Any]]] = []

        def _read_sdf_records(self, file_path: str) -> List[Any]:
            # The real reader's guard: a file no record of which reads is a typed failure
            # naming the file, and nothing else about the records is decided here.
            from services.ligand_preparer import LigandPreparationError

            mols = _sdf_records(file_path)
            if not any(mol is not None for mol in mols):
                raise LigandPreparationError(f"No valid molecules in {file_path}", "rdkit")
            return mols

        def read_ligand(self, file_path: str) -> Any:
            return next(mol for mol in _sdf_records(file_path) if mol is not None)

        def _prepare_molecule_reported(self, mol, ph, add_hydrogens, generate_3d, optimize):
            return mol, {"repairs": [], "ph_applied": bool(add_hydrogens),
                         "ph_method": PH_METHOD if add_hydrogens else None, "warnings": []}

        def save_as_pdb(self, mol: Any, output_path: str) -> str:
            lines = [_atom_line("HETATM", i, e, x, y, z) for i, (e, x, y, z) in enumerate(mol.atoms, 1)]
            _write(output_path, "\n".join(lines + ["END", ""]))
            return output_path

        def convert_to_pdbqt_meeko(self, pdb_path: str, output_path: str) -> Dict[str, Any]:
            atoms = [line for line in Path(pdb_path).read_text().splitlines() if line.startswith("HETATM")]
            body = [f"{line[:66]}    +0.000 {line[12:14].strip() or 'C':<2}" for line in atoms]
            _write(output_path, "\n".join(["ROOT", *body, "ENDROOT", "TORSDOF 0", ""]))
            return {"method": "meeko", "rotatable_bonds": 0, "charges": CHARGE_METHOD, "warnings": []}

        def _write_poses_meeko(self, pose_pdbqt_path: str, modes: List[Dict[str, Any]],
                               output_paths: Dict[str, str]) -> str:
            self.tagged_modes.append(modes)
            for fmt, path in output_paths.items():
                _write(path, f"{fmt} poses of {Path(pose_pdbqt_path).name}: {len(modes)}\n")
            return "meeko"

    return StubLigandPreparer(cache_dir)


def stub_protein_preparer(cache_dir: str) -> Any:
    """A `ProteinPreparer` whose pdb2pqr/Meeko step is a stand-in; reading, naming, counting,
    checksums and the batch result are the real ones."""
    from services.protein_preparer import METHOD_POLYMER, ProteinPreparer
    from services.protein_preparer.receptor import CHARGE_METHOD_NAME, PH_METHOD_NAME

    class StubProteinPreparer(ProteinPreparer):
        def __init__(self, cache_dir: Optional[str] = None):
            self.cache_dir = cache_dir
            self.last_read_warnings = []

        def _prepare_through_polymer(self, source_text, entry, *, ph, add_hydrogens, remove_waters,
                                     remove_heteroatoms, keep_residues, warnings) -> None:
            atoms = [line for line in source_text.splitlines() if line.startswith("ATOM")]
            _write(entry["pdb_path"], "\n".join(atoms + ["END", ""]))
            _write(entry["pdbqt_path"], "\n".join(f"{line[:66]}    +0.000 {line[77:78] or 'C'}"
                                                  for line in atoms) + "\n")
            entry.update(conversion_method=METHOD_POLYMER, charges=CHARGE_METHOD_NAME, ph_applied=True,
                         ph_method=PH_METHOD_NAME, dropped_residues=[])

    return StubProteinPreparer(cache_dir)


# --- Moldina ------------------------------------------------------------------------------------

#: The `REMARK VINA RESULT` scores of the stand-in's two default poses.
_DEFAULT_POSE_SCORES = ("-9.100 0.000 0.000", "-8.400 1.912 3.207")


def _pose_scores(poses: Optional[int]) -> Tuple[str, ...]:
    if poses is None:
        return _DEFAULT_POSE_SCORES
    return tuple(f"{-9.0 + 0.1 * n:.3f} {n:.3f} {2 * n:.3f}" for n in range(poses))


def stub_moldina_runner_writing_nothing(cache_dir: str, *, stdout: str = "", stderr: str = "") -> Any:
    """A `MoldinaRunner` whose process step exits 0 printing *stdout* and *stderr* and writes no
    pose file at all, as a Moldina run that finds nothing to write does."""
    runner = stub_moldina_runner(cache_dir, stdout=stdout, stderr=stderr)

    def _run_process(cmd: List[str], stop_check: Callable[[], bool]) -> Any:
        from services.moldina_runner import _ProcessResult

        return _ProcessResult(0, stdout, stderr)

    runner._run_process = _run_process  # type: ignore[method-assign]
    return runner


def stub_moldina_runner(cache_dir: str, *, stdout: str = MODE_TABLE, stderr: str = "",
                        poses: Optional[int] = None) -> Any:
    """A `MoldinaRunner` whose process step exits 0 printing *stdout* and *stderr* and writes
    *poses* poses (default: two, matching `MODE_TABLE`), each a `MODEL` holding the ligand file's
    text, instead of running the binary; command building, run files, progress, the log and the
    result are the real ones."""
    from common.config import ServerSettings
    from services.moldina_runner import MoldinaRunner, _ProcessResult

    scores = _pose_scores(poses)

    class StubMoldinaRunner(MoldinaRunner):
        def __init__(self, cache_dir: str):
            self.cache_dir = Path(cache_dir)
            self.is_windows = False
            self.wsl_distro = ""
            self.moldina_path = "moldina"
            # The real runner reads its settings to bound a co-dock, so the stub carries the
            # defaults rather than leaving `run_docking(co_dock=True)` to raise.
            self._settings = ServerSettings()

        def _run_process(self, cmd: List[str], stop_check: Callable[[], bool]) -> Any:
            out = cmd[cmd.index("--out") + 1]
            ligand = Path(cmd[cmd.index("--ligand") + 1]).read_text(encoding="utf-8")
            _write(out, "".join(f"MODEL {n}\nREMARK VINA RESULT: {a}\n{ligand}ENDMDL\n"
                                for n, a in enumerate(scores, 1)))
            return _ProcessResult(0, stdout, stderr)

    os.makedirs(cache_dir, exist_ok=True)
    return StubMoldinaRunner(cache_dir)


# --- Per service --------------------------------------------------------------------------------

def _downloader(cache_dir: str) -> Any:
    from services.rcsb_downloader import RCSBDownloader

    return RCSBDownloader(cache_dir=cache_dir, http=RcsbHttp())


#: Service name -> (server keyword, factory of the stand-in from a cache folder).
_COLLABORATORS: Dict[str, Tuple[str, Callable[[str], Any]]] = {
    "rcsb_downloader": ("downloader", _downloader),
    "ligand_preparer": ("preparer", stub_ligand_preparer),
    "protein_preparer": ("preparer", stub_protein_preparer),
    "moldina_runner": ("runner", stub_moldina_runner),
}


def collaborators(service: str, root: Path) -> Dict[str, Any]:
    """The keyword argument that gives *service*'s server its stand-in, caching under *root*."""
    keyword, factory = _COLLABORATORS[service]
    return {keyword: factory(str(Path(root) / "stub-cache"))}
