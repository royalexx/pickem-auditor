"""Deterministic Phase 1 QB pairing eligibility and leakage tests."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.nfl_qb_phase1_pairing import audit
from v2.contracts import ContractError


FREEZE = "2024-09-05T18:00:00Z"
DECISION = "2024-09-05T18:30:00Z"
KICKOFF = "2024-09-06T00:20:00Z"
FIT = "2024-09-05T12:00:00Z"


class QBPairingTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.archive = Path(directory.name)
        quote_bytes = b"synthetic full-game QB attempts threshold"
        feature_bytes = b"synthetic historical attempts feature"
        (self.archive / "quote").write_bytes(quote_bytes)
        (self.archive / "feature").write_bytes(feature_bytes)
        target = {"quote_id": "q1", "contract_id": "c1", "event_id": "2024_01_BAL_KC",
                  "sport": "NFL", "league": "NFL", "season": 2024, "team_id": "BAL",
                  "opponent_id": "KC", "player_id": "qb1", "stat_key": "pass attempts",
                  "period": "full", "line": 27.5, "quote_receipt_sha256": sha256(quote_bytes).hexdigest()}
        quote = {**target, "event_start_at": KICKOFF, "book": "research", "product_type": "test",
                 "quote_kind": "synthetic", "quote_at": "2024-09-05T17:00:00Z",
                 "settlement_policy": "strict_gt_lt_equal_push", "quote_archive_path": "quote"}
        source = {"source_id": "feature-r1", "content_sha256": sha256(feature_bytes).hexdigest(),
                  "archive_path": "feature", "source_uri": None, "source_kind": "archive_possession",
                  "first_available_at": FREEZE, "retrieved_at": FREEZE}
        self.data = {"schema": "nfl-qb-phase1-pairing-1", "baseline_model": "control",
                     "candidate_model": "candidate", "quotes": [quote], "forecasts": [],
                     "origins": [{"origin_id": "week1", "input_freeze_at": FREEZE,
                                  "decision_cutoff_at": DECISION, "quote_ids": ["q1"]}],
                     "settlements": [{"team_id": "BAL", "settlement": {
                         "event_id": target["event_id"], "player_id": "qb1", "stat_key": "pass attempts",
                         "period": "full", "status": "settled", "actual": 30,
                         "settled_at": "2024-09-06T04:00:00Z"}}],
                     "training": []}
        for model, digest in (("control", "a" * 64), ("candidate", "b" * 64)):
            snap = {**target, "forecast_id": model + "-1", "run_id": model + "-run",
                    "model_id": model, "model_version": "v1", "forecast_at": DECISION,
                    "input_freeze_at": FREEZE, "decision_cutoff_at": DECISION,
                    "model_training_cutoff_at": FIT, "model_artifact_sha256": digest,
                    "code_commit": "e" * 40, "sources": [deepcopy(source)],
                    "distribution": {"kind": "discrete", "masses": [[25, 0.5], [30, 0.5]]}}
            self.data["forecasts"].append({"origin_id": "week1", "snapshot": snap})
            self.data["training"].append({"model_artifact_sha256": digest, "labels": [
                {"event_id": "2023_18_BAL_PIT", "available_at": "2024-01-08T02:00:00Z"}]})

    def check(self):
        return audit(self.data, self.archive)

    def reason(self, code):
        result = self.check()
        self.assertEqual(result["all_contracts"], 1)
        self.assertEqual(result["eligible_contracts"], 0)
        self.assertIn(code, result["ledger"][0]["reasons"])

    def test_exact_pair_requires_no_refit_and_output_is_order_stable(self):
        result = self.check()
        self.assertEqual(result["eligible_contracts"], 1)
        self.assertEqual(result["ledger"][0]["contract_checked_forecast_ids"], ["control-1", "candidate-1"])
        self.assertFalse(result["pilot_approved"])
        self.data["forecasts"].reverse()
        self.data["training"].reverse()
        self.assertEqual(self.check(), result)

    def test_same_player_and_model_do_not_match_wrong_team_event_or_line(self):
        candidate = self.data["forecasts"][1]["snapshot"]
        for field, replacement in (("team_id", "KC"), ("event_id", "2024_02_BAL_LV"), ("line", 28.5)):
            with self.subTest(field=field):
                original = candidate[field]
                candidate[field] = replacement
                self.reason("candidate:forecast_quote_mismatch:" + field)
                candidate[field] = original

    def test_same_contract_cannot_match_different_split_or_cutoff(self):
        row = self.data["forecasts"][1]
        row["origin_id"] = "week2"
        self.reason("candidate:forecast_split_mismatch")
        row["origin_id"] = "week1"
        row["snapshot"]["decision_cutoff_at"] = "2024-09-05T18:29:59Z"
        self.reason("candidate:forecast_origin_clock_mismatch")

    def test_future_retrieval_is_excluded_even_if_original_bytes_match(self):
        row = self.data["forecasts"][1]["snapshot"]["sources"][0]
        row["first_available_at"] = row["retrieved_at"] = "2024-09-05T18:00:01Z"
        self.reason("candidate:future_source_retrieval")

    def test_same_fold_training_and_label_availability_are_rejected(self):
        label = self.data["training"][1]["labels"][0]
        label["event_id"] = "2024_01_BAL_KC"
        self.reason("candidate:same_origin_event_in_training")
        label["event_id"] = "2023_18_BAL_PIT"
        label["available_at"] = "2024-09-05T12:00:01Z"
        self.reason("candidate:training_label_available_after_model_cutoff")

    def test_missing_model_and_wrong_team_settlement_remain_in_denominator(self):
        self.data["forecasts"].pop()
        self.data["settlements"][0]["team_id"] = "KC"
        self.reason("candidate:missing_forecast")
        self.reason("settlement_team_mismatch")

    def test_changed_feature_bytes_and_missing_outcome_both_remain_visible(self):
        (self.archive / "feature").write_bytes(b"replacement")
        self.data["settlements"].clear()
        self.reason("original_source_bytes_digest_mismatch")
        self.reason("missing_settlement")

    def test_event_cannot_be_split_across_two_origins(self):
        second = {**self.data["quotes"][0], "quote_id": "q2", "contract_id": "c2"}
        self.data["quotes"].append(second)
        self.data["origins"].append({**self.data["origins"][0], "origin_id": "week2", "quote_ids": ["q2"]})
        with self.assertRaisesRegex(ContractError, "event_split_or_kickoff_conflict"):
            self.check()

    def test_exact_integer_line_push_stays_out_of_binary_comparison(self):
        self.data["quotes"][0]["line"] = 30
        for row in self.data["forecasts"]:
            row["snapshot"]["line"] = 30
        self.reason("push")

    def test_all_push_model_has_no_binary_comparator_probability(self):
        self.data["quotes"][0]["line"] = 25
        for row in self.data["forecasts"]:
            row["snapshot"]["line"] = 25
        self.data["forecasts"][0]["snapshot"]["distribution"]["masses"] = [[25, 1.0]]
        self.reason("control:nonpush_probability_unavailable")


if __name__ == "__main__":
    unittest.main()
