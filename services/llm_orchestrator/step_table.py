"""The Workflow's step table: each Step's name, the Steps whose results it consumes, and its work.

``execute_workflow`` runs the table's rows in order through one loop, which applies the Stop
guard, the reload, the report, the checkpoint and the recording to every row alike.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Collection, Dict, List, Mapping, Sequence, Tuple


@dataclass(frozen=True)
class Step:
    """One row of the step table.

    ``upstream`` names the Steps whose earlier result this Step's work consumes; a Step rerun
    without its dependents would leave their results describing inputs that are gone, which
    :func:`check_services_list` refuses. ``rerun_keeps_dependents`` marks a Step whose rerun
    leaves its dependents' inputs valid: a re-download keeps the files of the input kind that did
    not change.
    """

    name: str
    run: Callable[[Any], Mapping[str, Any]]
    upstream: frozenset = frozenset()
    rerun_keeps_dependents: bool = False


class ServicesListError(ValueError):
    """A services list the step table cannot run as asked: a name it does not hold, or a list that
    would leave an earlier result of a later Step stale."""

    def __init__(self, services: Sequence[str], stale: Sequence[str] = (), unknown: Sequence[str] = ()):
        self.services: Tuple[str, ...] = tuple(services)
        self.stale: Tuple[str, ...] = tuple(stale)
        if unknown:
            message = f"services {list(self.services)} name no Step of the Workflow: {', '.join(map(repr, unknown))}"
        else:
            message = (f"services {list(self.services)} would leave the earlier results of "
                       f"{', '.join(self.stale)} stale; list them too")
        super().__init__(message)


def _dependents(steps: Sequence[Step]) -> Dict[str, List[str]]:
    """For each Step, the Steps that consume its result, directly or through others, in table order."""
    direct: Dict[str, set] = {row.name: set() for row in steps}
    for row in steps:
        for name in row.upstream:
            direct.setdefault(name, set()).add(row.name)
    closure: Dict[str, List[str]] = {}
    for row in steps:
        seen: set = set()
        todo = list(direct[row.name])
        while todo:
            name = todo.pop()
            if name not in seen:
                seen.add(name)
                todo.extend(direct.get(name, ()))
        closure[row.name] = [other.name for other in steps if other.name in seen]
    return closure


def check_services_list(services: Sequence[str], earlier: Collection[str], steps: Sequence[Step]) -> None:
    """Refuse a services list the table cannot run without leaving a result stale.

    *earlier* names the Steps with a result already in the Job. A name not in *steps* is refused
    whatever the Job holds. A listed Step's dependents (``upstream``, transitively) must be listed
    too when they hold an earlier result, unless the Step's rerun keeps them valid.

    Raises :class:`ServicesListError`.
    """
    names = [row.name for row in steps]
    unknown = [name for name in services if name not in names]
    if unknown:
        raise ServicesListError(services, unknown=unknown)
    listed = set(services)
    dependents = _dependents(steps)
    keeps = {row.name for row in steps if row.rerun_keeps_dependents}
    stale = {
        name
        for step in listed - keeps
        for name in dependents[step]
        if name not in listed and name in earlier
    }
    if stale:
        raise ServicesListError(services, stale=[name for name in names if name in stale])
