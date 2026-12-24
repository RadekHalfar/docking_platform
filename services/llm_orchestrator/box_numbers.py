"""A box the LLM read is kept only when the user typed its numbers.

A small model fills ``center`` and ``box_size`` from its prompt's examples, or drops a minus
sign, often enough that every reader checks its reply against the user's own text: a box any
of whose numbers the text does not hold, sign included, is dropped, so the front end asks for
it as it does when none was given. A number counts when it stands alone in the text, so the
``1`` of ``1HSG`` and the ``7`` of ``6lu7`` never do; an ``x`` or ``×`` between two numbers
(``20x22x24``) and an ``Å`` after one separate them as a space does. Values compare as floats.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping

BOX_KEYS = ("center", "box_size")

_NUMBER_RE = re.compile(
    r"(?:(?<![\w.])|(?<=\d[x×]))"  # nothing glued before it, or a number and an x
    r"-?\d+(?:\.\d+)?"
    r"(?:(?![\w.])|(?=[x×]-?\d)|(?=Å))"  # nothing glued after it, an x and a number, or Å
)


def typed_numbers(text: str) -> List[float]:
    """The signed decimals standing alone in *text*, in order."""
    return [float(n) for n in _NUMBER_RE.findall(text or "")]


def _untyped(value: Any, typed: set) -> bool:
    """Whether box *value* holds a number not in *typed*. Its shape is the
    parser's concern: a box of two numbers the user typed is passed on."""
    numbers = value if isinstance(value, (list, tuple)) else [value]
    return any(isinstance(v, (int, float)) and not isinstance(v, bool) and float(v) not in typed for v in numbers)


def keep_typed_boxes(user_text: str, parameters: Mapping[str, Any]) -> Dict[str, Any]:
    """*parameters* without a ``center`` or ``box_size`` holding a number *user_text* does not."""
    typed = set(typed_numbers(user_text))
    return {k: v for k, v in parameters.items() if k not in BOX_KEYS or not _untyped(v, typed)}
