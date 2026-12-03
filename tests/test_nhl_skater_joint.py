import numpy as np
import pytest

from research.nhl_skater_joint.replay import estimate, joint_scores, pair_rows
from collections import Counter


def empirical(weights):
    return {"family":"empirical","histogram":list(enumerate(weights)),"sample_size":sum(weights)}


@pytest.mark.parametrize("theta", [-1., -.37, 0., .45, 1.])
def test_fgm_preserves_marginals_and_matches_brute_force_combo(theta):
    first, second = [2, 3, 1, 4], [4, 2, 3, 1]
    px, py = np.asarray(first)/sum(first), np.asarray(second)/sum(second)
    u, v = np.cumsum(np.r_[0.,px]), np.cumsum(np.r_[0.,py])
    joint_cdf = np.outer(u,v)+theta*np.outer(u*(1-u),v*(1-v))
    pmf = np.diff(np.diff(joint_cdf,axis=0),axis=1)
    assert np.all(pmf >= -1e-12)
    assert pmf.sum(axis=1) == pytest.approx(px)
    assert pmf.sum(axis=0) == pytest.approx(py)
    combo = np.zeros(7)
    for x,y in np.ndindex(pmf.shape):
        combo[x+y] += pmf[x,y]
    results, _ = joint_scores(empirical(first),empirical(second),3,2,theta)
    expected = np.sum((np.cumsum(combo)-(np.arange(7)>=5))**2)
    assert results[1][0] == pytest.approx(expected)
    assert results[1][1] == pytest.approx(-np.log(pmf[3,2]))
    assert results[1][-3:] == pytest.approx((pmf[0,0],pmf[3:,2:].sum(),combo[5:].sum()))


def test_fit_allows_negative_dependence_and_no_effect():
    assert estimate([-.4,-.2,-.1]) == -1.
    assert estimate([.4,.2,.1]) == 1.
    assert estimate([0,0,0]) == 0.


def test_pairing_requires_team_identity_and_both_laws():
    row = dict(event_id="g",team="A",player_id="1")
    a = dict(row,stat="shots on goal",laws={"90_10":{"weights":[.9,.1]}})
    b = dict(row,stat="blocked shots",laws={"gamma_poisson":{}})
    c = Counter()
    assert pair_rows([a,dict(b,team="B")],c) == []
    assert c["only_sog_law"] == c["only_blocks_law"] == 1
    pair, = pair_rows([a,b],Counter())
    assert pair["sog"]["weights"] == [.8,.2]
    assert a["laws"]["90_10"]["weights"] == [.9,.1]
