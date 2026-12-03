import json
import subprocess
import sys

import pytest

from research.nba_ws2.offline_forecast import forecast


def snapshot():
    history = [
        {"game_id": str(day), "game_date": f"2026-01-0{day}",
         "tipoff": f"2026-01-0{day}T00:00+00:00",
         "available_at": f"2026-01-0{day}T04:00+00:00"}
        for day in range(1, 6)
    ]
    pools = [{**row, "pool": 30} for row in history]
    return {
        "game_id": "target", "game_date": "2026-01-08",
        "tipoff": "2026-01-08T21:00+00:00", "as_of": "2026-01-08T20:00+00:00",
        "roster_available_at": "2026-01-08T19:00+00:00",
        "teams": ["A", "B"],
        "team_pools": {team: {"assists": pools, "rebounds": pools} for team in "AB"},
        "players": [{"player_id": "P", "team": "A", "history": {
            "points": [{**row, "count": n, "minutes": 10} for n, row in enumerate(history)],
            **{stat: [{**row, "count": 4, "minutes": 10} for row in pools]
               for stat in ("assists", "rebounds")},
        }}],
    }


def test_cli_emits_complete_laws_and_refuses_overwrite(tmp_path):
    source, output = tmp_path / "inputs.json", tmp_path / "forecast.json"
    source.write_text(json.dumps(snapshot()))
    command = [sys.executable, "-m", "research.nba_ws2.offline_forecast", str(source), str(output)]
    subprocess.run(command, check=True)
    frozen = output.read_bytes()
    result = json.loads(frozen)
    assert result["conditioning"] == "played"
    assist, rebound, points = (row["laws"] for row in result["forecasts"])
    assert assist["prior_pool"]["rates"] == pytest.approx([20.5 / 151 * 30] * 5)
    assert assist["same_mean_poisson"]["rate"] == pytest.approx(20.5 / 151 * 30)
    assert len(rebound["normalized_pool"]["rates"]) == 10
    allocation = result["rebound_allocation"]
    assert sum(allocation["named_shares"].values()) + allocation["unassigned_share"] == 1
    assert points["matched_moment_nb"] == {
        "family": "negative_binomial", "shape": 8, "probability": .8,
    }
    assert subprocess.run(command, capture_output=True).returncode != 0
    assert output.read_bytes() == frozen


@pytest.mark.parametrize("field,value", [
    ("game_id", "target"),
    ("available_at", "2026-01-08T20:01+00:00"),
    ("game_date", "2026-01-08"),
    ("count", -1),
    ("minutes", 0),
])
def test_rejects_invalid_history(field, value):
    data = snapshot()
    data["players"][0]["history"]["points"][0][field] = value
    with pytest.raises(ValueError):
        forecast(data)


def test_retains_missing_history_and_degenerate_points():
    data = snapshot()
    history = data["players"][0]["history"]
    history["assists"].pop()
    for row in history["points"]:
        row["count"] = 0
    assist, _, points = forecast(data)["forecasts"]
    assert assist["abstention"] == "insufficient_prior_history"
    assert assist["laws"] == {}
    assert points["laws"]["matched_moment_nb"] == {"family": "poisson", "rate": 0}
