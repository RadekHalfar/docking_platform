"""Local file uploads: saving them and taking them into the parameters.

How the GUI receives the file (NiceGUI's ``ui.upload`` event) stays in the
GUI; it hands over the name and the bytes.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PurePath
from typing import Sequence

from common.utils import ensure_shared_directory
from ui.core.state import reply
from ui.job_history import plain_text

#: The checked-in upload limits, which the server checks and the widgets set.
UPLOAD_LIMITS_FILE = Path(__file__).with_name("upload_limits.json")


@dataclass(frozen=True)
class UploadLimits:
    max_file_size: int  # bytes, per file
    max_files: int  # per drop


class UploadRefused(ValueError):
    """An upload over a limit; nothing of it was written."""


@lru_cache(maxsize=1)
def upload_limits() -> UploadLimits:
    """The limits in :data:`UPLOAD_LIMITS_FILE`: positive whole numbers, or a
    ValueError naming the file."""
    raw = json.loads(UPLOAD_LIMITS_FILE.read_text(encoding="utf-8"))
    values = {key: raw.get(key) if isinstance(raw, dict) else None for key in ("max_file_size", "max_files")}
    bad = [k for k, v in values.items() if not isinstance(v, int) or isinstance(v, bool) or v <= 0]
    if bad:
        raise ValueError(f"{UPLOAD_LIMITS_FILE}: {', '.join(bad)} must be a positive whole number")
    return UploadLimits(**values)


def _megabytes(size: int) -> str:
    return f"{size / 2**20:g} MiB"


def _check_size(name: str, data: bytes) -> None:
    limit = upload_limits().max_file_size
    if len(data) > limit:
        raise UploadRefused(
            f"{Path(name).name or name!r} is {_megabytes(len(data))}; an upload may be at most {_megabytes(limit)}.")


def save_uploads(files: Sequence[tuple[str, bytes]], upload_dir: Path) -> list[Path]:
    """One drop of ``(name, bytes)`` files, each saved by :func:`save_upload`.
    A drop of more files than the limit, or with any file over the size
    limit, is refused with :class:`UploadRefused` before anything is written."""
    limit = upload_limits().max_files
    if len(files) > limit:
        raise UploadRefused(f"{len(files)} files dropped; one upload takes at most {limit} files.")
    for name, data in files:
        _check_size(name, data)
    return [save_upload(name, data, upload_dir) for name, data in files]


def save_upload(name: str, data: bytes, upload_dir: Path) -> Path:
    """Save an uploaded file as ``<upload_dir>/<new dir>/<basename>``.

    A GUI's upload endpoint is a plain HTTP POST exposing whatever filename
    the client sends; without stripping directory components a crafted name
    (e.g. "../../etc/x") could write outside *upload_dir*.

    A file over the size limit (:func:`upload_limits`) is refused with
    :class:`UploadRefused` before anything is written.

    Each upload gets a directory of its own, so a file is never replaced
    once a session's parameters point to it: with one flat directory, a
    same-named upload from another tab would silently swap the molecule
    an earlier session docks -- and redocks.
    """
    safe_name = Path(name).name
    if not safe_name or safe_name in (".", ".."):
        raise ValueError(f"Unusable uploaded filename: {name!r}")
    _check_size(name, data)

    # Shared: the services (another container) read the files, and other
    # uids (e.g. a root container) may write here too.
    upload_dir = ensure_shared_directory(Path(upload_dir))
    dest_dir = ensure_shared_directory(tempfile.mkdtemp(dir=upload_dir, prefix="upload_"))
    dest = dest_dir / safe_name
    try:
        dest.write_bytes(data)
        os.chmod(dest, 0o666)
    except BaseException:
        # No half-written upload left behind; the write's error is raised.
        shutil.rmtree(dest_dir, ignore_errors=True)
        raise
    return dest


def apply_protein_upload(state, name: str, path: Path) -> None:
    """Dock against the uploaded protein file instead of a PDB ID. In Mixed,
    which shows both, the Protein ID field is cleared too, so the upload
    alone is the protein."""
    state.params["protein_file"] = str(path)
    state.params.pop("protein_id", None)
    if state.form.get("input_mode") == "mixed":
        state.form["param_protein_id"] = ""
    reply(state, f"Local protein file set: **{plain_text(name)}**")


def clear_protein_upload(state) -> None:
    state.params.pop("protein_file", None)


def apply_ligand_uploads(state, paths: Sequence[Path], *, folder_mode: bool = False) -> None:
    """Add one drop of uploaded ligand files to the ones already set (the
    Clear button empties them), replacing any ligand IDs, and in Batch
    Processing mode a ligand folder. The reply names them all.

    A dropped file named like one already set replaces it, and so does a
    later file of the same name in the same drop: two files of one name would fail the run's
    "Local ligand filename collision" check."""
    # Keyed by file name, in order: a replacement moves to the end. One pass,
    # so a Batch Processing drop of thousands of files stays cheap.
    by_name = {PurePath(f).name: f for f in state.params.get("ligand_files") or []}
    replaced: list[str] = []
    for path in paths:
        name = PurePath(path).name
        if by_name.pop(name, None) is not None:
            replaced.append(name)
        by_name[name] = str(path)
    files = list(by_name.values())
    state.params["ligand_files"] = files
    state.params.pop("ligand_ids", None)
    if folder_mode:
        state.params.pop("ligand_folder", None)
    names = [PurePath(f).name for f in files]
    message = f"{len(names)} local ligand file(s) set: **{', '.join(map(plain_text, names))}**"
    if replaced:
        message += f" (replaced the earlier {', '.join(map(plain_text, replaced))})"
    reply(state, message)


def clear_ligand_uploads(state) -> None:
    state.params.pop("ligand_files", None)
