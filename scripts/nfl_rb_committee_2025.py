"""Retrospective 2025 NFL RB carries count-law comparison using static CSVs."""

import argparse
from collections import Counter, defaultdict
from datetime import timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import fmean

from scripts.nfl_qb_retrospective_2025 import games, load
from scripts.nfl_qb_starter_volume import index
from scripts.nfl_wr_te_target_pool_2025 import poisson_probs, score
from scripts.phase15_diagnostics import bootstrap_interval

FILES = ("games.csv", "players.csv", "stats_player_week_2025.csv",
         "stats_team_week_2025.csv", "snap_counts_2025.csv")


def count(row, field):
    if not row or row[field] == "":
        return None
    value = int(row[field])
    return value if value >= 0 else None


def rb_pool(team_row, player_rows):
    total = count(team_row, "carries")
    credited = {p: count(row, "carries") for p, row in player_rows.items()}
    if not credited or None in credited.values() or sum(credited.values()) != total:
        return None
    if any(value > 0 and not player_rows[p]["position"] for p, value in credited.items()):
        return None
    return {p: n for p, n in credited.items() if player_rows[p]["position"] == "RB"}


def outcome(row, snaps):
    if row and row["position"] != "RB":
        return "different_recorded_position", None
    n = count(row, "carries")
    if n is not None and (n > 0 or (snaps is not None and snaps > 0)):
        return "observed_played", n
    if snaps == 0:
        return "observed_zero_offensive_snaps", None
    if snaps is not None:
        return "positive_snaps_missing_carries", None
    if n == 0:
        return "explicit_zero_unresolved_snaps", None
    return ("missing_carries_unresolved_snaps" if row else "missing_stat_and_snaps"), None


def is_committee(pool):
    total = sum(pool.values())
    return total > 0 and sum(4 * n >= total for n in pool.values()) >= 2


def candidate_models(prior):
    """Return common candidates and coherent state rates plus implied other bucket."""
    if len(prior) < 3:
        return {}, {}
    totals = {state: Counter() for state in (False, True)}
    states = Counter()
    observed = defaultdict(list)
    for _, pool, labels in prior:
        state = is_committee(pool)
        states[state] += 1
        totals[state].update(pool)
        for player, (_, value) in labels.items():
            if value is not None:
                observed[player].append(value)
    all_counts = totals[False] + totals[True]
    overall = all_counts.total()
    if not overall:
        return {}, {}
    control = {p: (sum(values) + .5) / len(values)
               for p, values in observed.items() if len(values) >= 2}
    components = {}
    for state, counts in totals.items():
        volume = counts.total()
        team_rate = (volume + 2 * overall / len(prior)) / (states[state] + 2)
        simplex = {p: (counts[p] + 12 * all_counts[p] / overall) / (volume + 12) for p in control}
        other = (volume - sum(counts[p] for p in control)
                 + 12 * (overall - sum(all_counts[p] for p in control)) / overall) / (volume + 12)
        if other < 0 or not math.isclose(sum(simplex.values()) + other, 1, abs_tol=1e-12):
            raise ValueError("invalid RB carry share simplex")
        components[state] = ((states[state] + 1) / (len(prior) + 2), team_rate, simplex, other)
    return control, components


def forecast(game, team_history):
    freeze = game["kickoff"] - timedelta(hours=1)
    prior = [(h, pool, labels) for h, pool, labels in team_history
             if h["week"] < game["week"] and h["available"] <= freeze and pool is not None][-6:]
    control, components = candidate_models(prior)
    return len(prior), control, components


def pmf(rate, actual):
    return [1.] if rate == 0 else poisson_probs(rate, actual)


def mixture(components, player, actual):
    probabilities = []
    for weight, team_rate, shares, _ in components.values():
        for i, probability in enumerate(pmf(team_rate * shares[player], actual)):
            if i == len(probabilities):
                probabilities.append(0.)
            probabilities[i] += weight * probability
    return probabilities


def quantile(probabilities, level):
    cumulative = 0.
    for value, probability in enumerate(probabilities):
        cumulative += probability
        if cumulative >= level:
            return value
    raise ValueError("predictive mass did not reach quantile")


def measures(probabilities, actual):
    lower, upper = (quantile(probabilities, level) for level in (.1, .9))
    return {**score(probabilities, actual), "coverage_80": int(lower <= actual <= upper),
            "width_80": upper - lower, "zero_mass_actual": int(
                actual >= len(probabilities) or probabilities[actual] == 0)}


