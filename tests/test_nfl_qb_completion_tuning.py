from datetime import datetime, timedelta, timezone

import pytest

from scripts.nfl_qb_completion_tuning import CompletionState, GRID, attempt_law


def test_team_weight_grid_reduces_same_team_weight():
    strong = attempt_law([10] * 4, [30] * 6, 6)
    weak = attempt_law([10] * 4, [30] * 6, 18)
    assert strong["components"] == [[10.5, .5], [30.5, pytest.approx(.5)]]
    assert weak["components"] == [[10.5, .75], [30.5, pytest.approx(.25)]]


def test_matured_daily_player_and_team_outcome_updates_law_and_zero_prior():
    state = CompletionState()
    freeze = datetime(2015, 10, 25, tzinfo=timezone.utc)
    target = {"season": 2015, "week": "2015-07", "event_id": "target", "team_id": "A"}
    base_record = {"start": "qb", "attempts": {"qb": 25}, "completions": {"qb": 16},
                   "team_attempts": 25, "reconciled_attempts": True, "snaps": {}}
    for i in range(5, 1, -1):
        historic = {**target, "event_id": str(i), "kickoff": freeze - timedelta(days=7 * i),
                    "available": freeze - timedelta(days=7 * i - 3), "opponent": "B"}
        state.settle(historic, base_record)
    first = state.predict(target, freeze, GRID, True)
    assert first["n_player"] == first["n_team"] == 4
    assert first["laws"]["6-20-12"][1] == .5
    settled = {**target, "kickoff": freeze + timedelta(hours=1),
               "available": freeze + timedelta(days=3), "opponent": "B"}
    state.settle(settled, {**base_record, "attempts": {"qb": 0}, "completions": {"qb": 0}})
    later = state.predict({**target, "event_id": "future"}, freeze + timedelta(days=7), GRID, True)
    assert later["n_player"] == later["n_team"] == 5
    assert later["n_prior_presumptions"] == 1
    assert later["laws"]["6-20-12"][1] == pytest.approx(10 / 13)
    assert later["laws"]["6-20-12"][0] != first["laws"]["6-20-12"][0]
