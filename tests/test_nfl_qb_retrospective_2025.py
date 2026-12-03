"""Prior-only selection and zero calibration controls for the locked replay."""

from datetime import datetime, timedelta, timezone
import unittest

from scripts.nfl_qb_retrospective_2025 import calibration, locked_targets


class QBRetrospectiveTests(unittest.TestCase):
    def test_selection_ignores_current_starter_and_uses_latest_available_team_game(self):
        kickoff = datetime(2025, 9, 8, 18, tzinfo=timezone.utc)
        games = []
        for i, hours in enumerate((150, 24, 0)):
            at = kickoff - timedelta(hours=hours)
            games.append({"event_id": f"event{i}", "team_id": "BUF", "player_id": f"qb{i}",
                          "kickoff": at, "available": at + timedelta(hours=48), "coach": "x",
                          "season": 2025, "week": f"2025-0{i+1}"})
        targets, sources, _ = locked_targets(games)
        self.assertEqual((targets[-1]["player_id"], sources[-1]["prior_event_id"]), ("qb0", "event0"))
        games[-1]["player_id"] = "replacement"
        self.assertEqual(locked_targets(games)[0], targets)

    def test_calibration_counts_zero_and_excludes_unpaired(self):
        a = {"p_zero": .25, "log_loss": 2, "central_80_covered": False}
        b = {"p_zero": .5, "log_loss": 1, "central_80_covered": True}
        result = calibration([{"actual": 0, "scores": {"baseline": a, "challenger": b}},
                              {"actual": 0}])
        self.assertEqual(result["observed_zero_count"], 1)
        self.assertEqual(result["baseline"]["zero_brier"], .5625)
        self.assertEqual(result["challenger"]["zero_actual_log_loss"], 1)
