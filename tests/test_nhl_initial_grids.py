import numpy as np
import pytest

from research.nhl_initial_grids.run import GRID, Metrics, mixtures
from research.nhl_sequential.scoring import score


def test_grid_endpoints_and_middle_match_native_analytical_scores():
    first = {"family": "negative_binomial", "shape": 12., "p": .84}
    second = {"family": "negative_binomial", "shape": 12., "p": .71}
    for actual in (0, 3, 25):
        scores = mixtures((first, second), actual, GRID, 3)
        exact_middle = {"family": "mixture", "weights": [.5, .5], "components": [first, second]}
        for observed, law in zip(scores, (first, exact_middle, second)):
            assert observed == pytest.approx(score(law, actual, 3))


def test_joint_metric_has_no_artificial_zero_tail_or_crps():
    metrics = Metrics(GRID)
    values = np.array([[3.], [2.], [1.]])
    metrics.add("joint", "game", "date", values)
    result = metrics.summary(uncertainty=True)["joint"]["1.0"]
    assert result["log_loss"] == 1.
    assert result["pairs"] == 1
    assert result["intervals"] == {"log_loss_delta": {"game": None, "date": None}}
