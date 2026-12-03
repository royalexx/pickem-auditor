import gzip
import json
from datetime import date, timedelta

from research.nba_ws2.sequential_count_replay import checkpoint, freeze


def run_snapshot(path, revised):
    source = path / "assists"
    source.mkdir(parents=True)
    with gzip.open(source / "2019.jsonl.gz", "wt") as output:
        for day in range(1, 10):
            for game in ("g", "h"):
                for team, opponent in (("BOS", "ATL"), ("ATL", "BOS")):
                    for player in range(5):
                        row = dict(game_date=str(date(2018, 11, 1) + timedelta(days=day)),
                                   game_id=f"{game}{day}", team=team, opponent=opponent,
                                   player_id=f"{team}{player}", season="2019", sport="NBA",
                                   stat="assists", workload=10, value=20 if revised and day == 7 else 3)
                        output.write(json.dumps(row) + "\n")
    artifact = path / "frozen.gz"
    result = freeze(path, "assists", [2019], artifact, None)
    state = checkpoint(path, "assists", [2019], artifact, path / "state.gz")
    assert state["state_sha256"] == result["state_sha256"]
    assert state["pending_games"] == 4
    with gzip.open(artifact, "rt") as incoming:
        return [row for row in map(json.loads, incoming) if row["kind"] == "game"]


def test_same_slate_and_next_date_ignore_unsettled_outcomes(tmp_path):
    original = run_snapshot(tmp_path / "original", False)
    revised = run_snapshot(tmp_path / "revised", True)
    assert original[:-2] == revised[:-2]
    assert original[-2]["state_sha256"] != revised[-2]["state_sha256"]
    assert original[-2]["forecasts"] != revised[-2]["forecasts"]
    assert original[-2]["state_sha256"] == original[-1]["state_sha256"]
    assert original[-1]["confidence"] is None


def test_rebound_allocation_preserves_pool_for_frozen_normalized_and_role_arms():
    from math import isclose
    from research.nba_ws2.sequential_count_adapter import CountHistory

    model = CountHistory("rebounds")
    for day in range(1, 6):
        model.update([dict(team=team, player_id=f"{team}{player}", value=2 + player,
                           workload=30 if player == 0 else 20, game_date=f"2018-11-0{day}")
                      for team in ("ATL", "BOS") for player in range(5)])
    records, allocation = model.predict(("ATL", "BOS"), date(2018, 11, 8))
    for column in (2, 3):
        assert isclose(sum(row[column] for row in allocation["named"])
                       + allocation["unassigned_share"], 1.0)
    assert len(records) == 10
    assert all("normalized_pool" in row["laws"] and "role_adjusted_pool" in row["laws"]
               for row in records)
