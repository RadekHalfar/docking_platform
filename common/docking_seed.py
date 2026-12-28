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
