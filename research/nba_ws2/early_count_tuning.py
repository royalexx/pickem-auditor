"""Early-only selection and locked decade count-law evaluation."""

import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
from itertools import islice, zip_longest
import json
from pathlib import Path

import numpy as np
from scipy.special import logsumexp
from scipy.stats import nbinom, poisson

from .offline_forecast import mixture
from .sequential_count_adapter import STATS
from .sequential_count_replay import encode, freeze, input_rows


EARLY = tuple(range(2014, 2017))
DECADE = tuple(range(2017, 2027))
GRID = {"assists": (1., .5, 0.), "rebounds": (1., .5, 0.), "points": (1., .5, 1.5)}
DEFAULT = {"assists": "prior_pool", "rebounds": "prior_pool", "points": "matched_moment_nb"}
TAIL = {"assists": 8, "rebounds": 12, "points": 25}
TUNED = "early_tuned"
PAIRS = {
    "assists": ((TUNED, "prior_pool"), (TUNED, "same_mean_poisson"),
                ("prior_pool", "same_mean_poisson")),
    "rebounds": ((TUNED, "prior_pool"), (TUNED, "same_mean_poisson"),
                 ("prior_pool", "same_mean_poisson"), ("normalized_pool", "prior_pool"),
                 ("role_adjusted_pool", "normalized_pool")),
    "points": ((TUNED, "matched_moment_nb"), ("prior_paired", "matched_moment_nb"),
               ("crossed_moment_control", "prior_paired")),
}
METRICS = ("crps", "log_loss", "zero_probability", "zero_brier", "coverage90", "width90",
           "tail_probability", "tail_brier")


def transform(stat, laws, setting):
    if setting not in GRID[stat]:
        raise ValueError("setting outside frozen grid")
    default = laws[DEFAULT[stat]]
    if setting == 1:
        return default
    if stat == "points":
        if default["family"] == "poisson":
            return default
        mu = default["shape"] * (1 - default["probability"]) / default["probability"]
        return {"family": "negative_binomial", "shape": default["shape"] / setting,
                "probability": 1 / (1 + setting * mu / default["shape"])}
    control = laws["same_mean_poisson"]
    if setting == 0:
        return control
    rates = tuple(default["rates"])
    return mixture(rates + (control["rate"],) * len(rates))


def choose(scores):
    best = min(scores.values())
    return min((s for s, v in scores.items() if v <= best + 1e-10),
               key=lambda s: (s != 1, s))


def metrics_from_cdf(cdf, y, loss, tail):
    grid = np.arange(cdf.shape[1])
    lo, hi = ((cdf < q).sum(axis=1) for q in (.05, .95))
    zero = cdf[:, 0]
    tail_probability = 1 - cdf[:, tail - 1]
    return np.column_stack((((cdf - (grid >= y[:, None])) ** 2).sum(axis=1),
                            loss, zero, (zero - (y == 0)) ** 2, (lo <= y) & (y <= hi),
                            hi - lo, tail_probability, (tail_probability - (y >= tail)) ** 2))


def score_batch(family, laws, y, tail):
    if family == "negative_binomial":
        shape = np.asarray([law["shape"] for law in laws])
        p = np.asarray([law["probability"] for law in laws])
        mu = shape * (1 - p) / p
        stop = max(int(y.max()), tail, int(np.max(mu + 12 * np.sqrt(mu / p + 1))))
        while (nbinom.sf(stop, shape, p) > 1e-12).any():
            stop *= 2
        cdf = nbinom.cdf(np.arange(stop + 1), shape[:, None], p[:, None])
        loss = -nbinom.logpmf(y, shape, p)
    else:
        rates = np.asarray([law["rates"] if "rates" in law else [law["rate"]] for law in laws])
        maximum = rates.max()
        stop = max(int(y.max()), tail, int(maximum + 12 * np.sqrt(maximum + 1)))
        while (poisson.sf(stop, rates) > 1e-12).any():
            stop *= 2
        cdf = poisson.cdf(np.arange(stop + 1), rates[:, :, None]).mean(axis=1)
        loss = np.log(rates.shape[1]) - logsumexp(poisson.logpmf(y[:, None], rates), axis=1)
    return metrics_from_cdf(cdf, y, loss, tail)


