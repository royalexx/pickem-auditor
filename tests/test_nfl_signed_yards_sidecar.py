from datetime import datetime, timedelta, timezone
import json
import subprocess
import sys

import pytest

from scripts.nfl_rolling_shadow import availability
from scripts.nfl_signed_yards_sidecar import BUNDLE, WEEKLY, produce, settle

NOW = datetime(2026, 12, 3, tzinfo=timezone.utc)
KICKOFF = datetime(2026, 11, 29, 18, tzinfo=timezone.utc)


def feature_bundle():
    history = []
    for team in ("A", "B"):
        for week in (8, 9, 10):
            kickoff = KICKOFF - timedelta(days=(12-week)*7)
            history.append({"event_id": f"past-{week}", "team": team, "season": 2026, "week": week,
                            "kickoff_at": kickoff.isoformat(), "available_at": availability(kickoff).isoformat(),
                            "pool": 30, "players": [{"player_id": team, "role": "WR", "targets": 4,
                                                      "receptions": 2, "receiving_yards": -3}]})
    return {"schema": BUNDLE, "mode": "reconstructed", "observed_at": (KICKOFF-timedelta(hours=1)).isoformat(),
            "sources": {"weekly": "b"*64},
            "event": {"event_id": "target", "espn_event_id": "1", "teams": ["A", "B"], "season": 2026,
                      "week": 12, "kickoff_at": KICKOFF.isoformat(),
                      "cutoff_at": (KICKOFF-timedelta(hours=1)).isoformat()},
            "history": history, "players": [{"player_id": "A", "espn_player_id": "10"},
                                              {"player_id": "B", "espn_player_id": "11"}]}


def actuals():
    return {"schema": WEEKLY, "mode": "reconstructed", "event_id": "target", "espn_event_id": "1",
            "teams": ["A", "B"], "completed_at": (KICKOFF+timedelta(hours=4)).isoformat(),
            "observed_at": availability(KICKOFF).isoformat(), "source_sha256": "a"*64,
            "rows": [{"team": "A", "player_id": "A", "espn_player_id": "10", "role": "WR",
                      "targets": 4, "receptions": 2, "receiving_yards": -7, "offense_snaps": 10},
                     {"team": "B", "player_id": "B", "espn_player_id": "11", "role": "WR",
                      "targets": 0, "receptions": 0, "receiving_yards": 9, "offense_snaps": None}]}


def test_forecast_cli_needs_no_outcome_file(tmp_path):
    path, result = tmp_path / "features.json", tmp_path / "forecast.json"
    path.write_text(json.dumps(feature_bundle()))
    subprocess.check_call([sys.executable, "-m", "scripts.nfl_signed_yards_sidecar", "forecast",
                           str(path), str(result)])
    doc = json.loads(result.read_bytes())
    assert len(doc["rows"]) == 2
    assert all(r["status"] == "FORECAST" and "actual" not in r for r in doc["rows"])
    assert doc["forecast_generated_at"] is None
    contaminated = feature_bundle()
    contaminated["history"][0]["event_id"] = "target"
    with pytest.raises(ValueError, match="target or future"):
        produce(contaminated, "hash", now=NOW)
    contaminated = feature_bundle()
    contaminated["actuals"] = actuals()
    with pytest.raises(ValueError, match="unexpected fields"):
        produce(contaminated, "hash", now=NOW)


def test_weekly_close_preserves_signed_yard_and_excludes_accounting_row():
    forecast = produce(feature_bundle(), "hash", now=NOW)
    weekly = actuals()
    with pytest.raises(ValueError, match="not yet observed"):
        settle(forecast, weekly, now=KICKOFF+timedelta(days=1), forecast_sha="test")
    result = settle(forecast, weekly, now=NOW, forecast_sha="test")
    assert result["counts"] == {"SCORED": 1, "ZERO_CATCH_NONZERO_YARDS_EXCLUDED": 1}
    scored = result["rows"][0]
    assert scored["actual"] == -7
    assert scored["scores"]["matched_geometric"]["bias"] == pytest.approx(scored["scores"]["compound"]["bias"])
    assert "actual" not in forecast["rows"][0]


def test_insufficient_history_and_identity_mismatch_abstain():
    bundle = feature_bundle()
    bundle["history"] = bundle["history"][1:]
    forecast = produce(bundle, "hash", now=NOW)
    assert forecast["teams"][0]["status"] == "INSUFFICIENT_SAME_TEAM_HISTORY"
    weekly = actuals()
    weekly["rows"][1]["espn_player_id"] = "999"
    result = settle(forecast, weekly, now=NOW, forecast_sha="test")
    assert result["counts"] == {"PLAYER_IDENTITY_ABSTENTION": 1}
    weekly["espn_event_id"] = "999"
    assert settle(forecast, weekly, now=NOW, forecast_sha="test")["status"] == "EVENT_IDENTITY_ABSTENTION"


def test_prospective_forecast_refuses_late_creation():
    bundle = feature_bundle()
    bundle["mode"] = "prospective"
    with pytest.raises(ValueError, match="before cutoff"):
        produce(bundle, "hash", now=NOW)
