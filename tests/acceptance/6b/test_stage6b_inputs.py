"""Stage 6b, inputs (R0-22): EC1, EC2, EC3.

Hermetic: `execute_workflow` against the fake tool services of `stage6b_support`, plus the
pure `allocate_ligand_inputs`.

Local input files live in the upload folder under the output base (`stage6b_support.uploads`),
inside the allowed roots (amended 2026-12-22, R9-1: local files are confined like a Ligand folder;
see `test_stage6b_input_roots.py`). The allocator checks only name paths; they read no file.

    python3 -m pytest tests/acceptance/6b/test_stage6b_inputs.py -p no:cacheprovider
"""

from __future__ import annotations

from pathlib import Path

import pytest
from stage6b_support import BOX, job_dir, read, run_workflow, same_path, uploads

pytestmark = pytest.mark.acceptance


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _stems(paths):
    return [Path(p).stem for p in paths]


# ---------------------------------------------------------------------------
# EC1 — a local ligand and a downloaded one sharing a stem both reach the dock
# ---------------------------------------------------------------------------

def test_a_local_and_a_downloaded_atp_both_reach_the_dock_distinctly(tmp_path):
    """EC1: "A local `ATP.sdf` and a downloaded ATP both reach the dock distinctly: the downloaded
    one keeps the ligand id `ATP`, the local one is docked as `ATP__2`, and the Step's message
    names the rename." """
    local = _write(uploads(tmp_path) / "mine" / "ATP.sdf", "LOCAL ATP\n")
    params = {"protein_id": "6lu7", "ligand_ids": ["ATP"], "ligand_files": [str(local)], **BOX}

    results, fake, messages, _ = run_workflow(tmp_path, params)

    assert results["status"] == "completed", results["errors"]
    dock = fake.call("run_docking")
    by_stem = {Path(p).stem: content for p, content in dock["inputs"].items()}
    assert sorted(_stems(dock["arguments"]["ligand_paths"])) == ["ATP", "ATP__2"], dock["arguments"]
    assert "DOWNLOADED LIGAND ATP" in by_stem["ATP"], by_stem
    assert "LOCAL ATP" in by_stem["ATP__2"], by_stem
    # The downloaded file itself was not overwritten by the local copy.
    downloaded = [p for p in fake.call("prepare_ligands")["arguments"]["ligand_paths"] if Path(p).stem == "ATP"]
    assert len(downloaded) == 1 and read(downloaded[0]).startswith("DOWNLOADED LIGAND ATP")

    renames = results["results"]["get_input_files"]["input_renames"]
    assert len(renames) == 1, renames
    assert renames[0]["ligand_id"] == "ATP__2" and renames[0]["renamed_from"] == "ATP", renames
    assert same_path(renames[0]["source"], local), renames

    step1 = messages[: fake.call("prepare_ligands")["message_index"]]
    assert any("ATP__2" in m and "ATP" in m.replace("ATP__2", "") for m in step1), step1


def test_local_files_and_downloads_no_longer_share_a_folder(tmp_path):
    """EC1 via the design: RCSB downloads stay in `downloads/`, local files go to
    `local/protein/` and `local/ligands/`."""
    local_ligand = _write(uploads(tmp_path) / "mine" / "HEM.sdf", "LOCAL HEM\n")
    local_protein = _write(uploads(tmp_path) / "mine" / "rec.pdb", "LOCAL PROTEIN\n")
    params = {"protein_file": str(local_protein), "ligand_ids": ["ATP"],
              "ligand_files": [str(local_ligand)], **BOX}

    results, fake, _, _ = run_workflow(tmp_path, params, services=["get_input_files"])

    assert results["status"] == "completed", results["errors"]
    job = job_dir(tmp_path)
    assert Path(fake.call("download_structures")["arguments"]["save_dir"]).name == "downloads"
    step = results["results"]["get_input_files"]
    assert same_path(step["protein_path"], job / "local" / "protein" / "rec.pdb"), step
    paths = step["ligand_paths"]
    assert any(same_path(p, job / "local" / "ligands" / "HEM.sdf") for p in paths), paths
    assert any(same_path(p, job / "downloads" / "ATP.sdf") for p in paths), paths
    assert not (job / "downloads" / "HEM.sdf").exists()
    assert not (job / "downloads" / "rec.pdb").exists()


