"""Starter-only NFL pass-attempt research forecasts and offline matched scoring."""

import argparse
from collections import Counter, defaultdict
from datetime import timedelta
from hashlib import sha256
import json
import math
from pathlib import Path

from scripts.phase15_diagnostics import bootstrap_interval, mean
from scripts.v25_phase1_replay import _unique_keys
from v2.contracts import ContractError, require_id, utc
from v2.phase15_pregame_factors import _read_verified_archive


def key(row):
    return tuple(row[field] for field in ("event_id", "team_id", "player_id"))


def index(rows, identity):
    result = {}
    for row in rows:
        k = identity(row)
        if k in result:
            raise ContractError(f"duplicate identity: {k}")
        result[k] = row
    return result


def count(value):
    if type(value) is not int or value < 0:
        raise ContractError("expected_nonnegative_integer_pass_attempts")
    return value


def starter(receipt, target, freeze, kickoff, root):
    meta, raw = _read_verified_archive(receipt, source_root=root)
    doc = json.loads(raw, object_pairs_hook=_unique_keys)
    if doc["schema"] != "nfl-qb-original-starter-1" or doc["status"] != "confirmed_starter" or doc["is_postgame"] is not False:
        raise ContractError("no_explicit_pregame_starter")
    if key(doc)[:2] != key(target)[:2]:
        raise ContractError("starter_event_team_mismatch")
    seen = utc(meta["source_retrieved_at"], "starter_possession")
    if not seen <= freeze < kickoff or freeze - seen > timedelta(hours=6):
        raise ContractError("starter_possession_outside_window")
    if doc.get("published_at") and utc(doc["published_at"], "starter_publication") > seen:
        raise ContractError("starter_publication_after_possession")
    require_id(doc["player_id"], "starter_player_id")
    return doc["player_id"]


def mixture(player_counts, team_counts=()):
    weight = len(team_counts) / (len(team_counts) + 6)
    masses = defaultdict(float)
    for sample, allocation in ((player_counts, 1 - weight), (team_counts, weight)):
        for y in sample:
            masses[y + 0.5] += allocation / len(sample)
    return {"kind": "poisson_mixture", "components": [[rate, p] for rate, p in sorted(masses.items())]}


def forecast(bundle, root, *, starter_resolver=starter):
    if bundle["schema"] != "nfl-qb-starter-volume-1":
        raise ContractError("unsupported_input_schema")
    cutoff = utc(bundle["baseline_cutoff_at"], "baseline_cutoff_at")
    history = []
    for row in index(bundle["history"], lambda r: key(r)[:2]).values():
        for field, value in zip(("event_id", "team_id", "player_id"), key(row)):
            require_id(value, field)
        start = utc(row["kickoff_at"], "history_kickoff")
        available = utc(row["available_at"], "history_available")
        if available <= start or row["started"] is not True:
            raise ContractError("history_requires_completed_starter_observation")
        history.append((start, available, key(row), count(row["pass_attempts"])))
    history.sort()
    sources = index(bundle["starter_receipts"], lambda r: (r["event_id"], r["team_id"]))
    targets = index(bundle["targets"], key)
    event_clocks = {}
    ledger = []
    for identity, target in sorted(targets.items()):
        for field, value in zip(("event_id", "team_id", "player_id"), identity):
            require_id(value, field)
        require_id(target["week"], "season_week")
        freeze = utc(target["freeze_at"], "freeze_at")
        kickoff = utc(target["kickoff_at"], "kickoff_at")
        event_clock = (kickoff, target["week"])
        if event_clocks.setdefault(identity[0], event_clock) != event_clock:
            raise ContractError("conflicting_game_kickoff_or_week")
        if not cutoff <= freeze < kickoff:
            raise ContractError("target_or_baseline_cutoff_outside_pregame")
        row = {k: target[k] for k in ("event_id", "team_id", "player_id", "week", "kickoff_at", "freeze_at")}
        ledger.append(row)
        source = sources.get(identity[:2])
        if source is None:
            row["status"] = "missing_starter_evidence"
            continue
        try:
            named = starter_resolver(source, target, freeze, kickoff, root)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            row.update(status="invalid_starter_evidence", reason=str(exc))
            continue
        row["starter_sha256"] = source.get("sha256")
        if named != identity[2]:
            row["status"] = "not_confirmed_starter"
            continue
        prior = [(k[0], y) for _, seen, k, y in history
                 if seen <= cutoff and k[0] != identity[0] and k[2] == identity[2]][-12:]
        recent = [(k[0], y) for start, seen, k, y in history
                  if freeze - timedelta(days=365) <= start < freeze and seen <= freeze
                  and k[0] != identity[0] and k[1] == identity[1]][-6:]
        row.update(player_history_event_ids=[e for e, _ in prior], team_history_event_ids=[e for e, _ in recent])
        if len(prior) < 4:
            row["status"] = "insufficient_frozen_player_starts"
            continue
        row["baseline"] = mixture([y for _, y in prior])
        if len(recent) < 3:
            row["status"] = "insufficient_available_team_starts"
            continue
        row["challenger"] = mixture([y for _, y in prior], [y for _, y in recent])
        row["status"] = "paired_forecast"
    return ledger


