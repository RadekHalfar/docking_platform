"""The recorded RCSB replies this suite and Stage 22's acceptance checks compare against
(`docs/stages/22/rcsb-fixtures/`) are the bytes recorded on 2026-12-18. They live outside the frozen spec
folders, so this check is what freezes them: an edit, a line-ending conversion or a deletion fails
here, and changing them needs `/amend-acceptance 22` (provenance and re-recording:
`docs/stages/22/acceptance.md`, "Recorded fixtures").

    python3 -m pytest tests/contract/22 -p no:cacheprovider
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rcsb_wire import RECORDED, RECORDED_MD5  # noqa: E402

pytestmark = pytest.mark.acceptance


@pytest.mark.parametrize("name", sorted(RECORDED_MD5))
def test_each_recorded_fixture_has_its_recorded_md5(name):
    body = (RECORDED / name).read_bytes()

    assert hashlib.md5(body).hexdigest() == RECORDED_MD5[name], (
        f"{RECORDED / name} changed since it was recorded; fixtures change only through /amend-acceptance 22")


def test_the_fixture_folder_keeps_its_bytes_on_every_checkout():
    """Its `.gitattributes` (`* -text`) stops `core.autocrlf=true` from rewriting line endings."""
    assert (RECORDED / ".gitattributes").read_text(encoding="utf-8").split() == ["*", "-text"]
