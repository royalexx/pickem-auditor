"""Deterministic NFL QB snap evidence tests without provider or job calls."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest

import test_nfl_qb_phase1_pairing as pairing
from scripts.nfl_qb_snap_oracle import audit
from v2.contracts import ContractError, parse_snapshot


class QBSnapOracleTests(unittest.TestCase):
    def setUp(self):
        fixture = pairing.QBPairingTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.root = fixture.archive
        self.phase1 = fixture.data
        # A workload measurement can exist without a paired binary settlement.
        self.phase1["forecasts"].pop(0)
        self.phase1["settlements"].clear()
        self.bundle = {"schema": "nfl-qb-snap-diagnostic-1", "phase1": self.phase1,
                       "pregame": [], "postgame": []}
        self.forecast = self.phase1["forecasts"][0]["snapshot"]
        self.identity = {key: self.forecast[key] for key in ("event_id", "team_id", "player_id")}
        self.projection()
        self.oracle()

    def receipt(self, filename, doc, observation):
        raw = json.dumps(doc, sort_keys=True).encode()
        (self.root / filename).write_bytes(raw)
        return {"archive_path": filename, "sha256": sha256(raw).hexdigest(), "retrieved_at": observation}

    def projection(self, expected=50, forecast=None, **changes):
        f = forecast or self.forecast
        fid = f["forecast_id"]
        doc = {"schema": "nfl-qb-snaps-producer-1", "forecast_id": fid,
               "snapshot_sha256": parse_snapshot(f).snapshot_sha256, "expected_offensive_snaps": expected}
        doc.update(changes)
        receipt = self.receipt("snap-" + fid, doc, "2024-09-05T18:30:01Z")
        self.bundle["pregame"] = [row for row in self.bundle["pregame"] if row["forecast_id"] != fid]
        self.bundle["pregame"].append({"forecast_id": fid, **receipt})

    def oracle(self, actual=60, **changes):
        doc = {"schema": "nfl-qb-snaps-final-oracle-1", **self.identity,
               "event_start_at": pairing.KICKOFF, "final_at": "2024-09-06T03:35:00Z",
               "offensive_snaps": actual}
        doc.update(changes)
        receipt = self.receipt("qb-oracle", doc, "2024-09-06T04:00:00Z")
        self.bundle["postgame"] = [{**self.identity, **receipt}]

    def second_contract(self, same_player=True):
        update = {"quote_id": "q2", "contract_id": "c2", "line": 29.5}
        if not same_player:
            update["player_id"] = "qb2"
        self.phase1["quotes"].append({**self.phase1["quotes"][0], **update})
        self.phase1["origins"][0]["quote_ids"].append("q2")
        second = {**deepcopy(self.forecast), **update, "forecast_id": "candidate-2"}
        self.phase1["forecasts"].append({"origin_id": "week1", "snapshot": second})
        return second

    def check(self):
        return audit(self.bundle, self.root)

    def test_two_lines_measure_one_qb_game_and_confirm_error(self):
        self.projection(forecast=self.second_contract())
        result = self.check()
        self.assertEqual((result["registered_quotes"], result["eligible_qb_games"], result["measured_qb_games"]),
                         (2, 1, 1))
        self.assertEqual(len(result["ledger"][0]["projections"]), 2)
        self.assertEqual(result["mean_signed_error"], -10)
        self.assertEqual(result["mean_absolute_error"], 10)
        self.assertEqual(result["mean_squared_error"], 100)
        self.assertFalse(result["pilot_approved"])

    def test_missing_qb_remains_in_denominator_and_explicit_zero_is_measured(self):
        self.second_contract(same_player=False)
        self.oracle(actual=0)
        result = self.check()
        self.assertEqual(result["measured_qb_games"], 1)
        self.assertEqual(result["unmeasured_qb_games"], 1)
        self.assertEqual(result["mean_signed_error"], 50)
        absent = result["ledger"][1]
        self.assertIsNone(absent["oracle_offensive_snaps"])
        self.assertEqual(absent["oracle_status"], "oracle_receipt_missing")
        self.assertEqual(absent["projection_exclusions"]["q2"], "snap_projection_receipt_missing")

    def test_conflicting_lines_do_not_choose_the_lower_error_forecast(self):
        self.projection(expected=60, forecast=self.second_contract())
        result = self.check()
        self.assertEqual(result["pregame_counts"], {"conflicting_projections": 1})
        self.assertEqual(result["measured_qb_games"], 0)
        self.assertIsNone(result["mean_squared_error"])

    def test_postgame_possession_or_embedded_actual_cannot_be_projection(self):
        self.bundle["pregame"][0]["retrieved_at"] = "2024-09-06T04:00:00Z"
        row = self.check()["ledger"][0]
        self.assertIn("snap_projection_not_possessed_pregame", row["projection_exclusions"]["q1"])
        self.projection(actual_offensive_snaps=60)
        result = self.check()
        self.assertEqual(result["oracle_counts"], {"available": 1})
        self.assertEqual(result["measured_qb_games"], 0)
        self.assertIn("unexpected_archive_schema_or_fields", result["ledger"][0]["projection_exclusions"]["q1"])

    def test_oracle_must_match_team_and_arrive_after_final(self):
        self.oracle(team_id="KC")
        self.assertEqual(self.check()["oracle_counts"], {"oracle_qb_event_team_player_or_kickoff_mismatch": 1})
        self.oracle(final_at="2024-09-06T04:00:01Z")
        self.assertEqual(self.check()["oracle_counts"], {"oracle_not_observed_after_final": 1})

    def test_realized_snaps_change_error_without_changing_pregame_ledger(self):
        first = self.check()["ledger"][0]
        self.oracle(actual=20)
        changed = self.check()["ledger"][0]
        for field in ("expected_offensive_snaps", "projections", "projection_exclusions", "pregame_status"):
            self.assertEqual(first[field], changed[field])
        self.assertEqual(first["signed_error"], -10)
        self.assertEqual(changed["signed_error"], 30)

    def test_expected_and_actual_null_are_separate_missing_categories(self):
        self.projection(expected=None)
        self.oracle(actual=None)
        row = self.check()["ledger"][0]
        self.assertEqual(row["projection_exclusions"]["q1"], "snap_projection_unmeasured")
        self.assertEqual(row["oracle_status"], "oracle_offensive_snaps_unmeasured")
        self.assertNotIn("signed_error", row)

    def test_hash_or_snapshot_mutations_fail_even_if_values_look_identical(self):
        self.projection(snapshot_sha256="0" * 64)
        row = self.check()["ledger"][0]
        self.assertEqual(row["projection_exclusions"]["q1"], "snap_projection_snapshot_mismatch")
        self.projection()
        path = self.root / "qb-oracle"
        path.write_bytes(path.read_bytes() + b"\n")
        self.assertEqual(self.check()["oracle_counts"], {"factor_source_hash_mismatch": 1})

    def test_oracle_cannot_introduce_unregistered_player(self):
        self.bundle["postgame"][0]["player_id"] = "qb999"
        with self.assertRaisesRegex(ContractError, "oracle_outside_registered_qb_universe"):
            self.check()


if __name__ == "__main__":
    unittest.main()
