"""Makes the repository importable when this folder is run on its own.

`pytest.ini` has `testpaths = tests`, so the eval set is never collected by a plain run; a
session that names `evals/12b` gets neither `tests/conftest.py` nor the repository root on
`sys.path`, which this puts back. The opt-in tier markers come from `pytest.ini`, which is
still the config file (the rootdir is the repository).
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for path in (str(REPO), str(Path(__file__).resolve().parent)):
    if path not in sys.path:
        sys.path.insert(0, path)
