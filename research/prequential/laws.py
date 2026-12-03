"""Bounded analytical count distributions for prequential research."""

from fractions import Fraction
import math
from itertools import accumulate

from v2.hosted_audit_evidence import require

LINE_TOLERANCE = 1e-12
CRPS_TOLERANCE = 1e-9
MAX_COMPONENTS = 1024
MAX_CRPS_POINTS = 8192
MAX_COMPONENT_POINTS = 1_048_576


def analytic_law(spec, parse_mass):
    from scipy.stats import nbinom, poisson

    leaves = []

    def visit(law, weight, depth):
        require(isinstance(law, dict) and depth <= 4 and len(leaves) < MAX_COMPONENTS,
                "ANALYTIC_LAW_COMPLEXITY_LIMIT")
        family = law.get("family")
        if family == "mixture":
            require(law.keys() == {"family", "components"} and isinstance(law["components"], list)
                    and 0 < len(law["components"]) <= MAX_COMPONENTS, "INVALID_MIXTURE")
            weights = []
            for item in law["components"]:
                require(item.keys() == {"weight", "law"}, "INVALID_MIXTURE_COMPONENT")
                value = item["weight"]
                require(type(value) in (int, float) and 0 < value <= 1, "INVALID_MIXTURE_WEIGHT")
                weights.append(Fraction(str(value)))
            total = sum(weights)
            require(abs(total - 1) <= Fraction(str(LINE_TOLERANCE)), "MIXTURE_WEIGHTS_DO_NOT_SUM_TO_ONE")
            for item, part in zip(law["components"], weights):
                visit(item["law"], weight * part / total, depth + 1)
        elif family == "empirical":
            require(law.keys() == {"family", "mass"}, "INVALID_EMPIRICAL_LAW")
            leaves.append((float(weight), parse_mass(law["mass"]), None, 0.0))
        elif family == "poisson":
            require(law.keys() == {"family", "rate"}, "INVALID_POISSON_LAW")
            rate = law["rate"]
            require(type(rate) in (int, float) and 0 <= rate <= 1e6, "UNSUPPORTED_POISSON_RATE")
            leaves.append((float(weight), poisson(rate), poisson(rate), rate))
        elif family == "negative_binomial":
            require(law.keys() == {"family", "shape", "p"}, "INVALID_NEGATIVE_BINOMIAL_LAW")
            shape, p = law["shape"], law["p"]
            require(type(shape) in (int, float) and 1e-8 <= shape <= 1e6 and
                    type(p) in (int, float) and 1e-12 <= p <= 1, "UNSUPPORTED_NEGATIVE_BINOMIAL_PARAMETERS")
            leaves.append((float(weight), nbinom(shape, p), nbinom(shape + 1, p), shape * (1-p) / p))
        else:
            raise ValueError("UNSUPPORTED_COUNT_LAW")

    visit(spec, Fraction(1), 0)
    require(all(weight > 0 for weight, *_ in leaves), "MIXTURE_WEIGHT_UNDERFLOW")
    return leaves


def analytic_line(leaves, line, empirical_line):
    import numpy as np

    result = {"under": [], "over": [], "push": []}
    positive = set()
    for weight, distribution, _, mean in leaves:
        if isinstance(distribution, dict):
            parts = empirical_line(distribution, line)
            positive.update(side for side, value in parts.items() if value > 0)
        else:
            if mean > 0:
                positive.add("over")
                if line > 0:
                    positive.add("under")
                if line >= 0 and line.denominator == 1:
                    positive.add("push")
            else:
                positive.add("under" if line > 0 else "over" if line < 0 else "push")
            parts = {"under": distribution.cdf(math.ceil(line) - 1),
                     "over": distribution.sf(math.floor(line)),
                     "push": distribution.pmf(int(line)) if line.denominator == 1 else 0.0}
        for side, value in parts.items():
            result[side].append(weight * float(value))
    probabilities = {side: math.fsum(values) for side, values in result.items()}
    require(all(np.isfinite(p) and 0 <= p <= 1 + LINE_TOLERANCE for p in probabilities.values())
            and abs(math.fsum(probabilities.values()) - 1) <= LINE_TOLERANCE, "ANALYTIC_LINE_NUMERIC_ERROR")
    require(all(probabilities[side] > 0 for side in positive), "ANALYTIC_LINE_UNDERFLOW")
    return probabilities


