"""Stage 6b, small fixes: EC5 (job log folder), EC6 (rerun completeness), EC10 (settings).

Hermetic: temp folders, `compute_rerun_steps` over the checked-in tables, `load_settings` with
`SETTINGS_FILE` pointed at a temp file.

The Step facts EC6's checks need -- the Workflow's Step names and order, and the Steps a Parameter
affects -- are read through `stage6b_support` (`workflow_steps`, `parameter_steps`), which takes
each from the one table that holds it.

    python3 -m pytest tests/acceptance/6b/test_stage6b_small_fixes.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import os
import stat
import sys

import pytest
from stage6b_support import parameter_steps, workflow_steps

pytestmark = pytest.mark.acceptance


# ---------------------------------------------------------------------------
# EC5 — append_job_log creates a shared Job folder
# ---------------------------------------------------------------------------

@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits (run on Linux: CI or an image)")
def test_append_job_log_creates_a_missing_job_folder_shared(tmp_path, umask_022):
    """EC5: "`append_job_log` into a Job folder that does not exist yet creates it through
    `ensure_shared_directory`: under umask 022 the folder's mode is 0o777"."""
    from common.job_log import append_job_log

    job_dir = tmp_path / "job_new"
    append_job_log(job_dir, "INFO", "first line")

    assert stat.S_IMODE(os.stat(job_dir).st_mode) == 0o777
    assert "first line" in (job_dir / "job.log").read_text(encoding="utf-8")


def test_append_job_log_goes_through_ensure_shared_directory(tmp_path, monkeypatch):
    """EC5 on every platform: the folder is created by `ensure_shared_directory` (observed at the
    `common.job_log` module and at `common.utils`, whichever way the call is spelled)."""
    import common.job_log as job_log
    import common.utils as utils

    real = utils.ensure_shared_directory
    seen = []

    def spy(path):
        seen.append(os.fspath(path))
        return real(path)

    monkeypatch.setattr(utils, "ensure_shared_directory", spy)
    monkeypatch.setattr(job_log, "ensure_shared_directory", spy, raising=False)
    job_dir = tmp_path / "job_new"
    job_log.append_job_log(job_dir, "INFO", "first line")

    assert any(os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(job_dir)) for p in seen), seen
    assert "first line" in (job_dir / "job.log").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# EC6 — every parameter invalidates something, or is exempt on purpose
# ---------------------------------------------------------------------------

def test_every_default_and_core_parameter_is_mapped_or_exempt():
    """EC6: "Every key of `DEFAULT_PARAMETERS` and `CORE_PARAMS` is in `PARAM_INVALIDATION_MAP`
    or in `PARAM_INVALIDATION_EXEMPT`, checked by a test over the defaults".

    Read as the fact: every Parameter of the defaults and the core set has the Steps it affects
    written down (possibly none, deliberately), and names no Step the step table does not hold
    (amended 2026-12-24: `stage6b_support.parameter_steps` reads the fact wherever the product
    keeps it, so the check no longer requires the two tables of today)."""
    from services.llm_orchestrator.workflow_definition import CORE_PARAMS, DEFAULT_PARAMETERS

    affected = parameter_steps()
    keys = set(DEFAULT_PARAMETERS) | set(CORE_PARAMS)
    unaccounted = sorted(k for k in keys if k not in affected)
    assert unaccounted == [], unaccounted
    steps = set(workflow_steps())
    unknown = sorted((key, sorted(set(affected[key]) - steps)) for key in keys if set(affected[key]) - steps)
    assert unknown == [], unknown


#: Hand-derived from where the Workflow's Steps read each parameter, closed downstream over
#: `get_input_files -> prepare_* -> dock -> visualize`.
NEW_KEYS_PLAN = {
    "add_hydrogens": ["prepare_ligands", "prepare_protein", "dock", "visualize"],  # read by both preparers
    "remove_waters": ["prepare_protein", "dock", "visualize"],
    "generate_3d": ["prepare_ligands", "dock", "visualize"],
    "optimize": ["prepare_ligands", "dock", "visualize"],
    "formats": ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"],  # read by the download
}


