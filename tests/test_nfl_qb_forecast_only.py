import json
import subprocess
import sys

import pytest

from scripts.nfl_qb_forecast_only import predict
from v2.contracts import ContractError


def test_forecast_only_cli_and_time_guards(tmp_path):
    freeze = "2026-10-01T00:00:00Z"
    base = {"team_id": "BUF", "player_id": "qb"}
    target = {**base, "event_id": "target", "continuity": "stable", "week": "2026-04",
              "freeze_at": freeze, "kickoff_at": "2026-10-01T01:00:00Z"}
    prior = {**base, "event_id": "prior", "kickoff_at": "2026-09-20T00:00:00Z",
             "available_at": "2026-09-23T00:00:00Z", "continuity": "stable", "pass_attempts": 0}
    history = [{**base, "event_id": f"game-{n}", "kickoff_at": f"2026-08-{n:02}T00:00:00Z",
                "available_at": f"2026-08-{n + 1:02}T00:00:00Z", "started": True, "pass_attempts": 29}
               for n in range(1, 5)]
    bundle = {"schema": "nfl-qb-forecast-only-1", "as_of": freeze,
              "baseline_cutoff_at": "2026-09-01T00:00:00Z", "history": history,
              "targets": [target, {**target, "team_id": "KC", "player_id": "unknown-presumed-qb"}],
              "prior_presumptions": [prior]}
    path = tmp_path / "input.json"
    path.write_text(json.dumps(bundle))
    output = json.loads(subprocess.check_output([sys.executable, "-m", "scripts.nfl_qb_forecast_only", str(path)]))
    first, second = output["ledger"]
    assert first["volume"]["components"][0] == pytest.approx([29.5, 1.0])
    assert first["hurdle"]["zero_mass"] == pytest.approx(10 / 13)
    assert second["status"] == "missing_presumed_qb"
    assert "hurdle" not in second
    with pytest.raises(ContractError, match="history must be prior"):
        predict({**bundle, "prior_presumptions": [{**prior, "event_id": "target"}]})
    with pytest.raises(ContractError, match="history must be prior"):
        predict({**bundle, "prior_presumptions": [{**prior, "available_at": "2026-10-02T00:00:00Z"}]})
    with pytest.raises(ContractError, match="expected fields"):
        predict({**bundle, "targets": [{**target, "actual": 0}]})
