"""Stage 16, EC5: the `ui` service mounts neither the repo root, nor `./cache`, nor any path holding
`.env`; it mounts `./ui_settings` read-write with `DOCKING_PLATFORM_SETTINGS_FILE` inside it; no
other service mounts `./ui_settings`; `ui_settings/` is git-ignored; the installer moves a settings
file left in `cache/` to `ui_settings/` and says so, and never overwrites one already there (it
leaves both and says the old one should be deleted).

Host tier: `docker-compose.yml` parsed with yaml (as Stage 13's checks do), `git check-ignore`,
and the installer's settings step through `harness.prepare_install_env` on temp folders. That
compose really starts with these mounts is the `docker` tier (`test_stage16_docker.py`).

    python3 -m pytest tests/acceptance/16/test_stage16_compose_and_installer.py -p no:cacheprovider
"""

from __future__ import annotations

import os
import posixpath
import subprocess
from pathlib import Path

import pytest
from stage16_support import (
    REPO,
    SETTINGS_FILE_ENV,
    STORED_KEY,
    compose_services,
    environment,
    host_path,
    is_host_path,
    mounts,
)

from tests import harness

pytestmark = pytest.mark.acceptance

OLD_SETTINGS = Path("cache") / ".docking_platform_settings.json"


def _ui():
    return compose_services()["ui"]


def _settings_mount():
    found = [m for m in mounts(_ui()) if is_host_path(m.source) and host_path(m.source) == REPO / "ui_settings"]
    assert len(found) == 1, f"ui mounts ./ui_settings {len(found)} times: {mounts(_ui())}"
    return found[0]


# ---------------------------------------------------------------------------
# The ui service's mounts
# ---------------------------------------------------------------------------

def test_ui_does_not_mount_the_repo_root():
    """EC5: "the `ui` service mounts neither the repo root (`./` or `.`) …"."""
    roots = [m for m in mounts(_ui()) if is_host_path(m.source) and host_path(m.source) == REPO]

    assert roots == [], roots


def test_ui_does_not_mount_the_cache_folder():
    """EC5: "… nor `./cache` …" (nor anything inside it)."""
    cache = REPO / "cache"
    found = [m for m in mounts(_ui()) if is_host_path(m.source)
             and (host_path(m.source) == cache or cache in host_path(m.source).parents)]

    assert found == [], found


def test_ui_mounts_no_path_holding_env():
    """EC5: "… nor any path holding `.env`": not `.env` itself, not a folder above it, and no
    mounted folder that holds a `.env` here."""
    env_file = REPO / ".env"
    offending = []
    for mount in mounts(_ui()):
        if not is_host_path(mount.source):
            continue
        path = host_path(mount.source)
        if path == env_file or path in env_file.parents or path.name == ".env" or (path / ".env").exists():
            offending.append(mount)

    assert offending == [], offending


def test_ui_mounts_ui_settings_read_write():
    """EC5: "it mounts `./ui_settings` read-write"."""
    assert _settings_mount().read_only is False


def test_the_settings_file_variable_points_inside_the_ui_settings_mount():
    """EC5: "`DOCKING_PLATFORM_SETTINGS_FILE` points inside it"."""
    target = _settings_mount().target.rstrip("/")
    value = environment(_ui()).get(SETTINGS_FILE_ENV)

    assert value, f"ui sets no {SETTINGS_FILE_ENV}"
    folder = posixpath.dirname(posixpath.normpath(value))
    assert folder == target or folder.startswith(target + "/"), (value, target)


def test_no_other_service_mounts_ui_settings():
    """EC5: "no other service mounts `./ui_settings`" (nor a folder inside it)."""
    folder = REPO / "ui_settings"
    holders = [(name, m) for name, service in compose_services().items() if name != "ui"
               for m in mounts(service)
               if is_host_path(m.source) and (host_path(m.source) == folder or folder in host_path(m.source).parents)]

    assert holders == [], holders


@pytest.mark.parametrize("service", ["rcsb-downloader", "ligand-preparer", "protein-preparer", "moldina-runner"])
def test_no_tool_service_can_read_the_settings_folder(service):
    """EC5: "… so no key stays readable by the tool services": no tool service mounts a folder
    that holds `ui_settings/` either. (The `dev`-profile runners mount the repository by design;
    see "Not covered" in `docs/stages/16/acceptance.md`.)"""
    folder = REPO / "ui_settings"
    above = [m for m in mounts(compose_services()[service])
             if is_host_path(m.source) and host_path(m.source) in folder.parents]

    assert above == [], above


