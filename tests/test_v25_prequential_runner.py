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
                      for ident, clock in ((day + "-b", start), (day + "-a", start_late))]
            candidates = []
            completed = start_late + timedelta(hours=2)
            for i in range(4):
                identity = {"id": str(i), "event_id": day + "-" + "ab"[i % 2], "player_id": str(i), "team_id": "T", "stat": "count"}
                offer = {"id": day + str(i), "side": "over", "line": "2", "kind": "genuine", "observed_at": observed}
                candidates.append({**identity, "offer": offer,
                                   "features": {"known": {"value": i, "observed_at": observed}}})
                game_start = next(event["start_at"] for event in events if event["id"] == identity["event_id"])
                outcomes.append({**identity, "day": day, "event_start_at": game_start,
                                 "completed_at": completed.isoformat(), "observed_at": completed.isoformat(),
                                 "actual": 3, "status": "played"})
            slates.append({"day": day, "season": season, "season_type": "regular", "cutoff_at": start.isoformat(),
                           "events": events, "candidates": candidates})
    design["calendar"] = {s["day"]: {"season": s["season"], "event_ids": sorted(e["id"] for e in s["events"])} for s in slates}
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
    assert [value[-1] for value in frozen["state"]["last_events"][-4:]] == ["a", "a", "b", "b"]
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


def test_global_reschedule_duplicate_is_rejected(tmp_path, dataset):
    design, slates, _ = dataset
    slates[1]["events"][0]["id"] = slates[0]["events"][0]["id"]
    design["calendar"][slates[1]["day"]]["event_ids"] = sorted(e["id"] for e in slates[1]["events"])
    with pytest.raises(ValueError, match="DUPLICATE_GLOBAL_EVENT"):
        replay(design, slates, [], tmp_path / "locks")


def test_outcome_change_requires_explicit_score_revision(tmp_path, dataset):
    design, slates, outcomes = dataset
    root = tmp_path / "locks"
    first = replay(design, slates, outcomes, root)
    locks = {path: path.read_bytes() for path in root.glob("20*.json")}
    outcomes[-1]["actual"] = 8
    with pytest.raises(ValueError, match="SCORE_OUTCOME_CONFLICT"):
        replay(design, slates, outcomes, root)
    second = replay(design, slates, outcomes, root, score_revision="correction-1")
    assert second["outcomes_sha256"] != first["outcomes_sha256"]
    assert second["models"]["ref"]["mean_crps"] != first["models"]["ref"]["mean_crps"]
    assert all(path.read_bytes() == raw for path, raw in locks.items())


def test_only_opted_in_rostered_explicit_dnp_enters_updates(tmp_path, dataset):
    design, slates, outcomes = dataset
    design["models"]["ref"]["learn_explicit_dnp"] = True
    for row in outcomes[:3]:
        row.update(status="dnp", actual=None)
    for row in outcomes[:2]:
        row["dnp_evidence"] = {"kind": "explicit_final_dnp", "ref": "fixture-dnp"}
    for row in slates[0]["candidates"][::2]:
        row["features"]["eligible_pregame_roster"] = {
            "value": {"eligible": True, "ref": "fixture-pregame"},
            "observed_at": row["features"]["known"]["observed_at"]}
    root = tmp_path / "locks"
    replay(design, slates, outcomes, root)
    lock = json.loads((root / f"{slates[1]['day']}.json").read_bytes())
    assert lock["models"]["ref"]["state"]["count"] == 2
    assert lock["models"]["negative"]["state"]["count"] == 1
    assert lock["models"]["ref"]["calibration_sha256"] == lock["models"]["negative"]["calibration_sha256"]


def test_analytic_laws_against_independent_tail_sums():
    import math
    from research.prequential.laws import analytic_law, analytic_line, analytic_score
    from research.prequential.scoring import masses

    poisson = {"family": "poisson", "rate": 2}
    nb = {"family": "negative_binomial", "shape": 2, "p": .5}
    empirical = {"family": "empirical", "mass": [[0, 1]]}
    mix = {"family": "mixture", "components": [
        {"weight": .2, "law": empirical}, {"weight": .4, "law": poisson}, {"weight": .4, "law": nb}]}

    def reference(k):
        return .2 * (k == 0) + .4 * math.exp(-2) * 2**k / math.factorial(k) + .4 * (k + 1) * .5**(k + 2)

    leaves = analytic_law(mix, masses)
    probabilities = analytic_line(leaves, Fraction(2), line_probabilities)
    terms = [reference(i) for i in range(100)]
    assert probabilities == pytest.approx({"under": sum(terms[:2]), "push": terms[2], "over": sum(terms[3:])})
    assert analytic_line(leaves, Fraction("2.5"), line_probabilities)["push"] == 0
    actual = 10
    exact = sum((sum(terms[k+1:]) - (k < actual))**2 for k in range(len(terms)))
    score = analytic_score(leaves, actual)
    assert score["count_log_loss"] == pytest.approx(-math.log(terms[actual]))
    assert abs(score["crps"] - exact) <= score["crps_tail_bound"] + 1e-12
    assert score["crps_tail_bound"] <= 1e-9


