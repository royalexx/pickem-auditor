"""Score a Poisson at the saved native snap-share mean and audit source exclusions."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
from random import Random

from scripts.nfl_defense_pbp_replay import METRICS, make_context, nb_metrics
from scripts.nfl_defense_pbp_volume import season_inputs
from scripts.nfl_rolling_shadow import digest, group, write_once
from scripts.nfl_wr_te_target_pool_2025 import poisson_probs
from scripts.nfl_rb_committee_2025 import measures

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "validation" / "nfl_defense_pbp_tuned_replay.json"
MODE = "constant_v1"
ARMS = ("snap_nb", "matched_poisson", "incumbent_nb")
ROLES = {"LB": {"LB", "MLB", "ILB", "OLB"}, "DL": {"DE", "DT", "NT"},
         "DB": {"CB", "DB", "S", "FS", "SS"}}
BOOTSTRAPS = 1000


def exposure(volume):
    if volume < 60:
        return "lt60"
    return "60_to_lt70" if volume < 70 else "ge70"


def poisson_metrics(mean, actual):
    pmf = [1.] if mean == 0 else poisson_probs(mean, actual)
    result = measures(pmf, actual)
    result["log_loss"] = (
        -(-mean + actual * math.log(mean) - math.lgamma(actual + 1)) if mean > 0
        else None if actual else 0.
    )
    return result


class Totals:
    def __init__(self):
        self.rows = 0
        self.zeros = 0
        self.metrics = defaultdict(Counter)
        self.infinite = Counter()
        self.common_finite_log_sum = Counter()
        self.common_finite = 0

    def add(self, scores, actual):
        self.rows += 1
        self.zeros += actual == 0
        finite = all(scores[m]["log_loss"] is not None for m in ARMS)
        self.common_finite += finite
        for model in ARMS:
            for key in METRICS:
                value = scores[model][key]
                if value is not None:
                    self.metrics[model][key] += value
            loss = scores[model]["log_loss"]
            self.infinite[model] += loss is None
            if finite:
                self.common_finite_log_sum[model] += loss

    def report(self):
        predictions = {
            model: {key: (value / self.rows if key != "log_loss" or self.infinite[model] == 0 else None)
                    for key, value in self.metrics[model].items()} for model in ARMS
        }
        for model in ARMS:
            predictions[model]["infinite_log_loss"] = self.infinite[model]
            predictions[model]["common_finite_log_loss"] = (self.common_finite_log_sum[model] / self.common_finite
                                                           if self.common_finite else None)
        return {"scored": self.rows, "zeros": self.zeros, "common_finite_log_loss_rows": self.common_finite,
                "metrics": predictions}


def contrasts(weeks):
    output = {}
    for reference in ARMS[1:]:
        row = output[reference] = {}
        for key in ("crps", "log_loss", "bias", "above_p90", "zero_brier", "width_80", "coverage_80"):
            if key == "log_loss":
                clusters = [(t.common_finite_log_sum["snap_nb"] - t.common_finite_log_sum[reference],
                             t.common_finite) for _, t in sorted(weeks.items()) if t.common_finite]
            else:
                clusters = [(t.metrics["snap_nb"][key] - t.metrics[reference][key], t.rows)
                            for _, t in sorted(weeks.items())]
            generator = Random(20261203)
            distribution = []
            for _ in range(BOOTSTRAPS):
                sample = generator.choices(clusters, k=len(clusters))
                distribution.append(sum(d for d, _ in sample) / sum(n for _, n in sample))
            distribution.sort()
            row["common_finite_log_loss" if key == "log_loss" else key] = {
                "week_clusters": len(clusters), "lower_95": distribution[25], "upper_95": distribution[975]}
    return output


def analyze(weekly, pbp, saved_locks):
    pinned_raw = REFERENCE.read_bytes()
    pinned = json.loads(pinned_raw)
    native_manifest = json.loads((saved_locks / "manifest.json").read_bytes())
    if native_manifest != pinned["manifest"] or native_manifest["modes"] != [MODE]:
        raise ValueError("the frozen native policy or source manifest differs")
    strata = defaultdict(lambda: defaultdict(Counter))
    schedule, _, defenders, inputs = season_inputs(weekly, pbp, list(range(2013, 2026)), exclusion_strata=strata)
    if digest(inputs) != digest(native_manifest["inputs"]):
        raise ValueError("reconstructed outcome sources differ from the frozen study")
    target_excluded = sum(r["snap_above_pbp"] for r in inputs["seasons"].values())
    for dimension in strata.values():
        if sum(r["snap_above_pbp"] for r in dimension.values()) != target_excluded:
            raise ValueError("exclusion strata do not reconcile")
    _, outcomes = make_context(schedule, defenders)
    scheduled = defaultdict(set)
    for game in schedule:
        if game["season"] >= 2016:
            scheduled[game["kickoff"].astimezone(game["available"].tzinfo).date().isoformat()].add(group(game))
    paths = sorted(saved_locks.glob("????-??-??.json"))
    if {p.stem for p in paths} != set(scheduled):
        raise ValueError("frozen slate dates differ")
    overall, by_volume, by_role, weeks = Totals(), *(defaultdict(Totals) for _ in range(3))
    tip, final_state, issued = None, None, 0
    exposure_counts = defaultdict(Counter)
    for path in paths:
        raw = path.read_bytes()
        lock = json.loads(raw)
        if (lock["previous"] != tip or sorted(tuple(r["identity"]) for r in lock["rows"])
                != sorted(scheduled[path.stem])):
            raise ValueError("frozen forecast chain or team-game identities differ")
        tip, final_state = sha256(raw).hexdigest(), lock["state_sha256"]
        for row in lock["rows"]:
            key = tuple(row["identity"])
            candidates = row["candidates"]
            if not candidates:
                continue
            band = exposure(row["volume"])
            for candidate in candidates:
                if "means" not in candidate:
                    continue
                issued += 1
                exposure_counts[band]["issued"] += 1
                target = outcomes[key].get(candidate["player"])
                if target is None:
                    exposure_counts[band]["unmatched"] += 1
                    continue
                actual = target["tackles_assists"]
                mu = candidate["means"][MODE]
                scores = {"snap_nb": nb_metrics(mu, actual), "matched_poisson": poisson_metrics(mu, actual),
                          "incumbent_nb": nb_metrics(candidate["means"]["control"], actual)}
                role = next(r for r, members in ROLES.items() if candidate["position"] in members)
                for bundle in (overall, by_volume[band], by_role[role], weeks[row["week"]]):
                    bundle.add(scores, actual)
    if (tip != pinned["forecast_tip_sha256"] or final_state != pinned["state_tip_sha256"]
            or issued != pinned["coverage"]["issued"] or overall.rows != pinned["coverage"]["scored"]):
        raise ValueError("matched outcomes or original forecast/state hash differ")
    summary = overall.report()
    for arm, old in (("snap_nb", MODE), ("incumbent_nb", "control")):
        for metric in METRICS:
            expected = pinned["metrics"][old][metric]
            found = summary["metrics"][arm][metric]
            if (expected is None) != (found is None) or expected is not None and not math.isclose(
                    expected, found, rel_tol=1e-12, abs_tol=1e-12):
                raise ValueError(f"frozen comparator score differs: {arm} {metric}")
    return {"native_reference_sha256": sha256(pinned_raw).hexdigest(), "forecast_tip_sha256": tip,
            "state_tip_sha256": final_state, "official_market_confidence": None, "issued": issued,
            "overall": summary, "week_cluster_snap_nb_minus_reference": contrasts(weeks),
            "by_forecast_team_plays": {k: {**v.report(), **exposure_counts[k]} for k, v in by_volume.items()},
            "by_frozen_role_group": {k: v.report() for k, v in by_role.items()},
            "source_snap_pbp_exclusions": strata}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weekly", type=Path)
    parser.add_argument("pbp", type=Path)
    parser.add_argument("saved_locks", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    if args.report.resolve().is_relative_to(args.saved_locks.resolve()):
        parser.error("report must be outside frozen archive")
    print(write_once(args.report, analyze(args.weekly, args.pbp, args.saved_locks)))


if __name__ == "__main__":
    main()
