"""Physical support and conditional-mean checks for the fixed challenger."""

import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from scipy.stats import beta

from research.nba_ws2.low_role_dispersion import dispersed_shapes, evaluate
from v2.nba_opportunity import MinuteLaw


class DispersionTests(unittest.TestCase):
    def test_conditional_support_normalization_and_mean(self):
        law = MinuteLaw(11, 20, .06, .18)
        a, b = law.shape()
        widened = dispersed_shapes(law)
        baseline, challenger = beta(a, b), beta(*widened)
        self.assertGreater(challenger.var(), baseline.var())
        for length, _ in law.ot_components():
            self.assertAlmostEqual(challenger.mean() * length, baseline.mean() * length, places=13)
            np.testing.assert_array_equal(challenger.cdf(np.array([-1, 0, length, length + 1]) / length),
                                          [0, 0, 1, 1])
        retained = sum(mass for _, mass in law.ot_components())
        tail = law.ot_probability * law.ot_continuation ** (len(law.ot_components()) - 1)
        self.assertAlmostEqual(retained + tail, 1, places=15)

    def test_boundary_means_and_degenerate_parameters(self):
        for mean in (1e-7, 48 - 1e-7):
            with self.subTest(mean=mean):
                distribution = beta(*dispersed_shapes(MinuteLaw(mean, 16, 0, .18)))
                self.assertAlmostEqual(distribution.mean() * 48, mean, places=13)
        for mean, variance in ((0, 16), (48, 16), (8, 0)):
            with self.subTest(mean=mean, variance=variance), self.assertRaises(ValueError):
                dispersed_shapes(MinuteLaw(mean, variance, 0, .18))

    def test_absence_or_unresolved_workload_cannot_enter_replay_as_played_zero(self):
        for workload in (0, float("nan")):
            with self.subTest(workload=workload), patch(
                "research.nba_ws2.low_role_dispersion.load_archive",
                return_value=(pd.DataFrame({"workload": [workload]}), {"family": "beta"}),
            ), self.assertRaisesRegex(ValueError, "played-conditional"):
                evaluate(None, None)
