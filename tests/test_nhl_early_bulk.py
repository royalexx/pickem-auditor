from types import SimpleNamespace

import pytest

from research.nhl_early_bulk.normalize import exact_count, verify_join, workload
from research.nhl_early_bulk.sog_grid import component_scores
from research.nhl_sequential.scoring import score


def test_old_box_has_explicit_zero_and_positive_workload():
    assert exact_count(0) == 0
    assert exact_count(float("nan")) is None
    assert exact_count(1.5) is None
    assert workload("00:00") is None
    assert workload("12:60") is None
    assert workload("12:30") == 12.5


def test_schedule_join_fails_closed():
    games = {"2016020001": ("2016-10-10", "H", "A")}
    row = SimpleNamespace(game_id=2016020001, game_date="2016-10-10", team_abbrev="A", home_away="away")
    assert verify_join(row, games)[-1] == ("A", "H")
    row.game_date = "2016-10-11"
    with pytest.raises(ValueError, match="Box/schedule disagreement"):
        verify_join(row, games)


def test_grid_formula_preserves_native_law():
    empirical = {"family": "empirical", "histogram": [(0, 3), (2, 2)], "sample_size": 5}
    nb = {"family": "negative_binomial", "shape": 4.5, "p": .75}
    for result, weight in zip(component_scores(empirical, nb, 1, (.05, .1, .2)), (.05, .1, .2)):
        mixture = {"family": "mixture", "weights": [1-weight, weight], "components": [empirical, nb]}
        assert result == pytest.approx(score(mixture, 1, 5))
