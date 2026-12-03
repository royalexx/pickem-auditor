"""Verify the archived 2024 QB attempts cohort and its same-line research control."""

import argparse
from collections import Counter
from datetime import date
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import fmean

from phase15_diagnostics import logloss, number
from phase15_qb_archive_bridge import identity


RECEIPT_SHA256 = "19492f00d2d428e31a0d8a2db321337ded8a1be96d06f5e5acc9befc73b0ebb5"
COHORT_STATES = ("graded", "not_graded", "missing_reveal", "no_team_oracle", "zero_team_actual")
CONTROL = "p_over_static_player"
CHALLENGER = "p_over_hurdle"


def checked_json(path, expected):
    payload = path.read_bytes()
    if sha256(payload).hexdigest() != expected:
        raise ValueError(f"archive SHA-256 mismatch: {path}")
    return json.loads(payload)


def unique_index(rows, key, label):
    result = {}
    for row in rows:
        ident = key(row)
        if ident in result:
            raise ValueError(f"duplicate {label} row: {ident}")
        result[ident] = row
    return result


def qb_index(rows, label):
    return unique_index((row for row in rows if row["market"] == "pass attempts"), identity, label)


def week_rows(root, oracle, week, hashes):
    name = f"week_{week:02d}.json"
    frozen = checked_json(root / "FROZEN" / name, hashes["frozen_sha256"])
    revealed = checked_json(root / "REVEALED" / name, hashes["revealed_sha256"])
    if (frozen["week"] != week or revealed["week"] != week
            or frozen["latest_revealed_week"] >= week or frozen["training_label_week_limit"] >= week
            or frozen["stage"] != "before_week_outcomes"
            or frozen["future_2024_week_data_accessed_by_forecaster"] is not False
            or frozen["research_only"] is not True or not frozen["models_input_sha"]
            or revealed["actuals_revealed_after_sha_lock"] is not True
            or revealed["frozen_sha"] != hashes["frozen_sha256"]):
        raise ValueError(f"invalid chronological lock: {name}")
    asof = date.fromisoformat(frozen["forecast_asof"])
    predictions = qb_index(frozen["predictions"], "frozen QB")
    outcomes = qb_index(revealed["full_research_rows"], "revealed QB")
    if outcomes.keys() - predictions.keys():
        raise ValueError(f"QB reveal has an unfrozen contract: {name}")
    players = unique_index(
        (row for row in oracle["players"] if row["stat"] == "pass attempts"),
        lambda row: (str(row["game_id"]), str(row["team"]), str(row["player_id"])), "oracle QB")
    teams = unique_index(oracle["team_games"], lambda row: (str(row["game_id"]), str(row["team"])),
                         "oracle team")
    counts = Counter(dict.fromkeys(COHORT_STATES, 0))
    scores = []
    for key, row in predictions.items():
        game, team, _player, _market, line = key
        if not game.startswith(f"2024_{week:02d}_"):
            raise ValueError(f"QB contract outside source week: {key}")
        if key not in outcomes:
            counts["missing_reveal"] += 1
            continue
        outcome = outcomes[key]
        for field in ("simulated_mean", "team_xgb_pass_mean", CHALLENGER, CONTROL):
            if row[field] != outcome[field]:
                raise ValueError(f"frozen {field} changed: {key}")
        player = players.get(key[:3])
        if player is None:
            if outcome["graded"] is not False or outcome["actual_stat"] is not None:
                raise ValueError(f"graded QB has no exact oracle player outcome: {key}")
            counts["not_graded"] += 1
            continue
        actual = number(player["value"], "oracle QB attempts", low=0)
        if (date.fromisoformat(player["game_date"]) < asof
                or outcome["graded"] is not True or outcome["actual_stat"] != actual):
            raise ValueError(f"QB reveal disagrees with dated oracle player outcome: {key}")
        if (game, team) not in teams:
            counts["no_team_oracle"] += 1
            continue
        team_actual = number(teams[game, team]["pass_attempts"], "oracle team attempts", low=0)
        if team_actual == 0:
            counts["zero_team_actual"] += 1
            continue
        qb_pred = number(row["simulated_mean"], "QB mean", low=0)
        team_pred = number(row["team_xgb_pass_mean"], "team mean", low=1e-12)
        if actual > team_actual or qb_pred > team_pred + team_pred * 1e-6:
            raise ValueError(f"QB mean or actual exceeds team attempts: {key}")
        # Exact two-factor Shapley calculation with postgame inputs confined to this audit.
        base = (qb_pred - actual) ** 2
        volume_only = (team_actual * qb_pred / team_pred - actual) ** 2
        share_only = (team_pred * actual / team_actual - actual) ** 2
        scores.append((game, float(line), actual, row[CHALLENGER], row[CONTROL],
                       (base - volume_only + share_only) / 2,
                       (base - share_only + volume_only) / 2))
        counts["graded"] += 1
    return asof, counts, scores


