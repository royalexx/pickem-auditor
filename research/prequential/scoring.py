"""Count distributions and issuance-only confidence for the research runner."""
from collections import Counter
from fractions import Fraction
from math import log, sqrt
from statistics import fmean

from research.prequential.laws import analytic_law, analytic_score
from v2.evaluation import brier
from v2.hosted_audit_evidence import require


def masses(rows):
    require(isinstance(rows, list) and 0 < len(rows) <= 4096, "INVALID_MASS")
    result = {}
    for value, count in rows:
        require(type(value) is int and type(count) is int and count > 0 and value not in result,
                "INVALID_MASS")
        result[value] = count
    return result


def compare(value, line):
    return "over" if value > line else "under" if value < line else "push"


def line_probabilities(mass, line):
    counts = Counter()
    for value, weight in mass.items():
        counts[compare(value, line)] += weight
    return {side: Fraction(counts[side], sum(mass.values())) for side in ("over", "under", "push")}


def count_score(mass, actual):
    total = sum(mass.values())
    cumulative, loss = 0, 0
    points = sorted(mass.keys() | {actual})
    for left, right in zip(points, points[1:]):
        cumulative += mass.get(left, 0)
        loss += (right - left) * (cumulative - total * (left >= actual))**2
    weight = mass.get(actual, 0)
    return {"crps": loss / total**2, "count_log_loss": log(total) - log(weight) if weight else None}


def confidence(cell, probability, history):
    """Fixed-bin prequential binomial smoothing; date penalty is a ranking heuristic."""
    key = (*cell, min(int(probability * 5), 4))
    group = history.get(key, (0, 0, set()))
    wins, n, dates = group
    info = {"cell": list(key), "prior_legs": n, "prior_dates": len(dates),
            "prior_win_rate": wins / n if n else None}
    if n < 20 or len(dates) < 5:
        return {**info, "status": "INSUFFICIENT_PRIOR_CALIBRATION"}
    calibrated = (wins + 1) / (n + 2)
    return {**info, "status": "RANKABLE", "win_probability": calibrated,
            "display_percent": round(100 * calibrated, 2),
            "ranking_confidence": max(0.0, calibrated - .5 / sqrt(len(dates)))}


def average(values):
    values = list(values)
    return fmean(values) if values else None


def summarize_locks(locks, outcomes, model_names, reference, top_k):
    """Score locked distribution and confidence; never recalibrate in evaluation."""
    metrics, matched = {}, {}
    for model in model_names:
        counts = Counter()
        distribution, full, top, calibration, intervals = {}, [], [], {}, []
        for lock in locks:
            if lock["phase"] != "evaluation":
                continue
            day = lock["day"]
            for row in lock["models"][model]["rows"]:
                cid = row["id"]
                counts["candidates"] += 1
                if "mass" not in row and "law" not in row:
                    counts["abstained"] += 1
                    continue
                counts["forecasts"] += 1
                actual = outcomes.get((day, cid))
                if actual is None or actual["status"] != "played":
                    counts["outcome_" + (actual["status"] if actual else "unavailable")] += 1
                else:
                    value = actual["actual"]
                    interval = row.get("distribution_uncertainty", {})
                    if interval.get("status") == "AVAILABLE":
                        intervals.append((interval["lower"] <= value <= interval["upper"], interval["width"]))
                    distribution[day, cid] = (
                        count_score(masses(row["mass"]), value) if "mass" in row
                        else analytic_score(analytic_law(row["law"], masses), value))
                info = row.get("confidence", {})
                if info.get("status") != "RANKABLE":
                    counts["confidence_unavailable"] += 1
                    continue
                counts["rankable"] += 1
                selected = row["rank"] <= top_k
                counts["top_k_selected"] += selected
                if actual is None or actual["status"] != "played":
                    continue
                offer = row["offer"]
                disposition = compare(value, Fraction(offer["line"]))
                counts["confidence_scored_pushes"] += disposition == "push"
                won = int(disposition == offer["side"])
                p = info["win_probability"]
                scores = (brier(p, won), -log(p if won else 1 - p))
                full.append(scores)
                if selected:
                    top.append(scores)
                key = min(int(p * 5), 4)
                calibration.setdefault(key, []).append((p, won))

        def pick_summary(rows):
            return {"scored": len(rows), "brier": average(x[0] for x in rows),
                    "log_loss": average(x[1] for x in rows)}

        matched[model] = distribution
        metrics[model] = {
            "counts": dict(counts), "distribution_scored": len(distribution),
            "crps_scored": sum(x["crps"] is not None for x in distribution.values()),
            "crps_computational_abstentions": sum(x["crps"] is None for x in distribution.values()),
            "crps_computational_reasons": dict(Counter(x["crps_status"] for x in distribution.values()
                                                     if x["crps"] is None)),
            "max_analytical_crps_tail_bound": max(
                (x["crps_tail_bound"] for x in distribution.values() if x.get("crps_tail_bound") is not None),
                default=None),
            "mean_crps": average(x["crps"] for x in distribution.values() if x["crps"] is not None),
            "infinite_count_log_losses": sum(x["count_log_loss"] is None for x in distribution.values()),
            "mean_finite_count_log_loss": average(x["count_log_loss"] for x in distribution.values()
                                                  if x["count_log_loss"] is not None),
            "distribution_interval": {"nominal_coverage": .8, "scored": len(intervals),
                                      "observed_coverage": average(hit for hit, _ in intervals),
                                      "mean_width": average(width for _, width in intervals)},
            "full_confidence": pick_summary(full), "top_k_confidence": pick_summary(top),
            "reliability": {key: {"n": len(group), "predicted": average(p for p, _ in group),
                                  "observed": average(y for _, y in group)}
                            for key, group in sorted(calibration.items())},
        }
    paired = {}
    control = matched[reference]
    for model, rows in matched.items():
        if model == reference:
            continue
        shared = sorted(rows.keys() & control.keys())
        crps_pairs = [k for k in shared if rows[k]["crps"] is not None and control[k]["crps"] is not None]
        common = [k for k in shared if rows[k]["count_log_loss"] is not None
                  and control[k]["count_log_loss"] is not None]
        paired[model] = {"reference": reference, "pairs": len(shared),
                         "date_clusters": len({day for day, _ in shared}),
                         "crps_pairs": len(crps_pairs),
                         "crps_delta": average(rows[k]["crps"] - control[k]["crps"] for k in crps_pairs),
                         "common_finite_pairs": len(common),
                         "common_finite_log_loss_delta": average(
                             rows[k]["count_log_loss"] - control[k]["count_log_loss"] for k in common)}
    return {"models": metrics, "paired": paired}
