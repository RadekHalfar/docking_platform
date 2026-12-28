"""A box the LLM read is kept only when the user typed its numbers.

A small model fills ``center`` and ``box_size`` from its prompt's examples, or drops a minus
sign, often enough that every reader checks its reply against the user's own text: a box any
of whose numbers the text does not hold, sign included, is dropped, so the front end asks for
it as it does when none was given. A number counts when it stands alone in the text, so the
``1`` of ``1HSG`` and the ``7`` of ``6lu7`` never do; an ``x`` or ``×`` between two numbers
(``20x22x24``) and an ``Å`` after one separate them as a space does. Values compare as floats.

Beside that rule, :func:`names_parameter` answers whether a text asks for one Parameter at all.
The CLI's clarification loop keeps an answer's updates for the Parameter it asked about and for
any other the answer names, so one answer cannot set a Parameter it never mentioned. The words
each Parameter is named by live in ``parameter_words.json``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Mapping, Tuple

from . import workflow_definition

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


#: The one home of the words each Parameter is named by.
WORDS_PATH = Path(__file__).with_name("parameter_words.json")


@dataclass(frozen=True)
class ParameterWords:
    """The vocabulary the config states: the everyday ``words`` each Parameter is asked for by
    (beside its table name), and per Parameter the ``qualifiers`` -- phrases in which one of its
    words only qualifies another Parameter, so it does not name this one."""

    words: Mapping[str, Tuple[str, ...]]
    qualifiers: Mapping[str, Tuple[str, ...]]


@lru_cache(maxsize=None)
def _words(path: str) -> ParameterWords:
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    return ParameterWords(
        words={k: tuple(v) for k, v in document["words"].items()},
        qualifiers={k: tuple(v) for k, v in document.get("qualifiers", {}).items()},
    )


def load_parameter_words(path: Path = WORDS_PATH) -> ParameterWords:
    """The vocabulary as *path* states it."""
    return _words(str(path))


def _whole_words(phrase: str) -> str:
    """*phrase* as a pattern matching it as whole words, whatever the spacing between them."""
    pattern = r"\s+".join(re.escape(word) for word in phrase.split())
    return rf"(?<![\w-]){pattern}(?![\w-])"


def _says(text: str, phrase: str) -> bool:
    """Whether *text* holds *phrase* as whole words (any spacing between them)."""
    return re.search(_whole_words(phrase), text) is not None


def names_parameter(text: str, name: str) -> bool:
    """Whether *text* asks for the Parameter *name*: its table name (written with ``_`` or with
    a space) or one of its everyday words from ``parameter_words.json``.

    A word that only qualifies another Parameter does not name this one: "box center
    13 22.5 5.5" and "center of the box" name ``center`` alone, although both hold the box
    size's word "box". The deterministic question for the centre is itself worded "Please
    provide docking box center", so an answer that echoes it must not set the box size.

    A name the Parameter table does not hold is never named.
    """
    if name not in workflow_definition.PARAMETERS:
        return False

    lowered = (text or "").lower()
    vocabulary = load_parameter_words()
    for phrase in vocabulary.qualifiers.get(name, ()):
        # The same pattern the words themselves are looked for with, so the two halves of the
        # rule agree about spacing: "box  center" qualifies the centre as "box center" does.
        lowered = re.sub(_whole_words(phrase), " ", lowered)

    spellings = (name, name.replace("_", " ")) + vocabulary.words.get(name, ())
    return any(_says(lowered, spelling) for spelling in spellings)