def test_uncapped_tail_and_explicit_computation_limit():
    from research.prequential.laws import analytic_law, analytic_line, analytic_score
    from research.prequential.scoring import masses

    large = analytic_law({"family": "poisson", "rate": 1e6}, masses)
    score = analytic_score(large, 10)
    assert score["crps"] is None and score["crps_status"] == "CRPS_COMPUTATION_LIMIT"
    assert score["count_log_loss"] is not None
    small = analytic_law({"family": "poisson", "rate": 1}, masses)
    assert analytic_score(small, 10000)["count_log_loss"] is not None
    with pytest.raises(ValueError, match="ANALYTIC_LINE_UNDERFLOW"):
        analytic_line(small, Fraction(10000), line_probabilities)


def test_mixed_analytical_and_legacy_runner(tmp_path, dataset):
    design, slates, outcomes = dataset
    module = tmp_path / "preq_analytic_fixture.py"
    module.write_text("""
def predict(state, slate):
    return {row["id"]: {"law": {"family": "negative_binomial", "shape": 2, "p": 0.5}}
            for row in slate["candidates"]}
def update(state, settled):
    return state
""")
    design["models"]["negative"].update(module=module.stem, sha256=sha256(module.read_bytes()).hexdigest())
    report = replay(design, slates, outcomes, tmp_path / "locks")
    assert report["paired"]["negative"]["crps_pairs"] == 40
    first = json.loads((tmp_path / "locks/2016-11-02.json").read_bytes())["models"]
    assert first["negative"]["rows"][0]["law"]["family"] == "negative_binomial"
    assert first["ref"]["rows"][0]["raw_line"]["push"] == "3/10"


def test_unpriced_issuance_interval_does_not_create_pick_confidence(tmp_path, dataset):
    from research.prequential.laws import analytic_law, predictive_interval
    from research.prequential.scoring import masses

    design, slates, outcomes = dataset
    first = slates[9]
    for row in first["candidates"]:
        row["offer"] = None
    root = tmp_path / "locks"
    report = replay(design, slates, outcomes, root)
    lock = json.loads((root / f"{first['day']}.json").read_bytes())
    rows = lock["models"]["ref"]["rows"]
    assert all("rank" not in row and "win_probability" not in row["confidence"] for row in rows)
    assert rows[0]["distribution_uncertainty"] == {
        "status": "AVAILABLE", "nominal_coverage": .8, "lower": 1, "upper": 3, "width": 2,
        "prior_coverage": 1, "prior_scored": 36, "prior_dates": 9}
    assert report["models"]["ref"]["distribution_interval"]["scored"] == 40
    law = analytic_law({"family": "poisson", "rate": 2}, masses)
    assert predictive_interval(None, law)["upper"] == 4


def test_artificial_threshold_simulation_cli_keeps_original_locks(tmp_path, dataset):
    design, slates, outcomes = dataset
    first = slates[9]
    for row in first["candidates"]:
        row["offer"] = None
    last_actual = outcomes[-1]
    last_actual.update(status="dnp", actual=None)
    root = tmp_path / "locks"
    replay(design, slates, outcomes, root)
    before = {p.name: p.read_bytes() for p in root.iterdir()}
    slate_path, outcome_path = tmp_path / "slates.json", tmp_path / "outcomes.json"
    slate_path.write_text(json.dumps(slates))
    outcome_path.write_text(json.dumps(outcomes))
    simulation, report = tmp_path / "simulation.json", tmp_path / "scores.json"
    command = [sys.executable, "-m", "research.prequential.artificial_threshold_sim"]
    subprocess.check_call([*command, "freeze", str(root), str(slate_path), str(simulation)])
    freeze = json.loads(simulation.read_bytes())
    row = freeze["days"][9]["rows"][0]
    assert row["threshold"] == "5/2" and row["models"]["ref"]["probabilities"] == {"over": "1/2", "under": "1/2"}
    subprocess.check_call([*command, "score", str(root), str(slate_path), str(simulation), str(outcome_path), str(report)])
    result = json.loads(report.read_bytes())
    assert result["official_pick_confidence"] is None and result["official_pick_rank"] is None
    over, under = (result["models"]["ref"][side] for side in ("over", "under"))
    assert over["raw"]["scored"] == under["raw"]["scored"] == 39
    assert over["counts"]["outcome_dnp"] == 1
    assert over["calibrated"]["scored"] == 39 and under["calibrated"]["scored"] == 39
    assert over["raw"]["brier"] == .25 and over["raw"]["ece"] == .5
    assert all((root / name).read_bytes() == contents for name, contents in before.items())


def test_artificial_simulation_prior_gate_and_strict_release(tmp_path, dataset):
    from research.prequential.artificial_threshold_sim import freeze, score
    from research.prequential.run import index_outcomes

    design, slates, outcomes = dataset
    for row in outcomes[:36]:
        row["observed_at"] = (datetime.fromisoformat(slates[10]["cutoff_at"]) + timedelta(microseconds=1)).isoformat()
    root = tmp_path / "locks"
    replay(design, slates, outcomes, root)
    result = score(freeze(root, slates), index_outcomes(slates, outcomes))["models"]["ref"]["over"]
    assert result["counts"]["thin_prior_support"] == 8
    assert result["calibrated"]["scored"] == 32
