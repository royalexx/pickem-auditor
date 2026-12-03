"""One-shot NBA points development attribution with matched-moment controls."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import nbinom

from .low_role_blend import interval
from .paired_points import PINS, rate_parameters, replay
from .prior_assist_pool import load, score_model


def controls(history):
    mean, paired = rate_parameters(history)
    points, minutes = np.asarray(history, dtype=float).T
    pooled = points.sum() / minutes.sum()
    crossed = (minutes[:, None] * (points[None, :] / minutes[None, :] + pooled) / 2).ravel()
    raw_mean = float(crossed.mean())
    raw_variance = float(crossed.var())
    target = float(np.var(paired)) if np.ptp(paired) else 0.
    if target == 0:
        corrected = np.full(len(crossed), mean)
    elif np.ptp(crossed) == 0:
        corrected = None
    else:
        corrected = mean + (crossed - raw_mean) * np.sqrt(target / raw_variance)
        if corrected.min() < 0:
            corrected = None
    if corrected is not None and not np.allclose(
        (corrected.mean(), corrected.var()), (mean, target), rtol=1e-12, atol=1e-12
    ):
        raise ValueError("crossed predictive moments do not match")
    return (mean, paired, corrected, target, raw_mean - mean,
            raw_mean + raw_variance - mean - target)


def score_nb(mean, rate_variance, actual):
    values = np.empty((len(actual), 8))
    poisson_limit = rate_variance == 0
    if poisson_limit.any():
        values[poisson_limit] = score_model(mean[poisson_limit, None], actual[poisson_limit],
                                           tail_threshold=25)
    if poisson_limit.all():
        return values
    mu, extra, y = mean[~poisson_limit], rate_variance[~poisson_limit], actual[~poisson_limit]
    shape, prob = mu ** 2 / extra, mu / (mu + extra)
    stop = max(128, int(y.max() + 1), int(np.max(mu + 20 * np.sqrt(mu + extra))))
    while (nbinom.sf(stop, shape, prob) > 1e-12).any():
        stop *= 2
    grid = np.arange(stop + 1)
    cdf = nbinom.cdf(grid, shape[:, None], prob[:, None])
    loss = -nbinom.logpmf(y, shape, prob)
    crps = ((cdf - (grid >= y[:, None])) ** 2).sum(axis=1)
    lo, hi = ((cdf < q).sum(axis=1) for q in (.05, .95))
    zero, tail = cdf[:, 0], nbinom.sf(24, shape, prob)
    values[~poisson_limit] = np.column_stack(
        (crps, loss, zero, (zero - (y == 0)) ** 2, (lo <= y) & (y <= hi),
         hi - lo, tail, (tail - (y >= 25)) ** 2))
    return values


def compare(frame, paired, control):
    metrics = ("crps", "zero_predicted", "zero_brier", "coverage90", "width90",
               "tail25_predicted", "tail25_brier")
    common = np.isfinite(paired[:, 1]) & np.isfinite(control[:, 1])
    delta = paired[:, 0] - control[:, 0]
    arms = {}
    for name, score in (("paired", paired), ("control", control)):
        arm = dict(zip(metrics, score[:, [0, 2, 3, 4, 5, 6, 7]].mean(axis=0).tolist()))
        arm["infinite_log_loss"] = int((~np.isfinite(score[:, 1])).sum())
        arm["log_loss"] = None if arm["infinite_log_loss"] else float(score[:, 1].mean())
        arm["common_finite_log_loss"] = float(score[common, 1].mean()) if common.any() else None
        arms[name] = arm
    return dict(rows=len(frame), games=frame.game.nunique(), dates=frame.date.nunique(),
                observed_zero=float((frame.actual == 0).mean()),
                observed_tail25=float((frame.actual >= 25).mean()),
                arms=arms, common_finite_rows=int(common.sum()), crps_delta=float(delta.mean()),
                date_ci95=interval(frame, delta, "date"))


def evaluate(rows):
    matched, ledger = replay(rows, parameters=controls)
    data = pd.DataFrame(matched, columns=["date", "game", "actual", "mean", "paired",
                                         "crossed", "rate_var", "raw_mean_gap", "raw_var_gap"])
    feasible = data.crossed.notna().to_numpy()
    actual = data.actual.to_numpy()
    paired, nb, crossed = [], [], []
    for start in range(0, len(data), 128):
        batch, y = data.iloc[start:start + 128], actual[start:start + 128]
        ok = feasible[start:start + 128]
        paired.append(score_model(np.asarray(batch.paired.tolist()), y, tail_threshold=25))
        nb.append(score_nb(batch["mean"].to_numpy(), batch.rate_var.to_numpy(), y))
        if ok.any():
            crossed.append(score_model(np.asarray(batch.crossed[ok].tolist()), y[ok], tail_threshold=25))
    paired = np.concatenate(paired)
    return dict(evidence="DEVELOPMENT_DATE_ORDER_ONLY", ledger=ledger,
                infeasible_crossed_rows=int((~feasible).sum()),
                raw_crossed_mean_mae=float(data.raw_mean_gap.abs().mean()),
                raw_crossed_predictive_variance_mae=float(data.raw_var_gap.abs().mean()),
                crossed_matched=compare(data[feasible], paired[feasible], np.concatenate(crossed)),
                negative_binomial_matched=compare(data, paired, np.concatenate(nb)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("population_directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(load(args.population_directory, PINS)), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