@pytest.mark.parametrize("key", sorted(NEW_KEYS_PLAN))
def test_changing_a_preparation_parameter_plans_its_steps_and_everything_downstream(key):
    """EC6: "changing `add_hydrogens`, `remove_waters`, `generate_3d`, `optimize` or `formats`
    plans the Steps that read it and all downstream Steps".

    The Job asked for every Step of the Workflow: its Step names come from the step table
    (amended 2026-12-24)."""
    from services.llm_orchestrator.rerun_planner import compute_rerun_steps

    assert compute_rerun_steps({key}) == NEW_KEYS_PLAN[key]
    assert compute_rerun_steps({key}, original_services=workflow_steps()) == NEW_KEYS_PLAN[key]


def test_every_mapped_parameter_invalidates_a_downstream_closed_set():
    """EC6 ("… and all downstream Steps") as a property of the whole map: a mapped Step's
    downstream Steps are always mapped too, so no key can plan a Step without what follows it.

    One exemption, by owner decision (2026-12-05, /amend-acceptance 6b): `get_input_files`
    fetches the protein and the ligands separately, so a key that maps it (`protein_id`,
    `ligand_ids` and its file alternatives) needs only the preparer of what it re-fetched, not
    the sibling preparer. At least one preparer must still follow it, and every Step below the
    preparers stays fully closed.

    The Step dependencies are read from the step table `execute_workflow` runs
    (`step_table.DEFAULT_STEPS`, each Step's `upstream`), where `visualize` reads both `dock` and
    `prepare_protein` (amended 2026-12-22, R9-10: the check read a second table the runtime does
    not use). The Steps each Parameter affects are read the same way, wherever the product writes
    them (amended 2026-12-24, R9-33)."""
    from services.llm_orchestrator.step_table import DEFAULT_STEPS

    upstream = {step.name: set(step.upstream) for step in DEFAULT_STEPS}
    downstream = {step: {s for s, ups in upstream.items() if step in ups} for step in upstream}
    for key, steps in parameter_steps().items():
        for step in steps:
            assert step in upstream, (key, step, sorted(upstream))
            if step == "get_input_files":
                assert downstream[step] & set(steps), (key, step, sorted(steps))
            else:
                assert downstream[step] <= set(steps), (key, step, sorted(steps))


# ---------------------------------------------------------------------------
# EC10 — a saved empty model/base_url wins over the environment
# ---------------------------------------------------------------------------

@pytest.fixture
def settings_file(tmp_path, monkeypatch):
    import ui.settings as settings

    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings, "SETTINGS_FILE", path)
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_MODEL", "env-model")
    monkeypatch.setenv("LLM_ENDPOINT", "http://env-endpoint:11434")
    monkeypatch.setenv("LLM_BASE_URL", "http://env-base-url")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    return path


def test_a_saved_empty_model_and_base_url_override_the_environment(settings_file):
    """EC10: "A saved empty `base_url` or `model` overrides the env value"."""
    from ui.settings import load_settings

    settings_file.write_text(json.dumps({"model": "", "base_url": ""}), encoding="utf-8")

    loaded = load_settings()

    assert loaded["model"] == ""
    assert loaded["base_url"] == ""


@pytest.mark.parametrize("saved_value", [5, None, ["m"], {"name": "m"}, True])
def test_a_saved_non_string_model_or_base_url_is_ignored(settings_file, saved_value):
    """EC10: "a saved non-string value is ignored" — the env value stays."""
    from ui.settings import load_settings

    settings_file.write_text(json.dumps({"model": saved_value, "base_url": saved_value}), encoding="utf-8")

    loaded = load_settings()

    assert loaded["model"] == "env-model"
    assert loaded["base_url"] == "http://env-base-url"


def test_a_saved_empty_provider_or_endpoint_still_falls_back(settings_file):
    """EC10: "`provider` and `endpoint` keep falling back when the saved value is empty"."""
    from ui.settings import load_settings

    settings_file.write_text(json.dumps({"provider": "", "endpoint": ""}), encoding="utf-8")

    loaded = load_settings()

    assert loaded["provider"] == "ollama"
    assert loaded["endpoint"] == "http://env-endpoint:11434"
