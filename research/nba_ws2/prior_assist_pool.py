"""Offline rolling-date NBA assists marginal, conditional on playing."""

import argparse
from collections import Counter, defaultdict, deque
import gzip
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
from statistics import median

import numpy as np
import pandas as pd
from scipy.special import logsumexp
from scipy.stats import poisson

from .low_role_blend import interval


FRANCHISES = frozenset(
    "ATL BOS BKN CHA CHI CLE DAL DEN DET GS HOU IND LAC LAL MEM MIA MIL MIN NO NY "
    "OKC ORL PHI PHX POR SAC SA TOR UTAH WSH".split()
)
PINS = {"2024": "5580f488ab1f546745acc592163137488edc95fc1276074351bdb84eadde74ed",
        "2025": "64a85332daa7b45823f4f35a324e225000d7609a207fec31f2eb19093a328c51"}


def load(root, pins=PINS):
    rows = []
    for season, pin in pins.items():
        path = root / (season + ".jsonl.gz")
        if sha256(path.read_bytes()).hexdigest() != pin:
            raise ValueError(f"unexpected input: {path}")
        with gzip.open(path, "rt") as src:
            rows.extend(json.loads(line) for line in src)
    return rows


def pool_share(counts, pools):
    return (sum(counts) + .5) / (sum(pools) + 1)


def count_parameters(history, team_pool):
    counts, minutes, pools = zip(*history)
    share = pool_share(counts, pools)
    return sum(counts) / sum(minutes) * median(minutes), share, tuple(team_pool)


def replay(rows, *, stat="assists"):
    game_pool = stat == "rebounds"
    ordered = sorted(rows, key=lambda row: (row["game_date"], row["game_id"], row["player_id"]))
    history = defaultdict(lambda: deque(maxlen=5))
    pools = defaultdict(lambda: deque(maxlen=5))
    excluded, pairs, seen = Counter(), [], set()
    for day, block in groupby(ordered, key=lambda row: row["game_date"]):
        games = defaultdict(lambda: defaultdict(list))
        for row in block:
            game, team, player = (row[k] for k in ("game_id", "team", "player_id"))
            identity = game, player
            if (identity in seen or row["sport"] != "NBA" or row["stat"] != stat
                    or type(row["value"]) is not int or row["value"] < 0
                    or not np.isfinite(row["workload"]) or row["workload"] <= 0):
                raise ValueError("invalid played appearance")
            seen.add(identity)
            if {team, row["opponent"]} <= FRANCHISES:
                games[game][team].append(row)
            elif row["season"] == "2025":
                excluded["non_franchise"] += 1
        # Form predictions from earlier-date histories only.
        for game, teams in games.items():
            for team, members in teams.items():
                for row in members:
                    if row["season"] != "2025":
                        continue
                    own = history[team, row["player_id"]]
                    opponent = row["opponent"]
                    pool = tuple(pools[team])
                    if game_pool:
                        if len(pools[opponent]) < 5:
                            excluded["insufficient_prior_history"] += 1
                            continue
                        pool += tuple(pools[opponent])
                    if min(len(own), len(pools[team])) < 5:
                        excluded["insufficient_prior_history"] += 1
                        continue
                    baseline, share, intensities = count_parameters(own, pool)
                    pairs.append((day, game, row["value"], baseline, share, intensities))
        # Only reveal current-date team pools for subsequent dates.
        for teams in games.values():
            if len(teams) != 2 or min(map(len, teams.values())) < 5:
                excluded["unavailable_team_pool_history"] += len(teams)
                continue
            combined = sum(row["value"] for members in teams.values() for row in members) if game_pool else None
            for team, members in teams.items():
                total = combined if game_pool else sum(row["value"] for row in members)
                pools[team].append(total)
                for row in members:
                    history[team, row["player_id"]].append((row["value"], row["workload"], total))
    return pairs, dict(excluded)


def score_model(rates, actual, *, tail_threshold=8):
    grid = np.arange(max(128, int(rates.max()) * 3 + int(actual.max()) + 1))
    cdf = poisson.cdf(grid[None, None, :], rates[:, :, None]).mean(axis=1)
    if np.any(poisson.sf(grid[-1], rates) > 1e-12):
        raise ValueError("insufficient numerical CRPS grid")
    crps = ((cdf - (grid >= actual[:, None])) ** 2).sum(axis=1)
    loss = np.log(rates.shape[1]) - logsumexp(poisson.logpmf(actual[:, None], rates), axis=1)
    lo, hi = ((cdf < quantile).sum(axis=1) for quantile in (.05, .95))
    zero = cdf[:, 0]
    covered = (lo <= actual) & (actual <= hi)
    tail = poisson.sf(tail_threshold - 1, rates).mean(axis=1)
    return np.column_stack((crps, loss, zero, (zero - (actual == 0)) ** 2, covered, hi - lo,
                            tail, (tail - (actual >= tail_threshold)) ** 2))


def same_mean_poisson(component_rates):
    return np.mean(component_rates, axis=1, keepdims=True)


def evaluate(rows, *, stat="assists", tail_threshold=8):
    pairs, excluded = replay(rows, stat=stat)
    pool_name = "assist_pool" if stat == "assists" else "rebound_pool"
    if not pairs:
        raise ValueError("no matched pairs")
    data = pd.DataFrame(pairs, columns=["date", "game", "actual", "baseline", "share", "team_rates"])
    actual = data.actual.to_numpy()
    results, scores = {}, {}
    rates = {"baseline": data.baseline.to_numpy()[:, None],
             pool_name: np.asarray(data.team_rates.tolist()) * data.share.to_numpy()[:, None]}
    rates["same_mean_poisson"] = same_mean_poisson(rates[pool_name])
    for name, matrix in rates.items():
        scored = np.concatenate([score_model(matrix[i:i + 512], actual[i:i + 512], tail_threshold=tail_threshold)
                                 for i in range(0, len(actual), 512)])
        scores[name] = scored
        result = dict(zip(("crps", "zero_predicted", "zero_brier", "coverage90", "width90",
                           f"tail{tail_threshold}_predicted", f"tail{tail_threshold}_brier"),
                          scored[:, [0, 2, 3, 4, 5, 6, 7]].mean(axis=0).tolist()))
        infinite = ~np.isfinite(scored[:, 1])
        result.update(log_loss=None if infinite.any() else float(scored[:, 1].mean()),
                      infinite_log_loss=int(infinite.sum()))
        results[name] = result
    contrasts = {}
    for left, right in ((pool_name, "baseline"), (pool_name, "same_mean_poisson"),
                        ("same_mean_poisson", "baseline")):
        common = np.isfinite(scores[left][:, 1]) & np.isfinite(scores[right][:, 1])
        finite = {name: float(scores[name][common, 1].mean())
                  for name in (left, right)} if common.any() else {}
        delta = scores[left][:, 0] - scores[right][:, 0]
        contrasts[f"{left}_minus_{right}"] = dict(
            crps_delta=float(delta.mean()), date_ci95=interval(data, delta, "date"),
            game_ci95=interval(data, delta, "game"),
            common_finite_log_loss=dict(rows=int(common.sum()), means=finite))
    return dict(evidence="DEVELOPMENT_DATE_ORDER_ONLY", rows=len(data),
                games=data.game.nunique(), dates=data.date.nunique(), excluded=excluded,
                observed_zero=float((actual == 0).mean()), **{f"observed_tail{tail_threshold}": float((actual >= tail_threshold).mean())},
                models=results, contrasts=contrasts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("population_directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(load(args.population_directory)), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
