"""Path confinement: where a Tool's path arguments may point.

A service's *path roots* are folders on its own file system (``ServerSettings.path_roots``). A
*work folder* is a first-level folder under a path root (a Job folder under
``/app/orchestrator_output``). Each path argument of a call must be absolute and must resolve
(symbolic links followed, ``..`` collapsed) to a work folder or a path below one, and all of one
call's paths must lie in the same work folder. The rule judges where a path resolves, not whether
it exists, so a missing input still reaches the Tool, which reports it.
"""

from __future__ import annotations

import os
from collections import Counter
from pathlib import Path
from typing import Any, Iterator, List, Mapping, Optional, Sequence, Tuple, Union

#: Why a path is refused (the text after the argument's name).
NOT_A_STRING = "must be a path (a string)"
NOT_ABSOLUTE = "must be an absolute path"
HAS_NUL = "must not hold a NUL character"
OUTSIDE = "must lie inside a work folder (a folder directly under one of the path roots)"
NOT_ENTRIES = "must be a list of objects"
SECOND_FOLDER = "must lie in the same work folder as the call's other paths"


class PathRefused(ValueError):
    """A path argument points somewhere the call may not reach; *argument* names it."""

    def __init__(self, argument: str, reason: str):
        self.argument = argument
        self.reason = reason
        super().__init__(f"{argument}: {reason}")


def _values(arguments: Mapping[str, Any], name: str) -> Iterator[Any]:
    """The values *name* gives in *arguments*: a plain name's value (each element of a list), or
    ``list[].field``'s field in each object of the list. Absent names, absent fields and ``None``
    give nothing: whether an argument may be left out is the Tool's ``required``."""
    if "[]." in name:
        list_name, field = name.split("[].", 1)
        entries = arguments.get(list_name)
        if entries is None:
            return
        if not isinstance(entries, list):
            raise PathRefused(name, NOT_ENTRIES)
        for entry in entries:
            if not isinstance(entry, Mapping):
                raise PathRefused(name, NOT_ENTRIES)
            if entry.get(field) is not None:
                yield entry[field]
        return
    value = arguments.get(name)
    if value is None:
        return
    yield from (value if isinstance(value, list) else [value])


def _work_folder(path: str, roots: Sequence[Path]) -> Optional[Path]:
    """The work folder *path* resolves into, or ``None`` when it resolves to no work folder."""
    resolved = Path(os.path.realpath(path))
    for root in roots:
        if resolved.is_relative_to(root) and resolved != root:
            return root / resolved.relative_to(root).parts[0]
    return None


def confine(
    arguments: Mapping[str, Any],
    path_arguments: Sequence[str],
    roots: Sequence[Union[str, Path]],
) -> None:
    """Refuse (:class:`PathRefused`) a call whose path arguments leave one work folder.

    *path_arguments* name the arguments that hold paths: a name (a string or a list of strings)
    or ``list[].field`` (a field of each object of a list). A call spanning two work folders
    names an argument outside the folder most of its paths share (on a tie, the later one).
    """
    resolved_roots = [Path(os.path.realpath(root)) for root in roots]
    found: List[Tuple[str, Path]] = []
    for name in path_arguments:
        for value in _values(arguments, name):
            if not isinstance(value, str):
                raise PathRefused(name, NOT_A_STRING)
            if "\x00" in value:
                raise PathRefused(name, HAS_NUL)
            if not os.path.isabs(value):
                raise PathRefused(name, NOT_ABSOLUTE)
            folder = _work_folder(value, resolved_roots)
            if folder is None:
                raise PathRefused(name, OUTSIDE)
            found.append((name, folder))
    if not found:
        return
    counts = Counter(folder for _, folder in found)
    shared = max(counts, key=lambda folder: counts[folder])  # the first seen wins a tie
    for name, folder in found:
        if folder != shared:
            raise PathRefused(name, SECOND_FOLDER)
