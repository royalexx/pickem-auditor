"""Evaluate a full-support moment-matched control on frozen signed-yard laws."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import fmean

import numpy as np

from scripts.nfl_rolling_shadow import digest, group, write_once
from scripts.nfl_signed_receiving_yards import compound, signed_labels, signed_score
from scripts.phase15_diagnostics import bootstrap_interval

ROOT = Path(__file__).resolve().parents[1]
PINNED_REPORT = ROOT / "validation" / "nfl_signed_yards_tuned_replay.json"
PROTOCOL = "acdc73b"
METRICS = ("crps", "log_loss", "bias", "p_zero", "zero_brier", "coverage_80", "width_80", "above_p90")


def moments(weights):
    norm = math.fsum(weights.values())
    mean = math.fsum(x * w for x, w in weights.items()) / norm
    variance = math.fsum((x - mean)**2 * w for x, w in weights.items()) / norm
    return mean, variance


def yard_moments(catch_pmf, marks):
    en, vn = moments(dict(enumerate(catch_pmf)))
    ey, vy = moments(marks)
    return en * ey, en * vy + vn * ey**2


def matched_parameters(mean, variance):
    center = math.floor(mean)
    fraction = mean - center
    residual = variance - fraction * (1 - fraction)
    if not math.isfinite(residual) or residual < -1e-10:
        raise ValueError("invalid lattice variance")
    if residual <= 1e-10:
        return None
    # Stable root of residual * (1-q)**2 = 2*q.
    q = residual / (residual + 1 + math.sqrt(1 + 2 * residual))
    return center, fraction, q


def distribution_tails(points, center, frac, q):
    left_position = points - center
    right_position = left_position - 1
    x = np.power(q, np.abs(left_position + (left_position >= 0))) / (1 + q)
    y = np.power(q, np.abs(right_position + (right_position >= 0))) / (1 + q)
    cdf = (1 - frac) * np.where(left_position >= 0, 1 - x, x)
    cdf += frac * np.where(right_position >= 0, 1 - y, y)
    survival = (1 - frac) * np.where(left_position >= 0, x, 1 - x)
    survival += frac * np.where(right_position >= 0, y, 1 - y)
    return cdf, survival


def quantile(level, center, frac, q):
    # At these integral endpoints each component is already beyond the desired tail.
    span = math.ceil(math.log(min(level, 1-level)) / math.log(q)) + 2
    low, high = center - span, center + span
    while low < high:
        middle = (low + high) // 2
        cdf, _ = distribution_tails(middle, center, frac, q)
        if cdf >= level:
            high = middle
        else:
            low = middle + 1
    return low


def control_score(parameters, actual):
    center, frac, q = parameters
    low, high = min(center - 1, actual - 1), max(center + 1, actual)
    points = np.arange(low, high + 1)
    cdf, survival = distribution_tails(points, center, frac, q)
    errors = np.where(points < actual, cdf, survival)
    tails = (cdf[0]**2 + survival[-1]**2) * q**2 / (1-q**2)
    log_factor = math.log1p(-q) - math.log1p(q)

    def log_mass(value):
        left = math.log1p(-frac) + abs(value-center)*math.log(q)
        if frac == 0:
            return log_factor + left
        right = math.log(frac) + abs(value-center-1)*math.log(q)
        return log_factor + float(np.logaddexp(left, right))

    p0 = math.exp(log_mass(0))
    lower, upper = (quantile(p, center, frac, q) for p in (.1, .9))
    return {"crps": float(errors @ errors + tails), "log_loss": -log_mass(actual),
            "bias": center + frac - actual, "p_zero": p0, "zero_brier": (p0 - (actual == 0))**2,
            "coverage_80": int(lower <= actual <= upper), "width_80": upper-lower,
            "above_p90": int(actual > upper)}


def archive():
    return json.loads(PINNED_REPORT.read_bytes())


def verified_locks(native):
    pinned = archive()
    if json.loads((native / "manifest.json").read_bytes()) != pinned["manifest"]:
        raise ValueError("frozen signed yardage manifest differs")
    paths = sorted(native.glob("????-??-??.json"))
    if {p.stem for p in paths} != set(pinned["daily"]):
        raise ValueError("frozen signed yardage calendar differs")
    previous = None
    for path in paths:
        raw = path.read_bytes()
        lock = json.loads(raw)
        if lock["previous"] != previous:
            raise ValueError("frozen signed yardage chain mismatch")
        previous = sha256(raw).hexdigest()
        yield path.stem, previous, lock
    if previous != pinned["forecast_tip_sha256"]:
        raise ValueError("frozen signed yardage chain tip differs")


def freeze(native, output):
    output.mkdir(parents=True, exist_ok=True)
    write_once(output / "manifest.json", {"protocol": PROTOCOL, "native_tip": archive()["forecast_tip_sha256"],
                                         "code_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
                                         "numpy": np.__version__})
    previous = None
    for day, native_sha, lock in verified_locks(native):
        scores = []
        for row in lock["rows"]:
            mean, variance = yard_moments(row["receptions_pmf"], dict(row["variants"]["36"]))
            scores.append({"identity": row["identity"], "mean": mean, "variance": variance,
                           "parameters": matched_parameters(mean, variance)})
        previous = write_once(output / (day + ".json"), {"previous": previous, "native_sha256": native_sha,
                                                         "rows": scores})
    return write_once(output / "sealed.json", {"forecast_tip_sha256": previous})


def score(native, output, sources):
    pinned = archive()
    manifest = json.loads((output / "manifest.json").read_bytes())
    seal = json.loads((output / "sealed.json").read_bytes())
    if (manifest["protocol"] != PROTOCOL or manifest["native_tip"] != pinned["forecast_tip_sha256"]
            or manifest["code_sha256"] != sha256(Path(__file__).read_bytes()).hexdigest()
            or manifest["numpy"] != np.__version__):
        raise ValueError("benchmark manifest differs")
    schedule, labels, excluded, source_hashes, raw_counts = signed_labels(sources, 2025)
    if source_hashes != pinned["manifest"]["sources"]:
        raise ValueError("original outcome sources differ")
    finals = {group(game) for game in schedule if game["final_recorded"]}
    previous, rows, total, daily = None, [], Counter(), {}
    if {p.stem for p in output.glob("????-??-??.json")} != set(pinned["daily"]):
        raise ValueError("benchmark lock calendar differs")
    for day, native_sha, lock in verified_locks(native):
        raw = (output / (day + ".json")).read_bytes()
        locked = json.loads(raw)
        if locked["previous"] != previous or locked["native_sha256"] != native_sha:
            raise ValueError("benchmark chain differs")
        previous = sha256(raw).hexdigest()
        counts = daily[day] = Counter()
        for old, frozen in zip(lock["rows"], locked["rows"], strict=True):
            if old["identity"] != frozen["identity"]:
                raise ValueError("benchmark population differs")
            event, team, player = old["identity"]
            key = event, team
            counts["issued"] += 1
            if player in excluded[key]:
                counts["excluded_zero_catches_nonzero_yards"] += 1
                continue
            observed = labels[key].get(player)
            if observed is None or key not in finals:
                counts["unresolved"] += 1
                continue
            counts["native_eligible_scored"] += 1
            parameters = frozen["parameters"]
            if parameters is None:
                counts["moment_match_abstention"] += 1
                continue
            actual = observed[1]
            native_law = compound(old["receptions_pmf"], dict(old["variants"]["36"]))
            estimates = {"compound": signed_score(native_law, actual),
                         "matched": control_score(parameters, actual)}
            if abs(estimates["compound"]["bias"] - estimates["matched"]["bias"]) > 1e-9:
                raise ValueError("moment-matched mean differs from frozen distribution")
            rows.append({"week": old["week"], "scores": estimates})
            counts.update({"scored": 1, "observed_zero": int(actual == 0), "observed_negative": int(actual < 0)})
        old_counts = pinned["daily"][day]
        for key, original_key in (("native_eligible_scored", "scored"), ("issued", "issued"),
                                  ("unresolved", "unresolved"), ("excluded_zero_catches_nonzero_yards",
                                                                 "excluded_zero_catches_nonzero_yards")):
            if counts[key] != old_counts.get(original_key, 0):
                raise ValueError(f"outcome scope differs: {day} {key}")
        total.update(counts)
    if previous != seal["forecast_tip_sha256"] or not rows:
        raise ValueError("benchmark score did not match forecast seal")
    models = ("compound", "matched")
    metrics = {}
    for model in models:
        values = [r["scores"][model] for r in rows]
        metrics[model] = {key: fmean(v[key] for v in values) if all(v[key] is not None for v in values) else None
                          for key in METRICS}
        metrics[model]["infinite_log_loss"] = sum(v["log_loss"] is None for v in values)
    finite = [r for r in rows if all(r["scores"][m]["log_loss"] is not None for m in models)]
    intervals = {}
    for metric in ("crps", "log_loss", "above_p90", "zero_brier", "width_80"):
        intervals[metric] = bootstrap_interval(
            finite if metric == "log_loss" else rows,
            lambda r: r["scores"]["compound"][metric] - r["scores"]["matched"][metric],
            cluster="week", replicates=1000, seed=20261203)
    return {"manifest": manifest, "forecast_tip_sha256": previous, "counts": total, "daily": daily,
            "metrics": metrics, "scored": len(rows), "full_log_loss_pairs": len(finite),
            "common_finite_log_loss": {m: fmean(r["scores"][m]["log_loss"] for r in finite) for m in models}
            if finite else None, "week_cluster_compound_minus_matched": intervals,
            "source_accounting": raw_counts, "confidence": None, "outcome_sources_sha256": digest(source_hashes)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "score"))
    parser.add_argument("native", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sources", type=Path)
    args = parser.parse_args()
    if (args.mode == "score") != bool(args.sources):
        parser.error("only score accepts --sources")
    if args.output.resolve().is_relative_to(args.native.resolve()):
        parser.error("benchmark output must be separate from frozen native locks")
    if args.mode == "freeze":
        print(freeze(args.native, args.output))
    else:
        result = score(args.native, args.output, args.sources)
        print(write_once(args.output / "report.json", result))


if __name__ == "__main__":
    main()
