from datetime import date, timedelta
import json

import pytest
from scipy.stats import nbinom, poisson

from research.nhl_blocks_phase7.replay import Appearance
from research.nhl_sequential.adapter import NHLState, midnight, released_at
from research.nhl_sequential.scoring import score


def test_embargo_dst_and_restored_state():
    start = date(2025, 3, 8)
    state = NHLState()
    games = {"hits": {"7": Appearance("A", "B", "F", "7", 16, 2, "fixture")}}
    with pytest.raises(ValueError, match="unavailable"):
        state.update(start, [games], midnight(start+timedelta(days=1)))
    assert released_at(start).isoformat() == "2025-03-10T00:00:00-04:00"
    for offset in range(5):
        day = start+timedelta(days=offset)
        state.update(day, [games], released_at(day))
    day = start+timedelta(days=6)
    schedule = [("match", {"A": "B", "B": "A"})]
    before = list(state.predict(day, schedule))
    restored = NHLState.restore(json.loads(json.dumps(state.snapshot())))
    assert before == list(restored.predict(day, schedule))
    assert before[0]["confidence"] is None
    assert before[0]["laws"]["position"]["family"] == "negative_binomial"
    with pytest.raises(ValueError, match="Future state"):
        list(state.predict(day-timedelta(days=1), schedule))


@pytest.mark.parametrize(("law", "ref"), [
    ({"family": "negative_binomial", "shape": 2.5, "p": .65}, nbinom(2.5, .65)),
    ({"family": "poisson", "mean": 1.2}, poisson(1.2)),
])
def test_scoring_against_scipy(law, ref):
    crps, loss, zero, upper = score(law, 4, 3)
    expected_crps = sum((ref.sf(k)-(k < 4))**2 for k in range(250))
    assert (crps, loss, zero, upper) == pytest.approx(
        (expected_crps, -ref.logpmf(4), ref.pmf(0), ref.sf(2)))
