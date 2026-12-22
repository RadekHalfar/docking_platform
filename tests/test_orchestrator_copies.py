"""The orchestrator's handling of copies of a ligand: each distinct input is fetched and
prepared once, and the dock call gets one prepared path per copy."""

from services.llm_orchestrator.orchestrator import distinct_ligand_ids, prepared_per_copy


def test_distinct_ids_keep_the_first_spelling_in_first_appearance_order():
    assert distinct_ligand_ids(["HEM", "ATP", " atp ", "hem", "NAD"]) == ["HEM", "ATP", "NAD"]


def test_distinct_ids_of_a_list_without_repeats_is_the_list():
    assert distinct_ligand_ids(["ATP", "HEM"]) == ["ATP", "HEM"]


def test_each_copy_gets_the_prepared_path_of_its_input():
    entries = [
        {"input_path": "/d/ATP.sdf", "pdbqt_path": "/p/ATP.pdbqt"},
        {"input_path": "/d/HEM.sdf", "pdbqt_path": "/p/HEM.pdbqt"},
    ]

    paths = prepared_per_copy(["/d/ATP.sdf", "/d/ATP.sdf", "/d/HEM.sdf"], entries)

    assert paths == ["/p/ATP.pdbqt", "/p/ATP.pdbqt", "/p/HEM.pdbqt"]


def test_an_input_that_failed_to_prepare_has_no_copy():
    entries = [{"input_path": "/d/HEM.sdf", "pdbqt_path": "/p/HEM.pdbqt"}]

    assert prepared_per_copy(["/d/ATP.sdf", "/d/ATP.sdf", "/d/HEM.sdf"], entries) == ["/p/HEM.pdbqt"]


def test_a_multi_molecule_input_keeps_every_molecule_it_expanded_into():
    """One SDF of several molecules prepares into several entries: each is one ligand."""
    entries = [
        {"input_path": "/d/set.sdf", "pdbqt_path": "/p/a.pdbqt"},
        {"input_path": "/d/set.sdf", "pdbqt_path": "/p/b.pdbqt"},
    ]

    assert prepared_per_copy(["/d/set.sdf"], entries) == ["/p/a.pdbqt", "/p/b.pdbqt"]


def test_entries_without_an_input_path_are_kept_in_order():
    """A preparer that does not report its inputs is docked as it answered."""
    entries = [{"pdbqt_path": "/p/a.pdbqt"}, {"pdbqt_path": "/p/b.pdbqt"}, {"pdbqt_path": None}]

    assert prepared_per_copy(["/d/a.sdf", "/d/b.sdf"], entries) == ["/p/a.pdbqt", "/p/b.pdbqt"]


def test_a_co_dock_summary_names_the_assembly():
    from services.llm_orchestrator.orchestrator import dock_summary

    result = {"successful": 1, "co_dock": True, "results": [
        {"ligand_id": "complex_2xATP", "affinity_scope": "assembly", "ligand_ids": ["ATP", "ATP"]}]}

    assert dock_summary(result) == "Docking completed: 1 successful (ATP ×2, co-docked)"


def test_a_screening_summary_is_unchanged():
    from services.llm_orchestrator.orchestrator import dock_summary

    result = {"successful": 2, "results": [{"ligand_id": "ATP"}, {"ligand_id": "HEM"}]}

    assert dock_summary(result) == "Docking completed: 2 successful"


def _get_input_files(tmp_path, parameters):
    from common.tool_fake import FakeToolServices
    from services.llm_orchestrator.orchestrator import WorkflowOrchestrator

    tools = FakeToolServices({"download_structures": lambda a: {
        "protein_path": None, "ligand_paths": [], "failed_ligands": [], "status": "ok"}})
    orchestrator = WorkflowOrchestrator(output_base=str(tmp_path / "out"), tools=tools, on_message=lambda _m: None)
    result = orchestrator.execute_workflow(
        {"services": ["get_input_files"], "parameters": parameters}, job_id="job_r9")
    return result, tmp_path / "out" / "job_r9"


def test_a_local_input_of_a_kind_no_step_reads_is_refused_before_it_is_copied(tmp_path):
    """R9-1: a Redock skips the parser's file check, so Step 1 itself refuses a local protein or
    ligand file whose extension no preparer reads (a settings file, /proc/.../environ) instead of
    copying it into the Job folder, where the GUI serves every file."""
    secret = tmp_path / "settings.json"
    secret.write_text('{"api_key": "k"}', encoding="utf-8")
    protein = tmp_path / "rec.pdb"
    protein.write_text("ATOM\n", encoding="utf-8")

    as_protein, job = _get_input_files(tmp_path / "a", {"protein_file": str(secret), "ligand_ids": ["ATP"]})
    as_ligand, job_b = _get_input_files(tmp_path / "b", {"protein_file": str(protein), "ligand_files": [str(secret)]})

    for result, folder in ((as_protein, job), (as_ligand, job_b)):
        assert result["status"] == "failed"
        assert "settings.json" in " ".join(map(str, result["errors"]))
        assert not list(folder.rglob("settings.json"))


def test_a_job_log_line_that_cannot_be_written_does_not_lose_the_run(tmp_path, monkeypatch):
    """R9-16: job.log is a log. A failed append ("Workflow finished", after every Step ran) used to
    escape execute_workflow before the results were merged, losing the run's work."""
    import services.llm_orchestrator.orchestrator as orchestrator_module

    real_append = orchestrator_module.append_job_log

    def append(job_dir, level, message):
        if message.startswith(("Workflow finished", "get_input_files completed")):
            raise TimeoutError("job.log lock busy")
        return real_append(job_dir, level, message)

    monkeypatch.setattr(orchestrator_module, "append_job_log", append)
    protein = tmp_path / "out" / "uploads" / "rec.pdb"
    protein.parent.mkdir(parents=True)
    protein.write_text("ATOM\n", encoding="utf-8")

    result, job = _get_input_files(tmp_path, {"protein_file": str(protein)})

    assert result["status"] == "completed", result["errors"]
    assert (job / "workflow_results.json").is_file()
