from datetime import date, timedelta

import pytest

from research.nhl_goalie_start.replay import Rotation, brier_log
from research.nhl_sequential.adapter import midnight, released_at


def test_rotation_uses_locked_previous_day_probabilities():
    first = date(2015, 1, 1)
    state = Rotation()
    state.update(first, [("A","1",[])], released_at(first))
    state.update(first+timedelta(days=1), [("A","2",["1"])], released_at(first+timedelta(days=1)))
    day = first+timedelta(days=5)
    prior = state.forecast_slate(day, [("g1", {"A":"B","B":"A"})], (0.,.5))[0]
    with pytest.raises(ValueError, match="outside chronological release"):
        state.update(day, [("A","2",prior["named_candidates"])], midnight(day+timedelta(days=1)))
    next_row = state.forecast_slate(day+timedelta(days=1), [("g2", {"A":"C","C":"A"})], (0.,.5))[0]
    assert next_row["back_to_back"]
    assert next_row["named_candidates"] == ["1","2"]
    assert next_row["models"]["0.5"] == pytest.approx(next_row["models"]["0.0"])
    assert next_row["models"]["0.5"]["other"] == pytest.approx(2/11)
    assert sum(next_row["models"]["0.5"].values()) == pytest.approx(1.)


def test_previous_locked_favorite_is_downweighted_and_other_stays():
    first = date(2015, 1, 1)
    state = Rotation()
    for index, player in enumerate(("1","2","1","1")):
        day = first+timedelta(days=index)
        state.update(day, [("A",player,[])], released_at(day))
    day = first+timedelta(days=6)
    teams = {"A":"B","B":"A"}
    original = state.forecast_slate(day, [("g1",teams)], (0.,.5))[0]["models"]
    assert original["0.5"]["1"] > original["0.0"]["1"]
    b2b = state.forecast_slate(day+timedelta(days=1), [("g2",teams)], (0.,.5))[0]["models"]
    assert b2b["0.5"]["1"] < b2b["0.0"]["1"]
    assert b2b["0.5"]["other"] == b2b["0.0"]["other"]


def test_other_is_scored_and_a_released_trade_removes_old_team_name():
    start = date(2015, 1, 1)
    state = Rotation()
    state.update(start,[("A","1",[])],released_at(start))
    day = start+timedelta(days=1)
    state.update(day,[("B","1",[])],released_at(day))
    future = start+timedelta(days=6)
    rows = state.forecast_slate(future,[("g",{"A":"B","B":"A"})],(0.,.5))
    assert rows[0]["models"]["0.0"] == {"other":1.}
    assert rows[1]["named_candidates"] == ["1"]
    assert brier_log(rows[0]["models"]["0.0"],"other") == (0.,0.)
