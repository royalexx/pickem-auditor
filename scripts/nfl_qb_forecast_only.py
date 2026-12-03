"""Emit frozen QB volume and hurdle distributions from a local as-of JSON bundle."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.nfl_qb_retrospective_2025 import LAG
from scripts.nfl_qb_starter_volume import count, forecast, index, key
from scripts.nfl_qb_zero_hurdle_2025 import zero_probability
from scripts.v25_phase1_replay import _unique_keys
from v2.contracts import ContractError, require_id, utc

GROUPS = {"stable", "uncertain"}
CLOCKS = {"kickoff_at", "available_at"}
KEYS = {"event_id", "team_id", "player_id"}


def fields(row, expected):
    if set(row) != expected:
        raise ContractError(f"expected fields {sorted(expected)}")


def predict(bundle):
    fields(bundle, {"schema", "as_of", "baseline_cutoff_at", "targets", "history", "prior_presumptions"})
    if bundle["schema"] != "nfl-qb-forecast-only-1":
        raise ContractError("unsupported_forecast_only_schema")
    as_of = utc(bundle["as_of"], "as_of")
    targets = index(bundle["targets"], lambda r: key(r)[:2])
    target_events = {event for event, _ in targets}
    sources = []
    for target in targets.values():
        fields(target, KEYS | {"kickoff_at", "freeze_at", "week", "continuity"})
        if utc(target["freeze_at"], "freeze") != as_of or target["continuity"] not in GROUPS:
            raise ContractError("expected a common as-of freeze and explicit continuity")
        if target["player_id"] != "unknown-presumed-qb":
            sources.append({k: target[k] for k in KEYS})
    label_history = []
    for name, extra in (("history", {"started", "pass_attempts"}),
                        ("prior_presumptions", {"continuity", "pass_attempts"})):
        for row in index(bundle[name], lambda r: key(r)[:2]).values():
            fields(row, KEYS | CLOCKS | extra)
            for field in KEYS:
                require_id(row[field], field)
            kickoff = utc(row["kickoff_at"], "prior_kickoff")
            seen = utc(row["available_at"], "prior_availability")
            if row["event_id"] in target_events or not kickoff < seen <= as_of:
                raise ContractError("history must be prior and available as of the forecast")
            count(row["pass_attempts"])
            if name == "prior_presumptions":
                if row["continuity"] not in GROUPS or row["player_id"] == "unknown-presumed-qb":
                    raise ContractError("historical presumption requires a known identity and continuity")
                if kickoff + LAG <= as_of:
                    label_history.append(row)
    volume_input = {
        "schema": "nfl-qb-starter-volume-1", "baseline_cutoff_at": bundle["baseline_cutoff_at"],
        "history": bundle["history"], "targets": list(targets.values()), "starter_receipts": sources,
    }
    ledger = forecast(volume_input, None, starter_resolver=lambda source, *_: source["player_id"])
    totals = Counter(row["continuity"] for row in label_history)
    zeros = Counter(row["continuity"] for row in label_history if row["pass_attempts"] == 0)
    for row in ledger:
        row["continuity"] = group = targets[key(row)[:2]]["continuity"]
        if row["status"] == "missing_starter_evidence":
            row["status"] = "missing_presumed_qb"
        if row["status"] == "paired_forecast":
            row["volume"] = row.pop("challenger")
            row["hurdle"] = {
                "kind": "zero_hurdle_poisson_mixture",
                "zero_mass": zero_probability(group, totals, zeros),
                "positive_base": "volume",
            }
        else:
            row.pop("baseline", None)
        row.pop("starter_sha256", None)
    return {"as_of": bundle["as_of"], "estimand": "presumed_qb_official_pass_attempts",
            "historical_presumptions": dict(totals), "historical_zeros": dict(zeros), "ledger": ledger}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    try:
        raw = args.bundle.read_bytes()
        output = predict(json.loads(raw, object_pairs_hook=_unique_keys))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"QB_FORECAST_ONLY_REJECTED {exc}\n")
    print(json.dumps({"input_sha256": sha256(raw).hexdigest(), **output}, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
