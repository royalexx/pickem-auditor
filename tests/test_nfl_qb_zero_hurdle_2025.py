"""Leakage and normalization controls for the presumed-starter hurdle."""

import math
import unittest

from scripts.nfl_qb_starter_volume import mixture, scores
from scripts.nfl_qb_zero_hurdle_2025 import participation, zero_forecasts


class ZeroHurdleTests(unittest.TestCase):
    def test_hurdle_preserves_positive_shape_and_normalizes(self):
        distribution = mixture([10, 15])
        p_zero = .2
        self.assertAlmostEqual(scores(distribution, 0, zero_mass=p_zero)["log_loss"], -math.log(p_zero))
        positive = [scores(distribution, n, zero_mass=p_zero)["log_loss"] for n in range(1, 90)]
        self.assertAlmostEqual(sum(math.exp(-loss) for loss in positive), 1 - p_zero)
        a, b = (scores(distribution, n)["log_loss"] for n in (5, 10))
        c, d = (scores(distribution, n, zero_mass=p_zero)["log_loss"] for n in (5, 10))
        self.assertAlmostEqual(a-b, c-d)

    def test_future_and_missing_labels_do_not_enter_hurdle(self):
        rows = [{"kickoff_at": "2025-09-07T20:00:00Z", "freeze_at": "2025-09-07T19:00:00Z",
                 "continuity": "stable", "actual": 20},
                {"kickoff_at": "2025-09-09T20:59:00Z", "freeze_at": "2025-09-09T19:59:00Z",
                 "continuity": "uncertain", "actual": 0},
                {"kickoff_at": "2025-09-09T21:00:00Z", "freeze_at": "2025-09-09T20:00:00Z",
                 "continuity": "uncertain"}]
        first = list(zero_forecasts(rows))
        self.assertEqual(first[1], (1, .5, 0, 0))
        self.assertEqual(first[2], (2, .25, 0, 1))
        rows[1]["actual"] = 30
        self.assertEqual(list(zero_forecasts(rows)), first)

    def test_missing_is_distinct_from_observed_zero_and_relief(self):
        row = {"snap_status": "unmatched", "actual_start_status": "did_not_start"}
        self.assertEqual(participation(row), "missing_attempt_outcome")
        row["actual"] = 0
        self.assertEqual(participation(row), "unmatched_snaps_zero_attempts")
        row["snap_status"] = "explicit_zero_offense_snaps"
        self.assertEqual(participation(row), "explicit_zero_offense_snaps")
        row["snap_status"] = "positive_offense_snaps"
        self.assertEqual(participation(row), "nonstarter_relief_zero_attempts")
