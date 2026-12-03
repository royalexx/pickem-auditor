from datetime import datetime, timedelta, timezone

import pytest

from scripts.nfl_presumed_qb_carries import CarriesState, carry_label, participation


def test_carry_zero_requires_explicit_or_reconciled_evidence():
    record = {"rush": {"rb": 20, "qb": 2}, "team_carries": 22}
    assert carry_label(record, "qb") == ("explicit", 2)
    assert carry_label(record, "presumed") == ("team_reconciled_absence", 0)
    assert carry_label({**record, "team_carries": 23}, "presumed")[1] is None
    missing = {**record, "rush": {"rb": 22, "presumed": None}}
    assert carry_label(missing, "presumed") == ("missing_player_count", None)
    assert carry_label({"rush": {"rb": 0}, "team_carries": 0}, "presumed")[1] is None


def test_wrong_presumption_settles_without_replacing_candidate():
    state = CarriesState()
    kickoff = datetime(2015, 10, 25, 18, tzinfo=timezone.utc)
    game = {"event_id": "current", "team_id": "A", "week": "2015-07", "season": 2015, "kickoff": kickoff}
    old = {"start": "qb1", "rush": {"qb1": 3, "rb": 20}, "team_carries": 23, "snaps": {}}
    for weeks in (4, 3, 2, 1):
        state.settle({**game, "event_id": str(weeks), "kickoff": kickoff - timedelta(weeks=weeks)}, old)
    frozen = state.predict(game, kickoff - timedelta(hours=1), (24,))
    assert frozen["player"] == "qb1"
    assert frozen["continuity"] == "stable"
    assert frozen["rate"] == pytest.approx(3.125)
    final = {"start": "qb2", "rush": {"qb2": 4, "rb": 20}, "team_carries": 24, "snaps": {}}
    assert participation(final, "qb1") == "other_starter_presumed_qb_snaps_unavailable"
    state.settle(game, final)
    assert state.totals[2015]["stable"] == state.zeros[2015]["stable"] == 1
    assert frozen["zero_mass"]["24"] == .5
    assert len(state.starts["qb1"]) == 4
