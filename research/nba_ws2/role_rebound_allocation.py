"""Fixed high-minute role adjustment inside a conserved rebound budget."""

import argparse
import json
import math
from pathlib import Path
from statistics import median

import numpy as np
import pandas as pd

from .low_role_blend import interval
from .normalized_rebound_pool import plan_game, replay
from .prior_assist_pool import load, score_model
from .prior_rebound_pool import PINS


def role_shares(shares, history):
    high = {key for key in shares if median(row[1] for row in history[key]) >= 28}
    if not high or len(high) == len(shares):
        return shares.copy(), high
    weights = {key: share * (1.15 if key in high else 1.) for key, share in shares.items()}
    scale = math.fsum(shares.values()) / math.fsum(weights.values())
    return {key: weight * scale for key, weight in weights.items()}, high


def evaluate(rows):
    audit = {}

    def prepare(day, game, teams, rosters, history, pools):
        plan = plan_game(teams, rosters, history, pools)
        if plan is None:
            return None
        rates, raw, normalized, others = plan
        adjusted, high = role_shares(normalized, history)
        if abs(math.fsum(adjusted.values()) + others - 1) > 1e-12:
            raise ValueError("role adjustment did not conserve the named budget")
        mean_pool = float(np.mean(rates))
        for key, share in normalized.items():
            audit[day, game, *key] = (share, key in high, (adjusted[key] - share) * mean_pool)
        return rates, raw, adjusted, others

    paired, ledger, _, residuals = replay(rows, prepare=prepare)
    if not paired:
        raise ValueError("no comparable played rows")
    data = pd.DataFrame(paired, columns=["date", "game", "team", "player", "actual",
                                         "rates", "frozen", "role"])
    joined = [audit[row.date, row.game, row.team, row.player] for row in data.itertuples()]
    data[["normalized", "high_role", "mean_drift"]] = pd.DataFrame(joined, index=data.index)
    actual, rates = data.actual.to_numpy(), np.asarray(data.rates.tolist())
    scores = {}
    for name in ("frozen", "normalized", "role"):
        matrix = rates * data[name].to_numpy()[:, None]
        scores[name] = np.concatenate([
            score_model(matrix[i:i + 512], actual[i:i + 512], tail_threshold=12)
            for i in range(0, len(data), 512)
        ])
    all_named = {}
    for label, flag in (("high_role", True), ("other_named", False)):
        subset = [drift for _, high, drift in audit.values() if high == flag]
        all_named[label] = drift_summary(subset)
    cohorts = {}
    for label, mask in (("overall", np.ones(len(data), dtype=bool)),
                        ("high_role", data.high_role.to_numpy(dtype=bool)),
                        ("other_named", ~data.high_role.to_numpy(dtype=bool))):
        group, models = data[mask], {}
        if group.empty:
            continue
        for name, values in scores.items():
            selected = values[mask]
            metrics = ("crps", "zero_predicted", "zero_brier", "coverage90", "width90",
                       "tail12_predicted", "tail12_brier")
            row = dict(zip(metrics, selected[:, [0, 2, 3, 4, 5, 6, 7]].mean(axis=0).tolist()))
            row["infinite_log_loss"] = int((~np.isfinite(selected[:, 1])).sum())
            row["log_loss"] = None if row["infinite_log_loss"] else float(selected[:, 1].mean())
            models[name] = row
        delta = scores["role"][mask, 0] - scores["normalized"][mask, 0]
        cohorts[label] = dict(rows=len(group), games=group.game.nunique(), dates=group.date.nunique(),
                              observed_zero=float((group.actual == 0).mean()),
                              observed_tail12=float((group.actual >= 12).mean()), models=models,
                              role_minus_normalized_crps=dict(delta=float(delta.mean()),
                                                              date_ci95=interval(group, delta, "date")),
                              mean_drift=drift_summary(group.mean_drift.tolist()))
    return dict(evidence="DEVELOPMENT_PRIOR_MINUTES_ROSTER_PROXY", ledger=ledger,
                residual_share_mean=float(np.mean(residuals)), all_named_mean_drift=all_named,
                cohorts=cohorts)


def drift_summary(values):
    return dict(rows=len(values), changed=sum(value != 0 for value in values),
                mean=math.fsum(values) / len(values) if values else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("population_directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(load(args.population_directory, PINS)), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
