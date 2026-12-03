"""Development-only opponent adjustment to the frozen QB pass-attempt marginal."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import fmean

from scripts.nfl_qb_retrospective_2025 import games, load, run
from scripts.nfl_qb_starter_volume import index, scores
from scripts.phase15_diagnostics import bootstrap_interval
from v2.contracts import utc


def opportunity(prior, offense, defense, week, freeze):
    eligible = [r for r in prior if r["week"] < week and r["available"] <= freeze
                and r["offense"] != offense]
    other = defaultdict(list)
    for row in eligible:
        if row["defense"] != defense:
            other[row["offense"]].append(row["attempts"])
    matched = [(r["attempts"], fmean(other[r["offense"]])) for r in eligible
               if r["defense"] == defense and len(other[r["offense"]]) >= 2]
    if not matched:
        return 1.0, 0
    pseudo = 8 * fmean(r["attempts"] for r in eligible)
    denominator = sum(expected for _, expected in matched) + pseudo
    if denominator <= 0:
        return 1.0, 0
    return (sum(actual for actual, _ in matched) + pseudo) / denominator, len(matched)


def compare(rows, section):
    def difference(row, metric):
        control, challenger = row[section]
        return challenger[metric] - control[metric]
    return {"n": len(rows), "weeks": len({r["week"] for r in rows}),
            "metrics": {m: {"control": fmean(r[section][0][m] for r in rows),
                            "opponent": fmean(r[section][1][m] for r in rows),
                            "delta": fmean(difference(r, m) for r in rows),
                            "interval": bootstrap_interval(rows, lambda r: difference(r, m),
                                                           cluster="week", replicates=1000, seed=20261203)}
                        for m in ("crps", "log_loss", "bias")}}


def evaluate(root):
    schedule = index((g for g in games(root) if g["season"] == 2025),
                     lambda g: (g["event_id"], g["team_id"]))
    teams = defaultdict(list)
    for event, team in schedule:
        teams[event].append(team)
    opponents = {(event, team): next(t for t in teams[event] if t != team) for event, team in schedule}
    stats = index(load(root, "stats_team_week_2025.csv"), lambda r: (r["game_id"], r["team"]))
    history = [{"offense": team, "defense": opponents[event, team], "week": game["week"],
                "available": game["available"], "attempts": int(row["attempts"])}
               for (event, team), game in schedule.items()
               if game["final_recorded"] and (row := stats.get((event, team))) and row["attempts"]]
    replay = run(root)
    rows = replay["ledger"]
    paired = []
    for row in rows:
        if "scores" not in row:
            continue
        key = row["event_id"], row["team_id"]
        factor, n = opportunity(history, row["team_id"], opponents[key], row["week"],
                                utc(row["freeze_at"], "freeze"))
        base = row["challenger"]
        control = row["scores"]["challenger"]
        zero = control["p_zero"]
        updated = {**base, "components": [[rate * factor, p] for rate, p in base["components"]]}
        row["opponent_factor"] = factor
        row["matched_opponent_games"] = n
        row["full_scores"] = control, scores(updated, row["actual"], zero_mass=zero)
        if row["actual"] > 0:
            row["positive_scores"] = tuple(scores(m, row["actual"], zero_mass=0) for m in (base, updated))
        paired.append(row)
    full = compare(paired, "full_scores")
    positive = compare([r for r in paired if "positive_scores" in r], "positive_scores")
    fm, pm = full["metrics"], positive["metrics"]
    advance = (fm["crps"]["delta"] < 0 and fm["log_loss"]["delta"] < 0
               and pm["crps"]["delta"] <= 0 and pm["log_loss"]["delta"] <= 0
               and all(abs(m["bias"]["opponent"]) <= abs(m["bias"]["control"]) for m in (fm, pm)))
    return {"mode": "2025_development_only", "advance": advance, "full": full, "positive": positive,
            "scheduled": len(rows), "volume_availability": replay["scoring"]["all"]["forecast_status"],
            "scored_start_labels": dict(Counter(r["actual_start_status"] for r in paired)),
            "scored_zeros": sum(r["actual"] == 0 for r in paired),
            "neutral_missing_factor_rows": sum(r["matched_opponent_games"] == 0 for r in paired),
            "factor_range": [min(r["opponent_factor"] for r in paired), max(r["opponent_factor"] for r in paired)],
            "weekly_counts": {w: {"scheduled": v["candidates"], "paired": v["paired_scored"],
                                  "positive": sum(r["week"] == w and "positive_scores" in r for r in paired)}
                              for w, v in replay["scoring"]["by_week"].items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path)
    args = parser.parse_args()
    report = evaluate(args.source_directory)
    report["sha256"] = {p.name: sha256(p.read_bytes()).hexdigest()
                        for p in sorted(args.source_directory.glob("*.csv"))}
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