@pytest.mark.parametrize(
    "files",
    [
        (("a/x.sdf", "FROM A"), ("b/x.mol2", "FROM B")),
        (("a/x.sdf", "FROM A"), ("b/x.sdf", "FROM B")),
    ],
    ids=["same-stem-different-extension", "same-basename-different-folders"],
)
def test_two_local_ligands_sharing_a_stem_are_both_kept(tmp_path, files):
    """EC1: "Two local ligands from different folders sharing a stem (`a/x.sdf`, `b/x.mol2`) are
    handled the same way instead of one being refused at preparation" — the first keeps `x`,
    the second becomes `x__2`, each with its own content and extension."""
    sources = [_write(uploads(tmp_path) / "in" / rel, text + "\n") for rel, text in files]
    params = {"protein_id": "6lu7", "ligand_files": [str(p) for p in sources], **BOX}

    results, fake, _, _ = run_workflow(tmp_path, params, services=["get_input_files", "prepare_ligands"])

    assert results["status"] == "completed", results["errors"]
    sent = fake.call("prepare_ligands")["arguments"]["ligand_paths"]
    assert _stems(sent) == ["x", "x__2"], sent
    assert [Path(p).suffix for p in sent] == [Path(rel).suffix for rel, _ in files], sent
    assert [read(p).strip() for p in sent] == ["FROM A", "FROM B"]
    renames = results["results"]["get_input_files"]["input_renames"]
    assert [(r["ligand_id"], r["renamed_from"]) for r in renames] == [("x__2", "x")], renames
    assert same_path(renames[0]["source"], sources[1])


def test_a_ligand_folder_with_one_basename_in_two_subfolders_docks_both(tmp_path):
    """EC1 for the folder input: a recursive scan finding `batch_a/ATP.sdf` and `batch_b/ATP.sdf`
    no longer fails the run; both are prepared, as `ATP` and `ATP__2`."""
    # Under the output base: the orchestrator's default ligand-folder roots (stage 17).
    folder = tmp_path / "out" / "ligands"
    _write(folder / "batch_a" / "ATP.sdf", "FROM_A\n")
    _write(folder / "batch_b" / "ATP.sdf", "FROM_B\n")
    params = {"protein_id": "6lu7", "ligand_folder": str(folder), **BOX}

    results, fake, _, _ = run_workflow(tmp_path, params, services=["get_input_files", "prepare_ligands"])

    assert results["status"] == "completed", results["errors"]
    sent = fake.call("prepare_ligands")["arguments"]["ligand_paths"]
    assert sorted(_stems(sent)) == ["ATP", "ATP__2"], sent
    assert sorted(read(p).strip() for p in sent) == ["FROM_A", "FROM_B"]


def test_the_same_local_file_listed_twice_still_maps_to_one_copy(tmp_path):
    """EC1 edge (design: "The same resolved source listed twice still maps to one destination,
    as today"): no `__2` for a file that is literally the same file."""
    local = _write(uploads(tmp_path) / "mine" / "HEM.sdf", "LOCAL HEM\n")
    params = {"protein_id": "6lu7", "ligand_files": [str(local), str(local)], **BOX}

    results, _, _, _ = run_workflow(tmp_path, params, services=["get_input_files"])

    assert results["status"] == "completed", results["errors"]
    step = results["results"]["get_input_files"]
    assert {Path(p).stem for p in step["ligand_paths"]} == {"HEM"}, step["ligand_paths"]
    assert step.get("input_renames") == [], step.get("input_renames")


# ---------------------------------------------------------------------------
# EC1 — the allocator (pure)
# ---------------------------------------------------------------------------

def test_the_allocator_gives_downloads_their_stem_first_then_locals_in_order(tmp_path):
    """EC1 / design slice 1: downloaded ligands claim their stems first, then local files in
    order; a stem already claimed by a different source gets `__2`, `__3`, …"""
    from services.llm_orchestrator.orchestrator import allocate_ligand_inputs

    dest = tmp_path / "job" / "local" / "ligands"
    downloaded = ["/app/orchestrator_output/job/downloads/ATP.sdf"]
    local = [str(tmp_path / "a" / "ATP.sdf"), str(tmp_path / "b" / "ATP.mol2"), str(tmp_path / "c" / "HEM.sdf")]

    allocations = allocate_ligand_inputs(downloaded, local, dest)

    by_source = {a.source: a for a in allocations}
    first = by_source[downloaded[0]]
    assert (first.ligand_id, first.renamed_from) == ("ATP", None)
    assert Path(first.destination) == Path(downloaded[0])
    a, b, c = (next(x for x in allocations if same_path(x.source, s)) for s in local)
    assert (a.ligand_id, a.renamed_from) == ("ATP__2", "ATP")
    assert (b.ligand_id, b.renamed_from) == ("ATP__3", "ATP")
    assert (c.ligand_id, c.renamed_from) == ("HEM", None)
    assert same_path(a.destination, dest / "ATP__2.sdf")
    assert same_path(b.destination, dest / "ATP__3.mol2")
    assert same_path(c.destination, dest / "HEM.sdf")


