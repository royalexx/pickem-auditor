"""Starter and chronological volume checks through the offline CLI."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.nfl_qb_starter_volume import evaluate, forecast, mixture, scores


class QBVolumeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.bundle = {"schema": "nfl-qb-starter-volume-1", "baseline_cutoff_at": "2024-09-01T00:00:00Z",
                       "starter_receipts": [], "history": [], "targets": []}
        self.outcomes = []
        for i, attempts in enumerate((22, 24, 25, 23)):
            self.history(f"prior{i}", "OLD", "qb", f"2024-08-{10+i:02d}", attempts)
        for i, attempts in enumerate((36, 39, 42)):
            self.history(f"team{i}", "NEW", "other", f"2024-08-{20+i:02d}", attempts)
        for i in range(6):
            kickoff = datetime(2024, 9, 8, 20, tzinfo=timezone.utc) + timedelta(weeks=i)
            game = f"expected{i}"
            target = {"event_id": game, "team_id": "NEW", "player_id": "qb", "week": f"2024-{i+1:02d}",
                      "kickoff_at": kickoff.isoformat(), "freeze_at": (kickoff-timedelta(hours=1)).isoformat()}
            self.bundle["targets"].append(target)
            original = {"schema": "nfl-qb-original-starter-1", "status": "confirmed_starter",
                        "is_postgame": False, "event_id": game, "team_id": "NEW", "player_id": "qb"}
            raw = json.dumps(original).encode()
            (self.root / game).write_bytes(raw)
            self.bundle["starter_receipts"].append({"event_id": game, "team_id": "NEW",
                "archive_path": game, "sha256": sha256(raw).hexdigest(), "retrieved_at": target["freeze_at"]})
            self.outcomes.append({"event_id": game, "team_id": "NEW", "player_id": "qb",
                                  "available_at": (kickoff+timedelta(hours=4)).isoformat(), "pass_attempts": 37+i})

    def history(self, event, team, player, day, attempts):
        self.bundle["history"].append({"event_id": event, "team_id": team, "player_id": player,
                                      "started": True, "pass_attempts": attempts,
                                      "kickoff_at": day+"T18:00:00Z", "available_at": day+"T23:00:00Z"})

    def test_exact_starter_leakage_cutoffs_and_freeze(self):
        self.history("expected0", "NEW", "qb", "2024-08-31", 100)
        self.history("future", "NEW", "qb", "2024-10-12", 99)
        self.bundle["history"][-2]["available_at"] = "2025-01-01T00:00:00Z"
        rows = forecast(self.bundle, self.root)
        self.assertEqual(rows[0]["status"], "paired_forecast")
        self.assertEqual(rows[0]["team_history_event_ids"], ["team0", "team1", "team2"])
        self.assertEqual(rows[0]["baseline"], rows[-1]["baseline"])
        self.assertNotEqual(rows[0]["challenger"], rows[-1]["challenger"])
        self.assertAlmostEqual(sum(w for _, w in rows[0]["challenger"]["components"]), 1)

    def test_absent_and_nonstarter_candidates_preserve_coverage(self):
        self.bundle["starter_receipts"].pop()
        backup = {**self.bundle["targets"][0], "player_id": "backup"}
        self.bundle["targets"].append(backup)
        self.outcomes[1]["pass_attempts"] = None
        report = evaluate(forecast(self.bundle, self.root), self.outcomes)["all"]
        self.assertEqual(report["candidates"], 7)
        self.assertEqual(report["paired_scored"], 4)
        self.assertEqual(report["forecast_status"]["not_confirmed_starter"], 1)
        self.assertEqual(report["forecast_status"]["missing_starter_evidence"], 1)

    def test_wrong_receipt_clock_and_missing_team_feature(self):
        self.bundle["starter_receipts"][0]["retrieved_at"] = self.bundle["targets"][0]["kickoff_at"]
        self.bundle["history"].pop()
        rows = forecast(self.bundle, self.root)
        self.assertEqual(rows[0]["status"], "invalid_starter_evidence")
        self.assertEqual(rows[1]["status"], "insufficient_available_team_starts")
        self.assertNotIn("challenger", rows[1])

    def test_scoring_analytic_poisson_log_loss(self):
        result = scores(mixture([0]), 0)
        self.assertAlmostEqual(result["log_loss"], 0.5)
        self.assertAlmostEqual(result["bias"], 0.5)
        pmf = [math.exp(-0.5) * 0.5 ** k / math.factorial(k) for k in range(20)]
        expected = 0.5 - 0.5 * sum(abs(i - j) * a * b
                                  for i, a in enumerate(pmf) for j, b in enumerate(pmf))
        self.assertAlmostEqual(result["crps"], expected)

    def test_cli_inference_and_matched_scores(self):
        path = self.root / "bundle"
        outcomes = self.root / "actuals"
        path.write_text(json.dumps(self.bundle))
        outcomes.write_text(json.dumps(self.outcomes))
        cmd = [sys.executable, "-m", "scripts.nfl_qb_starter_volume", str(path), str(self.root)]
        inferred = json.loads(subprocess.check_output(cmd))["ledger"]
        result = json.loads(subprocess.check_output(cmd + ["--outcomes", str(outcomes)]))
        report = result["scoring"]
        self.assertEqual([r["challenger"] for r in inferred], [r["challenger"] for r in result["ledger"]])
        self.assertEqual(report["all"]["paired_scored"], 6)
        self.assertEqual(len(report["by_week"]), 6)
        self.assertEqual(report["week_cluster_delta_95"]["crps"]["clusters"], 6)
        self.assertLess(report["all"]["crps"]["paired_delta"], 0)


if __name__ == "__main__":
    unittest.main()
