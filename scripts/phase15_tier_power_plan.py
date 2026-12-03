"""Plan one prespecified fixed-horizon family of Tier claims offline."""

import argparse
from decimal import Decimal, DecimalException
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path

from v2.hosted_audit_evidence import require, unique_fields


def fields(value, names, label):
    require(isinstance(value, dict) and value.keys() == set(names.split()), f"INVALID_FIELDS {label}")


def probability(value, label, *, endpoints=False):
    require(type(value) in (int, float, Decimal), f"INVALID_PROBABILITY {label}")
    decimal = Decimal(str(value))
    require(decimal.is_finite() and (0 <= decimal <= 1 if endpoints else 0 < decimal < 1),
            f"INVALID_PROBABILITY {label}")
    if decimal.is_zero():
        return Fraction(0)
    # Bound integer growth before converting an arbitrarily precise JSON token.
    _, digits, exponent = decimal.as_tuple()
    end = len(digits)
    while digits[end - 1] == 0:
        end -= 1
        exponent += 1
    require(exponent >= -64, f"PROBABILITY_PRECISION_EXCEEDS_64_PLACES {label}")
    return Fraction(Decimal((0, digits[:end], exponent)))


class BinomialTail:
    """Track P(X >= k) and P(X = k-1) over a common integer denominator."""

    def __init__(self, probability):
        self.hit = probability.numerator
        self.base = probability.denominator
        self.denominator = 1
        self.tail = 0
        self.boundary_mass = 1  # At n=0, k=1.

    def add_trial(self):
        self.tail = self.tail * self.base + self.boundary_mass * self.hit
        self.denominator *= self.base

    def update_boundary(self, n, k, raise_cutoff):
        # boundary_mass still refers to n-1. Both ratios are exact integers.
        if raise_cutoff:
            self.boundary_mass = self.boundary_mass * n * self.hit // k
            self.tail -= self.boundary_mass
        else:
            self.boundary_mass = self.boundary_mass * n * (self.base - self.hit) // (n - k + 1)

    def compare(self, threshold):
        return self.tail * threshold.denominator - self.denominator * threshold.numerator


def exact_fixed_n(p0, p1, *, alpha, target, maximum):
    null, alternative = BinomialTail(p0), BinomialTail(p1)
    k = 1
    parameters = {"null_rate": float(p0), "true_rate": float(p1)}
    for n in range(1, maximum + 1):
        null.add_trial()
        alternative.add_trial()
        # Coupling consecutive binomials by one Bernoulli trial gives
        # X_n <= X_(n+1) <= X_n + 1. The smallest valid k moves by at most one.
        raise_cutoff = null.compare(alpha) > 0
        null.update_boundary(n, k, raise_cutoff)
        alternative.update_boundary(n, k, raise_cutoff)
        k += int(raise_cutoff)
        if alternative.compare(target) >= 0:
            return {**parameters, "independent_events": n, "minimum_hits_for_rejection": k,
                    "actual_alpha": null.tail / null.denominator,
                    "achieved_power": alternative.tail / alternative.denominator,
                    "target_power": float(target), "test": "one_sided_exact_binomial_fixed_n"}
    return {**parameters, "status": "not_reached_with_maximum", "maximum": maximum}


def profile_sensitivity(profile, icc):
    require(isinstance(profile, list) and 1 <= len(profile) <= 366, "INVALID_DATE_PROFILE")
    games = []
    for date_sizes in profile:
        require(isinstance(date_sizes, list) and 1 <= len(date_sizes) <= 100, "INVALID_GAME_PROFILE")
        require(all(type(size) is int and 1 <= size <= 10000 for size in date_sizes), "INVALID_GAME_SIZE")
        games.extend(date_sizes)
    total = sum(games)
    size_weighted_mean = Fraction(sum(size**2 for size in games), total)
    return size_weighted_mean, {
        "date_clusters_in_profile": len(profile), "game_clusters_in_profile": len(games),
        "gradeable_legs_in_profile": total, "gradeable_game_sizes_by_date": profile,
        "arithmetic_mean_game_size": total / len(games),
        "size_weighted_mean_game_size": float(size_weighted_mean),
        "assumed_within_game_icc": [float(value) for value in icc],
    }


def scenario_accrual(independent_n, sensitivity_mean, icc, eligible_per_week, selection, gradeable):
    effect = 1 + icc * (sensitivity_mean - 1)
    result = {"assumed_within_game_icc": float(icc), "design_effect_sensitivity": float(effect),
              "approx_gradeable_legs_required": None, "approx_selected_legs_required": None,
              "approx_eligible_legs_required": None, "approx_weeks_required": None}
    if independent_n is not None:
        legs = math.ceil(independent_n * effect)
        result["approx_gradeable_legs_required"] = legs
        if gradeable:
            result["approx_selected_legs_required"] = math.ceil(legs / gradeable)
        if selection and gradeable:
            result["approx_eligible_legs_required"] = math.ceil(legs / (selection * gradeable))
            if eligible_per_week:
                result["approx_weeks_required"] = math.ceil(legs / (eligible_per_week * selection * gradeable))
    return result