def test_the_allocator_compares_stems_case_insensitively(tmp_path):
    """EC1: "Stems are compared case-insensitively (`ATP.sdf` and `atp.sdf` clash)" — the later
    source is suffixed; no two ids or destinations differ only by case."""
    from services.llm_orchestrator.orchestrator import allocate_ligand_inputs

    dest = tmp_path / "local" / "ligands"
    downloaded = ["/app/x/downloads/ATP.sdf"]
    local = [str(tmp_path / "a" / "atp.sdf"), str(tmp_path / "b" / "Atp.mol2")]

    allocations = allocate_ligand_inputs(downloaded, local, dest)

    first = next(a for a in allocations if a.source == downloaded[0])
    assert (first.ligand_id, first.renamed_from) == ("ATP", None)
    a, b = (next(x for x in allocations if same_path(x.source, s)) for s in local)
    assert a.ligand_id.lower() == "atp__2" and a.renamed_from is not None and a.renamed_from.lower() == "atp"
    assert b.ligand_id.lower() == "atp__3" and b.renamed_from is not None and b.renamed_from.lower() == "atp"
    folded_ids = [x.ligand_id.lower() for x in allocations]
    folded_destinations = [str(Path(x.destination)).lower() for x in allocations]
    assert len(set(folded_ids)) == 3, folded_ids
    assert len(set(folded_destinations)) == 3, folded_destinations


def test_two_local_ligands_differing_only_by_case_are_both_kept(tmp_path):
    """EC1 through the Workflow: `a/ATP.sdf` and `b/atp.sdf` reach preparation as two ligands
    whose ids differ case-insensitively, each with its own content."""
    sources = [_write(uploads(tmp_path) / "in" / "a" / "ATP.sdf", "FROM A\n"),
               _write(uploads(tmp_path) / "in" / "b" / "atp.sdf", "FROM B\n")]
    params = {"protein_id": "6lu7", "ligand_files": [str(p) for p in sources], **BOX}

    results, fake, _, _ = run_workflow(tmp_path, params, services=["get_input_files", "prepare_ligands"])

    assert results["status"] == "completed", results["errors"]
    sent = fake.call("prepare_ligands")["arguments"]["ligand_paths"]
    assert [s.lower() for s in _stems(sent)] == ["atp", "atp__2"], sent
    assert [read(p).strip() for p in sent] == ["FROM A", "FROM B"]
    renames = results["results"]["get_input_files"]["input_renames"]
    assert len(renames) == 1 and renames[0]["ligand_id"].lower() == "atp__2", renames


def test_the_allocator_never_hands_out_one_id_twice(tmp_path):
    """EC1 edge: a local file whose own stem is already `ATP__2` cannot be given the same id as
    the renamed `ATP`; every distinct source ends with a distinct id and destination."""
    from services.llm_orchestrator.orchestrator import allocate_ligand_inputs

    dest = tmp_path / "local" / "ligands"
    downloaded = ["/app/x/downloads/ATP.sdf"]
    local = [str(tmp_path / "a" / "ATP.sdf"), str(tmp_path / "b" / "ATP__2.sdf"), str(tmp_path / "c" / "ATP.sdf")]

    allocations = allocate_ligand_inputs(downloaded, local, dest)

    ids = [a.ligand_id for a in allocations]
    destinations = [str(Path(a.destination)) for a in allocations]
    assert len(set(ids)) == len(ids) == 4, ids
    assert len(set(destinations)) == 4, destinations
    assert all(Path(a.destination).stem == a.ligand_id for a in allocations), allocations


def test_the_allocator_maps_one_source_listed_twice_to_one_destination(tmp_path):
    """EC1 edge: the same resolved source twice is not a clash (relative and absolute spellings
    of one file included)."""
    from services.llm_orchestrator.orchestrator import allocate_ligand_inputs

    source = tmp_path / "a" / "HEM.sdf"
    spelled_differently = str(tmp_path / "a" / "." / "HEM.sdf")
    allocations = allocate_ligand_inputs([], [str(source), spelled_differently], tmp_path / "dest")

    assert {a.ligand_id for a in allocations} == {"HEM"}
    assert len({str(Path(a.destination)) for a in allocations}) == 1
    assert all(a.renamed_from is None for a in allocations)


