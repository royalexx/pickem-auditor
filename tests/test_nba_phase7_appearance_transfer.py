import gzip
import json

import pytest

from research.nba_ws2.appearance_transfer import FormerClubHistory, adjust, lock_selection, source_hash


def test_club_history_separates_no_prior_stale_transfer_and_established():
    state = FormerClubHistory()
    rows = [(("ATL", "veteran"), 24.), (("ATL", "new"), 0.),
            (("ATL", "unknown"), None)]
    state.update("2017-01-01", [("2017-01-01", "g", ("ATL", "BOS"), 2017, dict(rows))])
    assert state.describe("2017-01-03", "BOS", "veteran", "unknown") == ("recent_former_club", 1, 1)
    assert state.describe("2017-01-03", "ATL", "veteran", "mid") == ("established", None, None)
    assert state.describe("2018-01-03", "BOS", "veteran", "unknown") == ("stale_former_club", None, None)
    assert state.describe("2017-01-03", "BOS", "new", "unknown") == ("no_prior_positive", None, None)
    assert state.describe("2017-01-03", "BOS", "unknown", "unknown") == ("no_prior_positive", None, None)
    with pytest.raises(ValueError, match="disagrees"):
        state.describe("2017-01-03", "ATL", "veteran", "unknown")


def test_transfer_shrinks_toward_baseline():
    assert adjust(.3, 3, 4, 0.) == pytest.approx(.3)
    assert adjust(.3, 3, 4, .5) == pytest.approx(.45)


def test_locked_overlay_keeps_abstentions_and_frozen_controls(tmp_path):
    source, output = tmp_path / "features.gz", tmp_path / "forecast.gz"
    with gzip.open(source, "wt") as stream:
        for row in (
            {"kind": "manifest", "inputs": {}},
            {"kind": "game", "season": 2016, "forecasts": []},
            {"kind": "game", "season": 2017, "forecasts": [
                ["BOS", "v", "recent_former_club", .3, .25, 3, 4],
                ["BOS", "n", "no_prior_positive", .3, .25, None, None]]},
        ):
            stream.write(json.dumps(row) + "\n")
    selection = {"weight": .5, "season_end_years": [2014, 2015, 2016]}
    assert lock_selection(source, selection, output) == source_hash(output)
    with gzip.open(output, "rt") as stream:
        _, game = list(map(json.loads, stream))
    transfer, abstained = game["forecasts"]
    assert transfer[3:5] == [.3, .25]
    assert transfer[-1] == pytest.approx(.45)
    assert abstained[-1] is None


def test_feature_freeze_withholds_former_club_until_second_toronto_date(tmp_path):
    from research.nba_ws2.appearance_transfer import freeze

    source, output = tmp_path / "appearance.gz", tmp_path / "transfer.gz"
    days = ("2016-11-01", "2016-11-02", "2016-11-03")
    games = []
    with gzip.open(source, "wt") as stream:
        stream.write(json.dumps({"kind": "manifest", "inputs": {}}) + "\n")
        for i, day in enumerate(days):
            boxes = {("ATL", "v"): 25.} if i == 0 else {("BOS", "v"): 20.}
            games.append((day, str(i), ("ATL", "BOS"), 2017, boxes))
            forecasts = [] if i == 0 else [["BOS", "v", "unknown", [], .3, .25]]
            stream.write(json.dumps({"kind": "game", "event": str(i), "day": day,
                                     "season": 2017, "state_sha256": str(i),
                                     "forecasts": forecasts}) + "\n")
    freeze(games, source, source_hash(source), output)
    with gzip.open(output, "rt") as stream:
        _, _, on_d_plus_one, on_d_plus_two = list(map(json.loads, stream))
    assert on_d_plus_one["forecasts"][0][2] == "no_prior_positive"
    assert on_d_plus_two["forecasts"][0][2] == "recent_former_club"
    assert on_d_plus_two["forecasts"][0][-2:] == [1, 1]
