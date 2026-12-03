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
