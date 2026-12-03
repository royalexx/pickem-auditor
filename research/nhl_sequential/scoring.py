"""Score persisted NHL full-count laws against separately joined outcomes."""
import math

import numpy as np
from scipy.special import betainc, gammainc, gammaln, logsumexp

POINTS = np.arange(128)


def analytical(law, actual):
    family = law["family"]
    if family == "empirical":
        survival = np.zeros(len(POINTS))
        mass = 0.
        for count, freq in law["histogram"]:
            survival[:count] += freq / law["sample_size"]
            if count == actual:
                mass = freq / law["sample_size"]
        return survival, math.log(mass) if mass else -math.inf, 0.
    if family == "mixture":
        if all(x["family"] == "negative_binomial" for x in law["components"]):
            shape, p = (np.asarray([x[key] for x in law["components"]])
                        for key in ("shape", "p"))
            survival, mass, bound = nb_analytical(shape, p, actual)
            weights = np.asarray(law["weights"])
            return survival @ weights, float(logsumexp(mass, b=weights)), float(bound @ weights)
        parts = [analytical(x, actual) for x in law["components"]]
        weights = np.asarray(law["weights"])
        return (weights @ np.asarray([p[0] for p in parts]),
                float(logsumexp([p[1] for p in parts], b=weights)),
                float(weights @ np.asarray([p[2] for p in parts])))
    if family == "negative_binomial":
        k, p = law["shape"], law["p"]
        return nb_analytical(k, p, actual)
    if family == "poisson":
        mu = law["mean"]
        survival = gammainc(POINTS + 1, mu)
        log_mass = actual * math.log(mu) - mu - gammaln(actual + 1)
        return survival, log_mass, survival[-1] * mu * survival[-1]
    raise ValueError("Unsupported count law")


def nb_analytical(shape, p, actual):
    points = POINTS[:, None] if isinstance(shape, np.ndarray) else POINTS
    survival = betainc(points+1, shape, 1-p)
    first = shape * (1-p)/p * betainc(POINTS[-1], shape+1, 1-p)
    log_mass = (gammaln(actual+shape) - gammaln(shape) - gammaln(actual+1)
                + shape * np.log(p) + actual * np.log1p(-p))
    return survival, log_mass, survival[-1] * first


def score(law, actual, upper):
    if not 0 <= actual <= POINTS[-1]:
        raise ValueError("Invalid count CRPS outcome")
    survival, log_mass, bound = analytical(law, actual)
    if bound > 1e-9:
        raise ValueError("Unbounded count CRPS remainder")
    return float(np.sum((survival - (POINTS < actual))**2)), -float(log_mass), 1-float(survival[0]), float(survival[upper-1])
