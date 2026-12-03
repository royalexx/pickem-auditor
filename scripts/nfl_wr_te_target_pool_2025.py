"""Chronological, observed-played WR/TE target-pool development comparison."""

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
from scripts.phase15_diagnostics import bootstrap_interval


def target_pool(team, players):
    if not team or not players or not team["targets"] or not team["attempts"]:
        return None
    if any(not r["targets"] for r in players):
        return None
    total = int(team["targets"])
    return total if 0 <= total <= int(team["attempts"]) and sum(int(r["targets"]) for r in players) == total else None


def played_target(row, snaps):
    if row is None or row["targets"] == "":
        return None
    n = int(row["targets"])
    return n if n > 0 or (n == 0 and snaps is not None and snaps > 0) else None


def allocation(samples, pools):
    raw = {player: (sum(y for y, _ in obs) + .5) / (sum(t for _, t in obs) + 24)
           for player, obs in samples.items() if len(obs) >= 3}
    normalizer = max(1, sum(raw.values()))
    return {p: v / normalizer for p, v in raw.items()}, pools


def binomial_mixture(p, pools):
    probabilities = [0.] * (max(pools) + 1)
    for total in pools:
        for k in range(total + 1):
            probabilities[k] += math.comb(total, k) * p**k * (1-p)**(total-k) / len(pools)
    return probabilities


def poisson_probs(rate, actual):
    stop = max(actual, math.ceil(rate + 15*math.sqrt(rate) + 25))
    return [math.exp(-rate + k*math.log(rate) - math.lgamma(k + 1)) for k in range(stop + 1)]


def score(probs, actual):
    cdf, crps, upper = 0., 0., None
    for i in range(max(len(probs), actual+1)):
        cdf = min(1., cdf + (probs[i] if i < len(probs) else 0.))
        crps += (cdf - (i >= actual))**2
        if upper is None and cdf >= .9:
            upper = i
    mass = probs[actual] if actual < len(probs) else 0.
    return {"crps": crps, "log_loss": -math.log(mass) if mass else None,
            "bias": sum(i*p for i,p in enumerate(probs)) - actual,
            "p_zero": probs[0], "zero_brier": (probs[0] - (actual == 0))**2,
            "above_p90": int(actual > upper), "outside_support": int(actual >= len(probs))}


def summarize(rows):
    def delta(r, m):
        return r["pool"][m] - r["control"][m]
    output = {"pairs": len(rows), "observed_zeros": sum(r["actual"] == 0 for r in rows),
              "observed_zero_rate": fmean(r["actual"] == 0 for r in rows)}
    for m in ("crps", "log_loss", "bias", "p_zero", "zero_brier", "above_p90", "outside_support"):
        finite = [r for r in rows if all(r[a][m] is not None for a in ("control", "pool"))]
        output[m] = {
            "control": fmean(r["control"][m] for r in rows) if all(r["control"][m] is not None for r in rows) else None,
            "pool": fmean(r["pool"][m] for r in rows) if all(r["pool"][m] is not None for r in rows) else None,
            "infinite_pool_losses": len(rows) - len(finite) if m == "log_loss" else 0}
        if m in ("crps", "log_loss", "bias"):
            output[m]["paired_delta"] = fmean(delta(r,m) for r in rows) if len(finite)==len(rows) else None
            output[m]["intervals"] = {cluster: bootstrap_interval(
                rows, lambda r: delta(r,m), cluster=cluster, replicates=1000, seed=20261203)
                if len(finite)==len(rows) else {"status":"infinite_loss"}
                for cluster in ("week", "date")}
    return output


