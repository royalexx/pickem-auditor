"""One-shot, prior-paired points marginal development replay."""

import argparse
from collections import Counter, defaultdict, deque
from itertools import groupby
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .low_role_blend import interval
from .prior_assist_pool import FRANCHISES, load, score_model


PINS = {"2024": "962fcd89499e8b06bd5dfbef0cfad882da5f23bb308aed76383db4e3f111c8b6",
        "2025": "c129a51b37fe3ef2eb4771ab02a9897342fd90eb80ed3bb510fce06412b30f6d"}


def rate_parameters(history):
    points, minutes = zip(*history)
    mean = sum(points) / len(points)
    pooled_rate = sum(points) / sum(minutes)
    return mean, tuple((count + pooled_rate * exposure) / 2
                       for count, exposure in history)


def replay(rows):
    ordered = sorted(rows, key=lambda row: (row["game_date"], row["game_id"], row["player_id"]))
    history = defaultdict(lambda: deque(maxlen=5))
    seen, ledger, matched = set(), Counter(), []
    for date, group in groupby(ordered, key=lambda row: row["game_date"]):
        pending = []
        for row in group:
            game, player, team = (row[key] for key in ("game_id", "player_id", "team"))
            target = row["season"] == "2025"
            points, minutes = row["value"], row["workload"]
            identity = game, player
            if (identity in seen or row["sport"] != "NBA" or row["stat"] != "points"
                    or type(points) is not int or points < 0
                    or not np.isfinite(minutes) or minutes <= 0):
                raise ValueError("invalid played points row")
            seen.add(identity)
            ledger["target_played"] += target
            if not {team, row["opponent"]} <= FRANCHISES:
                if target:
                    ledger["non_franchise"] += 1
                continue
            key = team, player
            own = history[key]
            if target:
                if len(own) != 5:
                    ledger["insufficient_prior_history"] += 1
                else:
                    mean, rates = rate_parameters(own)
                    matched.append((date, game, points, mean, rates))
            pending.append((key, points, minutes))
        for key, points, minutes in pending:
            history[key].append((points, minutes))
    return matched, dict(ledger)


def evaluate(rows):
    matched, ledger = replay(rows)
    if not matched:
        raise ValueError("no matched played points rows")
    data = pd.DataFrame(matched, columns=["date", "game", "actual", "recent_mean", "paired_rates"])
    actual = data.actual.to_numpy()
    controls = {"recent_poisson": data.recent_mean.to_numpy()[:, None],
                "paired_workload": np.asarray(data.paired_rates.tolist())}
    if not np.allclose(controls["recent_poisson"][:, 0], controls["paired_workload"].mean(axis=1),
                       rtol=1e-13, atol=0):
        raise ValueError("paired mixture did not preserve mean")
    metrics = ("crps", "zero_predicted", "zero_brier", "coverage90", "width90",
               "tail25_predicted", "tail25_brier")
    scores, report = {}, {}
    for name, rates in controls.items():
        scored = np.concatenate([
            score_model(rates[offset:offset + 256], actual[offset:offset + 256], tail_threshold=25)
            for offset in range(0, len(actual), 256)
        ])
        scores[name] = scored
        values = dict(zip(metrics, scored[:, [0, 2, 3, 4, 5, 6, 7]].mean(axis=0).tolist()))
        infinite = ~np.isfinite(scored[:, 1])
        values.update(infinite_log_loss=int(infinite.sum()),
                      log_loss=None if infinite.any() else float(scored[:, 1].mean()))
        report[name] = values
    control, challenger = scores.values()
    common = np.isfinite(control[:, 1]) & np.isfinite(challenger[:, 1])
    delta = challenger[:, 0] - control[:, 0]
    return dict(evidence="DEVELOPMENT_DATE_ORDER_ONLY", rows=len(data), games=data.game.nunique(),
                dates=data.date.nunique(), ledger=ledger, actual_zero=float((actual == 0).mean()),
                actual_tail25=float((actual >= 25).mean()), models=report,
                paired_crps=dict(delta=float(delta.mean()), date_ci95=interval(data, delta, "date"),
                                 game_ci95=interval(data, delta, "game")),
                common_finite_log_loss=dict(rows=int(common.sum()), means={
                    name: float(values[common, 1].mean()) for name, values in scores.items()
                } if common.any() else {}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("population_directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(load(args.population_directory, PINS)), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