# ---------------------------------------------------------------------------
# EC2 — a protein and a ligand sharing a basename or a stem
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ligand_name", ["ATP.sdf", "ATP.pdb"], ids=["same-stem", "same-basename"])
def test_a_protein_and_a_ligand_named_alike_do_not_overwrite_each_other(tmp_path, ligand_name):
    """EC2: "A protein and a ligand sharing a basename or a stem (`ATP.pdb` as protein, `ATP.sdf`
    or `ATP.pdb` as ligand) no longer collide: neither input copy nor prepared PDBQT overwrites
    the other, and the dock receives the ligand's own prepared file." """
    protein = _write(uploads(tmp_path) / "proteins" / "ATP.pdb", "PROTEIN ATOMS")
    ligand = _write(uploads(tmp_path) / "ligands" / ligand_name, "LIGAND ATOMS")
    params = {"protein_file": str(protein), "ligand_files": [str(ligand)], **BOX}

    results, fake, _, _ = run_workflow(tmp_path, params)

    assert results["status"] == "completed", results["errors"]
    protein_copy = fake.call("prepare_proteins")["arguments"]["protein_paths"][0]
    ligand_copy = fake.call("prepare_ligands")["arguments"]["ligand_paths"][0]
    assert not same_path(protein_copy, ligand_copy)
    # Read after the whole run: neither copy was replaced by the other at any point.
    assert read(protein_copy) == "PROTEIN ATOMS"
    assert read(ligand_copy) == "LIGAND ATOMS"

    dock = fake.call("run_docking")
    assert len(dock["arguments"]["ligand_paths"]) == 1
    assert not same_path(dock["arguments"]["ligand_paths"][0], dock["arguments"]["receptor_path"])
    (docked_ligand,) = dock["inputs"].values()
    assert docked_ligand.startswith("LIGAND ") and "FROM LIGAND ATOMS" in docked_ligand, docked_ligand
    assert dock["receptor"].startswith("RECEPTOR ") and "FROM PROTEIN ATOMS" in dock["receptor"], dock["receptor"]


def test_receptor_preparation_writes_beside_not_over_the_prepared_ligands(tmp_path):
    """EC2 via the design: receptor preparation writes to `prepared/receptor/`, the ligands to
    `prepared/`."""
    protein = _write(uploads(tmp_path) / "proteins" / "ATP.pdb", "PROTEIN ATOMS")
    ligand = _write(uploads(tmp_path) / "ligands" / "ATP.sdf", "LIGAND ATOMS")
    params = {"protein_file": str(protein), "ligand_files": [str(ligand)], **BOX}

    run_workflow(tmp_path, params)

    job = job_dir(tmp_path)
    assert read(job / "prepared" / "ATP.pdbqt").startswith("LIGAND ")
    assert read(job / "prepared" / "receptor" / "ATP.pdbqt").startswith("RECEPTOR ")


# ---------------------------------------------------------------------------
# EC3 — no protein fails at the first Step
# ---------------------------------------------------------------------------

def _assert_failed_at_get_input_files(results, fake, state_manager):
    assert results["status"] == "failed"
    assert any("protein_id" in e and "protein_file" in e for e in results["errors"]), results["errors"]
    assert "get_input_files" not in state_manager.checkpointed_steps, state_manager.checkpointed_steps
    assert state_manager.checkpointed_steps == []
    assert set(fake.tools_called()) <= {"download_structures"}, fake.tools_called()
    assert "get_input_files" not in results["services_executed"]


def test_a_workflow_with_no_protein_at_all_fails_at_get_input_files(tmp_path):
    """EC3: "A Workflow with neither `protein_id` nor `protein_file` … fails at `get_input_files`
    with a message naming `protein_id`/`protein_file`; no checkpoint for that Step is written, and
    no later Step runs." Design: the download is not even called."""
    params = {"ligand_ids": ["ATP"], **BOX}

    results, fake, _, state_manager = run_workflow(tmp_path, params)

    _assert_failed_at_get_input_files(results, fake, state_manager)
    assert fake.tools_called() == []


def test_a_download_that_returns_no_protein_path_fails_at_get_input_files(tmp_path):
    """EC3: "… or a download that returns no `protein_path`, fails at `get_input_files` …"."""
    params = {"protein_id": "6lu7", "ligand_ids": ["ATP"], **BOX}

    results, fake, _, state_manager = run_workflow(tmp_path, params, protein_path_missing=True)

    _assert_failed_at_get_input_files(results, fake, state_manager)
    assert fake.tools_called() == ["download_structures"]
