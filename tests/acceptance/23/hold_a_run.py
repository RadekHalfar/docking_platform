"""Not a test module: the first run of a new Job (Stage 9's `CliDriver.start`, every Step, the
real orchestrator on Stage 9's fake Tool services), in a process of its own, held at its dock.

    python hold_a_run.py <output base> <started file>

When the run reaches the dock it writes <started file> and then waits until the process is killed,
so the Job has a live run in another process for as long as the test needs one.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests" / "characterization" / "9"))
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from session_driver import CliDriver, FakeTools


def main(output_base: str, started: str) -> None:
    tools = FakeTools()

    def hold() -> None:
        Path(started).write_text("at the dock", encoding="utf-8")
        while True:
            time.sleep(1)

    tools.hooks["run_docking"] = hold
    CliDriver(Path(output_base), None, tools=tools).start()


if __name__ == "__main__":
    main(*sys.argv[1:3])
