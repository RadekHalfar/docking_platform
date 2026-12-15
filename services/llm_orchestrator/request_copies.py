"""Copies of a ligand and co-docking, read from the request's own words.

A small model reads "two ATP" as one ``ATP`` often enough that the parser checks its reply
against the request: a ligand the reply named is given the copies the request counted, and the
words that ask for one box or for separate docks settle ``co_dock``. Only ligands the reply
named are touched, so a reply that dropped a ligand stays as it was.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping

from common.config import MAX_CO_DOCK_LIGANDS_BOUNDS

_COUNT_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "a pair of": 2, "pair of": 2,
}
_COUNT_RE = re.compile(
    r"\b(?P<count>\d+|" + "|".join(w.replace(" ", r"\s+") for w in _COUNT_WORDS) + r")\s+"
    r"(?:(?:copies|molecules|ligands|instances)\s+of\s+)?(?:the\s+)?(?P<ligand>[A-Za-z0-9_]+)\b",
    re.IGNORECASE,
)
_TOGETHER_RE = re.compile(
    r"\b(?:together|co-?\s?dock\w*|copies|(?:one|the\s+same|a\s+single)\s+box)\b", re.IGNORECASE
)
_APART_RE = re.compile(
    r"\b(?:separately|individually|each\s+on\s+its\s+own|one\s+at\s+a\s+time|screen\w*)\b",
    re.IGNORECASE,
)


#: One past the largest co-dock cap any configuration allows. A request counts in words a
#: person types, so a count can be any size; the copies are a list in this process before any
#: Tool service sees them, and the service refuses anything past its own cap anyway. Counting
#: no higher than this keeps a request for millions of copies from filling memory here, and
#: still leaves the refusal to the service, which names its own cap.
_COUNT_CEILING = MAX_CO_DOCK_LIGANDS_BOUNDS[1] + 1


def _counts(request: str) -> Dict[str, int]:
    """The copy count the request gives each word it counts, keyed case-insensitively; no count
    is read higher than :data:`_COUNT_CEILING`."""
    counts: Dict[str, int] = {}
    for match in _COUNT_RE.finditer(request):
        word = re.sub(r"\s+", " ", match["count"].lower())
        count = int(word) if word.isdigit() else _COUNT_WORDS[word]
        counts[match["ligand"].casefold()] = min(count, _COUNT_CEILING)
    return counts


def _with_copies(ligand_ids: List[str], counts: Mapping[str, int]) -> List[str]:
    """*ligand_ids* with each counted ligand topped up to its count, copies kept together."""
    result = list(ligand_ids)
    for ligand in dict.fromkeys(ligand_ids):
        missing = counts.get(ligand.casefold(), 0) - ligand_ids.count(ligand)
        if missing > 0:
            last = max(i for i, item in enumerate(result) if item == ligand)
            result[last + 1:last + 1] = [ligand] * missing
    return result


def read_copies(request: str, parameters: Mapping[str, Any]) -> Dict[str, Any]:
    """*parameters* (the LLM's reply) with copies and ``co_dock`` read from *request*.

    - A ligand the reply named fewer times than the request counts ("two ATP", "2 HEM
      molecules", "a pair of ATP") gets the missing copies, and the run co-docks.
    - Words asking for separate docks ("each on its own", "separately", "screen") set
      ``co_dock`` false; words asking for one box ("together", "co-dock", "copies", "one box")
      set it true.
    - Otherwise a reply's ``co_dock`` stands, except that ``co_dock`` true with neither
      copies nor a word asking for it is false. Copies the reply gave without ``co_dock`` are
      left so, for the source rule to refuse.
    A reply without ``ligand_ids`` (a folder, or no ligands) is returned unchanged."""
    result = dict(parameters)
    ligand_ids = result.get("ligand_ids")
    if not isinstance(ligand_ids, list) or not ligand_ids:
        return result

    topped_up = _with_copies(ligand_ids, _counts(request))
    result["ligand_ids"] = topped_up
    has_copies = len({ligand.casefold() for ligand in topped_up}) < len(topped_up)

    if _APART_RE.search(request):
        result["co_dock"] = False
    elif _TOGETHER_RE.search(request) or topped_up != ligand_ids:
        result["co_dock"] = True
    elif result.get("co_dock") is True and not has_copies:
        result["co_dock"] = False
    return result
