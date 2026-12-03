"""Independent read-only checks of the frozen Phase 7 WS2 minutes receipt."""

from collections import Counter
import csv
from datetime import date
import gzip
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import unittest


RESULTS = Path(__file__).resolve().parents[1] / "research/nba_ws2/results"
ARCHIVE_SHA256 = "0bec8ff5b547e1feead4428c501790bd74e81db7f241cdb9691a1be9e9264541"
REPORT_SHA256 = "0c35d53a1c7b82477b3cb47e15153ec64ecc5dd4894a27ba04e64e1c266d4a2d"
MODELS = ("M0", "M1", "M2")


class FrozenMinutesAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        archive = RESULTS / "matched_predictions.csv.gz"
        report_bytes = (RESULTS / "report.json").read_bytes()
        cls.hashes = (sha256(archive.read_bytes()).hexdigest(),
                      sha256(report_bytes).hexdigest())
        cls.report = json.loads(report_bytes)
        with gzip.open(archive, "rt", newline="") as source:
            cls.rows = list(csv.DictReader(source))

    def test_frozen_heldout_game_and_appearance_denominators(self):
        self.assertEqual(self.hashes, (ARCHIVE_SHA256, REPORT_SHA256))
        games = {}
        appearances = set()
        train_end, start, end = (date.fromisoformat(self.report[field])
                                 for field in ("train_end", "test_start", "test_end"))
        self.assertLess(train_end, start)
        for row in self.rows:
            day = date.fromisoformat(row["game_date"])
            previous = date.fromisoformat(row["last_observation_date"])
            self.assertTrue(start <= day <= end, row["game_id"])
            self.assertLess(previous, day, row["game_id"])
            self.assertEqual(games.setdefault(row["game_id"], day), day)
            appearance = (row["game_id"], row["player_id"])
            self.assertNotIn(appearance, appearances)
            appearances.add(appearance)
        self.assertEqual((len(appearances), len(games), len(set(games.values()))),
                         (25_641, 1_231, 164))

    def test_rebuild_coverage_from_archived_interval_endpoints(self):
        overall = {model: Counter() for model in MODELS}
        low_minutes = {model: Counter() for model in MODELS}
        for row in self.rows:
            actual = float(row["workload"])
            self.assertTrue(isfinite(actual) and actual > 0)
            for model in MODELS:
                lower = float(row[f"{model}_q05"])
                upper = float(row[f"{model}_q95"])
                self.assertTrue(isfinite(lower) and isfinite(upper) and 0 <= lower <= upper)
                region = "below" if actual < lower else "above" if actual > upper else "inside"
                self.assertEqual(int(region == "inside"), float(row[f"{model}_cover90"]))
                overall[model][region] += 1
                if actual <= 5:
                    low_minutes[model][region] += 1

        self.assertEqual({model: counts["inside"] for model, counts in overall.items()},
                         {"M0": 23_226, "M1": 22_812, "M2": 22_868})
        self.assertEqual(low_minutes, {
            "M0": Counter(inside=1739, below=397, above=18),
            "M1": Counter(inside=1665, below=489),
            "M2": Counter(inside=1558, below=586, above=10),
        })
