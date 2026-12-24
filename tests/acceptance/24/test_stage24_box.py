"""Stage 24, EC2: `run_docking` refuses a box that holds no receptor atom, before it writes
anything (`.scratch/r3-findings/issues/02`: such a dock reported success with affinity 0.000).

Host tier, through the real `moldina-runner` server around the stand-in binary
(`harness.stubbed_tool_server`), so the refusal is read where a caller reads it: the JSON-RPC
reply and the files in `output_dir`.

    python3 -m pytest tests/acceptance/24/test_stage24_box.py -p no:cacheprovider
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from stage24_support import call, files_under, ligand_file, post

from tests import harness

pytestmark = pytest.mark.acceptance

#: Where the receptor's atoms are, and a box that holds them.
ATOMS = [(10.0, 10.0, 10.0), (12.0, 11.0, 9.5)]
INSIDE = {"center": [11.0, 10.5, 10.0], "box_size": [20.0, 20.0, 20.0]}
#: 60 Å away, as the stage's real-data example words it.
OUTSIDE = {"center": [70.0, 70.0, 70.0], "box_size": [20.0, 20.0, 20.0]}


@pytest.fixture
def root(tmp_path):
    return tmp_path / "moldina_runner"


@pytest.fixture
def client(root):
    return harness.stubbed_tool_server("moldina_runner", root).app.test_client()


def _receptor(root, coords=ATOMS):
    return harness.receptor_with_atoms_at(root / "prepared" / "receptor.pdbqt", coords)


def _arguments(root, box, receptor=None):
    return {"receptor_path": (receptor or _receptor(root)).pdbqt,
            "ligand_paths": [str(ligand_file(root / "prepared"))],
            "output_dir": str(root / "docking_results"), **box}


def test_a_box_with_no_receptor_atom_is_refused_before_anything_is_written(client, root):
    """EC2: "`run_docking` refuses a request whose box contains no ATOM of the receptor:
    `-32000`, a message naming the box and the receptor, and nothing written into `output_dir`
    (no pose, no run file)."""
    status, body = post(client, call("run_docking", _arguments(root, OUTSIDE)))

    assert status == 200
    assert body["error"]["code"] == -32000, body
    message = body["error"]["message"]
    assert "70" in message and "receptor" in message.lower(), message
    assert files_under(root / "docking_results") == []


def test_a_box_holding_one_receptor_atom_docks_as_before(client, root):
    """EC2: "A box that holds at least one receptor atom docks as before." The stand-in binary
    prints the two-mode table, so the result is the one every earlier stage reads."""
    status, body = post(client, call("run_docking", _arguments(root, INSIDE)))

    assert status == 200 and "error" not in body, body
    result = body["result"]
    assert result["status"] == "ok" and result["successful"] == 1
    assert result["results"][0]["best_affinity"] == -9.1
    assert "LIG_out.pdbqt" in files_under(root / "docking_results")


def test_the_receptors_atoms_come_from_the_prepared_pdb_beside_it(client, root, tmp_path):
    """EC2: "The receptor is read from the prepared `<base>_prepared.pdb` beside
    `receptor_path`". The PDBQT here holds atoms far from the box and the PDB holds atoms
    inside it, so only the PDB can make this call dock."""
    receptor = _receptor(root, [(70.0, 70.0, 70.0)])
    near = harness.receptor_with_atoms_at(tmp_path / "near" / "receptor.pdbqt", ATOMS)
    shutil.copyfile(near.pdb, receptor.pdb)

    status, body = post(client, call("run_docking", _arguments(root, INSIDE, receptor=receptor)))

    assert status == 200 and "error" not in body, body
    assert body["result"]["successful"] == 1


def test_without_a_prepared_pdb_the_pdbqt_itself_decides(client, root):
    """EC2: "or from the PDBQT itself when there is none" — both ways round, so the fallback
    is a real check of the box and not a pass."""
    receptor = _receptor(root)
    Path(receptor.pdb).unlink()

    refused = post(client, call("run_docking", _arguments(root, OUTSIDE, receptor=receptor)))[1]
    docked = post(client, call("run_docking", _arguments(root, INSIDE, receptor=receptor)))[1]

    assert refused["error"]["code"] == -32000, refused
    assert "error" not in docked, docked
    assert docked["result"]["successful"] == 1


def test_the_refusal_names_the_receptor_file_and_the_box_it_was_given(client, root):
    """EC2: the message names "the box and the receptor", so the caller can see which of the
    two is wrong."""
    arguments = _arguments(root, OUTSIDE)

    body = post(client, call("run_docking", arguments))[1]

    message = body["error"]["message"]
    assert "receptor.pdbqt" in message, message
    assert "70" in message and "20" in message, message


def test_a_refused_box_leaves_the_work_folder_exactly_as_it_found_it(client, root):
    """EC2: "nothing written into `output_dir` (no pose, no run file)" — the per-run files
    (`center_<run_id>.txt`, `parameters_<run_id>.txt`, `docking_progress_<run_id>.json`)
    included."""
    arguments = _arguments(root, OUTSIDE)
    before = files_under(root)

    post(client, call("run_docking", arguments))

    assert files_under(root) == before
    assert "docking_results" not in "".join(files_under(root))


def test_a_box_touching_one_atom_at_its_face_still_docks(client, root):
    """The edge of EC2's rule: an atom exactly on the box's boundary counts as inside, so the
    refusal cannot swallow a box drawn around the crystal ligand's own atoms (the redocking
    gate is the guard on this)."""
    receptor = _receptor(root, [(0.0, 0.0, 0.0)])
    box = {"center": [10.0, 0.0, 0.0], "box_size": [20.0, 20.0, 20.0]}

    status, body = post(client, call("run_docking", _arguments(root, box, receptor=receptor)))

    assert status == 200 and "error" not in body, body
    assert body["result"]["successful"] == 1
