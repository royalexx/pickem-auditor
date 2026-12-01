"""Exercise immutable detached handoffs without shared SQLite or network."""
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import unittest

from scripts import v25_deadline_hosted as hosted
from v2 import freeze_pipeline as core, freeze_sources as source
from test_v25_freeze_pipeline import DAY, TIP, event, espn_event


class HostedDeadlineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.at = TIP - timedelta(hours=3)
        self.event = event()
        self.plan, = core.plans(DAY, "NBA", [self.event], {}, self.at)

    def fetch(self, url):
        self.assertEqual(url, source.board_url("NBA", DAY))
        doc = {"events": [espn_event(self.event)]}
        return source.source(url, json.dumps(doc).encode(), self.at)

    def instance(self):
        return hosted.Archive(self.root, clock=lambda: self.at, fetch=self.fetch)

    def test_cross_instance_forecast_and_duplicate_ownership(self):
        archive = self.instance()
        observations = []
        for index in range(4):
            started = self.at - timedelta(days=index + 1)
            observations.append({"sport": "NBA", "event": event(str(401900000 + index), started),
                                 "rows": [{"player": "42", "team": "PHI", "stat": "points", "value": 6 + index}],
                                 "source": {"observed_at": core.stamp(started + timedelta(hours=2)),
                                            "sha256": "fixture"}})
        model = core.parameters(observations, self.at)
        ref = core.digest(model)
        archive.put(f"models/{ref}.json", model)
        self.at = core.instant(self.plan["opens_at"])
        self.assertEqual(hosted.dispatch(self.instance(), self.plan, ref), {"FORECAST": 1})
        self.assertEqual(hosted.dispatch(self.instance(), self.plan, ref), "ALREADY_CLAIMED")
        self.at = core.instant(self.plan["seal_at"])
        receipt = hosted.finalize(self.instance(), self.plan)
        self.assertEqual(receipt["status"], "SEALED")
        self.assertEqual(receipt["rows"], {"FORECAST": 1})
        self.assertEqual(receipt["examples"][0]["mean"], 7.5)
        self.at = core.instant(self.plan["deadline"]) + timedelta(seconds=5)
        self.assertEqual(hosted.finalize(self.instance(), self.plan), receipt)

        def official_final(url):
            self.assertEqual(url, source.box_url("NBA", self.event["id"]))
            body = {"header": espn_event(self.event, "STATUS_FINAL", True), "boxscore": {
                "players": [{"team": {"id": "20", "abbreviation": "PHI"}, "statistics": [{
                    "labels": ["MIN", "PTS", "REB", "AST", "3PT"],
                    "athletes": [{"athlete": {"id": "42"}, "stats": ["35", "7", "0", "0", "0-1"]}],
                }]}],
            }}
            return source.source(url, json.dumps(body).encode(), self.at)

        self.at = TIP + timedelta(hours=3)
        next_morning = hosted.Archive(self.root, clock=lambda: self.at, fetch=official_final)
        grades = hosted.grade(next_morning, [self.plan], DAY)
        grade = grades[self.plan["key"]]
        self.assertEqual(grade["rows"], {"SCORED": 1})
        self.assertEqual(grade["events"], {self.event["id"]: "FINAL"})

    def test_missing_and_late_worker_are_visible(self):
        self.at = core.instant(self.plan["seal_at"])
        receipt = hosted.finalize(self.instance(), self.plan)
        self.assertEqual(receipt["events"], {"WORKER_NEVER_STARTED": 1})
        self.assertEqual(hosted.dispatch(self.instance(), self.plan, "unused"), "OUTSIDE_WORK_WINDOW")

    def test_corrupt_partial_packet_remains_an_abstention(self):
        key = hosted.name(self.plan)
        prefix = f"stages/{key}/{self.event['id']}"
        archive = self.instance()
        archive.put(prefix + ".ready.json", {"packet_sha256": "broken", "observed_at": core.stamp(self.at)})
        archive.path(prefix + ".json").write_text("{")
        self.at = core.instant(self.plan["seal_at"])
        out = hosted.finalize(self.instance(), self.plan)
        self.assertEqual(out["status"], "SEALED")
        self.assertEqual(out["events"], {"STAGED_RECEIPT_UNVERIFIED": 1})

    def test_missing_finalizer_cannot_publish_late(self):
        self.at = core.instant(self.plan["deadline"])
        result = hosted.finalize(self.instance(), self.plan)
        self.assertEqual(result["status"], "MISSED_DEADLINE")
        self.assertEqual(result["rows"], {})


if __name__ == "__main__":
    unittest.main()
