from datetime import datetime, timedelta, timezone

import pytest

from scripts.nfl_rb_committee_2025 import (
    candidate_models, forecast, is_committee, measures, mixture, outcome, rb_pool,
)


def row(position, carries):
    return {"position": position, "carries": carries}


def test_rb_pool_reconciles_all_positions_before_excluding_non_rb():
    rows = {"rb": row("RB", "16"), "qb": row("QB", "5"), "fb": row("FB", "2")}
    assert rb_pool({"carries": "23"}, rows) == {"rb": 16}
    assert rb_pool({"carries": "22"}, rows) is None
    assert rb_pool({"carries": "23"}, {**rows, "qb": row("", "5")}) is None
    assert rb_pool({"carries": "23"}, {**rows, "qb": row("QB", "")}) is None


def test_played_zero_requires_positive_offense_snaps_and_observed_count():
    assert outcome(row("RB", "0"), 2) == ("observed_played", 0)
    assert outcome(row("RB", "1"), None) == ("observed_played", 1)
    assert outcome(row("RB", "0"), 0) == ("observed_zero_offensive_snaps", None)
    assert outcome(row("RB", "0"), None) == ("explicit_zero_unresolved_snaps", None)
    assert outcome(None, 20) == ("positive_snaps_missing_carries", None)
    assert outcome(None, None) == ("missing_stat_and_snaps", None)


def test_committee_pmf_conserves_state_pool_and_explicit_other():
    assert not is_committee({"a": 10, "b": 0})
    assert not is_committee({"a": 0, "b": 0})
    assert is_committee({"a": 15, "b": 5})
    pool = {"a": 15, "b": 5}
    history = [(None, pool, {"a": ("observed_played", 15)})] * 3
    control, components = candidate_models(history)
    assert set(control) == {"a"}
    assert components[True][0] == .8
    assert all(shares["a"] + other == pytest.approx(1) and other == pytest.approx(.25)
               for _, _, shares, other in components.values())
    probabilities = mixture(components, "a", 18)
    assert sum(probabilities) == pytest.approx(1)
    assert sum(i * p for i, p in enumerate(probabilities)) == pytest.approx(15)
    assert measures(probabilities, 18)["zero_mass_actual"] == 0


def test_never_credited_candidate_exposes_infinite_loss_without_dropping_row():
    prior = (None, {"other": 15, "a": 0}, {"a": ("observed_played", 0)})
    control, components = candidate_models([prior] * 3)
    assert control["a"] > 0
    probabilities = mixture(components, "a", 1)
    rejected = measures(probabilities, 1)
    assert probabilities == pytest.approx([1.])
    assert rejected["log_loss"] is None
    assert rejected["zero_mass_actual"] == 1
    assert rejected["crps"] == pytest.approx(1.)


def test_forecast_rejects_current_week_and_prior_labels_after_freeze():
    kickoff = datetime(2025, 12, 7, 17, tzinfo=timezone.utc)
    target = {"kickoff": kickoff, "week": "2025-14"}
    game = {"week": "2025-13", "available": kickoff - timedelta(hours=1)}
    past = (game, {"a": 15}, {"a": ("observed_played", 15)})
    late = ({**game, "available": kickoff}, {"b": 200}, {"b": ("observed_played", 200)})
    current = ({**game, "week": "2025-14"}, {"b": 200}, {"b": ("observed_played", 200)})
    assert forecast(target, [past] * 3 + [late, current]) == forecast(target, [past] * 3)
    assert forecast(target, [past] * 2 + [late, current]) == (2, {}, {})
