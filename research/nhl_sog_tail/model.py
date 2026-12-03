"""Fixed, market-free Gamma–Poisson mixture for the NHL empirical SOG row."""

from dataclasses import dataclass
import math

import numpy as np
from scipy.special import logsumexp
from scipy.stats import nbinom

MODEL = "nhl-sog-empirical-gamma-poisson-mixture-v1"
TAIL_WEIGHT = 0.1
PRIOR_SHAPE = 0.5
PRIOR_RATE = 0.5


@dataclass(frozen=True)
class Mixture:
    histogram: tuple
    sample_size: int
    tail_weight: float = TAIL_WEIGHT

    @property
    def parameters(self):
        return (PRIOR_SHAPE + sum(k * n for k, n in self.histogram),
                PRIOR_RATE + self.sample_size)

    def log_mass(self, count):
        """Analytical log mass, including values far below float PMF precision."""
        _count(count)
        shape, rate = self.parameters
        empirical = dict(self.histogram).get(count, 0) / self.sample_size
        predictive = math.log(self.tail_weight) + nbinom.logpmf(count, shape, rate / (rate + 1))
        return float(logsumexp([math.log((1 - self.tail_weight) * empirical) if empirical else -math.inf,
                                predictive]))

    def probabilities(self):
        shape, rate = self.parameters
        p = rate / (rate + 1)
        zero = dict(self.histogram).get(0, 0) / self.sample_size
        tail = sum(n for k, n in self.histogram if k >= 5) / self.sample_size
        return {"empirical": {"zero": zero, "five_plus": tail},
                "challenger": {"zero": (1 - self.tail_weight) * zero + self.tail_weight * float(nbinom.pmf(0, shape, p)),
                               "five_plus": (1 - self.tail_weight) * tail + self.tail_weight * float(nbinom.sf(4, shape, p))}}

    def score(self, count):
        _count(count)
        shape, rate = self.parameters
        p = rate / (rate + 1)
        end = max(count, self.histogram[-1][0], int(nbinom.isf(1e-12, shape, p)))
        if end > 10000:
            raise ValueError("CRPS_SUPPORT_TOO_EXPENSIVE")
        # For k >= end the observed/empirical survival terms are zero.
        # Bound sum(S(k)^2) by S(end) * sum(S(k)), with the NB first-moment identity.
        tail = float(nbinom.sf(end, shape, p))
        bound = self.tail_weight**2 * tail * shape / rate * float(nbinom.sf(end - 1, shape + 1, p))
        if bound > 1e-9:
            raise ArithmeticError("CRPS_TAIL_UNBOUNDED")
        k = np.arange(end)
        empirical = sum((k < value) * frequency for value, frequency in self.histogram) / self.sample_size
        observed = k < count
        mixture = (1 - self.tail_weight) * empirical + self.tail_weight * nbinom.sf(k, shape, p)
        mass = dict(self.histogram).get(count, 0) / self.sample_size
        return {"empirical": {"crps": float(np.sum((empirical - observed) ** 2)),
                              "log_loss": -math.log(mass) if mass else None, "infinite_log_loss": not bool(mass)},
                "challenger": {"crps": float(np.sum((mixture - observed) ** 2)),
                               "log_loss": -self.log_mass(count), "infinite_log_loss": False},
                "challenger_crps_tail_error_bound": bound}


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError("SOG_MUST_BE_NONNEGATIVE_INTEGER")


def forecast(row):
    """Apply the fixed law to an existing eligible empirical forecast row."""
    if (row.get("status") != "FORECAST" or row.get("stat") != "shots on goal"
            or row.get("conditioning") != "played_with_explicit_stat"
            or "participation_probability" not in row or row["participation_probability"] is not None):
        raise ValueError("ELIGIBLE_PLAYED_SOG_FORECAST_REQUIRED")
    histogram = tuple(tuple(pair) for pair in row["histogram"])
    n = row["sample_size"]
    if type(n) is not int or not 4 <= n <= 8 or not histogram:
        raise ValueError("PLAYED_SAMPLE_SIZE_INVALID")
    for value, frequency in histogram:
        _count(value)
        if type(frequency) is not int or frequency <= 0:
            raise ValueError("HISTOGRAM_FREQUENCY_INVALID")
    support = [value for value, _ in histogram]
    if support != sorted(set(support)) or sum(frequency for _, frequency in histogram) != n:
        raise ValueError("HISTOGRAM_INVALID")
    return Mixture(histogram, n)
