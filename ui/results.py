"""Pure data-processing helpers for the results panel (no GUI framework dependency)."""
from __future__ import annotations

import html as _html
import logging
from typing import Any, Dict

from common.docking_algorithm import docking_algorithm_label

logger = logging.getLogger(__name__)


def prepare_affinity_data(dock_results: list) -> list[tuple[str, float]] | None:
    """Extract and sort (ligand_id, affinity) pairs from dock results.

    Returns None when there are no entries with a valid numeric affinity.
    Sorted most-negative (best binding) first.
    """
    valid = []
    for r in dock_results:
        if not isinstance(r, dict):
            logger.warning("Affinity chart: skipping a dock result that is not an object: %r", r)
            continue
        ligand_id, affinity = r.get("ligand_id"), r.get("best_affinity")
        if affinity is None:
            continue
        if not isinstance(ligand_id, str) or not isinstance(affinity, (int, float)) or isinstance(affinity, bool):
            logger.warning(
                "Affinity chart: skipping dock result ligand_id=%r best_affinity=%r", ligand_id, affinity
            )
            continue
        valid.append((ligand_id, affinity))
    if not valid:
        return None
    return sorted(valid, key=lambda x: x[1])


def make_affinity_chart_figure(dock_results: list):
    """Build a Plotly Figure from dock results. Returns None if no valid data.

    Requires plotly — only available in the UI image, not the base image.
    """
    data = prepare_affinity_data(dock_results)
    if data is None:
        return None

    import plotly.graph_objects as go

    labels, values = zip(*data)
    fig = go.Figure(
        go.Bar(
            x=list(values),
            y=list(labels),
            orientation="h",
            marker_color="steelblue",
        )
    )
    fig.update_layout(
        title="Binding Affinity (kcal/mol)",
        xaxis_title="Affinity (kcal/mol)",
        height=max(200, len(labels) * 40 + 80),
        margin=dict(l=10, r=10, t=40, b=40),
    )
    return fig


def build_comparison_dataframe(comparison: Dict[str, Any]):
    """Build a ligand x job affinity table from job_comparator.compare_jobs() output.

    Requires pandas — only available in the UI image, not the base image.
    """
    import pandas as pd

    return pd.DataFrame(
        comparison["affinities"],
        index=comparison["ligands"],
        columns=comparison["jobs"],
    )


def _describe_preparation(side: Any) -> str:
    """One side of one job's preparation, in words."""
    side = side if isinstance(side, dict) else {}
    version = side.get("version")
    parts = [side.get("method") or "unknown method", side.get("charges") or "no charges"]
    if side.get("ph_method"):
        parts.append(str(side["ph_method"]))
    label = f"version {version}" if version else "before versioning"
    return f"{label} ({', '.join(parts)})"


def _receptor_side(entry: Any) -> Any:
    """The receptor's keys, which live at the top of the entry: a comparison dict built by
    hand carries these three and nothing else."""
    if not isinstance(entry, dict):
        return entry
    return {key: entry.get(key) for key in ("version", "method", "charges")}


def _ligand_side(entry: Any) -> Any:
    """The ligand's keys, nested under `"ligand"`; absent from a comparison built without
    ligand preparation data."""
    if not isinstance(entry, dict):
        return None
    side = entry.get("ligand")
    return side if isinstance(side, dict) else None


#: The two sides a comparison can differ on, each named as the warning names it.
_PREPARATION_SIDES = (("receptor", _receptor_side), ("ligand", _ligand_side))


