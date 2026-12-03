"""Synthetic byte-pinned fixtures for the NFL QB evidence check."""

from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import nfl_qb_phase15_evidence as audit


class QBEvidenceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.oracle_path = self.root / "oracle_2024.json"
        self.receipt_path = self.root / "qb_receipt.json"
        self.frozen, self.revealed, self.oracle = {}, {}, {}
        for week in range(1, 19):
            self.make_week(week)

    def make_week(self, week):
        game = f"2024_{week:02d}_NE_BUF"
        asof = (date(2024, 9, 5) + timedelta(weeks=week - 1)).isoformat()
        input_rows = (("Q1", 4.5, 0.3, 6), ("Q2", 3.5, 0.4, None),
                      ("Q3", 4, 0.2, 4), ("Q4", 2.5, None, 2))
        predictions, outcomes, oracle_players = [], [], []
        for player, line, control, actual in input_rows:
            prediction = {"game_id": game, "team": "BUF", "player_id": player,
                          "market": "pass attempts", "research_line": line, "simulated_mean": 4,
                          "team_xgb_pass_mean": 8, audit.CHALLENGER: 0.6, audit.CONTROL: control}
            predictions.append(prediction)
            outcomes.append({**prediction, "graded": actual is not None, "actual_stat": actual})
            if actual is not None:
                oracle_players.append({"game_id": game, "team": "BUF", "player_id": player,
                                       "stat": "pass attempts", "value": actual, "game_date": asof})
        self.frozen[week] = {"week": week, "latest_revealed_week": week - 1,
                             "training_label_week_limit": week - 1,
                             "stage": "before_week_outcomes", "forecast_asof": asof,
                             "future_2024_week_data_accessed_by_forecaster": False,
                             "research_only": True, "models_input_sha": {"fixture": "synthetic"},
                             "predictions": predictions}
        self.revealed[week] = {"week": week, "actuals_revealed_after_sha_lock": True,
                               "full_research_rows": outcomes}
        self.oracle[str(week)] = {"players": oracle_players,
                                  "team_games": [{"game_id": game, "team": "BUF", "pass_attempts": 10}]}

    def write(self, path, document):
        path.parent.mkdir(exist_ok=True)
        data = json.dumps(document, sort_keys=True).encode()
        path.write_bytes(data)
        return sha256(data).hexdigest()

    def create_archive(self):
        weeks = {}
        for week, frozen in self.frozen.items():
            name = f"week_{week:02d}.json"
            frozen_sha = self.write(self.root / "FROZEN" / name, frozen)
            revealed = {**self.revealed[week], "frozen_sha": frozen_sha}
            revealed_sha = self.write(self.root / "REVEALED" / name, revealed)
            weeks[str(week)] = {"frozen_sha256": frozen_sha, "revealed_sha256": revealed_sha}
        oracle = {"weeks": self.oracle, "created_only_after_week1_frozen_sha": weeks["1"]["frozen_sha256"]}
        oracle_sha = self.write(self.oracle_path, oracle)
        receipt = {"n": 54, "games": 18, "weeks": 18, "excluded": {"not_graded": 18},
                   "mean_shapley_error_reduction": {"team_volume": -0.38 / 3,
                                                    "qb_allocation_share": 8.38 / 3},
                   "source_hashes": {"oracle_sha256": oracle_sha, "weeks": weeks}}
        return self.write(self.receipt_path, receipt)

    def check(self, receipt_sha=None):
        return audit.audit(self.root, self.oracle_path, self.receipt_path,
                           receipt_sha or self.create_archive())

    def test_reconciles_all_frozen_rows_and_paired_control_denominators(self):
        result = self.check()
        self.assertEqual(result["status"], "HISTORICAL_DATE_LEVEL_REPLAY_MATCH")
        self.assertEqual(result["frozen_qb_rows"], 72)
        self.assertEqual(result["cohort"]["not_graded"], 18)
        self.assertEqual(result["matched_phase1_control"], "UNAVAILABLE_IN_THIS_ARCHIVE")
        raw = result["synthetic_same_line_control"]
        self.assertEqual(raw["counts"], {"nonpush_matched": 18, "push": 18, "missing_control": 18})
        self.assertAlmostEqual(raw["scores"][audit.CONTROL]["brier"], 0.49)
        self.assertAlmostEqual(raw["scores"][audit.CHALLENGER]["brier"], 0.16)

    def test_frozen_without_reveal_stays_in_universe(self):
        self.revealed[3]["full_research_rows"].pop(1)
        result = self.check()
        self.assertEqual(result["status"], "HISTORICAL_REPLAY_MISMATCH")
        self.assertEqual(result["cohort"]["missing_reveal"], 1)
        self.assertEqual(result["cohort"]["not_graded"], 17)
        self.assertEqual(result["frozen_qb_rows"], 72)

    def test_wrong_team_oracle_cannot_grade_player(self):
        self.oracle["3"]["players"][0]["team"] = "NE"
        with self.assertRaisesRegex(ValueError, "no exact oracle player outcome"):
            self.check()

    def test_duplicate_reveal_is_not_silently_deduplicated(self):
        self.revealed[3]["full_research_rows"].append(deepcopy(self.revealed[3]["full_research_rows"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate revealed QB"):
            self.check()

    def test_frozen_control_cannot_change_in_reveal(self):
        self.revealed[3]["full_research_rows"][0][audit.CONTROL] = 0.9
        with self.assertRaisesRegex(ValueError, "frozen p_over_static_player changed"):
            self.check()

    def test_timing_rejects_same_week_training_and_already_played_game(self):
        self.frozen[3]["training_label_week_limit"] = 3
        with self.assertRaisesRegex(ValueError, "invalid chronological lock"):
            self.check()
        self.frozen[3]["training_label_week_limit"] = 2
        self.oracle["3"]["players"][0]["game_date"] = "2024-09-01"
        with self.assertRaisesRegex(ValueError, "dated oracle player outcome"):
            self.check()

    def test_external_hashes_detect_reformatted_receipt_and_source(self):
        SHA = self.create_archive()
        raw = self.receipt_path.read_bytes()
        self.receipt_path.write_bytes(raw + b"\n")
        with self.assertRaisesRegex(ValueError, "archive SHA-256 mismatch.*qb_receipt"):
            self.check(SHA)
        self.receipt_path.write_bytes(raw)
        raw_path = self.root / "REVEALED" / "week_03.json"
        raw_path.write_bytes(raw_path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "archive SHA-256 mismatch.*week_03"):
            self.check(SHA)


if __name__ == "__main__":
    unittest.main()
