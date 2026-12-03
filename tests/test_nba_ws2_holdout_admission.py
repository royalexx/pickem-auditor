"""Synthetic receipt controls for the read-only Phase 7 holdout reader."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from research.nba_ws2.holdout_admission import audit_packet


class HoldoutAdmissionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "objects").mkdir()
        (self.root / "sources").mkdir()
        self.game = {"game_id": "fixture:game:1", "identity_namespace": "fixture",
                     "team_ids": ["home", "away"], "event_start_at": "2025-02-06T00:00:00Z"}
        self.entry = {"game_id": self.game["game_id"],
                      "input_freeze_at": "2025-02-05T23:00:00Z",
                      "forecast_at": "2025-02-05T23:01:00Z"}
        self.registration = {"model_training_cutoff_at": "2025-01-31T00:00:00Z",
                             "registered_at": "2025-02-03T00:00:00Z",
                             "results_as_of": "2025-02-06T05:00:00Z", "games": [self.game]}
        self.roster = {**self.game, "source_sha256": self.source(b"synthetic roster"),
                       "available_at": "2025-02-05T21:00:00Z", "collected_at": "2025-02-05T22:00:00Z",
                       "players": [
                           {"team_id": "home", "player_id": "1", "availability": "confirmed_active"},
                           {"team_id": "away", "player_id": "2", "availability": "unverified"},
                       ]}
        self.first = {**self.game, "revision": 1, "supersedes_sha256": None, "status": "FINAL",
                      "event_end_at": "2025-02-06T02:30:00Z", "available_at": "2025-02-06T03:00:00Z",
                      "collected_at": "2025-02-06T03:05:00Z", "period_source": "official_periods",
                      "periods": [{"number": k, "length_seconds": 720 if k <= 4 else 300}
                                  for k in range(1, 6)]}
        source = self.first["source_sha256"] = self.source(b"synthetic official final v1")
        self.first["players"] = [
            {"team_id": "home", "player_id": "1", "participation": "PLAYED",
             "seconds_played": 3000, "revision": 1, "source_sha256": source},
            {"team_id": "away", "player_id": "2", "participation": "DNP",
             "seconds_played": None, "revision": 1, "source_sha256": source},
        ]

    def source(self, data):
        digest = sha256(data).hexdigest()
        (self.root / "sources" / f"{digest}.bin").write_bytes(data)
        return digest

    def store(self, record, filename=None):
        data = json.dumps(record, sort_keys=True).encode()
        digest = sha256(data).hexdigest()
        (self.root / (filename or f"objects/{digest}.json")).write_bytes(data)
        return digest

    def packet(self, outcomes=None, selected=0):
        hashes = [self.store(outcome) for outcome in (outcomes or [self.first])]
        entry = {**self.entry, "roster_sha256": self.store(self.roster),
                 "outcome_revision_hashes": hashes, "selected_outcome_sha256": hashes[selected]}
        registration = self.store(self.registration, "registration.json")
        manifest = self.store({"registration_sha256": registration, "games": [entry]}, "manifest.json")
        return {"registration_sha256": registration, "manifest_sha256": manifest}

    def corrected(self, available="2025-02-06T04:03:00Z", collected="2025-02-06T04:05:00Z"):
        correct = deepcopy(self.first)
        source = self.source(b"synthetic official final v2")
        correct.update(revision=2, supersedes_sha256=self.store(self.first), source_sha256=source,
                       available_at=available, collected_at=collected)
        for player in correct["players"]:
            player.update(revision=2, source_sha256=source)
        correct["players"][0]["seconds_played"] += 1
        return correct

    def reject(self, reason, pins=None):
        with self.assertRaisesRegex(ValueError, reason):
            audit_packet(self.root, **(pins or self.packet()))

    def test_admits_independently_pinned_fixture_and_keeps_dnp_separate(self):
        pins = self.packet()
        expected = json.loads((self.root / "manifest.json").read_bytes())
        outcome_sha = expected["games"][0]["selected_outcome_sha256"]
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = audit_packet(self.root, **pins)
        self.assertEqual(result["games"][self.game["game_id"]], {
            "played": 1, "dnp": 1, "overtime_periods": 1,
            "official_outcome_sha256": outcome_sha,
        })
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}, before)

    def test_inferred_overtime_and_missing_official_periods_are_rejected(self):
        self.first["period_source"] = "inferred_team_minutes"
        self.reject("OFFICIAL_FINAL_PERIODS_REQUIRED")
        self.first["period_source"] = "official_periods"
        del self.first["periods"][2]
        self.reject("INVALID_OFFICIAL_PERIODS")

    def test_future_roster_clock_and_pregame_outcome_field_are_rejected(self):
        self.roster["collected_at"] = "2025-02-05T23:00:00.000001Z"
        self.reject("PREGAME_CLOCK_VIOLATION")
        self.roster["collected_at"] = "2025-02-05T22:00:00Z"
        self.roster["players"][0]["overtime_periods"] = 1
        self.reject("INVALID_ROSTER_PLAYER")

    def test_unknown_or_absent_dnp_never_becomes_played_zero(self):
        row = self.first["players"][1]
        for state in ("UNKNOWN", "DNP"):
            row.update(participation=state, seconds_played=0)
            with self.subTest(state=state):
                self.reject("EXPLICIT_PLAYED_OR_DNP_REQUIRED")
        self.first["players"].pop()
        self.reject("OUTCOME_ROSTER_IDENTITY_MISMATCH")

    def test_conflicting_player_team_and_tampered_source_are_rejected(self):
        self.first["players"][0]["team_id"] = "away"
        self.reject("OUTCOME_ROSTER_IDENTITY_MISMATCH")
        self.first["players"][0]["team_id"] = "home"
        pins = self.packet()
        path = self.root / "sources" / (self.first["source_sha256"] + ".bin")
        path.write_bytes(b"changed after review")
        self.reject("RECEIPT_HASH_MISMATCH", pins)

    def test_mixed_and_orphaned_corrections_are_rejected(self):
        corrected = self.corrected()
        corrected["players"][1] = self.first["players"][1]
        self.reject("MIXED_OUTCOME_REVISION", self.packet([self.first, corrected], selected=1))
        corrected = self.corrected()
        corrected["supersedes_sha256"] = "f" * 64
        self.reject("OUTCOME_CHAIN_MISMATCH", self.packet([self.first, corrected], selected=1))

    def test_correction_is_selected_by_source_possession_at_cutoff(self):
        corrected = self.corrected(available="2025-02-06T04:55:00Z",
                                   collected="2025-02-06T05:00:00.000001Z")
        self.reject("OUTCOME_REVISION_NOT_CURRENT_AT_CUTOFF",
                    self.packet([self.first, corrected], selected=1))
        audit_packet(self.root, **self.packet([self.first, corrected], selected=0))
        corrected["collected_at"] = self.registration["results_as_of"]
        self.reject("OUTCOME_REVISION_NOT_CURRENT_AT_CUTOFF",
                    self.packet([self.first, corrected], selected=0))
        audit_packet(self.root, **self.packet([self.first, corrected], selected=1))

    def test_registered_game_missing_from_manifest_is_rejected(self):
        self.registration["games"].append(dict(self.game, game_id="fixture:game:2"))
        self.reject("HOLDOUT_DENOMINATOR_MISMATCH")

    def test_late_training_cutoff_and_post_tip_forecast_are_rejected(self):
        self.registration["model_training_cutoff_at"] = "2025-02-04T00:00:00Z"
        self.reject("HOLDOUT_REGISTRATION_CLOCK_ORDER")
        self.registration["model_training_cutoff_at"] = "2025-01-31T00:00:00Z"
        self.entry["forecast_at"] = self.game["event_start_at"]
        self.reject("PREGAME_CLOCK_VIOLATION")
