"""Independent scores for a frozen empirical distribution and official actual."""

import math

from v2.hosted_audit_evidence import require


def replay_score(forecast, actual):
    """Integrate squared CDF error exactly between consecutive count values."""
    total = forecast["sample_size"]
    histogram = forecast["histogram"]
    require(type(total) is int and total > 0 and isinstance(histogram, list), "INVALID_HISTOGRAM")
    mass = {}
    for bin in histogram:
        require(isinstance(bin, list) and len(bin) == 2, "INVALID_HISTOGRAM")
        value, count = bin
        require(type(value) is int and type(count) is int and count > 0 and value not in mass,
                "INVALID_HISTOGRAM")
        mass[value] = count
    require(sum(mass.values()) == total, "HISTOGRAM_COUNT_MISMATCH")

    points = sorted(mass.keys() | {actual})
    numerator = 0
    cumulative = 0
    for left, right in zip(points, points[1:]):
        cumulative += mass.get(left, 0)
        error = cumulative - (total if left >= actual else 0)
        numerator += (right - left) * error**2
    hits = mass.get(actual, 0)
    return {"crps": numerator / total**2,
            "log_loss": -math.log(hits / total) if hits else None,
            "infinite_log_loss": hits == 0}


def reported_score_matches(grade_row, scores):
    if grade_row.get("infinite_log_loss") is not scores["infinite_log_loss"]:
        return False
    for metric in ("crps", "log_loss"):
        expected = scores[metric]
        reported = grade_row.get(metric)
        if expected is None:
            if metric not in grade_row or reported is not None:
                return False
        elif type(reported) not in (int, float) or reported < 0 or not math.isclose(
                reported, expected, rel_tol=1e-12, abs_tol=1e-12):
            return False
    return True


def verified_support_gap(forecast, grade, official_actual):
    """Classify zero-mass outcomes after the caller verifies receipt lineage."""
    require(grade.get("status") == "SCORED" and type(official_actual) is int
            and type(grade.get("actual")) is int and grade["actual"] == official_actual,
            "UNVERIFIED_GRADED_ACTUAL")
    scores = replay_score(forecast, official_actual)
    require(reported_score_matches(grade, scores), "UNVERIFIED_GRADE_SCORE")
    if not scores["infinite_log_loss"]:
        return scores, None
    support = [value for value, _ in forecast["histogram"]]
    nearest = min(support, key=lambda value: (abs(official_actual - value), value))
    if official_actual < min(support):
        cause = "below_support"
    elif official_actual > max(support):
        cause = "above_support"
    else:
        cause = "internal_zero_mass"
    return scores, (cause, official_actual - nearest)
