from datetime import datetime
import json

import pytest

from scripts.nfl_rolling_shadow import availability, count_metrics, run_forecasts


def test_calendar_embargo_and_freeze_before_first_team_game(tmp_path):
    start = datetime.fromisoformat("2025-09-07T17:00:00+00:00")
    assert availability(start).isoformat() == "2025-09-10T00:00:00-04:00"
    batch = [{"event_id": "a", "team_id": "A", "season": 2025, "week": "2025-01",
              "kickoff": start, "available": availability(start), "day": "2025-09-07",
              "opponent": "B", "final_recorded": True}]
    # No record is available to the forecast call, even though a final exists in the schedule.
    run_forecasts(batch, {}, {}, tmp_path, 2025)
    forecast = tmp_path / "2025-09-07.json"
    payload = json.loads(forecast.read_text())
    assert payload["settled_prefix"] == 0
    assert payload["as_of"] == "2025-09-07T16:00:00+00:00"
    assert payload["rows"][0]["presumed"] is None
    run_forecasts(batch, {}, {}, tmp_path, 2025)
    forecast.write_text("{}")
    with pytest.raises(ValueError, match="checkpoint mismatch"):
        run_forecasts(batch, {}, {}, tmp_path, 2025)


def test_zero_only_count_law_keeps_impossible_actual():
    result = count_metrics({"kind": "poisson_mixture", "components": [[0., 1.]]}, 2, None)
    assert result["crps"] == 2
    assert result["zero_mass_actual"] == 1
    assert result["log_loss"] is None


def test_shared_finite_callback_exact_mass_and_abstention():
    from scripts.nfl_wr_finite_prequential import predict

    eligible = {"id": "wr", "stat": "targets", "features": {"nfl_wr_pool_parameters": {"value": {
        "share_numerator": 1, "share_denominator": 2, "pools": [1, 1, 2],
    }}}}
    absent = {"id": "other", "stat": "targets", "features": {}}
    assert predict({}, {"candidates": [eligible, absent]}) == {
        "wr": {"mass": [[0, 5], [1, 6], [2, 1]]},
        "other": {"abstain": "missing_clocked_wr_pool_parameters"},
    }
