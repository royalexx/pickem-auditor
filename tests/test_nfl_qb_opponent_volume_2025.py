"""Check prior-only opportunity timing and unchanged zero mass."""

from datetime import datetime, timedelta, timezone
import unittest

from scripts.nfl_qb_opponent_volume_2025 import opportunity
from scripts.nfl_qb_starter_volume import mixture, scores


class OpportunityTests(unittest.TestCase):
    def test_excludes_target_offense_same_week_and_late_labels(self):
        freeze = datetime(2025, 10, 1, tzinfo=timezone.utc)
        def row(offense, defense, attempts, week="2025-03", available=freeze):
            return {"offense": offense, "defense": defense, "attempts": attempts,
                    "week": week, "available": available}
        prior = [row("A", "DEF", 40), row("A", "X", 20), row("A", "Y", 20)]
        expected = (40 + 8 * 80 / 3) / (20 + 8 * 80 / 3)
        prior.extend([row("TARGET", "DEF", 100), row("A", "DEF", 100, week="2025-04"),
                      row("A", "DEF", 100, available=freeze + timedelta(seconds=1))])
        factor, n = opportunity(prior, "TARGET", "DEF", "2025-04", freeze)
        self.assertEqual(n, 1)
        self.assertAlmostEqual(factor, expected)
        self.assertEqual(opportunity(prior, "TARGET", "NONE", "2025-04", freeze), (1, 0))

    def test_adjustment_changes_positive_shape_but_not_zero_loss(self):
        base = mixture([25, 30], [32, 33, 34])
        zero = scores(base, 0)
        adjusted = {**base, "components": [[rate * 1.1, p] for rate, p in base["components"]]}
        self.assertAlmostEqual(zero["log_loss"], scores(adjusted, 0, zero_mass=zero["p_zero"])["log_loss"])
        self.assertNotEqual(scores(base, 27, zero_mass=0)["log_loss"],
                            scores(adjusted, 27, zero_mass=0)["log_loss"])
