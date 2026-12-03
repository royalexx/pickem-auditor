"""Controls for reconciled counts, observed zero, and bounded allocation."""

import unittest

from scripts.nfl_wr_te_target_pool_2025 import allocation, binomial_mixture, played_target, score, target_pool


class TargetPoolTests(unittest.TestCase):
    def test_denominator_exact_and_at_most_attempts(self):
        rows = [{"targets": "4"}, {"targets": "0"}, {"targets": "9"}]
        self.assertEqual(target_pool({"targets": "13", "attempts": "16"}, rows), 13)
        self.assertIsNone(target_pool({"targets": "12", "attempts": "16"}, rows))
        self.assertIsNone(target_pool({"targets": "13", "attempts": "12"}, rows))

    def test_observed_zero_requires_played_evidence(self):
        self.assertEqual(played_target({"targets": "0"}, 12), 0)
        self.assertEqual(played_target({"targets": "2"}, None), 2)
        self.assertIsNone(played_target({"targets": "0"}, None))
        self.assertIsNone(played_target({"targets": ""}, 12))

    def test_shared_pool_probabilities_conserve_and_distributions_normalize(self):
        samples = {p: [(9, 10)]*3 for p in ("x", "y", "z")}
        weights, team = allocation(samples, [10, 15])
        self.assertLessEqual(sum(weights.values()), 1)
        for weight in weights.values():
            marginal = binomial_mixture(weight, team)
            self.assertAlmostEqual(sum(marginal), 1)
            self.assertAlmostEqual(sum(i*p for i,p in enumerate(marginal)), 12.5*weight)
            self.assertIsNone(score(marginal, 16)["log_loss"])
            self.assertEqual(score(marginal, 16)["outside_support"], 1)
