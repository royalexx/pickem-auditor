import gzip
import json
from datetime import date, timedelta

import pytest

from research.nba_ws2.appearance_replay import evidence, freeze, score


@pytest.mark.parametrize(("flag", "minutes", "expected"), [
    ("TRUE", "", 0.), ("true", "0:00", 0.), ("FALSE", "12:15", 12.25),
    ("false", "0", None), ("false", "", None), ("", "23", None),
    ("true", "12", None), ("false", "2:90", None),
])
def test_explicit_appearance_evidence(flag, minutes, expected):
    assert evidence({"did_not_play": flag, "minutes": minutes}) == expected


def fixture_games(revised=False):
    result = []
    for offset in range(6):
        day = (date(2016, 11, 1) + timedelta(days=offset)).isoformat()
        rows = {("ATL", "a"): 25., ("BOS", "b"): 0.}
        if offset == 2:
            rows[("BOS", "debut")] = 18.
            if revised:
                rows[("ATL", "a")] = 0.
        if offset == 5:
            rows.pop(("ATL", "a"))
        result.append((day, str(offset), ("ATL", "BOS"), 2017, rows))
    return result


def read_forecasts(file):
    with gzip.open(file, "rt") as stream:
        next(stream)
        return list(map(json.loads, stream))


def test_appearance_lock_excludes_target_debut_and_d_plus_one_labels(tmp_path):
    a, b = tmp_path / "original.gz", tmp_path / "revised.gz"
    freeze(fixture_games(), {}, a)
    freeze(fixture_games(revised=True), {}, b)
    original, changed = read_forecasts(a), read_forecasts(b)
    assert original[:4] == changed[:4]
    assert original[4]["state_sha256"] != changed[4]["state_sha256"]
    assert [row[1] for row in original[2]["forecasts"]] == ["a", "b"]
    assert [row[1] for row in original[4]["forecasts"]] == ["a", "b", "debut"]


def test_appearance_score_counts_unknown_and_outside_proxy(tmp_path):
    artifact = tmp_path / "appearance.gz"
    games = fixture_games()
    forecast = freeze(games, {}, artifact)
    results = score(games, {}, artifact, forecast["forecast_sha256"])
    coverage = results["by_season"][2017]
    assert coverage["outside_proxy_played"] == 3
    assert coverage["outside_proxy_dnp"] == 2
    assert coverage["matched_played"] == 3
    assert coverage["matched_dnp"] == 4
    assert coverage["missing_candidate_box_row"] == 3
    assert results["decade"]["all"]["rows"] == 7
    json.dumps(results, allow_nan=False)
    with pytest.raises(ValueError, match="forecast hash"):
        score(games, {}, artifact, "wrong")


def test_identityless_box_row_is_quarantined(tmp_path):
    from collections import Counter
    from research.nba_ws2.appearance_replay import season_data
    calendar = {"season_type": "2", "season": "2014", "game_id": "g",
                "home_abbreviation": "BOS", "away_abbreviation": "ATL",
                "home_id": "1", "away_id": "2", "date": "2014-01-03T00:30:00Z",
                "status_type_name": "STATUS_FINAL"}
    box = {"season_type": "2", "season": "2014", "game_id": "g", "athlete_id": "",
           "team_id": "1", "minutes": "", "did_not_play": "true"}
    ledger = Counter()
    games = list(season_data([box], [calendar], 2014, ledger))
    assert games == [("2014-01-02", "g", ("ATL", "BOS"), {})]
    assert ledger["unidentified_box_rows"] == 1
