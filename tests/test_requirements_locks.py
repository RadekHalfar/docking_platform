"""The per-image requirement locks: pinned, hashed, and chemistry only where it is used."""

import re
from pathlib import Path

import pytest

REQ = Path(__file__).resolve().parents[1] / "requirements"
LOCKS = ["base", "ligand-preparer", "protein-preparer", "ui", "dev"]
CHEMISTRY = {"rdkit", "meeko", "gemmi", "openbabel-wheel", "pdb2pqr", "propka", "dimorphite-dl"}
ENTRY = re.compile(r"^([A-Za-z0-9][\w.-]*)==(\S+?)(\s*;[^\\]*)?\s+(--hash=sha256:[0-9a-f]{64}\s*)+$")


def _entries(lock: str) -> dict[str, str]:
    text = (REQ / f"{lock}.txt").read_text(encoding="utf-8")
    joined = re.sub(r"\\\r?\n\s*", " ", text)
    entries = {}
    for line in joined.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        match = ENTRY.match(line)
        assert match, f"{lock}.txt: not pinned and hashed: {line[:100]}"
        entries[match.group(1).lower()] = match.group(2)
    return entries


@pytest.mark.parametrize("lock", LOCKS)
def test_every_entry_is_pinned_with_a_hash(lock):
    assert _entries(lock)


@pytest.mark.parametrize("lock", ["base", "ui", "dev"])
def test_chemistry_stays_out_of_the_shared_and_ui_locks(lock):
    assert not set(_entries(lock)) & CHEMISTRY


def test_a_package_in_two_locks_has_one_version_against_base():
    """Service locks are compiled with -c base.txt, so layering never changes a base package."""
    base = _entries("base")
    for lock in LOCKS[1:]:
        clash = {n: v for n, v in _entries(lock).items() if n in base and base[n] != v}
        assert not clash, f"{lock}.txt changes base packages: {clash}"


def test_each_lock_is_compiled_from_an_in_file_that_pins_its_direct_packages():
    for lock in LOCKS:
        source = (REQ / f"{lock}.in").read_text(encoding="utf-8")
        for line in source.splitlines():
            line = line.split("#", 1)[0].strip()
            if line and not line.startswith(("-c", "-r")):
                assert "==" in line, f"{lock}.in: direct requirement not pinned: {line}"
