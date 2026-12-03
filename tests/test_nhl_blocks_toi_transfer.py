import numpy as np
import pytest
from scipy.stats import nbinom

from research.nhl_blocks_toi_transfer.replay import count_scores, freeze_laws, quantile_cell_means


def cdf(times, weights):
    values = np.zeros(3901)
    values[times] = weights
    return np.cumsum(values)


def test_quantile_cells_preserve_mean_with_fractional_atoms():
    means, mean, variance = quantile_cell_means(cdf([300,700,1000],[.23,.41,.36]))
    assert np.mean(means) == pytest.approx(.23*300+.41*700+.36*1000)
    assert np.mean(means) == pytest.approx(mean)
    assert min(means) >= 300 and max(means) <= 1000
    assert 0 < np.var(means) <= variance


def test_point_exposure_recovers_frozen_law_exactly():
    frozen = dict(family="negative_binomial",shape=8.,p=.85)
    arms = freeze_laws(frozen,[600]*5,cdf([600],[1.]))
    assert arms["p_at_mean"] == .85
    results = count_scores(arms,1)
    assert results[1] == pytest.approx(results[0])
    assert results[2] == pytest.approx(results[0])


def test_propagated_two_point_law_and_mean_control_are_distinct():
    frozen = dict(family="negative_binomial",shape=8.,p=.85)
    arms = freeze_laws(frozen,[600]*5,cdf([300,1200],[.5,.5]))
    p0 = .85
    odds = (1-p0)/p0
    probabilities = [1/(1+odds*toi/600) for toi in (300,1200)]
    assert arms["scenario_p"] == pytest.approx([probabilities[0]]*8+[probabilities[1]]*8)
    assert arms["p_at_mean"] == pytest.approx(1/(1+odds*750/600))
    rows = count_scores(arms,3)
    observed_loss = -np.log(np.mean([nbinom.pmf(3,8,p) for p in probabilities]))
    assert rows[2,1] == pytest.approx(observed_loss)
    assert rows[2,3] == pytest.approx(np.mean([nbinom.sf(2,8,p) for p in probabilities]))
    assert rows[2,3] != pytest.approx(rows[1,3])
