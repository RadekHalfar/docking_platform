"""Shared path normalization helpers for host/container workflows."""

from __future__ import annotations

import os
import platform
import posixpath
from pathlib import Path
from typing import Optional


def normalize_path_for_docker(path: str) -> str:
    """Normalize path separators for Docker-friendly JSON payloads."""
    return str(path).replace("\\", "/")


def to_container_path(path: str, workspace_root: Path, container_root: str = "/app") -> str:
    """Convert a host path into container-mounted path when possible.

    - Maps paths under ``workspace_root`` to ``container_root`` (this is the
      common case: a Windows or Linux host path under the project's
      bind-mounted ``orchestrator_output``/``demo_output`` trees, sent to a
      Dockerized MCP service as the equivalent ``/app/...`` path).
    - Keeps absolute Windows paths outside ``workspace_root`` as
      slash-normalized strings.
    - Returns absolute slash-normalized host path for other external
      locations.
    """
    path_str = normalize_path_for_docker(path)
    is_windows_drive_path = len(path_str) >= 3 and path_str[1] == ":" and path_str[2] == "/"

    # A Windows-drive-style string ("C:/...") can't be resolved correctly
    # with POSIX pathlib semantics -- if this code is itself running on
    # Linux (e.g. inside a container that received such a string from a
    # Windows caller), Path() would treat it as *relative* and resolve it
    # against the container's own cwd, producing nonsense. Preserve it
    # as-is in that case. On native Windows, resolving it below is correct
    # and necessary -- it's the only way to tell whether the path is
    # actually under workspace_root and should be remapped.
    if is_windows_drive_path and platform.system() != "Windows":
        return path_str

    abs_path = Path(path_str).resolve()

    try:
        rel_path = abs_path.relative_to(Path(workspace_root).resolve())
        return (Path(container_root) / rel_path).as_posix()
    except ValueError:
        return abs_path.as_posix()


def from_container_path(
    path: str, local_root: Path, container_root: str = "/app/orchestrator_output"
) -> Optional[Path]:
    """Reverse of :func:`to_container_path`: remap a path as an MCP service
    sees it on its own container mount (e.g. an ``"/app/orchestrator_output/
    job_x/..."`` result field) back to *this* process's own local mount of
    the same bind-mounted shared volume.

    Every process that reads the shared ``orchestrator_output/job_<id>/``
    tree -- each MCP service, the orchestrator/CLI process, and the ``ui``
    container -- sees it at a different path. *local_root* is that caller's own view
    of the ``orchestrator_output`` directory itself (``OUTPUT_BASE`` for the
    ``ui`` container, ``WorkflowOrchestrator.output_base`` for the CLI).

    With ``..`` collapsed: a path under *container_root* maps onto *local_root*; a path
    already under *local_root* (a front end whose results hold local paths) is returned
    as it is; any other path gives ``None``, so a result cannot point a reader elsewhere.
    """
    text = normalize_path_for_docker(path)
    container = posixpath.normpath(normalize_path_for_docker(container_root))
    if text.startswith("/"):
        collapsed = posixpath.normpath(text)
        if collapsed == container or collapsed.startswith(container.rstrip("/") + "/"):
            return Path(local_root) / posixpath.relpath(collapsed, container)
    local = Path(os.path.normpath(text))
    root = Path(os.path.normpath(str(local_root)))
    if local.is_absolute() and local.is_relative_to(root):
        return local
    return None
