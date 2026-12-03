"""Deterministic support and chronology tests for the separate assists marginal."""

from copy import deepcopy
import unittest

import numpy as np
from scipy.stats import binom, poisson

from research.nba_ws2.prior_assist_pool import count_parameters, replay, score_model


class AssistPoolTests(unittest.TestCase):
    def test_thinning_matches_explicit_physical_pool_distribution(self):
        baseline, share, rates = count_parameters([(1, 20, 10)] * 5, [8, 9, 10, 11, 12])
        self.assertEqual(baseline, 1)
        self.assertTrue(0 < share < 1)
        pools = np.arange(80)
        self.assertEqual(binom.pmf(pools + 1, pools, share).max(), 0)
        for outcome in (0, 2, 5):
            joint = sum(np.sum(poisson.pmf(pools, rate) * binom.pmf(outcome, pools, share))
                        for rate in rates) / len(rates)
            scored = score_model(np.array([rates]) * share, np.array([outcome]))
            self.assertAlmostEqual(joint, np.exp(-scored[0, 1]), places=13)
        self.assertTrue(np.isinf(score_model(np.array([[0.]]), np.array([1]))[0, 1]))

    def test_target_values_and_same_date_updates_cannot_change_forecasts(self):
        rows = []
        for index, day in enumerate([1, 2, 3, 4, 5, 6, 6]):
            for team, opponent in (("BOS", "ORL"), ("ORL", "BOS")):
                for player in range(5):
                    rows.append(dict(sport="NBA", stat="assists", game_id=str(index),
                                     game_date=f"2024-11-{day:02}", player_id=f"{team}-{player}",
                                     team=team, opponent=opponent, season="2025",
                                     value=player, workload=20))
        before, excluded = replay(rows)
        self.assertEqual(len(before), 20)
        self.assertEqual(excluded["insufficient_prior_history"], 50)
        changed = deepcopy(rows)
        for row in changed:
            if row["game_id"] == "5":
                row.update(value=15, workload=1)
        after, _ = replay(changed)
        self.assertNotEqual(before, after)
        self.assertEqual([r[3:] for r in before], [r[3:] for r in after])

    def test_same_mean_control_keeps_row_expectation_and_full_support(self):
        from research.nba_ws2.prior_assist_pool import same_mean_poisson

        rates = np.array([[0., 2., 4.], [1., 1., 1.], [0., 0., 0.]])
        control = same_mean_poisson(rates)
        np.testing.assert_array_equal(control, [[2.], [1.], [0.]])
        actual = np.array([12, 8, 0])
        scored = score_model(control, actual)
        self.assertTrue(np.isfinite(scored).all())
        np.testing.assert_allclose(scored[:, 6], poisson.sf(7, control[:, 0]))
        np.testing.assert_allclose(scored[1:], score_model(rates, actual)[1:])