def comparison_preparation_warning(comparison: Dict[str, Any]) -> str | None:
    """The caveat for a comparison whose jobs were not prepared the same way, or None.

    Each preparation version changes every affinity the pipeline produces, so runs
    prepared by different versions or methods are not comparable even though both are
    kcal/mol. The warning names the side that
    differs, because "the ligands were protonated differently" and "the receptor was
    built differently" send a reader to different places.

    Two runs of the same pipeline give identical sides and are not warned about, and a
    comparison built without preparation data at all is left alone -- the `.get()`
    convention this module already uses for `algorithms`.

    Returns plain text: `build_comparison_html` escapes it for the table, and the GUI
    label escapes it itself, so pre-escaping here would double-encode.
    """
    preparation = comparison.get("preparation")
    if not preparation or len(preparation) < 2:
        return None

    differing = []
    for name, read in _PREPARATION_SIDES:
        sides = [read(entry) for entry in preparation]
        if any(side != sides[0] for side in sides[1:]):
            differing.append((name, sides))
    if not differing:
        return None

    jobs = comparison.get("jobs") or [f"job {index + 1}" for index in range(len(preparation))]
    described = "; ".join(
        f"{job} — "
        + ", ".join(f"{name} {_describe_preparation(sides[index])}"
                    for name, sides in differing)
        for index, job in enumerate(jobs)
    )
    sides = " and ".join(name for name, _ in differing)
    return (
        f"⚠ These runs used different {sides} preparations, so their affinities are "
        f"not comparable: {described}."
    )


def build_comparison_html(comparison: Dict[str, Any], *, with_warning: bool = True) -> str:
    """Render a ligand x job affinity table as a self-contained HTML string.

    With ``with_warning`` (the default) a cross-preparation caveat is a banner above the
    table, so the HTML stands on its own. A page that mounts the caveat as its own element
    passes ``False``, so the user does not read the same warning twice.

    Built as raw HTML/inline-CSS (the GUI shows it with ``ui.html``) rather
    than a styled grid: a canvas-drawn dataframe grid can render
    highlighted cells as black text on a black background in dark mode. Plain HTML follows normal DOM/CSS and inherits the page's
    theme, so only
    the highlighted "best" cells need an explicit (theme-independent)
    background + text color; all other cells are left unstyled and inherit
    the correct default color for whichever theme is active.
    """
    df = build_comparison_dataframe(comparison)
    best_per_ligand = comparison.get("best_per_ligand", {})

    border = "border-bottom:1px solid rgba(128,128,128,0.4);"
    header_cells = "".join(
        f"<th style='text-align:left;padding:4px 10px;{border}'>{_html.escape(str(col))}</th>"
        for col in df.columns
    )
    rows = [
        f"<tr><th style='text-align:left;padding:4px 10px;{border}'>Ligand</th>{header_cells}</tr>"
    ]
    # One algorithm per job column, so a row rather than a column; absent
    # from comparison dicts built without algorithm data.
    algorithms = comparison.get("algorithms")
    if algorithms:
        algorithm_cells = "".join(
            f"<td style='padding:4px 10px;font-style:italic;{border}'>"
            f"{_html.escape(docking_algorithm_label(alg))}</td>"
            for alg in algorithms
        )
        rows.append(
            f"<tr><th style='text-align:left;padding:4px 10px;{border}'>Algorithm</th>{algorithm_cells}</tr>"
        )

    for ligand in df.index:
        best_job = best_per_ligand.get(ligand, (None, None))[0]
        cells = [f"<td style='padding:4px 10px;font-weight:600;{border}'>{_html.escape(str(ligand))}</td>"]
        for job in df.columns:
            val = df.loc[ligand, job]
            is_valid = val is not None and val == val  # excludes None and NaN
            text = f"{val:.2f}" if is_valid else "N/A"
            style = f"padding:4px 10px;{border}"
            if is_valid and job == best_job:
                style += "background-color:#90ee90;color:#111;font-weight:700;"
            cells.append(f"<td style='{style}'>{_html.escape(text)}</td>")
        rows.append(f"<tr>{''.join(cells)}</tr>")

    # A cross-preparation caveat belongs above the numbers it qualifies, not beside them.
    # Amber, explicit on both colours so it reads in either theme (same reason as the
    # "best" cell below).
    warning = comparison_preparation_warning(comparison) if with_warning else None
    banner = (
        "<div style='margin-bottom:8px;padding:6px 10px;border-radius:4px;"
        "background-color:#fff3cd;color:#664d03;font-size:0.85rem;'>"
        f"{_html.escape(warning)}</div>"
        if warning
        else ""
    )

    return (
        "<div style='overflow-x:auto;'>"
        f"{banner}"
        "<table style='border-collapse:collapse;width:100%;font-size:0.9rem;'>"
        f"{''.join(rows)}"
        "</table></div>"
    )
