import pytest

from scripts.nfl_volume_family_tuning import outcome_for, rb_smoothed_share, wr_shares


def test_rb_prior_retains_residual_and_opens_support_for_zero_role():
    shares = [0.0, .75, .25]
    smooth = [rb_smoothed_share(s, 30, 2, 4) for s in shares]
    assert sum(smooth) == pytest.approx(1)
    assert smooth[0] > 0
    assert smooth[-1] > 0


def test_wr_shrinkage_preserves_eligibility_and_conservation():
    samples = {"a": [(4, 4)] * 3, "b": [(4, 4)] * 3, "thin": [(1, 4)] * 2}
    less_shrink = wr_shares(samples, 12)
    more_shrink = wr_shares(samples, 48)
    assert less_shrink.keys() == more_shrink.keys() == {"a", "b"}
    assert sum(more_shrink.values()) < sum(less_shrink.values()) <= 1


def test_rb_and_wr_missing_outcomes_do_not_become_zeros():
    record = {"target_pool": 25, "wr_labels": {"explicit": 0}, "rb_pool": {"explicit": 0},
              "rb_labels": {"explicit": ("observed_played", 0), "missing": ("zero_snaps", None)}}
    for family in ("wr", "rb"):
        assert outcome_for(family, record, "explicit") == 0
        assert outcome_for(family, record, "missing") is None
