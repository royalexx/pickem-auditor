"""Fixture-only Phase 7 goalie starter and coupled count checks."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from research.nhl_goalie_phase7.conformance import SCHEMA, check_frozen_scenarios
from scripts.c03_context_cohorts import archive_response, canonical, SCHEMA_CLAIM


class GoalieConformanceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.packet = {
            "schema": SCHEMA, "source_class": "synthetic_fixture",
            "event_id": "fixture-event", "team_id": "TST", "player_id": "fixture-goalie",
            "count_scope": "on_ice_goalie_only_excludes_empty_net",
            "conditioning": "conditional_on_starting",
            "model_cutoff_at": "2026-01-01T00:00:00Z",
            "input_freeze_at": "2026-01-02T18:00:00Z",
            "generated_at": "2026-01-02T18:05:00Z", "event_start_at": "2026-01-02T19:00:00Z",
            "source_receipts": [], "source_claims": [],
            "scenarios": [
                {"game_seconds": 3600, "goalie_seconds": 3600,
                 "goalie_shots_against": 31, "saves": 29, "goals_against": 2},
                {"game_seconds": 3900, "goalie_seconds": 1750,
                 "goalie_shots_against": 18, "saves": 15, "goals_against": 3},
                {"game_seconds": 3600, "goalie_seconds": 10,
                 "goalie_shots_against": 0, "saves": 0, "goals_against": 0},
            ],
        }
        self.add_claim("roster_membership", "member")
        self.add_claim("named_nhl_starting_goalie", "starter")

    def add_claim(self, kind, value, player="fixture-goalie", received="2026-01-02T17:45:00Z"):
        identity = {"event_id": "fixture-event", "team_id": "TST", "player_id": player}
        receipt = archive_response(
            canonical({**identity, "status": value}), archive_root=self.root,
            source_url="https://api-web.nhle.com/v1/fixture",
            observed_at=received, received_at=received, source_id=kind,
            source_namespace="nhl_official", http_status=200,
        )
        self.packet["source_receipts"].append(receipt)
        self.packet["source_claims"].append({
            **identity, "schema": SCHEMA_CLAIM, "kind": kind, "value": value,
            "source_id": kind, "event_id_path": "/event_id", "team_id_path": "/team_id",
            "player_id_path": "/player_id", "value_path": "/status",
        })

    def check(self, packet=None, digest=None):
        raw = canonical(self.packet if packet is None else packet)
        return check_frozen_scenarios(
            raw, expected_sha256=digest or sha256(raw).hexdigest(), source_root=self.root,
        )

    def test_coupled_draws_include_short_starter_exposure_and_played_zero(self):
        result = self.check()
        self.assertEqual(result["status"], "FIXTURE_CONFORMS")
        self.assertEqual(result["scenario_count"], 3)
        self.assertEqual(result["conditioning"], "conditional_on_starting")
        self.assertIsNone(result["start_probability"])
        self.assertTrue(result["research_only"])
        self.assertEqual(self.check(), result)

    def test_missing_start_claim_does_not_use_roster_as_starter_evidence(self):
        self.packet["source_claims"].pop()
        self.assertEqual(self.check()["reason"], "NHL_STARTING_GOALIE_UNVERIFIED")

    def test_duplicate_start_claim_is_rejected(self):
        self.packet["source_claims"].append(deepcopy(self.packet["source_claims"][-1]))
        self.assertEqual(self.check()["reason"], "GOALIE_FIXTURE_CLAIM_SET_INVALID")

    def test_wrong_player_or_late_claim_is_rejected(self):
        for fields, reason in (({"player": "different-goalie"}, "NHL_GOALIE_IDENTITY_MISMATCH"),
                               ({"received": "2026-01-02T18:00:01Z"}, "SOURCE_AFTER_CUTOFF")):
            with self.subTest(fields=fields):
                self.packet["source_claims"] = self.packet["source_claims"][:1]
                self.packet["source_receipts"] = self.packet["source_receipts"][:1]
                self.add_claim("named_nhl_starting_goalie", "starter", **fields)
                self.assertEqual(self.check()["reason"], reason)

    def test_source_or_packet_tampering_fails_closed(self):
        self.assertEqual(self.check(digest="0" * 64)["reason"], "SCENARIO_DIGEST_MISMATCH")
        receipt = self.packet["source_receipts"][-1]
        (self.root / receipt["archive_path"]).write_bytes(b"{}")
        self.assertEqual(self.check()["reason"], "SOURCE_DIGEST_MISMATCH")

    def test_actual_and_after_freeze_fields_are_rejected(self):
        cases = (
            ({"source_class": "original"}, "ORIGINAL_SCENARIOS_NOT_ADMITTED"),
            ({"generated_at": self.packet["event_start_at"]}, "SCENARIO_AFTER_PUCK_DROP"),
            ({"model_cutoff_at": self.packet["generated_at"]}, "SCENARIO_TIME_ORDER"),
            ({"generated_at": "2026-01-02T17:59:59Z"}, "SCENARIO_TIME_ORDER"),
        )
        for change, reason in cases:
            with self.subTest(change=change):
                self.assertEqual(self.check({**self.packet, **change})["reason"], reason)
        self.packet["scenarios"][0]["target_actual_saves"] = 29
        self.assertEqual(self.check()["reason"], "SCENARIO_DRAW_FIELDS_INVALID")

    def test_exposure_and_count_invariants(self):
        for change, reason in (
            ({"goalie_seconds": 0}, "GOALIE_EXPOSURE_INVALID"),
            ({"goalie_seconds": 3601}, "GOALIE_EXPOSURE_INVALID"),
            ({"saves": 32}, "GOALIE_SHOT_ACCOUNTING_MISMATCH"),
            ({"goals_against": 1}, "GOALIE_SHOT_ACCOUNTING_MISMATCH"),
            ({"saves": True}, "GOALIE_COUNT_INVALID"),
        ):
            with self.subTest(change=change):
                packet = deepcopy(self.packet)
                packet["scenarios"][0].update(change)
                self.assertEqual(self.check(packet)["reason"], reason)


if __name__ == "__main__":
    unittest.main()
