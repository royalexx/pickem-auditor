"""Independent checks of the two predeclared controls."""

import math

import pytest

from research.nhl_blocks_phase7.controls import controlled_predict
from research.nhl_blocks_phase7.replay import Appearance, predict


def test_same_mean_and_exact_opponent_neutrality():
    own = [Appearance("A", "B", "D", "1", 20, count, "fixture") for count in (0, 1, 2, 1, 2)]
    odds = (own, .08, [16] * 10, [70] * 10, 12, 50)
    laws = controlled_predict(*odds)
    assert laws.full == predict(*odds)
    assert laws.full.shape == laws.neutral.shape
    assert laws.full.counts == laws.neutral.counts
    neutral_mean = laws.neutral.shape * (1 - laws.neutral.probability) / laws.neutral.probability
    assert laws.common_mean / neutral_mean == pytest.approx(math.sqrt(1.2))
    _, _, poisson, _ = laws.score(0)
    assert poisson[1] == pytest.approx(laws.common_mean)
    assert poisson[2] == pytest.approx(math.exp(-laws.common_mean))


def test_league_average_opponent_leaves_full_rule_unchanged():
    own = [Appearance("A", "B", "D", "1", 18, 0, "fixture")] * 5
    laws = controlled_predict(own, .06, [18, 14], [50, 50], 14, 50)
    assert laws.full == laws.neutral
    _, full, _, neutral = laws.score(0)
    assert full == neutral