def plan(spec):
    fields(spec, "family_alpha target_power maximum_independent_n claims accrual gradeable_game_sizes_by_date within_game_icc",
           "design")
    alpha = probability(spec["family_alpha"], "family_alpha")
    target = probability(spec["target_power"], "target_power")
    maximum = spec["maximum_independent_n"]
    require(type(maximum) is int and 1 <= maximum <= 5000, "INVALID_SEARCH_MAXIMUM")
    claims = spec["claims"]
    require(isinstance(claims, list) and 1 <= len(claims) <= 8, "INVALID_CLAIM_COUNT")

    accrual = spec["accrual"]
    fields(accrual, "eligible_legs_per_week selected_fraction_of_eligible gradeable_fraction_of_selected", "accrual")
    weekly = accrual["eligible_legs_per_week"]
    require(type(weekly) is int and 0 <= weekly <= 10000000, "INVALID_WEEKLY_ELIGIBLE")
    selection = probability(accrual["selected_fraction_of_eligible"], "selection", endpoints=True)
    gradeable = probability(accrual["gradeable_fraction_of_selected"], "gradeable", endpoints=True)
    raw_icc = spec["within_game_icc"]
    require(isinstance(raw_icc, list) and 1 <= len(raw_icc) <= 16, "INVALID_ICC_SCENARIO_COUNT")
    icc = [probability(value, "within_game_icc", endpoints=True) for value in raw_icc]
    require(len(set(icc)) == len(icc), "DUPLICATE_ICC")
    mean, profile = profile_sensitivity(spec["gradeable_game_sizes_by_date"], icc)

    allocated_alpha = alpha / len(claims)
    compiled = {}
    for claim in claims:
        fields(claim, "id null_rate alternative_rate", "claim")
        label = claim["id"]
        require(isinstance(label, str) and 0 < len(label.strip()) <= 128 and label not in compiled,
                "INVALID_OR_DUPLICATE_CLAIM_ID")
        p0 = probability(claim["null_rate"], "null_rate")
        p1 = probability(claim["alternative_rate"], "alternative_rate")
        require(p0 < p1, "NULL_MUST_BE_BELOW_ALTERNATIVE")
        compiled[label] = (p0, p1)
    results = {}
    for label, (p0, p1) in compiled.items():
        exact = exact_fixed_n(p0, p1, alpha=allocated_alpha, target=target, maximum=maximum)
        results[label] = {"exact_independent_fixed_n": exact, "assumptions_only": [
            scenario_accrual(exact.get("independent_events"), mean, rho, weekly, selection, gradeable)
            for rho in icc]}
    return {
        "schema": "pickem-phase15-tier-power-plan/1", "status": "ASSUMPTION_ONLY",
        "design": {"family_alpha": float(alpha), "claims": len(claims),
                   "per_claim_alpha": float(allocated_alpha), "method": "equal_bonferroni",
                   "target_marginal_power": float(target), "maximum_independent_n": maximum,
                   "per_claim_alpha_exact": str(allocated_alpha), "target_marginal_power_exact": str(target),
                   "fixed_looks_per_claim": 1, "sequential_monitoring": "outside_this_design"},
        "assumed_weekly_accrual_per_claim": {
            "eligible_legs_per_week": weekly, "selected_fraction_of_eligible": float(selection),
            "gradeable_fraction_of_selected": float(gradeable), "selected_legs_per_week": float(weekly * selection),
            "gradeable_legs_per_week": float(weekly * selection * gradeable),
        },
        "assumed_gradeable_cluster_profile_per_claim": profile,
        "measured": {"eligible_legs": None, "selected_legs": None, "gradeable_legs": None,
                     "game_clusters": None, "date_clusters": None, "effective_n": None},
        "claims": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path, help="JSON file of prespecified assumptions")
    args = parser.parse_args()
    try:
        with args.design.open("rb") as stream:
            raw = stream.read(262145)
        require(len(raw) <= 262144, "DESIGN_FILE_TOO_LARGE")
        report = plan(json.loads(raw, parse_float=Decimal, object_pairs_hook=unique_fields))
        report["design_file_sha256"] = hashlib.sha256(raw).hexdigest()
    except (OSError, ValueError, DecimalException, RecursionError) as exc:
        print(json.dumps({"status": "BLOCKED", "reason": str(exc)}))
        return 1
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
