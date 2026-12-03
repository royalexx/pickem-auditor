"""Deterministic controls for the low-role conditional-minute research law."""

import unittest

import numpy as np

from research.nba_ws2.low_role_blend import blend_cdfs, cdf_grid, scores
from v2.nba_opportunity import MinuteLaw


class LowRoleBlendTests(unittest.TestCase):
    def test_full_cdf_blend_and_strict_pregame_boundary(self):
        m0 = np.array([[0., .8, 1.]] * 2)
        m2 = np.array([[0., .4, 1.]] * 2)
        actual = blend_cdfs(m0, m2, np.array([13.999, 14.]))
        np.testing.assert_allclose(actual, [[0., .6, 1.], [0., .4, 1.]])

    def test_vectorized_cdf_matches_existing_law(self):
        from research.nba_ws2.low_role_blend import GRID
        cdf = cdf_grid([8., 16.], [12., 25.], .06, .18)
        np.testing.assert_allclose(cdf[0], MinuteLaw(8., 12., .06, .18).cdf(GRID))
        np.testing.assert_allclose(cdf[1], MinuteLaw(16., 25., .06, .18).cdf(GRID))
        self.assertTrue(np.all(np.diff(cdf, axis=1) >= 0))
        self.assertTrue(np.all(cdf[:, 0] == 0))
        baseline = scores(cdf, np.array([5., 17.]))
        same_law = scores(blend_cdfs(cdf, cdf, [6., 15.]), np.array([5., 17.]))
        for a, b in zip(baseline, same_law):
            np.testing.assert_array_equal(a, b)
