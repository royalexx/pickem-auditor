from datetime import datetime, timedelta, timezone
import json
import sys

import pytest

from research.nhl_sog_narrow import forecast as cli
from v2 import freeze_pipeline as core


@pytest.fixture
def pregame():
    start = datetime(2025, 2, 1, 23, tzinfo=timezone.utc)
    event = {"id": "999999991", "start": core.stamp(start), "home": "AAA", "away": "BBB",
             "status": "FUT"}
    plan, = core.plans("2025-02-01", "NHL", [event], {}, start - timedelta(hours=5))
    history = [{"event": str(i), "team": "AAA", "value": i % 2,
                "start": core.stamp(start - timedelta(days=i)),
                "observed_at": core.stamp(start - timedelta(days=i, hours=-3))}
               for i in range(1, 6)]
    row = {"player": "9", "team": "AAA", "stat": cli.SOG, "status": "FORECAST",
           "conditioning": "played_with_explicit_stat", "participation_probability": None,
           "history": history, "histogram": [[0, 2], [1, 3]], "sample_size": 5}
    seal = {"plan": plan, "sealed_at": plan["seal_at"], "shadow_only": True, "deadline_missed": False,
            "events": {event["id"]: {"at": plan["opens_at"], "result": {"status": "FORECAST", "rows": [row]}}}}
    return seal, row, start


def test_forecast_only_cli(pregame, monkeypatch, tmp_path, capsys):
    seal, row, start = pregame
    packet = next(iter(seal["events"].values()))
    abstention = {"player": "10", "team": "BBB", "stat": cli.SOG, "status": "INSUFFICIENT_PLAYED_HISTORY"}
    packet["result"]["rows"].append(abstention)
    fixture = tmp_path / "seal.json"
    fixture.write_text(json.dumps({"body": seal}))
    monkeypatch.setattr(cli, "now", lambda: start - timedelta(minutes=25))
    monkeypatch.setattr(sys, "argv", ["forecast", "--day", seal["plan"]["day"], str(fixture)])
    cli.main()
    report = json.loads(capsys.readouterr().out)
    pair = report["rows"][0]
    assert pair["comparator"]["histogram"] == row["histogram"]
    assert pair["challenger"]["nb_shape"] == 3.5 and pair["challenger"]["nb_p"] == 5.5 / 6.5
    assert pair["challenger"]["family"] == "nhl-sog-empirical-gamma-poisson-80-20-v1"
    assert pair["challenger"]["tail_weight"] == 0.20
    assert pair["challenger"]["empirical_weight"] == 0.80
    assert report["dispositions"] == {"FORECAST": 1, "ABSTAIN": 1}
    assert report["participation_probability"] is None


@pytest.mark.parametrize("cause", ["histogram_only", "same_day", "wrong_team", "four", "wrong_histogram", "late"])
def test_no_invented_or_ineligible_input(pregame, cause):
    seal, row, start = pregame
    if cause == "histogram_only":
        del row["history"]
    elif cause == "same_day":
        row["history"][0]["start"] = core.stamp(start - timedelta(hours=5))
    elif cause == "wrong_team":
        row["history"][0]["team"] = "BBB"
    elif cause == "four":
        row["history"].pop()
        row.update(sample_size=4, histogram=[[0, 2], [1, 2]])
    elif cause == "wrong_histogram":
        row["histogram"] = [[0, 3], [1, 2]]
    else:
        with pytest.raises(ValueError, match="RESEARCH_ISSUANCE_OUTSIDE_PREGAME"):
            cli.emit(seal, day=seal["plan"]["day"], issued_at=start)
        return
    result = cli.emit(seal, day=seal["plan"]["day"], issued_at=start - timedelta(minutes=25))
    assert result["dispositions"] == {"ABSTAIN": 1}
    assert "challenger" not in result["rows"][0]


def test_selected_weight_has_exact_analytical_tail(pregame):
    from math import exp, lgamma, log
    from research.nhl_sog_tail.model import forecast as c10_forecast

    _, row, _ = pregame
    law = cli.forecast(row)
    shape, p = 3.5, 5.5 / 6.5

    def nb_mass(k):
        return exp(lgamma(k + shape) - lgamma(shape) - lgamma(k + 1)
                   + shape * log(p) + k * log(1 - p))

    assert law.tail_weight == 0.20
    assert c10_forecast(row).tail_weight == 0.10
    assert exp(law.log_mass(9)) == pytest.approx(0.2 * nb_mass(9), rel=1e-12, abs=0)
    assert exp(law.log_mass(0)) == pytest.approx(0.8 * (2 / 5) + 0.2 * nb_mass(0))
    assert law.probabilities()["challenger"]["five_plus"] == pytest.approx(
        0.2 * (1 - sum(nb_mass(k) for k in range(5))))
    score = law.score(9)
    assert score["challenger"]["log_loss"] == pytest.approx(-log(0.2 * nb_mass(9)))
    assert score["empirical"]["infinite_log_loss"]
