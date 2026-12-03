import json
import subprocess
import sys

import pytest

from research.nba_ws2.daily_assist_adapter import SPECS, grade, predict
from test_nba_phase7_offline_assist_finals import example


def bundle():
    item = example()
    item["plan"].update(stop_at="2026-01-08T20:43+00:00",
                        seal_at="2026-01-08T20:45+00:00",
                        deadline="2026-01-08T21:00+00:00")
    return item


def test_public_cli_preserves_played_zero_and_exact_match(tmp_path):
    inputs = bundle()
    target = inputs["plan"]["events"][0]
    final = {"sport": "NBA", "event": {**target, "status": "STATUS_FINAL"},
             "source": {"observed_at": "2026-01-09T04:00+00:00"},
             "rows": [{"player": "A0", "team": "A", "stat": "assists", "value": 0},
                      {"player": "A1", "team": "B", "stat": "assists", "value": 99}]}
    source, packet, actual, scored = (tmp_path / name for name in ("source", "packet", "actual", "scored"))
    source.write_text(json.dumps(inputs))
    actual.write_text(json.dumps(final))
    entry = [sys.executable, "-m", "research.nba_ws2.daily_assist_adapter"]
    subprocess.run([*entry, "forecast", str(source), "2026-01-08T20:05+00:00", str(packet)], check=True)
    subprocess.run([*entry, "grade", str(packet), str(actual), str(scored)], check=True)
    data = json.loads(packet.read_bytes())
    results = json.loads(scored.read_bytes())
    assert data["planned_candidates"] == 10
    assert [entry["forecast_rows"] for entry in data["models"].values()] == [10, 10]
    for spec in SPECS.values():
        model_id = spec["model_id"]
        assert results["models"][model_id]["model_sha256"] == data["models"][model_id]["model_sha256"]
        rows = {row["player"]: row for row in results["models"][model_id]["rows"]}
        assert rows["A0"]["status"] == "SCORED"
        assert rows["A0"]["actual"] == 0
        assert rows["A1"]["status"] == "NO_EXPLICIT_PLAYED_STAT"
        assert results["models"][model_id]["scored_rows"] == 1


@pytest.mark.parametrize("generated", ["2026-01-08T19:59+00:00", "2026-01-08T20:43+00:00"])
def test_work_window_is_half_open(generated):
    with pytest.raises(ValueError, match="work window"):
        predict(bundle(), generated)


def test_phase_and_target_must_match():
    inputs = bundle()
    inputs["regular_season_event_ids"].remove("99")
    with pytest.raises(ValueError, match="regular-season"):
        predict(inputs, "2026-01-08T20:05+00:00")


def test_grade_rejects_changed_tip_even_with_same_identity():
    inputs = bundle()
    packet = predict(inputs, "2026-01-08T20:05+00:00")
    final = {"sport": "NBA", "event": {**inputs["plan"]["events"][0],
                                     "start": "2026-01-08T22:15+00:00", "status": "STATUS_FINAL"},
             "source": {"observed_at": "2026-01-09T04:00+00:00"}, "rows": []}
    with pytest.raises(ValueError, match="differs"):
        grade(packet, final)
