"""Tests for services/llm_orchestrator/job_comparator.py."""
import json

import pytest

from services.llm_orchestrator.job_comparator import compare_jobs, load_job_affinities


def _write_workflow_results(job_dir, dock_results, job_name=None, docking_algorithm=None):
    job_dir.mkdir(parents=True, exist_ok=True)
    data = {
        "job_id": job_dir.name,
        "status": "completed",
        "results": {
            "dock": {
                "results": dock_results,
            }
        },
    }
    if job_name is not None:
        data["job_name"] = job_name
    if docking_algorithm is not None:
        data["results"]["dock"]["docking_algorithm"] = docking_algorithm
    (job_dir / "workflow_results.json").write_text(json.dumps(data))


class TestLoadJobAffinities:
    def test_load_job_affinities_reads_results_json(self, tmp_path):
        job_dir = tmp_path / "job_abc"
        _write_workflow_results(
            job_dir,
            [
                {"ligand_id": "ATP", "best_affinity": -8.4},
                {"ligand_id": "HEM", "best_affinity": -7.1},
            ],
        )

        affinities = load_job_affinities(str(job_dir))

        assert affinities == {"ATP": -8.4, "HEM": -7.1}

    def test_load_job_affinities_missing_file_raises(self, tmp_path):
        job_dir = tmp_path / "no_such_job"

        with pytest.raises(FileNotFoundError):
            load_job_affinities(str(job_dir))

    def test_load_job_affinities_disambiguates_duplicate_ligand_ids(self, tmp_path):
        """Docking the same ligand_id twice in one job (e.g. 'two WWO ligands') must
        keep both results, not silently collapse to the last one."""
        job_dir = tmp_path / "job_dup"
        _write_workflow_results(
            job_dir,
            [
                {"ligand_id": "WWO", "best_affinity": -8.1},
                {"ligand_id": "WWO", "best_affinity": -7.9},
                {"ligand_id": "WWO", "best_affinity": -6.5},
            ],
        )

        affinities = load_job_affinities(str(job_dir))

        assert affinities == {"WWO": -8.1, "WWO #2": -7.9, "WWO #3": -6.5}

    def test_load_job_affinities_no_dock_results(self, tmp_path):
        job_dir = tmp_path / "job_no_dock"
        job_dir.mkdir(parents=True)
        (job_dir / "workflow_results.json").write_text(json.dumps({"results": {}}))

        affinities = load_job_affinities(str(job_dir))

        assert affinities == {}


