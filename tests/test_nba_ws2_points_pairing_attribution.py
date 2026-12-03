"""Moment matching, infeasibility, and limiting-law tests."""

import unittest

import numpy as np

from research.nba_ws2.points_pairing_attribution import controls, score_nb
from research.nba_ws2.prior_assist_pool import score_model


class PointsAttributionTests(unittest.TestCase):
    def test_crossed_mean_and_total_variance_match(self):
        mean, paired, crossed, variance, raw_mean_gap, raw_var_gap = controls(
            [(0, 10), (10, 15), (20, 20), (25, 25), (35, 30)])
        self.assertEqual(len(crossed), 25)
        self.assertAlmostEqual(crossed.mean(), mean)
        self.assertAlmostEqual(crossed.mean() + crossed.var(), np.mean(paired) + np.var(paired))
        self.assertAlmostEqual(crossed.var(), variance)
        self.assertNotEqual(raw_mean_gap, 0)
        self.assertNotEqual(raw_var_gap, 0)

    def test_negative_rate_projection_abstains_without_clipping(self):
        _, _, crossed, variance, _, _ = controls([(1, 27), (0, 4), (4, 45), (0, 25), (3, 35)])
        self.assertIsNone(crossed)
        self.assertGreater(variance, 0)

    def test_nb_moment_parameterization_and_poisson_limits(self):
        mu, variance = np.array([2., 0., 3.]), np.array([2., 0., 0.])
        actual = np.array([0, 1, 3])
        scores = score_nb(mu, variance, actual)
        self.assertAlmostEqual(scores[0, 2], .25)  # NB with shape 2, p=.5.
        self.assertAlmostEqual(scores[0, 1], -np.log(.25))
        np.testing.assert_allclose(scores[1:], score_model(mu[1:, None], actual[1:], tail_threshold=25))
