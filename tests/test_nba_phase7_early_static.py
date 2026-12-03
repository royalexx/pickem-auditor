import pytest

from research.nba_ws2.early_static import normalize


def test_final_calendar_controls_identity_and_toronto_date():
    game = {"season_type": "2", "season": "2014", "game_id": "g",
            "home_abbreviation": "BOS", "away_abbreviation": "ATL",
            "home_id": "1", "away_id": "2", "date": "2014-01-03T00:30:00Z",
            "status_type_name": "STATUS_FINAL"}
    box = {"season_type": "2", "season": "2014", "game_id": "g", "athlete_id": "9",
           "team_id": "1", "team_abbreviation": "BOS", "opponent_team_abbreviation": "ATL",
           "minutes": "21:30", "did_not_play": "FALSE", "points": "7",
           "rebounds": "3", "assists": "0", "athlete_position_abbreviation": "SF"}
    rows, summary, gaps = normalize([box, {**box, "athlete_id": "10", "did_not_play": "TRUE"}],
                                    [game, {**game, "game_id": "missing"}], 2014)
    assert rows[0]["workload"] == 21.5
    assert rows[0]["game_date"] == "2014-01-02"
    assert rows[0]["stats"]["assists"] == 0
    assert summary["explicit_dnp"] == 1
    assert gaps == [{"game_id": "missing", "game_date": "2014-01-02"}]
    with pytest.raises(ValueError, match="disagrees"):
        normalize([{**box, "team_id": "123"}], [game], 2014)


def test_minutes_uses_only_settled_workload_and_prior_team():
    pytest.importorskip("sklearn")
    from research.nba_ws2.sequential_minutes import slates

    def slate_features(revised):
        observations = [
            dict(game_date=f"2016-11-{day:02}", game_id=str(day), team=team,
                 opponent=opponent, home=team == "BOS", player_id=team, position="G",
                 workload=40 if revised and day == 7 else 20)
            for day in range(1, 10)
            for team, opponent in (("BOS", "ATL"), ("ATL", "BOS"))
        ]
        return {day: inputs for day, _, _, inputs, _ in slates(observations)}

    original = slate_features(False)
    changed = slate_features(True)
    assert original["2016-11-07"] == changed["2016-11-07"]
    assert original["2016-11-08"] == changed["2016-11-08"]
    assert original["2016-11-09"] != changed["2016-11-09"]
