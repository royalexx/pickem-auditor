"""Prespecified held-forward NHL blocks dispersion and opponent controls."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
import json
from statistics import mean

import numpy as np
from scipy.stats import poisson

from .replay import Prediction, join, predict, read_table, replay, summarize

START, END = "2026-01-06", "2026-04-16"


@dataclass(frozen=True)
class Controls:
    full: Prediction
    neutral: Prediction

    @property
    def common_mean(self):
        return self.full.shape * (1 - self.full.probability) / self.full.probability

    def score(self, actual):
        reference, full = self.full.score(actual)
        _, neutral = self.neutral.score(actual)
        mu = self.common_mean
        points = np.arange(256)
        survival = poisson.sf(points, mu)
        tail_bound = poisson.sf(256, mu) * mu * poisson.sf(255, mu)
        if tail_bound > 1e-9:
            raise ValueError("Control CRPS tail unbounded")
        same_mean = (float(np.sum((survival - (points < actual)) ** 2)),
                     -float(poisson.logpmf(actual, mu)), float(poisson.pmf(0, mu)), float(survival[2]))
        return reference, full, same_mean, neutral


def controlled_predict(own, peer_rate, team_blocks, opponent_pressure, league_blocks, league_pressure):
    full = predict(own, peer_rate, team_blocks, opponent_pressure, league_blocks, league_pressure)
    # Empty opponent history produces an exact league-mean pseudo-sample,
    # hence an opponent ratio of one. Cohort eligibility has already been checked.
    neutral = predict(own, peer_rate, team_blocks, (), league_blocks, league_pressure)
    return Controls(full, neutral)


def clustered_interval(clustered):
    counts, sums = np.asarray(list(clustered.values())).T
    rng = np.random.default_rng(20261203)
    means = []
    for _ in range(1000):
        draw = rng.integers(0, len(counts), len(counts))
        means.append(float(sums[draw].sum() / counts[draw].sum()))
    return np.quantile(means, [.025, .975]).tolist()


def contrast(scored, comparison, metric):
    diff, groups = [], [defaultdict(lambda: [0, 0.0]), defaultdict(lambda: [0, 0.0])]
    for game, date, _, scores in scored:
        delta = scores[1][metric] - scores[comparison][metric]
        diff.append(delta)
        for group, key in zip(groups, (game, date)):
            group[key][0] += 1
            group[key][1] += delta
    return {"mean": mean(diff),
            **{name: clustered_interval(group) if len(group) >= 2 else None
               for name, group in zip(("game_95", "date_95"), groups)}}


def summarize_controls(scored, coverage):
    result = summarize(scored, coverage)
    result["evaluation_window"] = [START, END]
    if not scored:
        return result
    finite = [row for row in scored if np.isfinite(row[3][0][1])]
    for column, name in enumerate(("same_mean_poisson", "opponent_neutral_gamma_poisson"), start=2):
        scores = [row[3][column] for row in scored]
        result[name] = {"crps": mean(s[0] for s in scores), "log_loss": mean(s[1] for s in scores),
                        "infinite_log_loss_count": 0, "predicted_zero": mean(s[2] for s in scores),
                        "predicted_three_plus": mean(s[3] for s in scores),
                        "common_finite_log_loss": mean(row[3][column][1] for row in finite) if finite else None}
    result["full_minus_control"] = {
        name: {"crps": contrast(scored, column, 0), "log_loss": contrast(scored, column, 1)}
        for name, column in (("same_mean_poisson", 2), ("opponent_neutral_gamma_poisson", 3))
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("blocks")
    parser.add_argument("shots")
    args = parser.parse_args()
    games = join(read_table(args.blocks, "blocked shots", end=END), read_table(args.shots, "shots on goal", end=END))
    result = replay(games, evaluation_start=START, predictor=controlled_predict, summarizer=summarize_controls)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
