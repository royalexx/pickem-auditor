"""Mean preservation and date-order controls for the points comparison."""

import unittest

import numpy as np
from scipy.stats import poisson

from research.nba_ws2.paired_points import rate_parameters, replay
from research.nba_ws2.prior_assist_pool import score_model


class PairedPointsTests(unittest.TestCase):
    def test_components_preserve_mean_and_count_support(self):
        mean, rates = rate_parameters([(0, 10), (10, 15), (20, 20), (25, 25), (35, 30)])
        np.testing.assert_allclose(rates, [4.5, 11.75, 19, 23.75, 31])
        self.assertEqual(mean, 18)
        self.assertAlmostEqual(sum(rates) / len(rates), mean)
        scored = score_model(np.array([rates]), np.array([25]), tail_threshold=25)
        self.assertAlmostEqual(scored[0, 6], poisson.sf(24, rates).mean())
        self.assertTrue(np.isfinite(scored).all())

    def test_target_and_same_date_labels_do_not_change_predictions(self):
        rows = [dict(game_date=f"2024-10-{day:02}", game_id=str(game), player_id="P", team="TOR",
                     opponent="MIA", sport="NBA", stat="points", workload=20,
                     value=day, season="2025")
                for game, day in enumerate([1, 2, 3, 4, 5, 6, 6])]
        pairs, ledger = replay(rows)
        changed = [dict(row, value=30, workload=1) if row["game_id"] == "5" else row for row in rows]
        newer, _ = replay(changed)
        self.assertEqual(len(pairs), 2)
        self.assertEqual(ledger, {"target_played": 7, "insufficient_prior_history": 5})
        self.assertNotEqual(pairs[0][2], newer[0][2])
        self.assertEqual([pair[3:] for pair in pairs], [pair[3:] for pair in newer])
