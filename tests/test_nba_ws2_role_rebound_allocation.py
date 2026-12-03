"""Tests for the fixed high-minute role multiplier and named budget."""

import unittest

import numpy as np

from research.nba_ws2.normalized_rebound_pool import sample_game
from research.nba_ws2.role_rebound_allocation import role_shares


class RoleReboundTests(unittest.TestCase):
    def test_role_boundary_and_residual_budget_preserved(self):
        names = {"high": .3, "low": .4}
        history = {"high": [(2, 28, 50)] * 5, "low": [(6, 27.99, 50)] * 5}
        weights, high = role_shares(names, history)
        self.assertEqual(high, {"high"})
        self.assertEqual(weights.keys(), names.keys())
        self.assertAlmostEqual(sum(weights.values()), .7)
        self.assertAlmostEqual(weights["high"] / weights["low"], 1.15 * .3 / .4)
        rng = np.random.default_rng(5)
        for _ in range(50):
            total, named, others = sample_game(((0, 88), names, weights, .3), rng)
            self.assertEqual(sum(named.values()) + others, total)

    def test_all_same_role_or_empty_roster_leaves_weights_unchanged(self):
        names = {"a": .5, "b": .45}
        for minutes in (27, 28):
            history = {key: [(3, minutes, 80)] * 5 for key in names}
            self.assertEqual(role_shares(names, history)[0], names)
        self.assertEqual(role_shares({}, {}), ({}, set()))