def analytic_score(leaves, actual):
    import numpy as np
    from scipy.special import logsumexp

    logs = []
    for weight, distribution, _, _ in leaves:
        if isinstance(distribution, dict):
            count = distribution.get(actual, 0)
            logmass = math.log(count) - math.log(sum(distribution.values())) if count else -math.inf
        else:
            logmass = float(distribution.logpmf(actual))
            # Distinguish a structural zero from an unsupported numerical result.
            if actual >= 0 and (actual == 0 or float(distribution.mean()) > 0):
                require(math.isfinite(logmass), "ANALYTIC_LOG_MASS_NUMERIC_ERROR")
        logs.append(math.log(weight) + logmass)
    logmass = float(logsumexp(logs))
    score = {"count_log_loss": -logmass if math.isfinite(logmass) else None, "crps": None,
             "crps_tail_bound": None, "crps_status": "CRPS_COMPUTATION_LIMIT"}
    require(not math.isnan(logmass), "ANALYTIC_LOG_MASS_NUMERIC_ERROR")

    empirical_support = [value for _, dist, _, _ in leaves if isinstance(dist, dict) for value in dist]
    lower = min([0, actual, *empirical_support])
    upper = max([0, actual, *empirical_support])
    limit = lower + min(MAX_CRPS_POINTS, MAX_COMPONENT_POINTS // len(leaves))
    if upper > limit:
        return score
    while True:
        survival, moment = [], []
        for weight, dist, shifted, mean in leaves:
            if not isinstance(dist, dict):
                survival.append(weight * float(dist.sf(upper)))
                moment.append(weight * mean * float(shifted.sf(upper - 1)))
        # Beyond upper, only the analytical survival remains in the squared error.
        # S(k) <= S(upper) and the sum of S(k) is E[(X-upper)+],
        # which is bounded by E[X * 1{X>upper}].
        bound = math.fsum(survival) * math.fsum(moment)
        if math.isfinite(bound) and bound <= CRPS_TOLERANCE:
            break
        if upper == limit:
            return score
        upper = min(limit, upper + max(32, upper - lower))
    points = np.arange(lower, upper)
    values = np.zeros(len(points))
    for weight, dist, _, _ in leaves:
        if isinstance(dist, dict):
            support = np.array(sorted(dist), dtype=np.int64)
            total = sum(dist.values())
            right = list(accumulate(dist[value] for value in reversed(support)))
            cumulative = np.array([value / total for value in reversed(right)] + [0.0])
            survival = cumulative[np.searchsorted(support, points, side="right")]
        else:
            survival = dist.sf(points)
        values += weight * survival
    score.update(crps=float(np.sum((values - (points < actual)) ** 2)),
                 crps_tail_bound=bound, crps_status="BOUNDED")
    require(math.isfinite(score["crps"]), "ANALYTIC_CRPS_NUMERIC_ERROR")
    return score


def count_quantiles(mass, leaves, probabilities):
    """Quantiles of a discrete law, with an explicit analytical search limit."""
    support = (list(mass) if leaves is None else
               [x for _, dist, _, _ in leaves if isinstance(dist, dict) for x in dist])
    low, limit = min([0, *support]), max([100_000_000, *support])

    def cdf(k):
        if leaves is None:
            return Fraction(sum(n for x, n in mass.items() if x <= k), sum(mass.values()))
        return math.fsum(weight * (sum(n for x, n in dist.items() if x <= k) / sum(dist.values())
                                   if isinstance(dist, dict) else float(dist.cdf(k)))
                         for weight, dist, _, _ in leaves)

    def quantile(q):
        left, right = low, max([0, *support])
        while cdf(right) < q:
            if right == limit:
                return None
            right = min(limit, 2 * right + 1)
        while left < right:
            middle = (left + right) // 2
            if cdf(middle) >= q:
                right = middle
            else:
                left = middle + 1
        return left

    return [quantile(probability) for probability in probabilities]


def predictive_interval(mass, leaves):
    """Inclusive equal-tailed central 80% count interval, independent of offers."""
    lower, upper = count_quantiles(mass, leaves, (Fraction(1, 10), Fraction(9, 10)))
    if lower is None or upper is None:
        return {"status": "INTERVAL_COMPUTATION_LIMIT", "nominal_coverage": .8}
    return {"status": "AVAILABLE", "nominal_coverage": .8, "lower": lower, "upper": upper,
            "width": upper - lower}