def scores(distribution, y, *, zero_mass=None):
    terms = distribution["components"]
    upper_rate = max(rate for rate, _ in terms)
    # Count CRPS = sum of squared CDF errors, with a far-right Poisson tail cutoff.
    stop = max(y, math.ceil(upper_rate + 15 * math.sqrt(upper_rate) + 25))
    p_zero = sum(w * math.exp(-rate) for rate, w in terms)
    cdf = crps = 0.0
    lower = upper = None
    for k in range(stop + 1):
        normalizer = math.lgamma(k + 1)
        cdf = min(1.0, cdf + sum(w * math.exp(-rate + k * math.log(rate) - normalizer)
                                 for rate, w in terms))
        scored_cdf = (cdf if zero_mass is None else
                      zero_mass + (1 - zero_mass) * max(0.0, (cdf - p_zero) / (1 - p_zero)))
        crps += (scored_cdf - (k >= y)) ** 2
        if lower is None and scored_cdf >= 0.1:
            lower = k
        if upper is None and scored_cdf >= 0.9:
            upper = k
    log_terms = [math.log(w) - rate + y * math.log(rate) - math.lgamma(y + 1) for rate, w in terms if w]
    top = max(log_terms)
    log_probability = top + math.log(sum(math.exp(x - top) for x in log_terms))
    expected = sum(rate * w for rate, w in terms)
    if zero_mass is not None:
        log_probability = (math.log(zero_mass) if y == 0 else
                           math.log1p(-zero_mass) + log_probability - math.log1p(-p_zero))
        expected *= (1 - zero_mass) / (1 - p_zero)
        p_zero = zero_mass
    return {"crps": crps, "log_loss": -log_probability, "bias": expected - y,
            "p_zero": p_zero, "central_80_covered": lower <= y <= upper,
            "central_80_width": upper - lower}



def summary(rows):
    paired = [r for r in rows if "scores" in r]
    out = {"candidates": len(rows), "paired_scored": len(paired),
           "forecast_status": dict(Counter(r["status"] for r in rows)),
           "outcome_status": dict(Counter(r["outcome_status"] for r in rows))}
    for metric in ("crps", "log_loss", "bias"):
        values = [r["scores"][m][metric] for r in paired for m in ("baseline", "challenger")]
        out[metric] = {"baseline": mean(values[::2]), "challenger": mean(values[1::2]),
                       "paired_delta": mean([b - a for a, b in zip(values[::2], values[1::2])])}
    return out


def evaluate(ledger, outcomes, *, first_scored_week=None):
    actuals = index(outcomes, key)
    for row in ledger:
        actual = actuals.get(key(row))
        if actual is None or actual.get("pass_attempts") is None:
            row["outcome_status"] = "actual_unavailable"
            continue
        if utc(actual["available_at"], "actual_available") <= utc(row["kickoff_at"], "kickoff"):
            row["outcome_status"] = "actual_not_postkickoff"
            continue
        y = count(actual["pass_attempts"])
        row.update(outcome_status="explicit_actual", actual=y)
        if row["status"] == "paired_forecast" and (first_scored_week is None or row["week"] >= first_scored_week):
            row["scores"] = {m: scores(row[m], y) for m in ("baseline", "challenger")}
    paired = [r for r in ledger if "scores" in r]
    weeks = defaultdict(list)
    for row in ledger:
        weeks[row["week"]].append(row)
    return {"all": summary(ledger), "by_week": {w: summary(r) for w, r in sorted(weeks.items())},
            "week_cluster_delta_95": {metric: bootstrap_interval(
                paired, lambda r: r["scores"]["challenger"][metric] - r["scores"]["baseline"][metric],
                cluster="week", replicates=1000, seed=20261203) for metric in ("crps", "log_loss", "bias")},
            "unmatched_outcome_rows": len(actuals.keys() - {key(r) for r in ledger})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("archive_root", type=Path)
    parser.add_argument("--outcomes", type=Path)
    args = parser.parse_args()
    try:
        raw = args.bundle.read_bytes()
        ledger = forecast(json.loads(raw, object_pairs_hook=_unique_keys), args.archive_root)
        if args.outcomes:
            outcome_raw = args.outcomes.read_bytes()
            results = evaluate(ledger, json.loads(outcome_raw, object_pairs_hook=_unique_keys))
            results["outcomes_sha256"] = sha256(outcome_raw).hexdigest()
        else:
            results = {"status": "inference_only"}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"QB_VOLUME_REJECTED {exc}\n")
    print(json.dumps({"input_sha256": sha256(raw).hexdigest(), "research_only": True,
                      "scoring": results, "ledger": ledger}, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
