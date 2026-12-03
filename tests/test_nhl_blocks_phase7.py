"""Checks for the played-conditional blocks research replay."""
from dataclasses import replace
from datetime import date, timedelta
import math

import pytest

from research.nhl_blocks_phase7.replay import Appearance, Prediction, join, replay


def test_count_scores_match_geometric_and_empirical_references():
    law = Prediction((0, 0, 2, 2, 2), 1, .5)
    empirical, challenger = law.score(1)
    assert empirical[0] == pytest.approx(.4**2 + .6**2)
    assert empirical[1] == math.inf
    assert challenger[0] == pytest.approx(.25 + (1 / 16) / (1 - 1 / 4))
    assert challenger[1] == pytest.approx(-math.log(.25))
    assert challenger[2:] == pytest.approx((.5, .125))


def test_pressure_uses_opponent_blocks_and_missing_rows_are_unjoined():
    key = ("2025-11-07", "example")
    a = Appearance("A", "B", "F", "1", 15, 4, "source")
    b = Appearance("B", "A", "D", "2", 20, 7, "source")
    blocks = {key: {"1": a, "2": b}}
    shots = {key: {"1": replace(a, count=25), "2": replace(b, count=29)}}
    assert list(join(blocks, shots))[0][2] == {"A": [4, 32], "B": [7, 33]}
    assert list(join(blocks, {key: {"1": a}})) == [(key, None, None)]


def test_target_toi_and_target_opportunity_are_not_predictors():
    start = date(2025, 11, 1)
    base = {"1": Appearance("A", "B", "F", "1", 15, 1, "source"),
            "2": Appearance("B", "A", "F", "2", 14, 2, "source")}

    def day(i, rows, totals):
        return ((start + timedelta(days=i)).isoformat(), str(i)), rows, totals

    old = [day(i, base, {"A": [1, 35], "B": [2, 30]}) for i in range(6)]
    normal = replay(old + [day(6, base, {"A": [1, 35], "B": [2, 30]})])
    changed = replay(old + [day(6, {"1": replace(base["1"], toi=2), "2": replace(base["2"], toi=50)},
                                       {"A": [13, 70], "B": [20, 60]})])
    assert normal["paired_player_games"] == 2
    assert normal == changed
