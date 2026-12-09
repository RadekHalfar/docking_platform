"""Shared helpers of the Stage 12b characterisation checks (not a test module).

The same faked Moldina binary as the acceptance checks, so both read the same thing: the
argument list the runner builds and the files it writes.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tests" / "acceptance" / "12b"))

from stage12b_support import (  # noqa: E402,F401
    RecordingTools,
    dock,
    files_under,
    ligand_arguments,
    moldina,
    prepared,
    progress_of,
    receptor,
    run_workflow,
    runner,
)
