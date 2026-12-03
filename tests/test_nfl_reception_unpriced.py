import pytest

from scripts.nfl_reception_unpriced import artificial_row, lower_median


def test_threshold_uses_only_incumbent_and_both_sides():
    row = {"player": "p", "control": {"kind": "poisson_mixture", "components": [[2., 1.]]},
           "variants": {"24": {"kind": "finite", "pmf": [.25, 0, .5, .25]}}}
    candidate = artificial_row("g", "t", row)
    assert lower_median(2.) == 2
    assert candidate["threshold"] == "2.5"
    finite = candidate["models"]["conversion"]["probabilities"]
    assert finite == {"over": "0.25", "under": "0.75"}
    recent = candidate["models"]["recent"]["probabilities"]
    assert float(recent["over"]) + float(recent["under"]) == pytest.approx(1.)
    assert "offer" not in candidate


def test_low_poisson_rate_has_lower_median_zero():
    assert lower_median(.4) == 0
