import numpy as np
import pytest

from scripts.nfl_signed_yards_fair_control import (
    control_score, distribution_tails, matched_parameters, yard_moments,
)
from scripts.nfl_signed_receiving_yards import compound


def test_compound_moments_and_full_support_match():
    receptions = [.25, .25, .5]
    marks = {-3: 2., 2: 3.}
    mean, variance = yard_moments(receptions, marks)
    start, pmf = compound(receptions, marks)
    counts = np.arange(start, start + len(pmf))
    assert pmf @ counts == pytest.approx(mean)
    assert pmf @ ((counts - mean)**2) == pytest.approx(variance)
    par = matched_parameters(mean, variance)
    points = np.arange(-1000, 1001)
    cdf, survival = distribution_tails(points, *par)
    mass = np.diff(cdf, prepend=0)
    assert cdf + survival == pytest.approx(np.ones(len(points)))
    assert mass @ points == pytest.approx(mean)
    assert mass @ ((points - mean)**2) == pytest.approx(variance)
    assert np.isfinite(control_score(par, -100_000)["log_loss"])


def test_closed_crps_matches_wide_signed_lattice():
    params = matched_parameters(-2.6, 120.)
    x = np.arange(-4000, 4001)
    cdf, survival = distribution_tails(x, *params)
    for actual in (-99, 0, 110):
        crps = np.square(np.where(x < actual, cdf, survival)).sum()
        assert control_score(params, actual)["crps"] == pytest.approx(crps, abs=1e-10)


def test_degenerate_lattice_match_abstains():
    assert matched_parameters(.5, .25) is None
    with pytest.raises(ValueError, match="lattice variance"):
        matched_parameters(.5, .1)