def load_recorded(root):
    schedule = sorted((g for g in games(root) if g["season"] == 2025), key=lambda g: g["kickoff"])
    index(schedule, lambda g: (g["event_id"], g["team_id"]))
    team_rows = index(load(root, FILES[3]), lambda r: (r["game_id"], r["team"]))
    player_rows = defaultdict(dict)
    for r in index(load(root, FILES[2]), lambda r: (r["game_id"], r["team"], r["player_id"])).values():
        player_rows[r["game_id"], r["team"]][r["player_id"]] = r
    forward, reverse = defaultdict(set), defaultdict(set)
    for r in load(root, FILES[1]):
        if r["gsis_id"] and r["pfr_id"]:
            forward[r["gsis_id"]].add(r["pfr_id"])
            reverse[r["pfr_id"]].add(r["gsis_id"])
    crosswalk = {next(iter(ids)): p for p, ids in forward.items()
                 if len(ids) == 1 and len(reverse[next(iter(ids))]) == 1}
    snaps, snap_rbs, unlinked = defaultdict(dict), defaultdict(set), Counter()
    for r in index((r for r in load(root, FILES[4]) if r["pfr_player_id"]),
                   lambda r: (r["game_id"], r["team"], r["pfr_player_id"])).values():
        group = r["game_id"], r["team"]
        player = crosswalk.get(r["pfr_player_id"])
        if player:
            snaps[group][player] = count(r, "offense_snaps")
            if r["position"] == "RB":
                snap_rbs[group].add(player)
        elif r["position"] == "RB":
            unlinked[group] += 1
    return schedule, team_rows, player_rows, snaps, snap_rbs, unlinked


def summarize(rows):
    if not rows:
        return {"pairs": 0, "advance": False}
    observed_zero_rate = fmean(r["actual"] == 0 for r in rows)
    report = {"pairs": len(rows), "observed_zero_rate": observed_zero_rate,
              "observed_zeros": sum(r["actual"] == 0 for r in rows)}
    for metric in rows[0]["control"]:
        def delta(row):
            return row["committee"][metric] - row["control"][metric]

        valid = all(r[model][metric] is not None for r in rows for model in ("control", "committee"))
        report[metric] = {
            model: fmean(r[model][metric] for r in rows)
            if all(r[model][metric] is not None for r in rows) else None
            for model in ("control", "committee")
        }
        report[metric]["delta"] = fmean(delta(r) for r in rows) if valid else None
        if valid and metric in ("crps", "log_loss", "bias", "zero_brier", "coverage_80",
                                "width_80", "above_p90"):
            report[metric]["bootstrap"] = {
                cluster: bootstrap_interval(rows, delta, cluster=cluster, replicates=1000, seed=20261203)
                for cluster in ("week", "game")
            }
    coverage = report["coverage_80"]
    checks = {
        "log_loss_lower": report["log_loss"]["delta"] is not None and report["log_loss"]["delta"] < 0,
        "crps_lower": report["crps"]["delta"] < 0,
        "week_crps_upper_below_zero": report["crps"]["bootstrap"]["week"].get("upper_95", 0) < 0,
        "absolute_bias_not_worse": abs(report["bias"]["committee"]) <= abs(report["bias"]["control"]),
        "coverage_error_nondegradation": abs(coverage["committee"] - .8) <= abs(coverage["control"] - .8) + .02,
        "width_increase_at_most_two": report["width_80"]["delta"] <= 2,
        "no_zero_mass_actuals": report["zero_mass_actual"]["committee"] == 0,
    }
    report["advance_checks"] = checks
    report["advance"] = all(checks.values())
    report["zero_mass_cases"] = [
        {field: r[field] for field in ("game", "team", "player", "actual")}
        for r in rows if r["committee"]["zero_mass_actual"]
    ]
    return report


def evaluate(root):
    schedule, team_rows, player_rows, snaps, snap_rbs, unlinked = load_recorded(root)
    pairs, weekly, history = [], defaultdict(Counter), defaultdict(list)
    for game in schedule:
        group = game["event_id"], game["team_id"]
        week = weekly[game["week"]]
        prior_count, control, components = forecast(game, history[game["team_id"]])
        pool = rb_pool(team_rows.get(group), player_rows[group])
        rb_stats = {p for p, r in player_rows[group].items() if r["position"] == "RB"}
        labels = {p: outcome(player_rows[group].get(p), snaps[group].get(p))
                  for p in sorted(rb_stats | snap_rbs[group] | control.keys())}
        history[game["team_id"]].append((game, pool, labels))
        week["scheduled_team_games"] += 1
        week["team_games_with_forecasts"] += bool(control)
        week["insufficient_prior_team_games"] += prior_count < 3
        week["no_candidates_with_sufficient_prior_team_games"] += prior_count >= 3 and not control
        week["unreconciled_current_team_games"] += pool is None
        week["unlinked_rb_snap_rows"] += unlinked[group]
        week["pregame_candidates"] += len(control)
        for player, (status, actual) in labels.items():
            if player not in control:
                week["outside_pregame_universe_" + status] += 1
            elif actual is None:
                week["candidate_" + status] += 1
            elif pool is None:
                week["candidate_observed_played_unreconciled"] += 1
            else:
                week["paired_observed_played"] += 1
                pairs.append({"game": game["event_id"], "team": game["team_id"], "player": player,
                              "week": game["week"], "actual": actual,
                              "control": measures(pmf(control[player], actual), actual),
                              "committee": measures(mixture(components, player, actual), actual)})
    totals = Counter()
    for counts in weekly.values():
        totals.update(counts)
    return {"metrics": summarize(pairs), "coverage": dict(totals), "weekly_coverage": weekly,
            "inputs_sha256": {name: sha256((root / name).read_bytes()).hexdigest() for name in FILES}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.source_directory), indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
