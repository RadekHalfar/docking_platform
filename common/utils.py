"""
Common utilities for the docking system.
"""
import hashlib
import logging
import math
import os
import re
import secrets
import string
from pathlib import Path
from typing import Any, Dict, Optional
from datetime import datetime

logger = logging.getLogger(__name__)


def is_finite_number(value: Any) -> bool:
    """Whether *value* is a number a float can hold: no bool, no text, no nan or infinity, and no
    whole number beyond a float's range (one of 309 digits or more), which ``float`` and
    ``math.isfinite`` answer with an OverflowError."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def whole_number(value: Any) -> Optional[int]:
    """*value* as a whole number >= 1, or None if it isn't one.

    Accepts ints and numeric strings, and cuts a fraction to its whole part
    ("4", "4.0", 4.7 -> 4), since an LLM or a form may hand over any of
    them; "all", "", None and anything below 1 give None.
    """
    if isinstance(value, bool):
        return None
    try:
        number = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None
    return number if number >= 1 else None


def ensure_directory(path: str) -> Path:
    """
    Ensure a directory exists, create if it doesn't.

    Args:
        path: Directory path

    Returns:
        Path object
    """
    dir_path = Path(path)
    dir_path.mkdir(parents=True, exist_ok=True)
    return dir_path


def ensure_shared_directory(path: "str | os.PathLike[str]") -> Path:
    """Ensure a directory exists and is writable by every service container.

    Use this (instead of :func:`ensure_directory`) only for directories under
    the shared ``orchestrator_output`` job tree that one container creates
    but a *different* container must later write into (e.g. the orchestrator
    process creates ``job_<id>/downloads/`` and then the separate
    ``rcsb_downloader`` container, running as a different, non-root uid,
    writes the actual downloaded file into it). A plain ``mkdir`` there
    inherits the creating process's umask (typically root's default 022,
    producing mode 755), which blocks a different, non-root uid from
    creating files inside it — this explicitly ``chmod``s to 0o777 after
    creation, bypassing umask, so any container/uid can write into it.

    That includes directories several uids write into (the uid-1000 GUI
    and services, and root containers such as ``script-runner``): the job dir and ``WorkflowStateManager``'s ``checkpoints/``,
    ``saved_results/`` and each bundle's directories, and ``uploads/``.
    Only a directory that one process alone ever writes into can use plain
    :func:`ensure_directory`.
    """
    dir_path = Path(path)
    dir_path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(dir_path, 0o777)
    except OSError:
        # Best-effort: some filesystems (notably native Windows paths, as
        # opposed to a Linux container's view of a Docker Desktop bind
        # mount) don't support POSIX permission bits at all.
        logger.debug("ensure_shared_directory: chmod not supported for %s", dir_path)
    return dir_path


def compute_file_checksum(file_path: str, algorithm: str = "md5") -> str:
    """
    Compute checksum of a file.
    
    Args:
        file_path: Path to file
        algorithm: Hash algorithm (md5, sha256)
        
    Returns:
        Hex digest of checksum
    """
    hash_obj = hashlib.new(algorithm)
    with open(file_path, 'rb') as f:
        for chunk in iter(lambda: f.read(4096), b""):
            hash_obj.update(chunk)
    return hash_obj.hexdigest()


def generate_job_id() -> str:
    """
    Generate a unique job ID.

    Returns:
        Job ID string (format: job_YYYYMMDD_HHMMSS_<random>)
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    random_suffix = secrets.token_hex(3)
    return f"job_{timestamp}_{random_suffix}"


#: A PDB id: exactly four ASCII letters or digits.
_PDB_ID = re.compile(r"[0-9A-Za-z]{4}")

#: The characters a sanitised file name keeps as they are; every other one is percent-encoded.
_FILENAME_SAFE = frozenset(string.ascii_letters + string.digits + "._-")


def validate_pdb_id(pdb_id: str) -> bool:
    """Whether *pdb_id* is a PDB id: exactly four ASCII letters or digits (no other script's
    digits, no surrounding space or newline)."""
    return isinstance(pdb_id, str) and _PDB_ID.fullmatch(pdb_id) is not None


def sanitize_filename(filename: str) -> str:
    """*filename* as one safe file-name component: ``[A-Za-z0-9._-]`` kept, every other
    character percent-encoded as its UTF-8 bytes (``%`` itself included), so distinct names
    stay distinct (``urllib.parse.unquote`` gives the name back) and no result holds a path
    separator, ``:`` or NUL.

    Raises ValueError for a name that cannot be a file name: empty, ``.``, ``..`` or holding NUL.
    """
    if filename in ("", ".", "..") or "\x00" in filename:
        raise ValueError(f"not a usable file name: {filename!r}")
    return "".join(
        char if char in _FILENAME_SAFE
        else "".join(f"%{byte:02X}" for byte in char.encode("utf-8", errors="surrogatepass"))
        for char in filename
    )
