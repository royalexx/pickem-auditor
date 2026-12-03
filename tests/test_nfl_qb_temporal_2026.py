"""Deterministic controls for the locked temporal acceptance decision."""

import unittest

from scripts.nfl_qb_temporal_2026 import gates


def cohort(n, observed, volume, hurdle):
    return {"scored": n, "observed_zero_rate": observed, "volume": volume, "hurdle": hurdle}


class TemporalGateTests(unittest.TestCase):
    def test_thresholds_apply_even_when_global_scores_improve(self):
        volume = {"crps": 8, "log_loss": 5, "zero_brier": .20, "p_zero": .01,
                  "central_80_width": 25, "central_80_covered": .76}
        hurdle = {"crps": 7, "log_loss": 4, "zero_brier": .15, "p_zero": .12,
                  "central_80_width": 30, "central_80_covered": .80}
        report = {"all": cohort(51, .14, volume, hurdle),
                  "by_continuity": {"uncertain": cohort(10, .15, volume, hurdle)}}
        self.assertTrue(gates(report)["advance_for_shadow_evaluation"])
        report["by_continuity"]["uncertain"] = cohort(5, .20, volume, dict(hurdle, crps=9, p_zero=.35))
        report["all"]["hurdle"] = dict(hurdle, central_80_width=33)
        self.assertEqual({k for k,v in gates(report)["checks"].items() if not v},
                         {"uncertain_sample_at_least_10", "uncertain_crps_not_higher",
                          "uncertain_zero_gap_at_most_10pp", "width_increase_at_most_6"})
