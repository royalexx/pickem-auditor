import numpy as np
import pytest
from scipy.stats import poisson

from research.nba_ws2.appearance_assist_joint import candidate_rows, mixture_l2, report_pair, score_joint


def test_candidate_union_preserves_unpaired_components():
    a = [["BOS", "p", "mid", [], .7, .8], ["BOS", "only_a", "unknown", [], .3, .2]]
    c = [["BOS", "p", {"family": "equal_weight_poisson_mixture", "rates": [2., 4.]}],
         ["ATL", "only_c", {"family": "equal_weight_poisson_mixture", "rates": [1.]}]]
    frame = list(candidate_rows(a, c))
    assert frame[0] == ["ATL", "only_c", None, None, None, c[1][2]]
    assert frame[1] == ["BOS", "only_a", "unknown", .3, .2, None]
    assert frame[2] == ["BOS", "p", "mid", .7, .8, c[0][2]]
    with pytest.raises(ValueError, match="duplicate"):
        list(candidate_rows(a + a, c))


def test_joint_scores_keep_dnp_separate_from_played_zero():
    rates = np.array([[0.], [0.]])
    p = np.array([[.8, .6], [.8, .6]])
    brier, loss, crps = score_joint(rates, p, np.array(["DNP", "played"]), np.array([9, 0]))
    assert brier[0] == pytest.approx([2 * .8**2, 2 * .6**2])
    assert brier[1] == pytest.approx([2 * .2**2, 2 * .4**2])
    assert loss[0] == pytest.approx(-np.log([.2, .4]))
    assert loss[1] == pytest.approx(-np.log([.8, .6]))
    assert np.isnan(crps[0])
    assert crps[1] == 0.


def test_analytic_squared_mass_matches_direct_sum():
    rates = np.array([[1.2, 4.5, 12.], [.5, 0., 3.]])
    pmf = poisson.pmf(np.arange(150)[None, None, :], rates[:, :, None]).mean(axis=1)
    assert mixture_l2(rates) == pytest.approx((pmf**2).sum(axis=1))


def test_joint_report_keeps_structural_loss_visible():
    result = report_pair(np.array([[np.inf, np.inf]]), np.array(["2019-01-01"]))
    assert result["matched_common_finite"] == 0
    assert result["infinite_baseline"] == 1
    assert result["baseline"] is None
