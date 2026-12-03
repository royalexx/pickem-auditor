from datetime import datetime, timedelta, timezone
import json

import pytest

from scripts.nfl_reception_conversion import conversion_mass, forecast_run


def test_beta_binomial_respects_exact_target_support():
    assert conversion_mass([1.], 2., 3.) == [1.]
    assert conversion_mass([0., 0., 1.], 1., 1.) == pytest.approx([1/3] * 3)
    assert conversion_mass([.5, .5], 2., 3.) == pytest.approx([.8, .2])


def test_late_and_current_records_are_never_read_for_forecast(tmp_path):
    kickoff = datetime(2025, 9, 7, 17, tzinfo=timezone.utc)
    game = {"event_id": "current", "team_id": "BUF", "season": 2025, "week": "2025-01",
            "day": "2025-09-07", "kickoff": kickoff, "available": kickoff + timedelta(days=3),
            "final_recorded": True}
    forecast_run([game], {}, {}, {}, tmp_path, [8], False, "test")
    lock = json.loads((tmp_path / "2025-09-07.json").read_bytes())
    assert lock["rows"][0]["forecasts"] == []
    assert lock["rows"][0]["coverage"] == {"insufficient_team_history": 1}
