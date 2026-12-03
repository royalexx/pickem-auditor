from datetime import date,timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from research.nhl_sequential.adapter import midnight,released_at
from research.nhl_skater_toi.replay import Candidate,MAX_SECONDS,State,cdf_arrays,score,seconds


def test_regular_season_integer_second_support():
    assert seconds(.016667) == 1
    assert seconds(60.016667) == 3601
    assert seconds(65.) == 3900
    with pytest.raises(ValueError,match="support"):
        seconds(65.01)
    with pytest.raises(ValueError,match="resolution"):
        seconds(.01)


def test_score_in_minutes_on_exact_two_point_distribution():
    fixture = Candidate("g","A","1","F","low",(60,120),"unavailable",None)
    first,second = cdf_arrays(fixture)
    assert np.array_equal(first,second)
    assert score(first,90) == pytest.approx({"crps":.25,"bias":0,"coverage_80":1,"width_80":1})
    assert len(first) == MAX_SECONDS+1 and first[-1] == 1.


def test_state_rejects_unreleased_toi_and_excludes_candidate_from_team_pool():
    first = date(2015,1,1)
    state = State()
    a = SimpleNamespace(team="A",role="F")
    with pytest.raises(ValueError,match="embargo"):
        state.push(first,[("1",a,800,("F","mid"))],midnight(first+timedelta(days=1)))
    for index in range(6):
        day = first+timedelta(days=index)
        rows = [("1",a,800,("F","mid"))]+[(str(j+2),a,830,("F","mid")) for j in range(10)]
        state.push(day,rows,released_at(day))
    candidates = list(state.slate(first+timedelta(days=7),[("g",{"A":"B","B":"A"})]))
    target = next(row for _,pid,row in candidates if pid=="1")
    assert target.peer_source == "team"
    assert target.peer_counts[800] == 0
    assert target.peer_counts[830] == 60