def scored(block, tail):
    """Deduplicate identical same-row laws before computing count scores."""
    groups, arrays = defaultdict(list), {}
    for index, (_, _, actual, arms) in enumerate(block):
        unique = defaultdict(list)
        for name, law in arms.items():
            if name not in arrays:
                arrays[name] = np.full((len(block), len(METRICS)), np.nan)
            unique[encode(law)].append((name, law))
        for entries in unique.values():
            law = entries[0][1]
            groups[law["family"], len(law.get("rates", ()))].append(
                (index, actual, law, [name for name, _ in entries])
            )
    for (family, _), entries in groups.items():
        for start in range(0, len(entries), 512):
            batch = entries[start:start + 512]
            values = score_batch(family, [row[2] for row in batch],
                                 np.asarray([row[1] for row in batch]), tail)
            for (index, _, _, names), value in zip(batch, values):
                for name in names:
                    arrays[name][index] = value
    return arrays


def blocks(rows, size=2048):
    while batch := list(islice(rows, size)):
        yield batch


def game_records(stream):
    return (record for record in map(json.loads, stream) if record["kind"] == "game")


def source_hash(source):
    digest = sha256()
    with gzip.open(source, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def lock(stat, source, config, expected_hash, destination):
    """Freeze all named selected forecasts before using any decade outcome."""
    if source_hash(source) != expected_hash:
        raise ValueError("published prior-only decade artifact hash mismatch")
    digest = sha256()
    with gzip.open(source, "rt") as prior, gzip.open(destination, "xb", compresslevel=3) as output:
        manifest = json.loads(next(prior))
        if manifest["stat"] != stat or set(manifest["inputs"]) != set(map(str, DECADE)):
            raise ValueError("wrong prior-only decade forecast scope")

        def write(row):
            payload = encode(row) + b"\n"
            digest.update(payload)
            output.write(payload)

        write({**manifest, "selection": config, "prior_forecast_sha256": expected_hash})
        for game in game_records(prior):
            candidates = []
            for candidate in game["forecasts"]:
                laws = candidate["laws"]
                candidates.append([candidate["team"], candidate["player_id"],
                                   transform(stat, laws, config["setting"]) if laws else None])
            write({"kind": "game", "day": game["day"], "game_id": game["game_id"],
                   "state_sha256": game["state_sha256"], "confidence": None,
                   "forecasts": candidates})
    return digest.hexdigest()


def matched_rows(root, stat, seasons, source, ledger, selected=None):
    rows, manifest = input_rows(root, stat, seasons)
    if set(manifest) != set(map(str, seasons)):
        raise ValueError("season archive missing")
    actual = defaultdict(dict)
    for row in rows:
        actual[row["game_id"]][row["team"], row["player_id"]] = row["value"]
    with gzip.open(source, "rt") as stream:
        header = json.loads(next(stream))
        if header["inputs"] != manifest or header["stat"] != stat:
            raise ValueError("forecast input manifest mismatch")
        prior = game_records(stream)
        games = ((game, None) for game in prior) if selected is None else zip_longest(prior, selected)
        for game, tuned_game in games:
            day, event = game["day"], game["game_id"]
            tuned = {}
            if selected is not None:
                if (day, event, game["state_sha256"]) != (
                        tuned_game["day"], tuned_game["game_id"], tuned_game["state_sha256"]):
                    raise ValueError("selected forecast lineage mismatch")
                tuned = {(team, player): law for team, player, law in tuned_game["forecasts"]}
            observed = actual[event]
            ledger["games"] += 1
            ledger["played_outcomes"] += len(observed)
            covered = 0
            for candidate in game["forecasts"]:
                ledger["named"] += 1
                key = candidate["team"], candidate["player_id"]
                outcome = observed.get(key)
                if outcome is None:
                    ledger["named_without_played_stat"] += 1
                laws = candidate["laws"]
                if not laws:
                    ledger["abstentions"] += 1
                if outcome is None or not laws:
                    continue
                covered += 1
                if selected is None:
                    arms = {str(s): transform(stat, laws, s) for s in GRID[stat]}
                else:
                    if tuned[key] is None:
                        raise ValueError("selected forecast unexpectedly abstained")
                    arms = {**laws, TUNED: tuned[key]}
                yield day, event, outcome, arms
            ledger["played_without_distribution"] += len(observed) - covered


def select(root, stat, artifact):
    metadata = freeze(root, stat, EARLY, artifact, None)
    ledger, totals = Counter(), Counter()
    selected_rows = 0
    for block in blocks(matched_rows(root, stat, EARLY, artifact, ledger)):
        selected_rows += len(block)
        for setting, values in scored(block, TAIL[stat]).items():
            totals[float(setting)] += float(values[:, 0].sum())
    if not selected_rows:
        raise ValueError("no matched early grid rows")
    means = {s: v / selected_rows for s, v in totals.items()}
    _, manifest = input_rows(root, stat, EARLY)
    return {"selection_season_end_years": EARLY, "early_inputs": manifest,
            "setting": choose(means), "grid_crps": {str(s): v for s, v in means.items()},
            "rows": selected_rows, "ledger": dict(ledger), "forecast": metadata}


def paired_interval(by_date):
    units = np.asarray([by_date[day] for day in sorted(by_date)])
    rng = np.random.default_rng(20261203)
    picks = rng.integers(0, len(units), size=(1000, len(units)))
    totals = units[picks].sum(axis=1)
    return np.quantile(totals[:, 0] / totals[:, 1], [.025, .975]).tolist()


def evaluate(root, stat, source, config, expected_hash, selected_path):
    ledger, rows_by_arm, infinities = Counter(), Counter(), Counter()
    outcomes_by_arm = defaultdict(lambda: np.zeros(2))
    metrics = defaultdict(lambda: np.zeros(len(METRICS)))
    dates = {pair: defaultdict(lambda: np.zeros(2)) for pair in PAIRS[stat]}
    games = {pair: Counter() for pair in PAIRS[stat]}
    common_loss = {pair: np.zeros(3) for pair in PAIRS[stat]}
    lock_hash = lock(stat, source, config, expected_hash, selected_path)
    if source_hash(selected_path) != lock_hash:
        raise ValueError("selected forecast readback hash mismatch")
    with gzip.open(selected_path, "rt") as locked:
        next(locked)
        audit = blocks(matched_rows(root, stat, DECADE, source, ledger, game_records(locked)))
        for block in audit:
            arrays = scored(block, TAIL[stat])
            actual = np.asarray([game[2] for game in block])
            for name, values in arrays.items():
                present = ~np.isnan(values[:, 0])
                subset = values[present]
                rows_by_arm[name] += int(present.sum())
                infinities[name] += int(np.isinf(subset[:, 1]).sum())
                outcomes_by_arm[name] += [int((actual[present] == 0).sum()),
                                          int((actual[present] >= TAIL[stat]).sum())]
                metrics[name] += np.where(np.isfinite(subset), subset, 0.).sum(axis=0)
            for pair in PAIRS[stat]:
                challenger, reference = pair
                if challenger not in arrays or reference not in arrays:
                    continue
                left, right = arrays[challenger], arrays[reference]
                delta = left[:, 0] - right[:, 0]
                paired = ~np.isnan(delta)
                finite = paired & np.isfinite(left[:, 1]) & np.isfinite(right[:, 1])
                common_loss[pair] += [left[finite, 1].sum(), right[finite, 1].sum(), finite.sum()]
                for i in np.flatnonzero(paired):
                    day, game, _, _ = block[i]
                    dates[pair][day] += [delta[i], 1]
                    games[pair][game] += delta[i]
    arms = {}
    for name, values in metrics.items():
        count = rows_by_arm[name]
        summary = dict(zip(METRICS, (values / count).tolist()))
        if infinities[name]:
            summary["log_loss"] = None
        zero, tail = outcomes_by_arm[name] / count
        arms[name] = dict(summary, rows=count, infinite_log_loss=infinities[name],
                          observed_zero=float(zero), observed_tail=float(tail))
    pairs = {}
    for pair, by_date in dates.items():
        if not by_date:
            continue
        difference, count = np.sum(list(by_date.values()), axis=0)
        left, right, finite = common_loss[pair]
        wins = sum(bool(delta < -1e-12) for delta in games[pair].values())
        ties = sum(bool(abs(delta) <= 1e-12) for delta in games[pair].values())
        pairs["__vs__".join(pair)] = {
            "rows": int(count), "games": len(games[pair]), "dates": len(by_date),
            "crps_delta": float(difference / count), "date_block_ci95": paired_interval(by_date),
            "game_wins": wins, "game_ties": ties, "game_losses": len(games[pair]) - wins - ties,
            "common_finite_log_loss_rows": int(finite),
            "common_finite_log_loss_challenger": float(left / finite) if finite else None,
            "common_finite_log_loss_reference": float(right / finite) if finite else None,
        }
    return {"ledger": dict(ledger), "arms": arms, "pairs": pairs, "tail_threshold": TAIL[stat],
            "prior_forecast_sha256": expected_hash, "selected_forecast_sha256": lock_hash}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("select", "evaluate"))
    parser.add_argument("root", type=Path)
    parser.add_argument("stat", choices=STATS)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--selection", type=Path)
    parser.add_argument("--prior-result", type=Path)
    parser.add_argument("--selected-output", type=Path)
    args = parser.parse_args()
    if args.phase == "select":
        result = select(args.root, args.stat, args.artifact)
    else:
        settings = json.loads(args.selection.read_bytes())
        prior = json.loads(args.prior_result.read_bytes())
        result = evaluate(args.root, args.stat, args.artifact, settings[args.stat],
                          prior["markets"][args.stat]["forecast"]["forecast_sha256"], args.selected_output)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
