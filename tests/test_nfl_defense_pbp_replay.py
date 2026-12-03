from datetime import datetime, timedelta, timezone

import pytest

from scripts.nfl_defense_pbp_replay import forecast_run, nb_metrics
from scripts.nfl_defense_pbp_volume import aggregate


def test_eligible_plays_and_exact_duplicates():
    base = {"game_id": "g", "posteam": "A", "defteam": "B", "play_id": 1, "season_type": "REG",
            "play_type": "pass", "pass_attempt": 0, "rush_attempt": 0, "sack": 0, "qb_dropback": 1,
            "two_point_attempt": 0}
    plays = [base, base, {**base, "play_id": 2, "play_type": "no_play"},
             {**base, "play_id": 3, "two_point_attempt": 1}]
    volume, dropped = aggregate(plays, {("g", "A"): "B"})
    assert volume == {("g", "A"): 1}
    assert dropped == {"exact_duplicate": 1, "nullified_or_admin": 1, "two_point_attempt": 1}
    with pytest.raises(ValueError, match="conflicting"):
        aggregate([base, {**base, "sack": 1}], {("g", "A"): "B"})


def test_negative_binomial_zero_case_and_exact_mass():
    assert nb_metrics(0, 0)["crps"] == 0
    assert nb_metrics(0, 1)["log_loss"] is None
    assert nb_metrics(8, 0)["p_zero"] == pytest.approx(.5**8)


def test_target_volume_and_outcome_cannot_change_frozen_forecast(tmp_path):
    day = datetime(2015, 12, 20, 18, tzinfo=timezone.utc)
    schedule, volumes, defenders = [], {}, []
    for i in range(4):
        start = day - timedelta(days=7*(3-i))
        for team in ("A", "B"):
            game = {"event_id": str(i), "team_id": team, "kickoff": start, "season": 2015,
                    "week": f"2015-{i+9:02}", "day": start.date().isoformat(),
                    "available": start + timedelta(days=3)}
            schedule.append(game)
            volumes[str(i), team] = 60
            defenders.append({"game_id": str(i), "team": team, "player_id": team, "position": "LB",
                              "start_time": start.isoformat(), "available_at": game["available"].isoformat(),
                              "team_defensive_plays": 60, "player_defensive_snaps": 45, "tackles_assists": 4})
    mode = ("constant_v1",)
    first, changed = tmp_path / "first", tmp_path / "changed"
    forecast_run(schedule, volumes, defenders, {}, first, mode, True, None)
    volumes["3", "A"] = 90
    defenders[-2]["tackles_assists"] = 40
    forecast_run(schedule, volumes, defenders, {}, changed, mode, True, None)
    file = day.date().isoformat() + ".json"
    assert (first / file).read_bytes() == (changed / file).read_bytes()
