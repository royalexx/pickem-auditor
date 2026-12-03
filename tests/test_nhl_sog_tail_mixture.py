"""Full-count challenger tests. All counts are synthetic."""

from datetime import date, datetime, timedelta, timezone
import math

import pytest

from research.nhl_sog_tail.model import forecast
from research.nhl_sog_tail.replay import report


def row(**kwargs):
    base = {"status": "FORECAST", "stat": "shots on goal", "sample_size": 4,
            "conditioning": "played_with_explicit_stat", "participation_probability": None,
            "histogram": [[2, 2], [4, 2]]}
    return {**base, **kwargs}


def test_full_support_and_crps_against_independent_absolute_distance():
    law = forecast(row())
    shape, rate = 12.5, 4.5
    nb = (rate / (rate + 1)) ** shape
    pmf = []
    for k in range(150):
        pmf.append(.1 * nb + (.45 if k in (2, 4) else 0))
        nb *= (shape + k) / ((k + 1) * (rate + 1))
    reference = sum(abs(k - 3) * weight for k, weight in enumerate(pmf))
    reference -= .5 * sum(abs(i - j) * a * b for i, a in enumerate(pmf) for j, b in enumerate(pmf))
    score = law.score(3)
    assert score["empirical"] == {"crps": .5, "log_loss": None, "infinite_log_loss": True}
    assert score["challenger"]["crps"] == pytest.approx(reference, abs=1e-12)
    assert score["challenger"]["log_loss"] == pytest.approx(-math.log(pmf[3]))
    assert law.probabilities()["challenger"]["five_plus"] == pytest.approx(sum(pmf[5:]))
    assert math.isfinite(law.log_mass(2500))


def test_all_zero_history_and_support_tradeoff():
    law = forecast(row(histogram=[[0, 4]]))
    assert law.log_mass(1) < 0
    assert math.isfinite(law.score(10)["challenger"]["log_loss"])
    assert law.score(0)["challenger"]["log_loss"] > law.score(0)["empirical"]["log_loss"]


@pytest.mark.parametrize("override", [{"histogram": [[2, 3]]}, {"status": "INSUFFICIENT_PLAYED_HISTORY"},
                                      {"participation_probability": .9}, {"histogram": [[True, 4]]}])
def test_rejects_incompatible_baseline_rows(override):
    with pytest.raises(ValueError):
        forecast(row(**override))


def test_replay_excludes_future_archival_observation_and_checks_denominators():
    start = date(2026, 10, 25)
    def game(i, count, delayed=False):
        day = start + timedelta(days=i)
        available = datetime.combine(day, datetime.min.time(), timezone.utc) + timedelta(hours=23)
        if delayed:
            available += timedelta(days=10)
        return day, str(i), available, {"AAA", "BBB"}, {"101": ("AAA", count)}
    games = [game(0, 2), game(1, 4), game(2, 2), game(3, 4),
             game(4, 100, delayed=True), game(5, 3)]
    result = report(games)
    assert result["paired_player_games"] == result["paired_games"] == result["paired_dates"] == 2
    assert result["empirical"]["infinite_log_loss_count"] == 2
    assert result["challenger"]["infinite_log_loss_count"] == 0
    assert result["empirical"]["mean_predicted_five_plus"] == 0
