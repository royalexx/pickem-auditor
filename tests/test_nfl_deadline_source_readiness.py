"""Offline replay of the December 1 NFL shadow's schedule receipts."""

from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import unittest

from scripts import nfl_deadline_source_readiness as audit
from scripts import v25_deadline_hosted as hosted
from v2 import freeze_pipeline as core, freeze_sources as source


DAY = "2026-12-06"
GAME = "401999001"
KICKOFF = core.instant("2026-12-07T01:20:00Z")
OPEN = KICKOFF - timedelta(minutes=60)


def scoreboard_event(event_id=GAME, kickoff=KICKOFF, status="STATUS_SCHEDULED"):
    teams = [{"homeAway": side, "team": {"id": team_id, "abbreviation": abbr}}
             for side, team_id, abbr in (("home", "2", "BUF"), ("away", "17", "NE"))]
    competition = {"id": event_id, "date": core.stamp(kickoff), "competitors": teams,
                   "status": {"type": {"name": status, "completed": False}}}
    return {"id": event_id, "date": competition["date"], "competitions": [competition]}


class NFLSourceReadinessTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.at = OPEN - timedelta(hours=4)
        self.board_at = self.at
        self.board = {"events": [scoreboard_event()]}
        self.archive = hosted.Archive(self.root, clock=lambda: self.at, fetch=self.fetch)
        events, link = hosted.schedule(self.archive, DAY, "NFL")
        self.plan, = core.plans(DAY, "NFL", events, link, self.at)
        self.key = hosted.name(self.plan)
        self.archive.put(f"days/{DAY}.json", {"day": DAY, "plans": [self.plan]})
        model = core.parameters([], self.at)
        self.model_ref = core.digest(model)
        self.archive.put(f"models/{self.model_ref}.json", model)
        self.at = self.board_at = OPEN

    def fetch(self, url):
        self.assertEqual(url, source.board_url("NFL", DAY))
        return source.source(url, core.canonical(self.board).encode(), self.board_at)

    def dispatch(self):
        return hosted.dispatch(self.archive, self.plan, self.model_ref)

    def check(self):
        return audit.review(self.root, DAY, GAME)

    def files(self):
        return {path.relative_to(self.root): path.read_bytes()
                for path in self.root.rglob("*.json")}

    def test_binds_distinct_scoreboards_for_toronto_day_without_writes(self):
        # An unrelated later game and a metadata change alter the raw bytes.
        self.board["events"].append(scoreboard_event("401999002", KICKOFF + timedelta(hours=1)))
        self.board["provider_metadata"] = "fresh read"
        self.board["events"][0]["competitions"][0]["competitors"].reverse()
        self.assertEqual(self.dispatch(), {"NO_QUALIFIED_CANDIDATES": 1})
        files = self.files()
        result = self.check()
        self.assertEqual(result["status"], "NFL_SCHEDULE_EVIDENCE_VERIFIED")
        self.assertEqual(result["event"]["start"], core.stamp(KICKOFF))
        self.assertEqual(result["team_ids"], {"home": "2", "away": "17"})
        self.assertEqual(result["worker_status"], "NO_QUALIFIED_CANDIDATES")
        self.assertNotEqual(result["planning"]["sha256"], result["recheck"]["sha256"])
        self.assertEqual(result["recheck"]["observed_at"], core.stamp(OPEN))
        self.assertEqual(self.files(), files)

    def test_rescheduled_game_keeps_explicit_abstention(self):
        self.board["events"] = [scoreboard_event(kickoff=KICKOFF + timedelta(hours=1))]
        self.assertEqual(self.dispatch(), {"OFFICIAL_SCHEDULE_CHANGED": 1})
        with self.assertRaisesRegex(ValueError, "recheck event identity changed"):
            self.check()

    def test_same_abbreviation_with_changed_official_team_id_is_rejected(self):
        competitors = self.board["events"][0]["competitions"][0]["competitors"]
        competitors[0]["team"]["id"] = "999"
        self.assertEqual(self.dispatch(), {"NO_QUALIFIED_CANDIDATES": 1})
        with self.assertRaisesRegex(ValueError, "recheck official team IDs changed"):
            self.check()

    def test_missing_id_cannot_be_replaced_with_same_matchup(self):
        self.board["events"] = [scoreboard_event("401999099")]
        self.assertEqual(self.dispatch(), {"OFFICIAL_SCHEDULE_CHANGED": 1})
        with self.assertRaisesRegex(ValueError, "recheck event missing"):
            self.check()

    def test_duplicate_event_blocks_before_recheck_receipt(self):
        self.board["events"].append(deepcopy(self.board["events"][0]))
        self.assertEqual(self.dispatch(), {"SCHEDULE_RECHECK_BLOCKED": 1})
        with self.assertRaisesRegex(ValueError, "missing recheck scoreboard link"):
            self.check()

    def test_postponed_event_does_not_qualify(self):
        self.board["events"] = [scoreboard_event(status="STATUS_POSTPONED")]
        self.assertEqual(self.dispatch(), {"OFFICIAL_SCHEDULE_CHANGED": 1})
        with self.assertRaisesRegex(ValueError, "recheck event is not pregame"):
            self.check()

    def test_recheck_receipt_outside_claim_to_stage_bounds(self):
        # The pinned worker stages this packet. The offline audit refuses it.
        for delta in (-1, 1):
            with self.subTest(seconds_from_stage=delta):
                self.board_at = OPEN + timedelta(seconds=delta)
                self.assertEqual(self.dispatch(), {"NO_QUALIFIED_CANDIDATES": 1})
                with self.assertRaisesRegex(ValueError, "recheck observation outside claim-to-stage interval"):
                    self.check()
                # Remove only the synthetic outputs to replay another clock mutation.
                for path in (self.root / "claims", self.root / "stages"):
                    for fixture in path.rglob("*.json"):
                        fixture.unlink()

    def test_staged_receipt_cannot_point_to_missing_scoreboard(self):
        self.assertEqual(self.dispatch(), {"NO_QUALIFIED_CANDIDATES": 1})
        staged = self.archive.get(f"stages/{self.key}/{GAME}.json")
        ref = staged["result"]["recheck"]["ref"]
        self.archive.path(f"sources/{ref}.json").unlink()
        with self.assertRaisesRegex(ValueError, "missing or invalid content reference"):
            self.check()

    def test_changed_source_bytes_are_detected_even_with_fresh_envelope_hash(self):
        self.assertEqual(self.dispatch(), {"NO_QUALIFIED_CANDIDATES": 1})
        staged = self.archive.get(f"stages/{self.key}/{GAME}.json")
        ref = staged["result"]["recheck"]["ref"]
        path = self.archive.path(f"sources/{ref}.json")
        envelope = json.loads(path.read_bytes())
        envelope["body"]["body"] = "e30="
        envelope["sha256"] = core.digest(envelope["body"])
        path.write_text(core.canonical(envelope))
        with self.assertRaisesRegex(ValueError, "missing or invalid content reference"):
            self.check()


if __name__ == "__main__":
    unittest.main()