class TestCompareJobs:
    def test_compare_two_jobs_all_ligands_present(self, tmp_path):
        job_a = tmp_path / "job_abc"
        job_b = tmp_path / "job_def"
        _write_workflow_results(job_a, [{"ligand_id": "ATP", "best_affinity": -8.4}])
        _write_workflow_results(job_b, [{"ligand_id": "ATP", "best_affinity": -7.9}])

        comparison = compare_jobs([str(job_a), str(job_b)])

        assert comparison["ligands"] == ["ATP"]
        assert comparison["jobs"] == ["job_abc", "job_def"]
        assert comparison["affinities"] == [[-8.4, -7.9]]

    def test_compare_jobs_with_missing_ligand(self, tmp_path):
        job_a = tmp_path / "job_abc"
        job_b = tmp_path / "job_def"
        _write_workflow_results(job_a, [{"ligand_id": "ATP", "best_affinity": -8.4}])
        _write_workflow_results(job_b, [{"ligand_id": "HEM", "best_affinity": -7.1}])

        comparison = compare_jobs([str(job_a), str(job_b)])

        assert comparison["ligands"] == ["ATP", "HEM"]
        assert comparison["affinities"] == [[-8.4, None], [None, -7.1]]

    def test_compare_jobs_identifies_best_per_ligand(self, tmp_path):
        job_a = tmp_path / "job_abc"
        job_b = tmp_path / "job_def"
        _write_workflow_results(job_a, [{"ligand_id": "HEM", "best_affinity": -7.1}])
        _write_workflow_results(job_b, [{"ligand_id": "HEM", "best_affinity": -8.2}])

        comparison = compare_jobs([str(job_a), str(job_b)])

        assert comparison["best_per_ligand"]["HEM"] == ("job_def", -8.2)

    def test_compare_jobs_aligns_duplicate_ligand_only_present_in_one_job(self, tmp_path):
        """job_a docks WWO twice, job_b docks WWO once: 'WWO' aligns across both,
        'WWO #2' only has a value for job_a and is N/A (None) for job_b."""
        job_a = tmp_path / "job_abc"
        job_b = tmp_path / "job_def"
        _write_workflow_results(
            job_a,
            [
                {"ligand_id": "WWO", "best_affinity": -8.1},
                {"ligand_id": "WWO", "best_affinity": -7.9},
            ],
        )
        _write_workflow_results(job_b, [{"ligand_id": "WWO", "best_affinity": -8.5}])

        comparison = compare_jobs([str(job_a), str(job_b)])

        assert comparison["ligands"] == ["WWO", "WWO #2"]
        assert comparison["affinities"] == [[-8.1, -8.5], [-7.9, None]]

    def test_compare_single_job(self, tmp_path):
        job_a = tmp_path / "job_abc"
        _write_workflow_results(job_a, [{"ligand_id": "ATP", "best_affinity": -8.4}])

        comparison = compare_jobs([str(job_a)])

        assert comparison["jobs"] == ["job_abc"]
        assert comparison["ligands"] == ["ATP"]
        assert comparison["affinities"] == [[-8.4]]

    def test_compare_jobs_empty_list_raises(self, tmp_path):
        with pytest.raises(ValueError):
            compare_jobs([])

    def test_compare_jobs_uses_job_name_when_present(self, tmp_path):
        job_a = tmp_path / "job_abc"
        job_b = tmp_path / "job_def"
        _write_workflow_results(job_a, [{"ligand_id": "ATP", "best_affinity": -8.4}], job_name="Wide box")
        _write_workflow_results(job_b, [{"ligand_id": "ATP", "best_affinity": -7.9}])

        comparison = compare_jobs([str(job_a), str(job_b)])

        assert comparison["jobs"] == ["Wide box", "job_def"]

    def test_compare_jobs_tells_apart_jobs_with_the_same_name(self, tmp_path):
        # Two sessions both named "trial" must not give the comparison
        # table two columns with one label (the GUI can't draw that).
        job_a = tmp_path / "job_abc"
        job_b = tmp_path / "job_def"
        job_c = tmp_path / "job_ghi"
        _write_workflow_results(job_a, [{"ligand_id": "ATP", "best_affinity": -8.4}], job_name="trial")
        _write_workflow_results(job_b, [{"ligand_id": "ATP", "best_affinity": -7.9}], job_name="trial")
        _write_workflow_results(job_c, [{"ligand_id": "ATP", "best_affinity": -7.0}], job_name="other")

        comparison = compare_jobs([str(job_a), str(job_b), str(job_c)])

        assert comparison["jobs"] == ["trial (job_abc)", "trial (job_def)", "other"]
        assert comparison["best_per_ligand"]["ATP"] == ("trial (job_abc)", -8.4)

    def test_compare_jobs_records_each_jobs_docking_algorithm(self, tmp_path):
        # The comparison names which search produced each column;
        # results without the key (older versions) were Moldina (PSO).
        job_a = tmp_path / "job_abc"
        job_b = tmp_path / "job_def"
        _write_workflow_results(job_a, [{"ligand_id": "ATP", "best_affinity": -5.8}], docking_algorithm="vina")
        _write_workflow_results(job_b, [{"ligand_id": "ATP", "best_affinity": -4.3}])

        comparison = compare_jobs([str(job_a), str(job_b)])

        assert comparison["algorithms"] == ["vina", "moldina"]


