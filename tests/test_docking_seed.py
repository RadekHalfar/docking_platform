"""The minted docking seed: what a run gets when its caller names none.

    python3 -m pytest tests/test_docking_seed.py -p no:cacheprovider
"""

from __future__ import annotations

from common.docking_seed import MAX_SEED, new_seed


def test_a_minted_seed_is_one_the_binary_searches_with():
    """0 is the binary's own "choose one", which is not reproducible, and the seed is a signed
    32-bit integer there."""
    seeds = [new_seed() for _ in range(200)]

    assert all(isinstance(seed, int) for seed in seeds)
    assert all(1 <= seed <= MAX_SEED for seed in seeds)


def test_two_minted_seeds_differ():
    """Two runs of the same inputs must be told apart by the seed each recorded."""
    seeds = {new_seed() for _ in range(50)}

    assert len(seeds) == 50
