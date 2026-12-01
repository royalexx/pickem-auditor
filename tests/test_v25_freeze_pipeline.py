"""Clock-controlled deadline and source regression tests."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import v25_freeze_pipeline as app
from v2 import freeze_pipeline as core
from v2 import freeze_sources as source

DAY = "2026-11-25"
TIP = core.instant("2026-11-25T22:00:00Z")


def event(event_id="401909317", start=TIP):
    return {"id": event_id, "start": core.stamp(start), "home": "PHI", "away": "ORL",
            "status": "STATUS_SCHEDULED"}


def teams():
    return [{"homeAway": side, "team": {"id": team_id, "abbreviation": team}}
            for side, team_id, team in (("home", "20", "PHI"), ("away", "14", "ORL"))]


def espn_event(item, status="STATUS_SCHEDULED", completed=False):
    head = {"id": item["id"], "date": item["start"], "status": {"type": {
        "name": status, "completed": completed}}, "competitors": teams()}
    return {"id": item["id"], "date": item["start"], "competitions": [head]}


class DeadlineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.at = TIP - timedelta(hours=4)
        self.journal = core.Journal(Path(folder.name) / "deadline.db", lambda: self.at)
        self.plan, = core.plans(DAY, "NBA", [event(), event("401909318", TIP + timedelta(hours=2))],
                                {"sha256": "synthetic"}, self.at)
        self.revision = self.journal.register(self.plan)
        self.key = self.plan["key"]

    def advance(self, field, seconds=0):
        self.at = core.instant(self.plan[field]) + timedelta(seconds=seconds)

    def test_time_policies_and_toronto_date(self):
        for sport, offset in {"NBA": (120, 60), "NHL": (65, 15), "NFL": (60, 30)}.items():
            plan, = core.plans(DAY, sport, [event()], {}, self.at)
            self.assertEqual(core.instant(plan["opens_at"]), TIP - timedelta(minutes=offset[0]))
            self.assertEqual(core.instant(plan["deadline"]), TIP - timedelta(minutes=offset[1]))
        self.assertEqual(self.plan["deadline"], core.stamp(TIP - timedelta(hours=1)))
        with self.assertRaisesRegex(ValueError, "invalid schedule event"):
            core.plans("2026-11-26", "NBA", [event()], {}, self.at)

    def test_worker_crash_keeps_partial_and_rejects_late_writes(self):
        self.advance("opens_at")
        self.assertEqual(self.journal.claim(self.key, self.revision)[1], "CLAIMED")
        self.assertEqual(self.journal.stage(self.plan, "401909317", {"status": "ABSTAIN", "rows": []}), "STAGED")
        self.advance("stop_at")
        self.assertEqual(self.journal.stage(self.plan, "401909318", {}), "WRITE_WINDOW_CLOSED")
        self.advance("seal_at")
        outcome = self.journal.seal(self.key, self.revision)
        self.assertEqual(outcome["status"], "SEALED")
        self.assertEqual(outcome["receipt"]["events"]["401909317"]["result"]["status"], "ABSTAIN")
        self.assertEqual(outcome["receipt"]["events"]["401909318"]["result"]["status"], "WORKER_NO_RESULT")
        self.advance("deadline", 20)
        self.assertEqual(self.journal.seal(self.key, self.revision), outcome)
        self.assertEqual(app.verify(self.journal, self.key)["status"], "VERIFIED_SHADOW_SEAL")

    def test_dead_worker_and_platform_delay_are_distinct(self):
        self.advance("seal_at", -1)
        self.assertEqual(self.journal.seal(self.key, self.revision)["status"], "NOT_DUE")
        self.advance("deadline")
        receipt = self.journal.seal(self.key, self.revision)
        self.assertEqual(receipt["status"], "MISSED_DEADLINE")
        self.assertTrue(receipt["receipt"]["deadline_missed"])
        self.assertEqual(app.grade(self.journal, self.key)["status"], "NO_VERIFIED_ON_TIME_SEAL")

    def test_finalizer_on_time_without_worker(self):
        self.advance("seal_at")
        receipt = self.journal.seal(self.key, self.revision)
        self.assertTrue(receipt["readback"]["on_time"])
        self.assertEqual({entry["result"]["status"] for entry in receipt["receipt"]["events"].values()},
                         {"WORKER_NEVER_STARTED"})

    def test_duplicate_launch_is_serialized(self):
        self.advance("opens_at")
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(lambda _: self.journal.claim(self.key, self.revision)[1], range(2)))
        self.assertCountEqual(statuses, ["CLAIMED", "ALREADY_CLAIMED_OR_SEALED"])

    def test_official_schedule_revision_invalidates_old_timer(self):
        self.advance("opens_at")
        moved = event(start=TIP + timedelta(hours=1))
        same = event("401909318", TIP + timedelta(hours=2))

        def fetch(url):
            body = json.dumps({"events": [espn_event(item) for item in (moved, same)]}).encode()
            return source.source(url, body, self.at)
        result = app.dispatch(self.journal, self.key, self.revision, fetch)
        self.assertEqual(result["status"], "RESCHEDULED")
        self.assertEqual(result["timer"]["dispatch"], core.stamp(TIP - timedelta(hours=1)))
        self.assertEqual(self.journal.seal(self.key, self.revision)["status"], "STALE_TIMER")

    def test_timeout_abstains_and_leaves_no_forecasts(self):
        self.advance("opens_at")

        def timeout(_):
            raise TimeoutError("fixture")
        result = app.dispatch(self.journal, self.key, self.revision, timeout)
        self.assertEqual(result["events"]["401909317"]["disposition"], "SCHEDULE_RECHECK_BLOCKED:TimeoutError")
        self.advance("seal_at")
        self.assertEqual(self.journal.seal(self.key, self.revision)["status"], "SEALED")

    def test_forecast_verified_and_graded_against_box(self):
        nba_url = source.board_url("NBA", DAY)

        def raw_receipt(url, doc):
            return source.source(url, json.dumps(doc).encode(), self.at)

        def fetch(url):
            self.assertEqual(url, nba_url)
            return raw_receipt(url, {"events": [espn_event(row) for row in self.plan["events"]]})

        older = []
        for index in range(5):
            when = self.at - timedelta(days=index + 1)
            older.append({
                "event": event(str(401900000 + index), when), "sport": "NBA",
                "source": {"observed_at": core.stamp(when + timedelta(hours=3)), "sha256": "fixture"},
                "rows": [{"player": "42", "team": "PHI", "stat": "points", "value": index + 1},
                         {"player": "43", "team": "PHI", "stat": "points", "value": index + 1}],
            })
        model = core.parameters(older, self.at)
        self.journal.save_evidence("models", model)
        self.advance("opens_at")
        app.dispatch(self.journal, self.key, self.revision, fetch)
        self.advance("seal_at")
        self.journal.seal(self.key, self.revision)
        self.assertEqual(app.verify(self.journal, self.key)["event_states"], {"FORECAST": 2})

        def final(url):
            item = next(row for row in self.plan["events"] if url.endswith(row["id"]))
            head = espn_event(item, "STATUS_FINAL", True)
            box = {"players": [{"team": {"id": "20", "abbreviation": "PHI"}, "statistics": [{
                "labels": ["MIN", "PTS", "REB", "AST", "3PT"],
                "athletes": [{"athlete": {"id": "42"}, "stats": ["10", "3", "0", "0", "1-1"]},
                             {"athlete": {"id": "43"}, "didNotPlay": True, "stats": []}]}]}]}
            return raw_receipt(url, {"header": head, "boxscore": box})
        self.at = TIP + timedelta(hours=5)
        out = app.grade(self.journal, self.key, final)
        scored, absent = out["events"]["401909317"]["rows"]
        self.assertEqual(scored["actual"], 3)
        self.assertAlmostEqual(scored["crps"], 0.4)
        self.assertEqual(absent["status"], "NO_EXPLICIT_PLAYED_STAT")
        self.assertNotIn("actual", absent)
        self.assertIsNone(model["candidates"][0].get("roster"))


class SourceTests(unittest.TestCase):
    def test_nfl_signed_yards_and_no_missing_to_zero(self):
        document = {"boxscore": {"players": [{"team": {"id": "1"}, "statistics": [
            {"name": "rushing", "labels": ["CAR", "YDS"], "athletes": [
                {"athlete": {"id": "5"}, "stats": ["2", "-3"]},
                {"athlete": {"id": "6"}, "didNotPlay": True, "stats": ["0", "0"]}]},
            {"name": "receiving", "labels": ["REC", "YDS"], "athletes": [
                {"athlete": {"id": "5"}, "stats": ["0", "0"]}]}]}]}}
        rows = source.nfl_rows(document, {"1": "BUF"})
        self.assertEqual({row["stat"]: row["value"] for row in rows}, {"rush attempts": 2,
                         "rushing yards": -3, "receptions": 0, "receiving yards": 0})
        self.assertEqual({row["player"] for row in rows}, {"5"})

    def test_future_box_score_is_never_in_parameters(self):
        document = {"event": event(), "sport": "NBA", "source": {
            "observed_at": core.stamp(TIP + timedelta(hours=1))},
            "rows": [{"player": "5", "team": "PHI", "stat": "points", "value": 100}]}
        self.assertEqual(core.parameters([document], TIP)["candidates"], [])


class RuntimeTests(unittest.TestCase):
    def test_independent_finalizer_after_real_worker_exit(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "deadline.db"
            started = core.now()
            first = event()
            late = event("401909318")
            plan, = core.plans(DAY, "NBA", [first, late], {}, started)
            plan.update(opens_at=core.stamp(started - timedelta(seconds=1)),
                        stop_at=core.stamp(started + timedelta(seconds=2)),
                        seal_at=core.stamp(started + timedelta(seconds=3)),
                        deadline=core.stamp(started + timedelta(seconds=15)))
            journal = core.Journal(path)
            revision = journal.register(plan)
            worker = """import os, sys
from v2.freeze_pipeline import Journal
journal = Journal(sys.argv[1])
plan, _ = journal.claim(sys.argv[2], sys.argv[3])
journal.stage(plan, "401909317", {"status": "ABSTAIN_FIXTURE", "rows": []})
os._exit(17)
"""
            result = subprocess.run([sys.executable, "-c", worker, str(path), plan["key"], revision],
                                    timeout=5)
            self.assertEqual(result.returncode, 17)
            command = [sys.executable, "-m", "scripts.v25_freeze_pipeline", "--db", str(path),
                       "supervise", "finalize", core.stamp(started + timedelta(seconds=5))]
            outcome = subprocess.run(command, timeout=10, capture_output=True, text=True, check=True)
            receipt = json.loads(outcome.stdout)
            self.assertTrue(receipt["readback"]["on_time"])
            self.assertEqual(receipt["event_states"], {"401909317": "ABSTAIN_FIXTURE",
                                                      "401909318": "WORKER_NO_RESULT"})
            self.assertEqual(journal.stage(plan, late["id"], {}), "WRITE_WINDOW_CLOSED")


if __name__ == "__main__":
    unittest.main()
