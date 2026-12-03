"""Prior snap chronology and explicit zero/absence controls."""

from datetime import datetime, timedelta, timezone
import unittest

from scripts.nfl_wr_te_role_entry_2025 import classify, entry_candidates


class RoleEntryTests(unittest.TestCase):
    def test_prior_snap_rule_ignores_same_week_and_future_and_respects_team(self):
        freeze = datetime(2025, 11, 20, tzinfo=timezone.utc)
        def old(team="BUF", days=12, week="2025-10", lag=0):
            return {"team_id": team, "kickoff": freeze - timedelta(days=days),
                    "available": freeze + timedelta(hours=lag), "week": week}
        history = {"add": [(old(), 20, "WR"), (old(days=1, week="2025-12"), 0, "WR")],
                   "moved": [(old(), 30, "TE"), (old("NYJ",days=7), 20, "TE")],
                   "stale": [(old(days=85), 60, "WR")],
                   "late": [(old(lag=1), 40, "WR")], "low": [(old(), 19, "WR")],
                   "ambiguous": [(old(), 30, "TE"), (old("NYJ"), 30, "TE")]}
        self.assertEqual(entry_candidates(history, {"team_id":"BUF","week":"2025-12"}, freeze), {"add"})

    def test_missing_target_is_not_zero(self):
        r = classify({"zero", "out", "no-target", "missing"}, {"zero": 0},
                     {"zero": 20, "out": 0, "no-target": 12})
        self.assertEqual(r["observed_played_zero_target"], 1)
        self.assertEqual(r["explicit_zero_offense_snaps"], 1)
        self.assertEqual(r["positive_snaps_without_target_observation"], 1)
        self.assertEqual(r["unmatched_participation_or_target"], 1)