def load_recorded(root):
    schedule = sorted((g for g in games(root) if g["season"] == 2025), key=lambda g: g["kickoff"])
    team_stats = index(load(root, "stats_team_week_2025.csv"), lambda r: (r["game_id"], r["team"]))
    stats = defaultdict(dict)
    for r in index(load(root, "stats_player_week_2025.csv"),
                   lambda r: (r["game_id"], r["team"], r["player_id"])).values():
        stats[r["game_id"], r["team"]][r["player_id"]] = r
    snap_rows = index((r for r in load(root, "snap_counts_2025.csv") if r["pfr_player_id"]),
                      lambda r: (r["game_id"], r["team"], r["pfr_player_id"]))
    links = defaultdict(set)
    for r in load(root, "players.csv"):
        if r["gsis_id"] and r["pfr_id"]:
            links[r["gsis_id"]].add(r["pfr_id"])
    recorded = {}
    for g in schedule:
        team_game = g["event_id"], g["team_id"]
        records = stats[team_game]
        pool = target_pool(team_stats.get(team_game), records.values())
        receivers = {}
        for p,r in records.items():
            if r["position"] not in ("WR","TE"):
                continue
            ids = links[p]
            snap = snap_rows.get((*team_game, next(iter(ids)))) if len(ids) == 1 else None
            receivers[p] = played_target(r, int(snap["offense_snaps"]) if snap and snap["offense_snaps"] else None)
        recorded[team_game] = pool, receivers

    return schedule, recorded, snap_rows, links


def evaluate(root):
    schedule, recorded, _, _ = load_recorded(root)
    ledger, paired, game_counts = [], [], Counter()
    for g in schedule:
        team_game = g["event_id"], g["team_id"]
        freeze = g["kickoff"] - timedelta(hours=1)
        prior = [(h, recorded[h["event_id"], h["team_id"]]) for h in schedule
                 if h["team_id"] == g["team_id"] and h["week"] < g["week"] and h["available"] <= freeze
                 and recorded[h["event_id"], h["team_id"]][0] is not None][-6:]
        samples = defaultdict(list)
        for _, (pool, people) in prior:
            for player, y in people.items():
                if y is not None:
                    samples[player].append((y, pool))
        weights, pools = allocation(samples, [pool for _, (pool, _) in prior])
        # The forecast is defined before accessing the current team's realized pool or player labels.
        forecasts = {p: (fmean(y for y,_ in samples[p]) + .5/len(samples[p]), binomial_mixture(w, pools))
                     for p,w in weights.items()} if len(prior) >= 3 else {}
        actual_pool, outcomes = recorded[team_game]
        game_counts["scheduled_team_games"] += 1
        if len(prior)<3:
            game_counts["insufficient_prior_team_games"] += 1
        for p in sorted(samples.keys() | outcomes.keys()):
            row = {"game": g["event_id"], "team": g["team_id"], "player": p, "week": g["week"],
                   "date": g["kickoff"].date().isoformat()}
            ledger.append(row)
            if p not in samples:
                row["status"] = "observed_played_outside_prior_pool" if outcomes[p] is not None else "outside_pool_without_played_target"
            elif len(prior)<3:
                row["status"] = "insufficient_prior_team_games"
            elif p not in forecasts:
                row["status"] = "insufficient_prior_played_player_games"
            elif actual_pool is None:
                row["status"] = "unreconciled_current_team_targets"
            elif outcomes.get(p) is None:
                row["status"] = "no_observed_played_target"
            else:
                actual = outcomes[p]
                rate, pmf = forecasts[p]
                row.update(status="paired_observed_played", actual=actual,
                           control=score(poisson_probs(rate, actual), actual), pool=score(pmf, actual))
                paired.append(row)
    result = summarize(paired)
    result.update(coverage=dict(Counter(r["status"] for r in ledger)), team_games=dict(game_counts),
                  weekly={w: dict(Counter(r["status"] for r in ledger if r["week"]==w))
                          for w in sorted({r["week"] for r in ledger})})
    result["advance"] = (result["log_loss"]["paired_delta"] is not None
                         and result["log_loss"]["paired_delta"] < 0 and result["crps"]["paired_delta"] < 0
                         and abs(result["bias"]["pool"]) <= abs(result["bias"]["control"])
                         and result["outside_support"]["pool"] == 0)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path)
    args = parser.parse_args()
    report = evaluate(args.source_directory)
    report["inputs_sha256"] = {name: sha256((args.source_directory/name).read_bytes()).hexdigest() for name in
                              ("games.csv", "players.csv", "stats_player_week_2025.csv",
                               "stats_team_week_2025.csv", "snap_counts_2025.csv")}
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