class TestPreparationOfEachJob:
    """CF-3: the receptor fix makes every earlier affinity incomparable, so a comparison
    has to carry which preparation pipeline produced each job's receptor."""

    @staticmethod
    def _write(job_dir, *, version, method, charges="amber", affinity=-8.0):
        job_dir.mkdir(parents=True, exist_ok=True)
        entry = {"id": "6LU7", "conversion_method": method}
        block = {"status": "ok", "prepared_proteins": [entry]}
        if version is not None:
            entry.update(
                preparation_version=version, charges=charges, ph_applied=True,
                ph_method="propka",
            )
            block["preparation_version"] = version
        (job_dir / "workflow_results.json").write_text(
            json.dumps(
                {
                    "status": "completed",
                    "results": {
                        "dock": {"results": [{"ligand_id": "ATP", "best_affinity": affinity}]},
                        "prepare_protein": block,
                    },
                }
            ),
            encoding="utf-8",
        )
        return str(job_dir)

    def test_each_job_gets_one_preparation_entry_aligned_with_jobs(self, tmp_path):
        new = self._write(tmp_path / "new", version=2, method="meeko_polymer")
        old = self._write(tmp_path / "old", version=None, method="manual_rigid", affinity=-7.0)

        comparison = compare_jobs([new, old])

        assert len(comparison["preparation"]) == len(comparison["jobs"]) == 2
        assert comparison["preparation"][0] == {
            "version": 2, "method": "meeko_polymer", "charges": "amber",
            # These fixtures prepare no ligands, so the ligand side reads as a run that
            # recorded nothing -- not as absent, which would make a mixed comparison of
            # a ligand difference invisible.
            "ligand": {"version": None, "method": None, "charges": None,
                       "ph_method": None},
        }

    def test_a_pre_stage_run_claims_no_version_it_did_not_have(self, tmp_path):
        old = self._write(tmp_path / "old", version=None, method="manual_rigid")

        preparation = compare_jobs([old])["preparation"][0]

        assert preparation["version"] is None
        assert preparation["method"] == "manual_rigid"
        assert preparation["charges"] is None

    def test_two_runs_of_the_same_pipeline_compare_equal(self, tmp_path):
        first = self._write(tmp_path / "a", version=2, method="meeko_polymer")
        second = self._write(tmp_path / "b", version=2, method="meeko_polymer", affinity=-7.5)

        preparation = compare_jobs([first, second])["preparation"]

        assert preparation[0] == preparation[1]

    def test_a_fallback_run_is_distinguishable_from_a_polymer_run(self, tmp_path):
        """Both are version 2, but one has no real charges, so they are not comparable."""
        polymer = self._write(tmp_path / "p", version=2, method="meeko_polymer")
        fallback = self._write(
            tmp_path / "f", version=2, method="manual_rigid", charges="none", affinity=-7.0
        )

        preparation = compare_jobs([polymer, fallback])["preparation"]

        assert preparation[0] != preparation[1]

    def test_a_results_file_with_no_prepare_protein_step_still_compares(self, tmp_path):
        job_dir = tmp_path / "nostep"
        job_dir.mkdir()
        (job_dir / "workflow_results.json").write_text(
            json.dumps(
                {
                    "status": "completed",
                    "results": {
                        "dock": {"results": [{"ligand_id": "ATP", "best_affinity": -6.0}]}
                    },
                }
            ),
            encoding="utf-8",
        )

        comparison = compare_jobs([str(job_dir)])

        assert comparison["preparation"] == [
            {
            "version": None, "method": None, "charges": None,
            "ligand": {"version": None, "method": None, "charges": None,
                       "ph_method": None},
        }
        ]
        assert comparison["affinities"] == [[-6.0]]


