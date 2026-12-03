"""Summarize NHL archive experiments from already written season results."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from .adapter import SOURCE


def interval(blocks, metric, denominator):
    counts = np.array([block.get(denominator, 0) for block in blocks])
    sums = np.array([block.get(metric, 0.) for block in blocks])
    if np.count_nonzero(counts) < 2:
        return None
    rng = np.random.default_rng(782)
    means = []
    for _ in range(1000):
        ix = rng.integers(0, len(counts), size=len(counts))
        n = counts[ix].sum()
        if n:
            means.append(float(sums[ix].sum()/n))
    return np.quantile(means, [.025, .975]).tolist()


def build_report(output):
    seasons = {}
    coverage, clusters, scores, paired = (defaultdict(Counter), defaultdict(list),
                                          defaultdict(Counter), defaultdict(Counter))
    for path in sorted(output.glob("*/result.json")):
        directory = path.parent
        result = json.loads(path.read_bytes())
        daily = directory / "daily.json"
        clusters_file = directory / "clusters.json"
        seasons[directory.name] = {
            "inventory": result["inventory"], "slate_dates": result["dates"], "paired": result["paired"],
            "manifest_sha256": sha256(daily.read_bytes()).hexdigest(),
            "state_sha256": sha256((directory/"state-final.json").read_bytes()).hexdigest(),
            "score_clusters_sha256": sha256(clusters_file.read_bytes()).hexdigest(),
        }
        for stat, counters in result["coverage"].items():
            coverage[stat].update(counters)
        for stat, name, counters in result["summary"]:
            scores[stat, name].update(counters)
        for stat, name, axis, _, block in json.loads(clusters_file.read_bytes()):
            clusters[stat, name, axis].append(block)
        for stat, (games, dates) in result["paired"].items():
            paired[stat].update(games=games, dates=dates)
    if not seasons:
        raise ValueError("No completed NHL archive seasons")
    metrics = defaultdict(dict)
    for (stat, name), sums in sorted(scores.items()):
        row = {
            "pairs": sums["n"], "crps": sums["crps"]/sums["n"],
            "log_loss": "infinite" if sums["infinite"] else sums["log_loss"]/sums["finite"],
            "infinite_log_loss_count": sums["infinite"], "predicted_zero": sums["zero"]/sums["n"],
            "predicted_upper": sums["upper"]/sums["n"],
        }
        for metric, denominator in (("crps", "n"), ("nll", "finite")):
            blocks = clusters[stat, name, "game"]
            n = sum(block.get(denominator, 0) for block in blocks)
            row[metric+"_delta"] = {
                "mean": sum(block.get(metric, 0) for block in blocks)/n if n else None,
                "pairs": n,
                **{axis+"_95": interval(clusters[stat, name, axis], metric, denominator)
                   for axis in ("game", "date")},
            }
        metrics[stat][name] = row
    return {"source": SOURCE, "timing": "reconstructed_toronto_midnight_plus_one_clear_day",
            "condition": "played_with_explicit_stat", "seasons": seasons,
            "coverage": coverage, "paired_games_and_dates": paired, "models": metrics}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("season_results", type=Path)
    args = parser.parse_args()
    print(json.dumps(build_report(args.season_results), sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
