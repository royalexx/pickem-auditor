from datetime import date, timedelta

import numpy as np
import pytest
from scipy.stats import nbinom

from research.nhl_hits_phase7 import replay


def test_count_control_and_mixture_against_independent_mass_sum():
    history = [replay.Appearance("A", "B", "F", hits, toi)
               for hits, toi in zip([0, 1, 0, 4, 1], [9, 10, 15, 20, 25])]
    role = {"hits": 100, "minutes": 1000, "games": 80}
    control, mixture = replay.forecast(history, role)
    shape = 6 + 5 * 100.5 / 80.5
    rate = 79 + 5 * 1000 / 80
    counts = np.arange(150)
    control_mass = nbinom.pmf(counts, shape, 10 / 11)
    mixture_mass = np.mean([nbinom.pmf(counts, shape, rate / (rate + toi))
                            for toi in (9, 10, 15, 20, 25)], axis=0)
    for law, mass in ((control, control_mass), (mixture, mixture_mass)):
        assert sum(mass) == pytest.approx(1)
        actual = 3
        assert law.score(actual) == pytest.approx((
            sum((np.cumsum(mass) - (counts >= actual)) ** 2),
            -np.log(mass[actual]),
            mass[0],
            sum(mass[3:]),
        ))


def test_earlier_date_only_and_missing_outcome_distinct_from_zero(monkeypatch):
    start = date(2026, 1, 6)
    history = {"one": replay.Appearance("A", "B", "F", 2, 14),
               "two": replay.Appearance("A", "B", "F", 1, 16),
               "other": replay.Appearance("B", "A", "D", 1, 19)}
    games = {(start - timedelta(days=age), f"past-{age}"): history.copy()
             for age in range(1, 6)}
    games[start, "target-a"] = {
        "one": replay.Appearance("A", "B", "D", 0, 41),
        "other": replay.Appearance("B", "A", "D", 3, 40),
    }
    games[start, "target-b"] = {
        "one": replay.Appearance("A", "B", "D", 5, 52),
        "other": replay.Appearance("B", "A", "D", 3, 54),
    }
    actual_forecast = replay.forecast
    inputs = []

    def capture(prior, role):
        inputs.append((list(prior), dict(role)))
        return actual_forecast(prior, role)

    monkeypatch.setattr(replay, "forecast", capture)
    scored, coverage = replay.replay(games)
    assert inputs[:3] == inputs[3:]
    assert [actual for _, _, actual, _ in scored] == [0, 3, 5, 3]
    assert coverage["candidates"] == 6
    assert coverage["no_matched_explicit_played_hit_result"] == 2
    assert coverage["explicit_played_rows_without_pair"] == 0


def test_rejects_unpinned_input(tmp_path):
    source = tmp_path / "hits.jsonl.gz"
    source.write_bytes(b"wrong archive")
    with pytest.raises(ValueError, match="Unexpected NHL hits archive"):
        replay.load_games(source)