class TestPreparationLookupPrecisely:
    """`_preparation_of`'s edge cases, pinned after mutation testing found the lookup's
    fallbacks and its tolerance of odd shapes unexercised."""

    @staticmethod
    def _compare(results):
        import tempfile
        from pathlib import Path as _Path

        job_dir = _Path(tempfile.mkdtemp()) / "job"
        job_dir.mkdir()
        (job_dir / "workflow_results.json").write_text(
            json.dumps({"status": "completed", "results": results})
        )
        return compare_jobs([str(job_dir)])["preparation"][0]

    def test_the_batch_level_version_is_preferred(self):
        entry = self._compare(
            {
                "dock": {"results": []},
                "prepare_protein": {
                    "preparation_version": 2,
                    "prepared_proteins": [{"conversion_method": "meeko_polymer"}],
                },
            }
        )

        assert entry["version"] == 2
        assert entry["method"] == "meeko_polymer"
        assert entry["charges"] is None
        # The ligand side of the same entry: this job prepared no ligands.
        assert entry["ligand"]["version"] is None

    def test_a_per_protein_version_is_used_when_the_batch_has_none(self):
        """The orchestrator merges steps across runs, so a block can carry one and not
        the other."""
        entry = self._compare(
            {
                "prepare_protein": {
                    "prepared_proteins": [
                        {"preparation_version": 2, "conversion_method": "meeko_polymer"}
                    ]
                }
            }
        )

        assert entry["version"] == 2

    def test_an_empty_prepared_proteins_list_is_tolerated(self):
        entry = self._compare({"prepare_protein": {"status": "failed", "prepared_proteins": []}})

        assert entry == {
        "version": None, "method": None, "charges": None,
        "ligand": {"version": None, "method": None, "charges": None,
                   "ph_method": None},
    }

    def test_a_null_prepare_protein_step_is_tolerated(self):
        entry = self._compare({"prepare_protein": None})

        assert entry == {
        "version": None, "method": None, "charges": None,
        "ligand": {"version": None, "method": None, "charges": None,
                   "ph_method": None},
    }

    def test_receptors_prepared_differently_are_all_described(self):
        entry = self._compare(
            {
                "prepare_protein": {
                    "preparation_version": 2,
                    "prepared_proteins": [
                        {"conversion_method": "meeko_polymer", "charges": "amber"},
                        {"conversion_method": "manual_rigid", "charges": "none"},
                    ],
                }
            }
        )

        assert entry["method"] == "manual_rigid + meeko_polymer"
        assert entry["charges"] == "amber + none"

    @pytest.mark.parametrize("entry, ph", [
        ({"ph_applied": True, "preparation_params": {"ph": 7.4}}, 7.4),
        ({"ph_applied": True, "preparation_params": {"ph": 7}}, 7.0),
        ({"ph_applied": False, "preparation_params": {"ph": 7.4}}, None),
        ({"ph_applied": "yes", "preparation_params": {"ph": 7.4}}, None),
        ({"ph_applied": True, "preparation_params": {}}, None),
        ({"ph_applied": True}, None),
        ({"preparation_params": {"ph": 7.4}}, None),
    ])
    def test_the_ph_is_the_one_that_was_applied(self, entry, ph):
        side = self._compare({"prepare_ligands": {"prepared_ligands": [entry]}})["ligand"]

        assert side.get("ph") == ph and ("ph" in side) is (ph is not None)

    def test_a_field_only_some_entries_have_reads_none_for_the_others(self):
        receptors = [{"charges": "amber"}, {"charges": None}, {"charges": "amber"}]

        side = self._compare({"prepare_protein": {"prepared_proteins": receptors}})

        assert side["charges"] == "amber + none"

    def test_a_whole_number_ph_mixes_as_a_decimal(self):
        entries = [{"ph_applied": True, "preparation_params": {"ph": ph}} for ph in (7, 7.0, 6.5)]

        assert self._compare({"prepare_protein": {"prepared_proteins": entries}})["ph"] == "6.5 + 7.0"


class TestAResultsFileMissingItsResultsKey:
    """A `workflow_results.json` with no `results` key at all: mutation testing showed
    every fixture had one, so the `.get("results", {})` defaults were never exercised and
    a malformed file would have crashed the comparison with an AttributeError."""

    @staticmethod
    def _job(tmp_path, name, payload):
        job_dir = tmp_path / name
        job_dir.mkdir(parents=True)
        (job_dir / "workflow_results.json").write_text(json.dumps(payload))
        return str(job_dir)

    def test_a_file_with_no_results_key_compares_without_raising(self, tmp_path):
        job = self._job(tmp_path, "bare", {"status": "completed"})

        comparison = compare_jobs([job])

        assert comparison["ligands"] == []
        assert comparison["preparation"] == [
            {
            "version": None, "method": None, "charges": None,
            "ligand": {"version": None, "method": None, "charges": None,
                       "ph_method": None},
        }
        ]
        # `algorithms` keeps its own pre-existing default for a missing dock step; the
        # preparation lookup deliberately does not invent one, because claiming a version
        # a run did not record is the silent comparison CF-3 forbids.
        assert comparison["algorithms"] == ["moldina"]

    def test_an_empty_object_compares_without_raising(self, tmp_path):
        job = self._job(tmp_path, "empty", {})

        comparison = compare_jobs([job])

        assert comparison["ligands"] == []
        assert comparison["preparation"][0]["version"] is None

    def test_a_bare_file_beside_a_real_one_does_not_hide_the_real_one(self, tmp_path):
        bare = self._job(tmp_path, "bare", {"status": "completed"})
        real = self._job(
            tmp_path,
            "real",
            {
                "status": "completed",
                "results": {
                    "dock": {"results": [{"ligand_id": "ATP", "best_affinity": -8.0}]},
                    "prepare_protein": {
                        "preparation_version": 2,
                        "prepared_proteins": [{"conversion_method": "meeko_polymer"}],
                    },
                },
            },
        )

        comparison = compare_jobs([bare, real])

        assert comparison["ligands"] == ["ATP"]
        assert comparison["affinities"] == [[None, -8.0]]
        assert comparison["preparation"][1]["version"] == 2


