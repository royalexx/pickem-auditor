"""Offline NBA daily shadow adapter for the frozen assist shape comparison."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from .early_count_tuning import score_batch
from .offline_assist_finals import forecast
from .offline_forecast import clock, integer
from .sequential_count_replay import encode


REFERENCE_REVISION = "3d2469f45952f7526e0742ea755d4bf509201b92"
SPECS = {
    "prior_pool": {
        "model_id": "PA-V25-NBA-ASSIST-PRIOR-TEAM-POOL-1",
        "law": "equal_weight_poisson_mixture",
        "conditioning": "played_with_explicit_stat",
        "reference_revision": REFERENCE_REVISION,
    },
    "same_mean_poisson": {
        "model_id": "PA-V25-NBA-ASSIST-SAME-MEAN-POISSON-1",
        "law": "poisson",
        "conditioning": "played_with_explicit_stat",
        "reference_revision": REFERENCE_REVISION,
    },
}


def digest(value):
    return sha256(encode(value)).hexdigest()


def predict(bundle, generated_at):
    """Return a research sidecar for the coordinator to stage by model ID."""
    plan = bundle["plan"]
    opened, stop, seal, deadline = (
        clock(plan[field]) for field in ("opens_at", "stop_at", "seal_at", "deadline")
    )
    generated = clock(generated_at)
    if not opened <= generated < stop < seal < deadline:
        raise ValueError("outside NBA daily shadow work window")
    if not plan["events"] or not all(deadline < clock(event["start"]) for event in plan["events"]):
        raise ValueError("daily deadline must precede all slate starts")
    event, = [row for row in plan["events"] if row["id"] == bundle["game_id"]]
    if event["status"] != "STATUS_SCHEDULED":
        raise ValueError("target is outside scheduled pregame scope")
    result = forecast(bundle)
    by_model = {}
    for arm, spec in SPECS.items():
        rows = []
        for item in result["forecasts"]:
            law = item["laws"].get(arm)
            row = {"player": item["player_id"], "team": item["team"], "stat": "assists",
                   "conditioning": spec["conditioning"], "participation_probability": None,
                   "betting_eligible": False, "status": "FORECAST" if law else "INSUFFICIENT_PLAYED_HISTORY"}
            if law:
                row["distribution"] = law
            rows.append(row)
        by_model[spec["model_id"]] = {"spec": spec, "model_sha256": digest(spec), "rows": rows,
                                      "candidate_rows": len(rows),
                                      "forecast_rows": sum(row["status"] == "FORECAST" for row in rows)}
    return {"schema": "nba_daily_assist_shadow_v1", "status": "UNCERTIFIED/SHADOW",
            "event": {key: event[key] for key in ("id", "start", "home", "away")},
            "plan_sha256": digest(plan), "bundle_sha256": digest(bundle),
            "as_of": result["as_of"], "generated_at": generated.isoformat(),
            "models": by_model, "planned_candidates": len(result["forecasts"]),
            "ineligible_prior_pool_games": result["ineligible_prior_pool_games"]}


def grade(packet, final):
    """Score the two assist candidates from the native normalized FINAL rows."""
    expected, event = packet["event"], final["event"]
    if (packet["schema"] != "nba_daily_assist_shadow_v1" or final["sport"] != "NBA"
            or event["status"] != "STATUS_FINAL"
            or any(expected[key] != event[key] for key in ("id", "home", "away"))
            or clock(event["start"]) != clock(expected["start"])
            or clock(final["source"]["observed_at"]) <= clock(event["start"])):
        raise ValueError("normalized final differs from the daily forecast event")
    values = {}
    for row in final["rows"]:
        if row["stat"] != "assists":
            continue
        key = row["player"], row["team"], row["stat"]
        if key in values or row["team"] not in (event["home"], event["away"]):
            raise ValueError("invalid normalized assist actual identity")
        values[key] = integer(row["value"])
    scored = {}
    for model_id, model in packet["models"].items():
        spec = model["spec"]
        if spec["model_id"] != model_id or model["model_sha256"] != digest(spec) or spec not in SPECS.values():
            raise ValueError("unexpected assist model identity")
        entries, paired = [], []
        for row in model["rows"]:
            key = row["player"], row["team"], row["stat"]
            y = values.get(key)
            details = dict(zip(("player", "team", "stat"), key))
            if row["status"] != "FORECAST" or y is None:
                status = "NO_EXPLICIT_PLAYED_STAT" if row["status"] == "FORECAST" else row["status"]
                entries.append({**details, "status": status})
                continue
            paired.append((details, y, row["distribution"]))
        if paired:
            metrics = score_batch(spec["law"], [row[2] for row in paired],
                                  np.asarray([row[1] for row in paired]), tail=8)
            for (details, value, _), (crps, loss, *_) in zip(paired, metrics):
                entries.append({**details, "status": "SCORED", "actual": value,
                                "crps": float(crps), "log_loss": float(loss) if np.isfinite(loss) else None,
                                "infinite_log_loss": bool(np.isinf(loss))})
        scored[model_id] = {"model_sha256": model["model_sha256"], "rows": entries,
                            "scored_rows": len(paired), "forecast_rows": model["forecast_rows"]}
    return {"schema": "nba_daily_assist_shadow_grade_v1", "event_id": event["id"],
            "packet_sha256": digest(packet), "final_sha256": digest(final), "models": scored}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="operation", required=True)
    emit = subs.add_parser("forecast")
    emit.add_argument("bundle", type=Path)
    emit.add_argument("generated_at")
    settle = subs.add_parser("grade")
    settle.add_argument("packet", type=Path)
    settle.add_argument("final", type=Path)
    for operation in (emit, settle):
        operation.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.operation == "forecast":
        result = predict(json.loads(args.bundle.read_bytes()), args.generated_at)
    else:
        result = grade(json.loads(args.packet.read_bytes()), json.loads(args.final.read_bytes()))
    with args.output.open("xb") as dest:
        dest.write(encode(result) + b"\n")


if __name__ == "__main__":
    main()
