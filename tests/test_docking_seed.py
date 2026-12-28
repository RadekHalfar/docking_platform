"""The minted docking seed: what a run gets when its caller names none.

    python3 -m pytest tests/test_docking_seed.py -p no:cacheprovider
"""

from __future__ import annotations

import pytest

from common import docking_seed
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


@pytest.mark.parametrize("drawn, expected", [(0, 1), (MAX_SEED - 1, MAX_SEED)])
def test_the_minted_seed_spans_one_to_max_seed(monkeypatch, drawn, expected):
    """The two ends of the range, which random draws cannot show: the smallest draw mints 1, never
    0 (the binary's own "choose one"), and the largest mints MAX_SEED, never one above it, which is
    no longer a signed 32-bit integer."""
    asked = []
    monkeypatch.setattr(docking_seed.secrets, "randbelow",
                        lambda below: asked.append(below) or drawn)

    assert docking_seed.new_seed() == expected
    assert asked == [MAX_SEED]


class TestTheSeedARequestNames:
    """The published Tool and the request schema both say "0 or above", and nothing validates a
    request against that schema at run time, so the step that takes the seed has to refuse one
    the Tool does not accept rather than pass it to the binary."""

    @pytest.mark.parametrize("given", [0, 1, 7, docking_seed.MAX_SEED])
    def test_a_seed_the_tool_accepts_comes_back_unchanged(self, given):
        assert docking_seed.validate_seed(given) == given

    @pytest.mark.parametrize("given", [-1, -5, docking_seed.MAX_SEED + 1, 2 ** 64])
    def test_a_seed_outside_the_binarys_range_is_refused(self, given):
        with pytest.raises(ValueError, match="seed"):
            docking_seed.validate_seed(given)

    @pytest.mark.parametrize("given", [2.5, "7", None, True, [1]])
    def test_a_seed_that_is_not_a_whole_number_is_refused(self, given):
        """`int(2.5)` would silently dock with 2, and `True` is not a seed, though Python counts
        it as the integer 1."""
        with pytest.raises(ValueError, match="seed"):
            docking_seed.validate_seed(given)