class TestTheLigandSideOfAPreparationEntry:
    """Survivors the stage-close mutation run found: ten mutants of the ligand lookup
    (`ph_method` hard-wired to None, the step and entry keys misspelled or case-changed)
    lived through this file, because nothing here read the ligand side's own fields. The
    frozen acceptance checks did catch them; these are the unit-level equivalents."""

    def _ligand_side(self, tmp_path, step):
        job = tmp_path / "job"
        job.mkdir(exist_ok=True)
        (job / "workflow_results.json").write_text(
            json.dumps({"status": "completed", "results": {"prepare_ligands": step}}),
            encoding="utf-8",
        )
        return compare_jobs([str(job)])["preparation"][0]["ligand"]

    def test_the_ligand_side_reads_the_prepare_ligands_step(self, tmp_path):
        side = self._ligand_side(tmp_path, {
            "preparation_version": 2,
            "prepared_ligands": [{
                "conversion_method": "meeko", "charges": "gasteiger",
                "ph_method": "dimorphite-dl",
            }],
        })

        assert side == {
            "version": 2, "method": "meeko", "charges": "gasteiger",
            "ph_method": "dimorphite-dl",
        }

    def test_the_ligand_sides_ph_method_is_read_and_not_assumed(self, tmp_path):
        """The pH method is the field this stage added, and the one that decides whether two
        runs docked the same molecule, so a hard-wired None must fail here."""
        side = self._ligand_side(tmp_path, {
            "prepared_ligands": [{"ph_method": "dimorphite-dl"}],
        })

        assert side["ph_method"] == "dimorphite-dl"

    def test_a_pre_stage_ligand_step_claims_no_ph_method_it_did_not_have(self, tmp_path):
        side = self._ligand_side(tmp_path, {
            "prepared_ligands": [{"conversion_method": "meeko"}],
        })

        assert side == {
            "version": None, "method": "meeko", "charges": None, "ph_method": None,
        }

    def test_the_receptor_side_reports_no_ph_method_key_at_all(self, tmp_path):
        """The receptor's identity keeps the three keys it has always had: the receptor path
        applies no pH this comparison reads, and Stage 2's frozen checks build entries with
        exactly those three."""
        job = tmp_path / "job"
        job.mkdir()
        (job / "workflow_results.json").write_text(
            json.dumps({"status": "completed", "results": {"prepare_protein": {
                "prepared_proteins": [{"conversion_method": "meeko_polymer",
                                       "ph_method": "propka"}],
            }}}),
            encoding="utf-8",
        )
        entry = compare_jobs([str(job)])["preparation"][0]

        assert set(entry) == {"version", "method", "charges", "ligand"}


def test_a_preparation_step_that_is_not_a_mapping_reads_as_unknown(tmp_path):
    """A results file is read from the shared volume and may be malformed: a step that is
    not a dict describes nothing, so both sides read as unknown rather than raising."""
    from services.llm_orchestrator.job_comparator import preparation_of_job

    (tmp_path / "workflow_results.json").write_text(
        json.dumps({"results": {"prepare_protein": ["x"], "prepare_ligands": "y"}})
    )

    preparation = preparation_of_job(tmp_path)

    assert preparation["version"] is None and preparation["method"] is None
    assert preparation["ligand"]["version"] is None