def paired_control(scores):
    matched = []
    counts = Counter({"nonpush_matched": 0, "push": 0, "missing_control": 0})
    for _game, line, actual, model, control, *_ in scores:
        if actual == line:
            counts["push"] += 1
        elif control is None:
            counts["missing_control"] += 1
        else:
            counts["nonpush_matched"] += 1
            matched.append((actual > line, number(model, CHALLENGER, low=0, high=1),
                            number(control, CONTROL, low=0, high=1)))
    result = {"model": CONTROL, "counts": dict(counts), "scores": {}}
    for i, label in ((1, CHALLENGER), (2, CONTROL)):
        if matched:
            result["scores"][label] = {
                "brier": fmean((row[i] - row[0]) ** 2 for row in matched),
                "log_loss": fmean(logloss(row[i], row[0]) for row in matched),
            }
    return result


def audit(root, oracle_path, receipt_path, receipt_sha256=RECEIPT_SHA256):
    receipt = checked_json(receipt_path, receipt_sha256)
    sources = receipt["source_hashes"]
    oracle = checked_json(oracle_path, sources["oracle_sha256"])
    if oracle["created_only_after_week1_frozen_sha"] != sources["weeks"]["1"]["frozen_sha256"]:
        raise ValueError("oracle does not reference the first frozen week")
    all_scores, weekly, dates = [], {}, []
    totals = Counter(dict.fromkeys(COHORT_STATES, 0))
    for week in range(1, 19):
        key = str(week)
        asof, counts, scores = week_rows(root, oracle["weeks"][key], week, sources["weeks"][key])
        if dates and asof <= dates[-1]:
            raise ValueError(f"forecast as-of date did not increase: week {week}")
        dates.append(asof)
        all_scores.extend(scores)
        weekly[key] = {"forecast_asof": asof.isoformat(), **counts}
        totals.update(counts)
    gains = {k: fmean(row[i] for row in all_scores) if all_scores else None
             for k, i in (("team_volume", 5), ("qb_allocation_share", 6))}
    games = len({row[0] for row in all_scores})
    scored_weeks = sum(counts["graded"] > 0 for counts in weekly.values())
    expected = {"graded": receipt["n"], "missing_reveal": 0,
                **{k: receipt["excluded"].get(k, 0) for k in COHORT_STATES
                   if k not in ("graded", "missing_reveal")}}
    agrees = (dict(totals) == expected and games == receipt["games"] and scored_weeks == receipt["weeks"]
              and all(gains[k] is not None and math.isclose(gains[k], v, rel_tol=1e-11, abs_tol=1e-11)
                      for k, v in receipt["mean_shapley_error_reduction"].items()))
    return {"status": "HISTORICAL_DATE_LEVEL_REPLAY_MATCH" if agrees else "HISTORICAL_REPLAY_MISMATCH",
            "clock_evidence": "WEEK_ORDER_SIMULATED_INTRADAY_UNVERIFIED",
            "matched_phase1_control": "UNAVAILABLE_IN_THIS_ARCHIVE",
            "pilot_status": "REQUIRES_P1_5_09_DECISION",
            "receipt_sha256": receipt_sha256, "source_hashes": sources,
            "frozen_qb_rows": totals.total(), "cohort": dict(totals), "weeks": weekly,
            "scored_games": games, "scored_weeks": scored_weeks, "mean_shapley_error_reduction": gains,
            "synthetic_same_line_control": paired_control(all_scores)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Original FROZEN/REVEALED archive root")
    parser.add_argument("oracle", type=Path)
    parser.add_argument("receipt", type=Path, help="Original pinned QB diagnostic receipt")
    args = parser.parse_args()
    try:
        result = audit(args.root, args.oracle, args.receipt)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(json.dumps({"status": "HISTORICAL_REPLAY_BLOCKED", "reason": str(exc)}))
        return 1
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return int(result["status"] != "HISTORICAL_DATE_LEVEL_REPLAY_MATCH")


if __name__ == "__main__":
    raise SystemExit(main())
