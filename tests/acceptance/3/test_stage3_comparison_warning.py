"""Stage 3 acceptance — the Comparison view warns on a ligand difference (EC9, CF-3).

GUI tier: pandas and NiceGUI live in the UI image only, so this module skips on the host and
runs with the GUI config:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-docking-ui:<tag> \
      python -m pytest -c ui_nice/pytest.ini \
      tests/acceptance/3/test_stage3_comparison_warning.py -p no:cacheprovider --fail-on-skip

The comparisons are built by `compare_jobs` from real job folders rather than by hand, so
these checks do not depend on the shape the stage gives the `preparation` entry — only on
what the view does with it.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("pandas")
pytest.importorskip("nicegui")

from tests.nicegui_harness import element  # noqa: E402
from ui.results import build_comparison_html, comparison_preparation_warning  # noqa: E402

pytestmark = pytest.mark.acceptance

WARNING_MARK = "compare-version-warning"
#: Words that may only appear when the comparison really is across preparations.
WARNING_SIGNS = ("warn", "⚠", "not comparable", "differ", "different")


def comparison_of(tmp_path, **jobs) -> dict:
    """`compare_jobs` over one job folder per keyword: `name=(receptor, ligand, affinity)`."""
    from test_stage3_version_reporting import write_job

    from services.llm_orchestrator.job_comparator import compare_jobs

    directories = [
        str(write_job(tmp_path, name, receptor=receptor, ligand=ligand, affinity=affinity))
        for name, (receptor, ligand, affinity) in jobs.items()
    ]
    return compare_jobs(directories)


def hand_built_comparison() -> dict:
    """A comparison dict with no preparation data at all — `tests/test_ui_comparison.py`
    builds them like this, so every lookup has to stay `.get()`-based."""
    return {
        "ligands": ["ATP"],
        "jobs": ["job_a", "job_b"],
        "algorithms": ["vina", "vina"],
        "affinities": [[-8.4, -7.9]],
        "best_per_ligand": {"ATP": ("job_a", -8.4)},
    }


# ---------------------------------------------------------------------------
# EC9 — the rendered banner
# ---------------------------------------------------------------------------

def test_the_banner_warns_when_only_the_ligand_preparation_differs(tmp_path):
    """EC9: "the Comparison view warns when rows differ in **ligand** preparation as well as
    receptor preparation". Both jobs share the receptor side, so only the ligand difference
    can raise this warning."""
    comparison = comparison_of(
        tmp_path,
        job_new=("v2", "v2", -8.4),
        job_old=("v2", "pre", -7.9),
    )

    warning = comparison_preparation_warning(comparison)
    html = build_comparison_html(comparison)

    assert warning, comparison["preparation"]
    assert "ligand" in warning.lower(), warning
    lowered = html.lower()
    assert "preparation" in lowered
    assert any(sign in lowered for sign in WARNING_SIGNS), html


def test_the_banner_still_warns_when_only_the_receptor_preparation_differs(tmp_path):
    """EC9: "as well as receptor preparation" — extending the banner must not cost Stage 2's
    own case."""
    comparison = comparison_of(
        tmp_path,
        job_new=("v2", "v2", -8.4),
        job_old=("pre", "v2", -7.2),
    )

    warning = comparison_preparation_warning(comparison)

    assert warning, comparison["preparation"]
    assert "receptor" in warning.lower(), warning


@pytest.mark.parametrize(
    "jobs",
    [
        {"job_a": ("v2", "v2", -8.4), "job_b": ("v2", "v2", -7.9)},
        {"job_a": ("pre", "pre", -8.4), "job_b": ("pre", "pre", -7.9)},
        {"job_a": ("absent", "absent", -8.4), "job_b": ("absent", "absent", -7.9)},
    ],
    ids=["both-this-pipeline", "both-pre-stage", "no-preparation-steps"],
)
def test_a_comparison_that_is_not_mixed_shows_no_warning(tmp_path, jobs):
    """EC9: no false alarm — two runs of one pipeline, two runs from before it, and results
    files with no preparation steps at all."""
    comparison = comparison_of(tmp_path, **jobs)

    assert comparison_preparation_warning(comparison) is None, comparison["preparation"]
    html = build_comparison_html(comparison)
    lowered = html.lower()
    assert not any(sign in lowered for sign in WARNING_SIGNS), html
    assert "<table" in html and "-8.40" in html


def test_a_hand_built_comparison_without_preparation_data_still_renders():
    """The design's third backward-compatibility trap: "`tests/test_ui_comparison.py` builds
    comparison inputs with no preparation keys at all, so every lookup stays
    `.get()`-based"."""
    comparison = hand_built_comparison()

    assert comparison_preparation_warning(comparison) is None
    html = build_comparison_html(comparison)

    assert "<table" in html
    assert not any(sign in html.lower() for sign in WARNING_SIGNS), html


def test_the_banner_escapes_what_it_shows(tmp_path):
    """A method name comes out of a job folder on disk, so it is data, never markup."""
    comparison = comparison_of(
        tmp_path,
        job_new=("v2", "v2", -8.4),
        job_old=("v2", "pre", -7.9),
    )
    hostile = dict(comparison)
    entries = [dict(entry) if isinstance(entry, dict) else entry
               for entry in comparison["preparation"]]
    injected = json_safe_inject(entries[-1])
    entries[-1] = injected
    hostile["preparation"] = entries

    html = build_comparison_html(hostile)

    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def json_safe_inject(entry):
    """Put `<script>` where a method name is, whatever nesting the entry uses."""
    hostile = "<script>alert(1)</script>"
    if not isinstance(entry, dict):
        return hostile
    injected = {}
    for key, value in entry.items():
        injected[key] = json_safe_inject(value) if isinstance(value, dict) else (
            hostile if key in {"method", "ph_method", "charges"} else value
        )
    if not any(key in injected for key in ("method", "ph_method", "charges")):
        injected["method"] = hostile
    return injected


# ---------------------------------------------------------------------------
# EC9 — the banner is really visible in the GUI
# ---------------------------------------------------------------------------

async def test_the_ligand_preparation_warning_is_visible_in_the_gui(user, page, tmp_path):
    """EC9/CF-3: the warning is mounted and visible for a ligand-only difference, beside the
    table it qualifies."""
    comparison = comparison_of(
        tmp_path,
        job_new=("v2", "v2", -8.4),
        job_old=("v2", "pre", -7.9),
    )
    await user.open("/")
    page.state.comparison = comparison
    page.results.sync()

    warning = element(user, WARNING_MARK)

    assert warning.visible
    shown = getattr(warning, "content", None) or getattr(warning, "text", "") or ""
    assert re.search(r"ligand", str(shown), re.I), shown
    assert element(user, "compare-table").visible


async def test_no_warning_is_mounted_for_a_uniform_comparison(user, page, tmp_path):
    """EC9: the GUI shows the banner only for a mixed comparison."""
    comparison = comparison_of(
        tmp_path,
        job_a=("v2", "v2", -8.4),
        job_b=("v2", "v2", -7.9),
    )
    await user.open("/")
    page.state.comparison = comparison
    page.results.sync()

    assert element(user, "compare-table").visible
    with pytest.raises(AssertionError):
        element(user, WARNING_MARK)
