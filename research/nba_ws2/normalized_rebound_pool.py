"""Research-only conserved rebound allocation on a prior-game roster proxy."""

import argparse
from collections import Counter, defaultdict, deque
from itertools import groupby
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from .low_role_blend import interval
from .prior_assist_pool import FRANCHISES, count_parameters, load, score_model
from .prior_rebound_pool import PINS


def allocate_shares(raw):
    total = math.fsum(raw.values())
    scale = .95 / total if total > .95 else 1.
    named = {key: share * scale for key, share in raw.items()}
    return named, 1. - math.fsum(named.values())


def plan_game(teams, rosters, history, pools):
    if len(teams) != 2 or any(len(pools.get(team, ())) < 5 for team in teams):
        return None
    rates = tuple(rate for team in teams for rate in pools[team])
    identities = [(team, player) for team in teams for player in rosters[team]]
    counts = Counter(player for _, player in identities)
    raw = {key: count_parameters(history[key], rates)[1]
           for key in identities if counts[key[1]] == 1 and len(history.get(key, ())) == 5}
    shares, residual = allocate_shares(raw)
    return rates, raw, shares, residual


def sample_game(plan, rng):
    rates, _, shares, residual = plan
    count = int(rng.poisson(rng.choice(rates)))
    credits = rng.multinomial(count, [*shares.values(), residual])
    return count, dict(zip(shares, map(int, credits[:-1]))), int(credits[-1])


def replay(rows, *, prepare=None):
    history = defaultdict(lambda: deque(maxlen=5))
    pools = defaultdict(lambda: deque(maxlen=5))
    rosters, seen = {}, set()
    ledger, matched, changes, residuals = Counter(), [], [], []
    rng = np.random.default_rng(20261203)
    ordered = sorted(rows, key=lambda row: (row["game_date"], row["game_id"], row["player_id"]))
    for day, block in groupby(ordered, key=lambda row: row["game_date"]):
        games = defaultdict(lambda: defaultdict(list))
        for row in block:
            game, player, team, opponent = (row[k] for k in ("game_id", "player_id", "team", "opponent"))
            target = row["season"] == "2025"
            ledger["target_played_rows"] += target
            identity = game, player
            if (identity in seen or row["sport"] != "NBA" or row["stat"] != "rebounds"
                    or type(row["value"]) is not int or row["value"] < 0
                    or not np.isfinite(row["workload"]) or row["workload"] <= 0):
                raise ValueError("invalid played appearance")
            seen.add(identity)
            if {team, opponent} <= FRANCHISES:
                games[game][team].append(row)
            elif target:
                ledger["non_franchise_target_rows"] += 1

        # Current-date game identity supplies the matchup. Prior state alone
        # supplies candidates and all law parameters, before the outcome join.
        for game, sides in games.items():
            targets = [row for members in sides.values() for row in members if row["season"] == "2025"]
            if not targets:
                continue
            ledger["target_franchise_games"] += 1
            teams = sorted({identity for row in targets for identity in (row["team"], row["opponent"])})
            plan = (plan_game(teams, rosters, history, pools) if prepare is None
                    else prepare(day, game, teams, rosters, history, pools))
            if plan is None:
                ledger["unavailable_pool_games"] += 1
                ledger["unavailable_pool_target_rows"] += len(targets)
                continue
            rates, raw, shares, residual = plan
            residuals.append(residual)
            ledger["forecast_games"] += 1
            ledger["scaled_games"] += math.fsum(raw.values()) > .95
            ledger["named_forecasts"] += len(shares)
            count, sampled, others = sample_game(plan, rng)
            if sum(sampled.values()) + others != count or min([others, *sampled.values()]) < 0:
                raise ValueError("draw did not conserve credits")
            mean_pool = float(np.mean(rates))
            changes.extend((shares[key] - raw[key]) * mean_pool for key in shares)

            observed = {(row["team"], row["player_id"]): row["value"] for row in targets}
            ledger["named_without_matched_played_row"] += len(shares.keys() - observed.keys())
            ledger["target_outside_named_forecasts"] += len(observed.keys() - shares.keys())
            for key in shares.keys() & observed.keys():
                matched.append((day, game, key[0], key[1], observed[key], rates, raw[key], shares[key]))
        for sides in games.values():
            if len(sides) != 2 or min(map(len, sides.values())) < 5:
                continue
            total = sum(row["value"] for members in sides.values() for row in members)
            for team, members in sides.items():
                rosters[team] = tuple(row["player_id"] for row in members)
                pools[team].append(total)
                for row in members:
                    history[team, row["player_id"]].append((row["value"], row["workload"], total))
    return sorted(matched), dict(ledger), changes, residuals


def evaluate(rows):
    matched, ledger, changes, residuals = replay(rows)
    if not matched:
        raise ValueError("no comparable played rows")
    data = pd.DataFrame(matched, columns=["date", "game", "team", "player", "actual",
                                         "rates", "frozen_share", "normalized_share"])
    actual = data.actual.to_numpy()
    rates = np.asarray(data.rates.tolist())
    models, losses, crps = {}, {}, {}
    for name in ("frozen", "normalized"):
        matrix = rates * data[name + "_share"].to_numpy()[:, None]
        scored = np.concatenate([score_model(matrix[i:i + 512], actual[i:i + 512], tail_threshold=12)
                                 for i in range(0, len(actual), 512)])
        crps[name], losses[name] = scored[:, 0], scored[:, 1]
        result = dict(zip(("crps", "zero_predicted", "zero_brier", "coverage90", "width90",
                           "tail12_predicted", "tail12_brier"),
                          scored[:, [0, 2, 3, 4, 5, 6, 7]].mean(axis=0).tolist()))
        result["infinite_log_loss"] = int((~np.isfinite(losses[name])).sum())
        result["log_loss"] = None if result["infinite_log_loss"] else float(losses[name].mean())
        models[name] = result
    common = np.isfinite(losses["frozen"]) & np.isfinite(losses["normalized"])
    delta = crps["normalized"] - crps["frozen"]
    drift = ((data.normalized_share - data.frozen_share) * rates.mean(axis=1)).to_numpy()
    return dict(evidence="DEVELOPMENT_PRIOR_GAME_ROSTER_PROXY", ledger=ledger,
                rows=len(data), games=data.game.nunique(), dates=data.date.nunique(),
                observed_zero=float((actual == 0).mean()), observed_tail12=float((actual >= 12).mean()),
                residual_share_mean=float(np.mean(residuals)),
                all_named_mean_drift=dict(mean=float(np.mean(changes)), min=min(changes),
                                          changed=sum(change != 0 for change in changes)),
                matched_mean_drift=dict(mean=float(drift.mean()), min=float(drift.min()),
                                        changed=int(np.count_nonzero(drift))),
                models=models, paired_crps=dict(delta=float(delta.mean()),
                                                date_ci95=interval(data, delta, "date")),
                common_finite_log_loss=dict(rows=int(common.sum()), means={
                    name: float(loss[common].mean()) for name, loss in losses.items()} if common.any() else {}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("population_directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(load(args.population_directory, PINS)), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
