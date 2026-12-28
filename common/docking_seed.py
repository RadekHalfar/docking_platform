"""The random seed one docking run searches with.

Both of the binary's searches honour ``--seed``, and it never reports the seed it chose itself,
so a reproducible dock needs a seed of ours. ``--seed 0``, the binary's fallback, means "choose
one" and is not reproducible, so a minted seed is never 0.
"""

from __future__ import annotations

import secrets

#: The largest seed minted here: the binary's seed is a signed 32-bit integer.
MAX_SEED = 2 ** 31 - 1


def new_seed() -> int:
    """A fresh docking seed, 1 to :data:`MAX_SEED`."""
    return secrets.randbelow(MAX_SEED) + 1


def validate_seed(seed: object) -> int:
    """Return *seed* if the Tool accepts it, else raise ValueError.

    The published Tool and the request schema both say a seed is a whole number from 0 up, and no
    request is validated against that schema at run time, so a seed a caller names is checked here
    before it reaches the binary: ``2.5`` would otherwise dock with 2, and a number outside the
    binary's signed 32-bit range would be read as something else entirely.
    """
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError(f"Invalid seed {seed!r}: expected a whole number from 0 to {MAX_SEED}")
    if not 0 <= seed <= MAX_SEED:
        raise ValueError(f"Invalid seed {seed}: expected a whole number from 0 to {MAX_SEED}")
    return seed
