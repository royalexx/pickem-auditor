import json
import subprocess
import sys

import pytest

from research.nba_ws2.offline_assist_finals import forecast
from research.nba_ws2.prior_assist_pool import count_parameters


def example():
    finals = []
    for day in range(1, 7):
        finals.append({
            "sport": "NBA",
            "event": {"id": str(day), "start": f"2026-01-0{day}T21:00+00:00",
                      "home": "A", "away": "B", "status": "STATUS_FINAL"},
            "source": {"observed_at": f"2026-01-0{day}T23:30+00:00"},
            "rows": [{"player": f"{team}{p}", "team": team, "stat": "assists", "value": day + p}
                     for team in "AB" for p in range(5)],
        })
    finals[-1]["source"]["observed_at"] = "2026-01-08T20:01+00:00"
    return {
        "plan": {"sport": "NBA", "day": "2026-01-08", "planned_at": "2026-01-08T14:00+00:00",
                 "opens_at": "2026-01-08T20:00+00:00",
                 "events": [{"id": "99", "start": "2026-01-08T22:00+00:00",
                             "home": "A", "away": "B", "status": "STATUS_SCHEDULED"}]},
        "game_id": "99", "as_of": "2026-01-08T20:00+00:00",
        "regular_season_event_ids": ["99", "1", "2", "3", "4", "5", "6"],
        "finals": finals,
    }


def test_cli_matches_frozen_shape_arms(tmp_path):
    source, output = tmp_path / "in.json", tmp_path / "out.json"
    source.write_text(json.dumps(example()))
    command = [sys.executable, "-m", "research.nba_ws2.offline_assist_finals", str(source), str(output)]
    subprocess.run(command, check=True)
    frozen = output.read_bytes()
    packet = json.loads(frozen)
    assert len(packet["forecasts"]) == 10
    laws = packet["forecasts"][0]["laws"]
    pools = [day * 5 + 10 for day in range(1, 6)]
    _, share, rates = count_parameters([(d, 12, p) for d, p in enumerate(pools, 1)], pools)
    assert set(laws) == {"prior_pool", "same_mean_poisson"}
    assert laws["prior_pool"]["rates"] == pytest.approx([share * rate for rate in rates])
    assert laws["same_mean_poisson"]["rate"] == pytest.approx(share * 25)
    assert subprocess.run(command, capture_output=True).returncode != 0
    assert output.read_bytes() == frozen


def test_missing_phase_or_incomplete_box_cannot_add_a_pool():
    bundle = example()
    bundle["regular_season_event_ids"].remove("1")
    bundle["finals"][1]["rows"].pop()
    result = forecast(bundle)
    assert len(result["forecasts"]) == 10
    assert result["ineligible_prior_pool_games"] == ["2"]
    assert all(row["abstention"] == "insufficient_prior_history" for row in result["forecasts"])
    bundle["regular_season_event_ids"].remove("99")
    with pytest.raises(ValueError, match="regular-season"):
        forecast(bundle)
