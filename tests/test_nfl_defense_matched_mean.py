import math

import pytest

from scripts.nfl_defense_matched_mean import Totals, exposure, poisson_metrics
from scripts.nfl_defense_pbp_replay import nb_metrics


def test_poisson_and_native_nb_have_identical_saved_mean_with_different_zero_mass():
    mean, observed = 5.25, 3
    poisson = poisson_metrics(mean, observed)
    native = nb_metrics(mean, observed)
    assert poisson["bias"] == pytest.approx(native["bias"])
    assert poisson["p_zero"] == pytest.approx(math.exp(-mean))
    assert poisson["p_zero"] < native["p_zero"]
    assert poisson["log_loss"] == pytest.approx(mean - observed * math.log(mean) + math.lgamma(observed + 1))


def test_common_finite_denominator_keeps_impossible_counts_in_full_scores():
    total = Totals()
    for incumbent in (0., 2.):
        total.add({"snap_nb": nb_metrics(2., 1), "matched_poisson": poisson_metrics(2., 1),
                   "incumbent_nb": nb_metrics(incumbent, 1)}, 1)
    report = total.report()
    assert report["scored"] == 2
    assert report["common_finite_log_loss_rows"] == 1
    assert report["metrics"]["incumbent_nb"]["infinite_log_loss"] == 1
    assert report["metrics"]["incumbent_nb"]["log_loss"] is None


def test_exposure_bins_use_frozen_team_volume():
    assert [exposure(x) for x in (59.9, 60, 69.9, 70)] == ["lt60", "60_to_lt70", "60_to_lt70", "ge70"]
