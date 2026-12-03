"""Fit a single SOG mixture weight on the frozen initialization seasons."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from datetime import date
import gzip
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from research.nhl_sequential.adapter import SOG, read_season
from research.nhl_sequential.archive_exercise import canonical, write
from research.nhl_sequential.report import interval
from research.nhl_sequential.scoring import POINTS, analytical

INITIAL = (2013, 2014, 2015)
TEST = tuple(range(2016, 2026))
GRID = (.10, .05, .20)  # also the tie-break order


def origins(root, season):
    folder = root / str(season)
    for day, entry in sorted(json.loads((folder / "daily.json").read_bytes()).items()):
        raw = gzip.decompress((folder / f"{day}.json.gz").read_bytes())
        if sha256(raw).hexdigest() != entry["forecast_sha256"]:
            raise ValueError("Forecast content differs from frozen manifest")
        yield date.fromisoformat(day), [r for r in json.loads(raw) if r["stat"] == SOG and r["laws"]], entry


def identity_outcome(row, day, outcomes):
    outcome = outcomes[day, row["event_id"]].get(SOG, {}).get(row["player_id"])
    return outcome.count if outcome is not None and outcome.team == row["team"] else None


def component_scores(empirical, nb, actual, weights):
    e, le, eb = analytical(empirical, actual)
    n, ln, nb_bound = analytical(nb, actual)
    if not 0 <= actual <= POINTS[-1] or max(eb, nb_bound) > 1e-9:
        raise ValueError("Unbounded mixture CRPS remainder")
    w = np.asarray(weights)
    survival = e * (1-w[:, None]) + n * w[:, None]
    residuals = survival - (POINTS < actual)
    return np.column_stack((np.sum(residuals**2, axis=1),
                            -np.logaddexp(np.log1p(-w) + le, np.log(w) + ln),
                            1-survival[:, 0], survival[:, 4]))


def fit(warehouse, forecasts):
    total = np.zeros(len(GRID))
    pairs = {}
    inputs = {}
    for season in INITIAL:
        _, outcomes, evidence = read_season(warehouse, season)
        n = 0
        for day, rows, _ in origins(forecasts, season):
            for row in rows:
                actual = identity_outcome(row, day, outcomes)
                if actual is None:
                    continue
                full = row["laws"]["90_10"]
                total += component_scores(*full["components"], actual, GRID)[:, 0]
                n += 1
        if not n:
            raise ValueError("No initialization score pairs")
        pairs[season] = n
        inputs[season] = {"normalized": evidence[SOG]["sha256"], "forecasts":
                          sha256((forecasts / str(season) / "daily.json").read_bytes()).hexdigest()}
    return {"initial_seasons": list(INITIAL), "grid": list(GRID), "pairs": pairs, "inputs": inputs,
            "mean_crps": (total / sum(pairs.values())).tolist(), "selected": GRID[int(np.argmin(total))]}


def evaluate(early_warehouse, early_forecasts, late_warehouse, late_forecasts, selection, output):
    fit_result = json.loads(selection.read_bytes())
    if fit_result["grid"] != list(GRID) or fit_result["initial_seasons"] != list(INITIAL):
        raise ValueError("Selection contract mismatch")
    selected = GRID[int(np.argmin(fit_result["mean_crps"]))]
    if selected != fit_result["selected"]:
        raise ValueError("Selection weight mismatch")
    output.mkdir(parents=True)
    seasons, manifest = {}, {}
    total = np.zeros((2, 4))
    paired = Counter()
    clusters = defaultdict(Counter)
    for season in TEST:
        warehouse, forecasts = ((early_warehouse, early_forecasts) if season < 2018
                                else (late_warehouse, late_forecasts))
        _, outcomes, evidence = read_season(warehouse, season)
        sums = np.zeros((2, 4))
        coverage = Counter()
        for day, rows, entry in origins(forecasts, season):
            locked = []
            for row in rows:
                unchanged = row["laws"]["90_10"]
                candidate = {**unchanged, "weights": [1-selected, selected]}
                locked.append({**row, "laws": {**row["laws"], "preperiod_tuned": candidate}})
            raw = canonical(locked)
            path = output / f"{day}.json.gz"
            path.write_bytes(gzip.compress(raw, compresslevel=1, mtime=0))
            manifest[str(day)] = {"forecast_sha256": sha256(raw).hexdigest(), "input_sha256": entry["forecast_sha256"],
                                  "rows": len(locked), "source_origin_availability": entry["available_through"]}
            for row in json.loads(gzip.decompress(path.read_bytes())):
                outcome = identity_outcome(row, day, outcomes)
                coverage["forecast"] += 1
                if outcome is None:
                    coverage["unmatched"] += 1
                    continue
                coverage.update(pairs=1, observed_zero=outcome == 0, observed_five_plus=outcome >= 5)
                scores = component_scores(*row["laws"]["90_10"]["components"], outcome, (.1, selected))
                sums += scores
                delta = scores[1] - scores[0]
                for key in (("game", row["event_id"]), ("date", str(day))):
                    clusters[key].update(n=1, crps=float(delta[0]), log_loss=float(delta[1]))
        total += sums
        paired.update(coverage)
        seasons[season] = {"coverage": coverage, "source": evidence[SOG],
                           "mean_crps_logloss_zero_fiveplus": (sums / coverage["pairs"]).tolist()}
    metrics = {}
    for i, name in enumerate(("crps", "log_loss")):
        metrics[name] = {"delta": float((total[1, i]-total[0, i])/paired["pairs"]),
                         **{axis+"_95": interval([c for (a, _), c in clusters.items() if a == axis], name, "n")
                            for axis in ("game", "date")}}
    return {"selection_sha256": sha256(selection.read_bytes()).hexdigest(),
            "selected": selected, "coverage": paired, "result": (total/paired["pairs"]).tolist(),
            "metrics": metrics, "test_seasons": seasons, "manifest_sha256": write(output / "manifest.json", manifest),
            "paired_games": sum(axis == "game" for axis, _ in clusters),
            "paired_dates": sum(axis == "date" for axis, _ in clusters)}


def main():
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fit_args = commands.add_parser("fit")
    for key in ("warehouse", "forecasts", "selection"):
        fit_args.add_argument(key, type=Path)
    test_args = commands.add_parser("evaluate")
    for key in ("early_warehouse", "early_forecasts", "late_warehouse", "late_forecasts", "selection", "output"):
        test_args.add_argument(key, type=Path)
    args = parser.parse_args()
    if args.command == "fit":
        if args.selection.exists():
            raise ValueError("Selection already frozen")
        result = fit(args.warehouse, args.forecasts)
        write(args.selection, result)
    else:
        result = evaluate(args.early_warehouse, args.early_forecasts, args.late_warehouse,
                          args.late_forecasts, args.selection, args.output)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