class TestWhatTheComparisonSaysWhenItLeavesSomethingOut:
    """The exact warnings and log lines, so the user can find what was left out."""

    def test_each_left_out_dock_result_is_named_by_position_and_value(self, tmp_path, caplog):
        job = tmp_path / "job_a"
        _write_workflow_results(job, [
            {"ligand_id": "ATP", "best_affinity": -8.0},
            {"best_affinity": -7.0},
            {"ligand_id": "HEM", "best_affinity": "strong"},
        ], job_name="run")

        with caplog.at_level("WARNING", logger="services.llm_orchestrator.job_comparator"):
            comparison = compare_jobs([str(job)])

        assert comparison["warnings"] == [
            "run (job_a): dock result 2 has no ligand_id, left out",
            "run (job_a): ligand HEM has a best_affinity that is not a number ('strong'), left out",
        ]
        assert [r.getMessage() for r in caplog.records] == [f"Comparison: {w}" for w in comparison["warnings"]]

    def test_an_unreadable_job_is_logged_with_the_comparison_prefix(self, tmp_path, caplog):
        good, missing = tmp_path / "job_good", tmp_path / "job_missing"
        _write_workflow_results(good, [{"ligand_id": "ATP", "best_affinity": -8.0}])
        missing.mkdir()

        with caplog.at_level("WARNING", logger="services.llm_orchestrator.job_comparator"):
            comparison = compare_jobs([str(good), str(missing)])

        assert comparison["warnings"] == [
            f"{missing}: results could not be read, left out (No results found in {missing})"
        ]
        assert [r.getMessage() for r in caplog.records] == [f"Comparison: {comparison['warnings'][0]}"]

    def test_no_readable_job_names_every_folder_tried(self, tmp_path):
        a, b = tmp_path / "job_a", tmp_path / "job_b"
        a.mkdir()
        b.mkdir()

        with pytest.raises(ValueError) as raised:
            compare_jobs([str(a), str(b)])

        assert str(raised.value) == f"No readable results in any of: {a}, {b}"

    def test_no_job_at_all_says_one_is_required(self):
        with pytest.raises(ValueError, match="^At least one job directory is required$"):
            compare_jobs([])

    def test_a_dock_step_that_is_not_an_object_reads_as_no_results(self, tmp_path):
        job = tmp_path / "job_a"
        job.mkdir()
        (job / "workflow_results.json").write_text(
            json.dumps({"status": "completed", "results": {"dock": "not a step"}}), encoding="utf-8"
        )

        comparison = compare_jobs([str(job)])

        assert comparison["ligands"] == [] and comparison["warnings"] == []

    def test_load_job_affinities_logs_a_left_out_entry_naming_the_job_folder(self, tmp_path, caplog):
        job = tmp_path / "job_a"
        _write_workflow_results(job, [{"ligand_id": "ATP", "best_affinity": -8.0}, {"best_affinity": -7.0}])

        with caplog.at_level("WARNING", logger="services.llm_orchestrator.job_comparator"):
            affinities = load_job_affinities(str(job))

        assert affinities == {"ATP": -8.0}
        assert [r.getMessage() for r in caplog.records] == [
            f"Comparison: {job}: dock result 2 has no ligand_id, left out"
        ]

    def test_load_job_affinities_on_a_folder_without_results_names_it(self, tmp_path):
        with pytest.raises(FileNotFoundError, match="^No results found in "):
            load_job_affinities(str(tmp_path))


def test_one_job_with_two_assemblies_names_both_in_the_scope_warning(tmp_path):
    import json

    from services.llm_orchestrator.job_comparator import compare_jobs, scope_warning

    job = tmp_path / "j"
    job.mkdir()
    entries = [
        {"ligand_id": "complex_2xATP", "affinity_scope": "assembly", "ligand_ids": ["ATP", "ATP"],
         "best_affinity": -4.5},
        {"ligand_id": "complex_3xHEM", "affinity_scope": "assembly", "ligand_ids": ["HEM"] * 3,
         "best_affinity": -3.0},
    ]
    (job / "workflow_results.json").write_text(
        json.dumps({"job_name": "two runs", "results": {"dock": {"results": entries}}}), encoding="utf-8")

    warning = scope_warning(compare_jobs([str(job)]))

    assert warning == ("⚠ two runs reports one affinity for a co-docked assembly (ATP ×2; HEM ×3), "
                       "which is not comparable with per-ligand affinities.")


def test_scope_warning_of_a_comparison_without_the_keys_is_none():
    from services.llm_orchestrator.job_comparator import scope_warning

    assert scope_warning({"jobs": ["a"]}) is None
