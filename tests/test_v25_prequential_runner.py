from copy import deepcopy
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from hashlib import sha256
import json
import subprocess
import sys

import pytest

from research.prequential.run import replay
from research.prequential.scoring import line_probabilities


@pytest.fixture
def dataset(tmp_path, monkeypatch):
    module = tmp_path / "preq_fixture_model.py"
    module.write_text("""
def predict(state, slate):
    bias = state.get("count", 0) % 2
    return {row["id"]: {"mass": [[1, 2], [2, 3], [3 + bias, 5]]} for row in slate["candidates"]}

def update(state, settled):
    return {"count": state.get("count", 0) + len(settled),
            "last_events": [row["outcome"]["event_id"] for row in settled]}
""")
    monkeypatch.syspath_prepend(str(tmp_path))
    card = dict.fromkeys(("opportunity", "history", "opponent", "updates", "outcomes", "tradeoffs"), "Fixture")
    model = {"status": "research", "module": module.stem, "sha256": sha256(module.read_bytes()).hexdigest(), "card": card}
    design = {"sport": "NHL", "clock_mode": "recorded", "top_k": 1, "reference": "ref",
              "models": {"ref": model, "negative": {**model, "status": "negative_shadow"},
                         "closed": {"status": "blocked", "reason": "no data", "card": card}}}
    slates, outcomes = [], []
    for season in range(2013, 2026):
        for offset in range(3 if season < 2016 else 1):
            start = datetime(season, 11, 2 + offset, 23, tzinfo=timezone.utc)
            day = start.date().isoformat()
            start_late = start + timedelta(hours=2)
            observed = (start - timedelta(hours=2)).isoformat()
            events = [{"id": ident, "start_at": clock.isoformat(), "status": "scheduled", "observed_at": observed}
                      for ident, clock in (("b", start), ("a", start_late))]
            candidates = []
            completed = start_late + timedelta(hours=2)
            for i in range(4):
                identity = {"id": str(i), "event_id": "ab"[i % 2], "player_id": str(i), "team_id": "T", "stat": "count"}
                offer = {"id": day + str(i), "side": "over", "line": "2", "kind": "genuine", "observed_at": observed}
                candidates.append({**identity, "offer": offer,
                                   "features": {"known": {"value": i, "observed_at": observed}}})
                game_start = next(event["start_at"] for event in events if event["id"] == identity["event_id"])
                outcomes.append({**identity, "day": day, "event_start_at": game_start,
                                 "completed_at": completed.isoformat(), "observed_at": completed.isoformat(),
                                 "actual": 3, "status": "played"})
            slates.append({"day": day, "season": season, "season_type": "regular", "cutoff_at": start.isoformat(),
                           "events": events, "candidates": candidates})
    design["calendar"] = {s["day"]: {"season": s["season"], "event_ids": ["a", "b"]} for s in slates}
    return design, slates, outcomes


def test_exact_contract_and_public_cli(tmp_path, dataset, monkeypatch):
    assert line_probabilities({1: 2, 2: 3, 3: 5}, Fraction("2.0")) == {
        "over": Fraction(1, 2), "under": Fraction(1, 5), "push": Fraction(3, 10)}
    import os
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join((str(tmp_path), os.getcwd())))
    inputs = []
    for i, data in enumerate(dataset):
        path = tmp_path / f"input{i}.json"
        path.write_text(json.dumps(data))
        inputs.append(str(path))
    lock_dir = tmp_path / "locks"
    command = [sys.executable, "-m", "research.prequential.run", *inputs, str(lock_dir)]
    output = subprocess.check_output(command)
    assert subprocess.check_output(command) == output
    report = json.loads(output)
    assert report["evaluation_dates"] == 10 and report["models"]["ref"]["distribution_scored"] == 40
    assert report["models"]["ref"]["top_k_confidence"]["scored"] == 10
    assert report["paired"]["negative"]["crps_delta"] == 0
    assert report["models_config"]["closed"]["status"] == "blocked"
    last_warmup = json.loads((lock_dir / "2015-11-04.json").read_bytes())
    first_test = json.loads((lock_dir / "2016-11-02.json").read_bytes())
    assert last_warmup["phase"] == "initial"
    assert first_test["phase"] == "evaluation"
    assert first_test["models"]["ref"]["rows"][0]["raw_line"] == {"over": "1/2", "under": "1/5", "push": "3/10"}


def test_delayed_and_mutated_outcome_does_not_change_frozen_rank(tmp_path, dataset):
    design, slates, outcomes = dataset
    first = slates[9]
    delayed = outcomes[0]
    delayed["observed_at"] = (datetime.fromisoformat(first["cutoff_at"]) + timedelta(microseconds=1)).isoformat()
    late_offer = first["candidates"][0]["offer"]
    late_offer["observed_at"] = first["cutoff_at"]
    first["candidates"][1]["offer"].pop("side")
    a, b = tmp_path / "a", tmp_path / "b"
    replay(design, slates, outcomes, a)
    changed = deepcopy(outcomes)
    target = next(row for row in changed if row["day"] == first["day"])
    target["actual"] = 1
    replay(design, slates, changed, b)
    filename = first["day"] + ".json"
    assert (a / filename).read_bytes() == (b / filename).read_bytes()
    frozen = json.loads((a / filename).read_bytes())["models"]["ref"]
    assert frozen["state"]["count"] == 35
    assert frozen["state"]["last_events"][-4:] == ["a", "a", "b", "b"]
    assert [row["confidence"]["status"] for row in frozen["rows"]][:2] == ["OFFER_INELIGIBLE"] * 2
    assert all("mass" in row for row in frozen["rows"])
    next_lock = json.loads((a / (slates[10]["day"] + ".json")).read_bytes())
    assert next_lock["models"]["ref"]["state"]["count"] == 40


@pytest.mark.parametrize("issue", ["duplicate", "reschedule", "no_clock", "feature_future", "partial_calendar", "missing_game"])
def test_invalid_inputs_fail_closed(tmp_path, dataset, issue):
    design, slates, outcomes = dataset
    if issue == "duplicate":
        outcomes.append(outcomes[0])
    elif issue == "reschedule":
        outcomes[0]["event_start_at"] = outcomes[0]["completed_at"]
    elif issue == "no_clock":
        outcomes[0].pop("observed_at")
    elif issue == "feature_future":
        slates[0]["candidates"][0]["features"]["known"]["observed_at"] = slates[0]["cutoff_at"]
    elif issue == "missing_game":
        slates[0]["events"].pop()
    else:
        slates.pop()
    with pytest.raises(ValueError):
        replay(design, slates, outcomes, tmp_path / "locks")
    assert not (tmp_path / "locks").exists()