def test_ui_settings_is_git_ignored():
    """EC5: "`ui_settings/` is git-ignored"."""
    for name in ("ui_settings/.docking_platform_settings.json", "ui_settings/settings.json"):
        done = subprocess.run(["git", "check-ignore", "--no-index", "-q", name], cwd=str(REPO),
                              capture_output=True, text=True, timeout=30)
        assert done.returncode == 0, f"{name} is not ignored: {done.stdout}{done.stderr}"


# ---------------------------------------------------------------------------
# The installer's settings step
# ---------------------------------------------------------------------------

def _settings_name() -> str:
    """The file name the GUI reads inside `ui_settings/` (compose's `DOCKING_PLATFORM_SETTINGS_FILE`)."""
    return posixpath.basename(environment(_ui())[SETTINGS_FILE_ENV])


def _old_settings(install_dir: Path, key: str = STORED_KEY) -> bytes:
    path = install_dir / OLD_SETTINGS
    path.parent.mkdir(parents=True, exist_ok=True)
    content = ('{"provider": "openai", "model": "gpt-x", "endpoint": "http://e:1", "base_url": "", '
               f'"remember_api_key": true, "api_key": "{key}"}}').encode()
    path.write_bytes(content)
    return content


def test_the_installer_moves_a_settings_file_left_in_cache(tmp_path, capsys):
    """EC5: "The installer moves a settings file left at `cache/.docking_platform_settings.json`
    to `ui_settings/` (when none is there yet) …: after the step no
    `cache/.docking_platform_settings.json` is left, and the installer prints that it moved the file"."""
    content = _old_settings(tmp_path)

    harness.prepare_install_env(tmp_path)

    moved = tmp_path / "ui_settings" / _settings_name()
    assert moved.is_file(), sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
    assert moved.read_bytes() == content
    assert not (tmp_path / OLD_SETTINGS).exists()
    left = [p for p in (tmp_path / "cache").rglob("*") if p.is_file() and STORED_KEY.encode() in p.read_bytes()]
    assert left == [], left
    printed = capsys.readouterr()
    said = printed.out + printed.err
    assert "moved" in said.lower() and ".docking_platform_settings.json" in said and "ui_settings" in said, said
    assert STORED_KEY not in said


def test_the_installer_never_overwrites_an_existing_settings_file(tmp_path, capsys):
    """EC5: "It never overwrites a file already in `ui_settings/` (then it leaves both and prints
    that the old one should be deleted)"."""
    old_key = "sk-old-" + "o" * 20
    old = _old_settings(tmp_path, key=old_key)
    current = tmp_path / "ui_settings" / _settings_name()
    current.parent.mkdir(parents=True)
    current.write_bytes(b'{"provider": "ollama", "remember_api_key": false}')

    harness.prepare_install_env(tmp_path)

    assert current.read_bytes() == b'{"provider": "ollama", "remember_api_key": false}'
    assert (tmp_path / OLD_SETTINGS).read_bytes() == old
    printed = capsys.readouterr()
    said = printed.out + printed.err
    assert "delete" in said.lower() and ".docking_platform_settings.json" in said and "cache" in said, said
    assert old_key not in said


def test_the_settings_step_is_idempotent(tmp_path):
    content = _old_settings(tmp_path)

    harness.prepare_install_env(tmp_path)
    harness.prepare_install_env(tmp_path)

    assert (tmp_path / "ui_settings" / _settings_name()).read_bytes() == content
    assert not (tmp_path / OLD_SETTINGS).exists()


def test_the_settings_step_needs_no_cache_folder(tmp_path):
    """Edge: a fresh install has no `cache/`; the step does nothing there and the `.env` step still runs."""
    harness.prepare_install_env(tmp_path)

    assert (tmp_path / ".env").is_file()
    assert not (tmp_path / "ui_settings" / _settings_name()).exists()


@pytest.mark.skipif(os.name != "posix", reason="file modes are POSIX")
def test_a_moved_settings_file_stays_readable_only_by_its_owner(tmp_path):
    """Edge: the file may hold the key; `ui.settings` writes it 0600, and moving it must not widen that."""
    _old_settings(tmp_path)
    os.chmod(tmp_path / OLD_SETTINGS, 0o600)

    harness.prepare_install_env(tmp_path)

    assert (tmp_path / "ui_settings" / _settings_name()).stat().st_mode & 0o077 == 0
