"""Offline archive fixtures. No sports provider or hosted execution is called."""
from contextlib import closing
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from scripts import v25_deadline_hosted as hosted, v25_shadow_reconcile as audit
from scripts.v25_close_run_evidence import compare_runs
from scripts.v25_export_grade_evidence import export
from scripts.v25_grade_retention_prototype import preserve_before_publication
from v2 import freeze_pipeline as core, freeze_sources as source
from test_v25_freeze_pipeline import DAY, TIP, event, espn_event


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.game = event()
        self.eid = self.game["id"]
        self.now = TIP - timedelta(hours=3)
        self.archive = hosted.Archive(self.root, clock=lambda: self.now, fetch=self.fetch)
        self.plan, = core.plans(DAY, "NBA", [self.game], {}, self.now)
        self.key = hosted.name(self.plan)
        observations = []
        for i in range(4):
            start = self.now - timedelta(days=i + 1)
            observations.append({"sport": "NBA", "event": event(str(401800000 + i), start),
                                 "rows": [{"player": player, "team": "PHI", "stat": "points", "value": i}
                                          for player in ["42", "43"]],
                                 "source": {"observed_at": core.stamp(start + timedelta(hours=2)),
                                            "sha256": "fixture"}})
        model = core.parameters(observations, self.now)
        model_ref = self.archive.put(f"models/{core.digest(model)}.json", model)
        self.day = {"day": DAY, "plans": [self.plan], "model": model_ref,
                    "sports": {s: {"status": "VERIFIED", "events": int(s == "NBA"), "canceled": 0}
                               for s in audit.SPORTS}}
        self.day_path = f"days/{DAY}.json"
        self.archive.put(self.day_path, self.day)
        self.now = core.instant(self.plan["opens_at"])
        hosted.dispatch(self.archive, self.plan, model_ref)
        self.now = core.instant(self.plan["seal_at"])
        hosted.finalize(self.archive, self.plan)
        self.now = TIP + timedelta(hours=4)
        self.final = self.fetch(source.box_url("NBA", self.eid))
        hosted.grade(self.archive, [self.plan], DAY)
        self.grade_path, = (self.root / "grades" / DAY).glob("*.json")
        self.grade = self.archive.get(self.grade_path)
        self.final_path = f"sources/{core.digest(self.final)}.json"

    def fetch(self, url):
        if url == source.board_url("NBA", DAY):
            doc = {"events": [espn_event(self.game)]}
        else:
            self.assertEqual(url, source.box_url("NBA", self.eid))
            doc = {"header": espn_event(self.game, "STATUS_FINAL", True), "boxscore": {
                "players": [{"team": {"id": "20", "abbreviation": "PHI"}, "statistics": [{
                    "labels": ["MIN", "PTS", "REB", "AST", "3PT"],
                    "athletes": [{"athlete": {"id": p}, "stats": ["20", "0", "0", "0", "0-1"]}
                                 for p in ("42", "43")]}]}]}}
        return source.source(url, json.dumps(doc).encode(), self.now)

    def replace(self, path, body):
        (self.root / path).unlink()
        self.archive.put(path, body)

    def update_grade(self, *, retain_old=False):
        if not retain_old:
            self.grade_path.unlink()
        body = {k: v for k, v in self.grade.items() if k != "report_sha256"}
        self.grade["report_sha256"] = core.digest({"kind": "shadow_grade", **body})
        self.grade_path = self.root / "grades" / DAY / f"{self.key}-{core.digest(self.grade)}.json"
        self.archive.put(self.grade_path, self.grade)

    def sport(self):
        return audit.reconcile(self.root, DAY)["sports"]["NBA"]

    def original_final(self):
        self.archive.put(self.final_path, self.final)

    def test_hosted_grader_alone_loses_exact_final_source_in_temporary_journal(self):
        self.assertEqual(self.grade["status"], "GRADED")
        self.assertFalse((self.root / self.final_path).exists())
        result = self.sport()
        self.assertEqual((result["known_sealed_forecasts"], result["known_unresolved"], result["officially_graded"]),
                         (2, 2, 0))

    def test_cli_exact_final_read_only_zero_is_scored(self):
        self.original_final()
        def hashes():
            return {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob("*.json")}
        before = hashes()
        run = subprocess.run([sys.executable, "-m", "scripts.v25_shadow_reconcile", "--day", DAY,
                              "--root", str(self.root)], capture_output=True, text=True, check=True)
        report = json.loads(run.stdout)
        self.assertEqual(hashes(), before)
        self.assertEqual(report["gate"], "MATCHED")
        self.assertEqual(report["sports"]["NFL"]["status"], "NO_PLANNED_EVENTS")
        rows = report["sports"]["NBA"]["scopes"][0]["events"][0]["rows"]
        self.assertEqual([r["actual"] for r in rows], [0, 0])

    def test_late_check_blocks_even_when_flag_is_true(self):
        path = f"seals/{self.key}.check.json"
        self.replace(path, {**self.archive.get(path), "observed_at": self.plan["deadline"]})
        self.assertEqual(self.sport()["events_with_unknown_seals"], 1)

    def test_missing_seal_does_not_create_zero_forecast_denominator(self):
        (self.root / f"seals/{self.key}.json").unlink()
        result = self.sport()
        self.assertEqual((result["planned_events"], result["events_with_unknown_seals"]), (1, 1))

    def test_mismatched_ready_hash_retains_unknown_event(self):
        path = f"stages/{self.key}/{self.eid}.ready.json"
        self.replace(path, {**self.archive.get(path), "packet_sha256": "0" * 64})
        self.assertIsNone(self.sport()["scopes"][0]["events"][0]["sealed_forecasts"])

    def test_missing_grade_retains_every_sealed_row(self):
        self.grade_path.unlink()
        self.assertEqual(self.sport()["known_unresolved"], 2)

    def test_partial_grade_preserves_matched_side(self):
        self.original_final()
        self.grade["events"][self.eid]["rows"].pop()
        self.update_grade()
        sport = self.sport()
        self.assertEqual((sport["officially_graded"], sport["known_unresolved"]), (1, 1))
        self.assertEqual(sport["scopes"][0]["events"][0]["rows"][1]["status"], "MISSING_GRADE_ROW")

    def test_duplicate_grade_row_never_offsets_missing_identity(self):
        self.original_final()
        rows = self.grade["events"][self.eid]["rows"]
        rows[1] = rows[0]
        self.update_grade()
        sport = self.sport()
        self.assertEqual(sport["officially_graded"], 0)
        self.assertEqual([r["status"] for r in sport["scopes"][0]["events"][0]["rows"]],
                         ["DUPLICATE_GRADE_IDENTITY", "MISSING_GRADE_ROW"])

    def test_duplicate_grade_attempts_cannot_be_picked_by_filename(self):
        self.grade["events"][self.eid]["rows"].pop()
        self.update_grade(retain_old=True)
        self.assertIn("AMBIGUOUS_GRADE_RECEIPTS", self.sport()["scopes"][0]["issues"][0])

    def test_actual_disagreement_is_row_local(self):
        self.original_final()
        self.grade["events"][self.eid]["rows"][0]["actual"] = False
        self.update_grade()
        self.assertEqual(self.sport()["officially_graded"], 1)

    def test_mismatched_official_event_with_correct_hash_is_blocked(self):
        doc = source.decode(self.final)
        doc["header"]["competitions"][0]["id"] = "401999999"
        invalid = source.source(self.final["url"], json.dumps(doc).encode(), self.now)
        ref = self.archive.put(f"sources/{core.digest(invalid)}.json", invalid)
        link = self.grade["events"][self.eid]["final_source"]
        link.update(ref=ref, sha256=invalid["sha256"])
        self.update_grade()
        self.assertEqual(self.sport()["known_unresolved"], 2)

    def test_bad_grade_seal_hash_and_corrupt_envelope(self):
        self.grade["seal_sha256"] = "0" * 64
        self.update_grade()
        self.assertIn("GRADE_SEAL_MISMATCH", self.sport()["scopes"][0]["issues"])
        self.grade_path.write_text('{"sha256":"x","body":{},"body":{}}')
        self.assertIn("DUPLICATE_JSON_KEY", self.sport()["scopes"][0]["issues"])

    def test_grouping_and_deadlines_for_all_three_sports(self):
        events = [self.game, event("401909318", TIP + timedelta(hours=3))]
        for sport, minutes in [("NBA", 60), ("NHL", 15), ("NFL", 30)]:
            with self.subTest(sport=sport):
                plans = core.plans(DAY, sport, events, {}, TIP - timedelta(hours=4))
                day = {**self.day, "plans": plans, "sports": {sport: {"status": "VERIFIED", "events": 2, "canceled": 0}}}
                report = audit.audit_sport(audit.Evidence(self.root), day, DAY, sport)
                self.assertEqual(len(report["scopes"]), 1 if sport == "NBA" else 2)
                for plan in plans:
                    self.assertEqual(core.instant(plan["deadline"]),
                                     core.instant(plan["events"][0]["start"]) - timedelta(minutes=minutes))
                plans[0]["deadline"] = plans[0]["events"][-1]["start"]
                self.assertEqual(audit.audit_sport(audit.Evidence(self.root), day, DAY, sport)["issues"],
                                 ["PLAN_BOUNDARY_MISMATCH"])

    def test_absent_plan_entrypoint_emits_blocked_report(self):
        run = subprocess.run([sys.executable, "-m", "scripts.v25_shadow_reconcile", "--day", DAY,
                              "--root", str(self.root / "missing")], capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertEqual(json.loads(run.stdout)["gate"], "BLOCKED")
        self.assertFalse((self.root / "missing").exists())

    def close_run(self):
        check = self.archive.get(f"seals/{self.key}.check.json")
        output = {"status": "SEALED", "readback": check, "receipt_path": f"seals/{self.key}.json",
                  "events": {"FORECAST": 1}, "rows": {"FORECAST": 2}}
        line = {"day": DAY, "results": {"seal:" + self.plan["key"]: output}}
        run = {"runId": str(uuid4()), "notebookId": "coordinator", "status": "success",
               "createdAt": self.plan["seal_at"], "completedAt": self.plan["deadline"],
               "snapshotBlocks": [{"id": "fixture-block", "outputs": [
                   {"output_type": "stream", "name": "stdout", "text": json.dumps(line)}]}]}
        return run, line, output

    def compare(self, run, *, repeats=1):
        path = self.root / "run.json"
        path.write_text(json.dumps(run))
        return compare_runs(self.root, DAY, audit.reconcile(self.root, DAY), [path] * repeats, "coordinator")

    def test_exported_close_count_and_recount_are_disjoint(self):
        run, _, _ = self.close_run()
        result = self.compare(run)
        self.assertTrue(result["complete"])
        scope = result["scopes"][self.plan["key"]]
        self.assertEqual((scope["seal_body_recounted"], scope["finalizer_output_only"]), (2, 0))
        (self.root / f"seals/{self.key}.json").unlink()
        scope = self.compare(run)["scopes"][self.plan["key"]]
        self.assertEqual((scope["seal_body_recounted"], scope["finalizer_output_only"]), (0, 2))
        self.assertEqual(self.sport()["officially_graded"], 0)

    def test_changed_counts_conflict_with_readable_body(self):
        run, line, output = self.close_run()
        output["rows"]["FORECAST"] = 3
        run["snapshotBlocks"][0]["outputs"][0]["text"] = json.dumps(line)
        result = self.compare(run)
        self.assertFalse(result["complete"])
        self.assertEqual(result["issues"][0]["reason"], "CLOSE_BODY_COUNT_MISMATCH")

    def test_duplicate_snapshot_and_truncated_export_fail_closed(self):
        run, _, _ = self.close_run()
        self.assertEqual(self.compare(run, repeats=2)["issues"][0]["reason"], "AMBIGUOUS_CLOSE_OUTPUT")
        run["snapshotBlocks"][0]["outputHead"] = "fragment"
        self.assertEqual(self.compare(run)["issues"][0]["reason"], "TRUNCATED_SNAPSHOT")

    def test_other_notebook_and_impossible_run_clock_are_rejected(self):
        run, _, _ = self.close_run()
        run["createdAt"] = self.plan["deadline"]
        self.assertEqual(self.compare(run)["issues"][0]["reason"], "CLOSE_TIME_MISMATCH")
        run["notebookId"] = "different-notebook"
        self.assertEqual(self.compare(run)["issues"][0]["reason"], "WRONG_RUN_OR_STATUS")

    def test_unplanned_nfl_receipt_is_visible_on_empty_day(self):
        self.archive.put(f"seals/{DAY}_NFL_401999999.check.json", {"on_time": True})
        nfl = audit.reconcile(self.root, DAY)["sports"]["NFL"]
        self.assertEqual(nfl["status"], "BLOCKED")
        self.assertIn("UNPLANNED_RECEIPTS", nfl["issues"])
        self.assertEqual(nfl["unexpected_paths"], [f"seals/{DAY}_NFL_401999999.check.json"])

    def test_missing_row_status_retains_sibling_grade(self):
        self.original_final()
        del self.grade["events"][self.eid]["rows"][0]["status"]
        self.update_grade()
        sport = self.sport()
        self.assertEqual((sport["known_unresolved"], sport["officially_graded"]), (1, 1))

    def test_hosted_nfl_dispatch_refuses_claim_clock_violations(self):
        for skew in (-1, 1):
            with self.subTest(skew=skew), tempfile.TemporaryDirectory() as tmp:
                at = TIP - timedelta(hours=2)
                plan, = core.plans(DAY, "NFL", [self.game], {}, at)
                def fetch(url):
                    self.assertEqual(url, source.board_url("NFL", DAY))
                    return source.source(url, json.dumps({"events": [espn_event(self.game)]}).encode(),
                                         at + timedelta(seconds=skew))
                archive = hosted.Archive(tmp, clock=lambda: at, fetch=fetch)
                history = []
                for i in range(4):
                    start = at - timedelta(days=i + 1)
                    history.append({"sport": "NFL", "event": event(str(401800000 + i), start),
                                    "rows": [{"player": "42", "team": "PHI", "stat": "rush attempts", "value": i}],
                                    "source": {"observed_at": core.stamp(start + timedelta(hours=2)), "sha256": "fixture"}})
                model = core.parameters(history, at)
                ref = archive.put(f"models/{core.digest(model)}.json", model)
                bundle = {"day": DAY, "plans": [plan], "model": ref, "sports": {
                    s: {"status": "VERIFIED", "events": int(s == "NFL"), "canceled": 0} for s in audit.SPORTS}}
                archive.put(f"days/{DAY}.json", bundle)
                at = core.instant(plan["opens_at"]) + timedelta(minutes=1)
                reason = "SCOREBOARD_OUTSIDE_CLAIM_STAGE_WINDOW"
                self.assertEqual(hosted.dispatch(archive, plan, ref), {reason: 1})
                at = core.instant(plan["seal_at"])
                close = hosted.finalize(archive, plan)
                self.assertEqual(close["rows"], {})
                self.assertEqual(close["events"], {reason: 1})
                self.assertEqual(archive.get(f"seals/{hosted.name(plan)}.json")["events"][self.eid]["result"]["rows"], [])

    def test_preexisting_staged_forecasts_remain_counted_but_ineligible_for_grading(self):
        self.original_final()
        key = self.key
        prefix = f"stages/{key}/{self.eid}"
        packet = self.archive.get(prefix + ".json")
        link = packet["result"]["recheck"]
        board = self.archive.get("sources/" + link["ref"] + ".json")
        board["observed_at"] = core.stamp(core.instant(packet["at"]) - timedelta(seconds=1))
        ref = self.archive.put(f"sources/{core.digest(board)}.json", board)
        link.update(ref=ref, observed_at=board["observed_at"])
        self.replace(prefix + ".json", packet)
        ready = self.archive.get(prefix + ".ready.json")
        self.replace(prefix + ".ready.json", {**ready, "packet_sha256": core.digest(packet)})
        seal = self.archive.get(f"seals/{key}.json")
        seal["events"][self.eid] = packet
        self.replace(f"seals/{key}.json", seal)
        check = self.archive.get(f"seals/{key}.check.json")
        self.replace(f"seals/{key}.check.json", {**check, "sha256": core.digest(seal)})
        self.grade["seal_sha256"] = core.digest(seal)
        self.update_grade()
        event_report = self.sport()["scopes"][0]["events"][0]
        self.assertEqual(event_report["dispatch_lineage"], "SCOREBOARD_OUTSIDE_CLAIM_STAGE_WINDOW")
        self.assertEqual((event_report["sealed_forecasts"], event_report["officially_graded"], event_report["unresolved"]),
                         (2, 0, 2))

    def copy_grade_journal(self):
        journal_copy = self.root / "grading-copy.sqlite"
        real_grade = hosted.app.grade

        def capture(journal, key, fetch):
            result = real_grade(journal, key, fetch)
            with closing(sqlite3.connect(journal.path)) as src, closing(sqlite3.connect(journal_copy)) as dest:
                src.backup(dest)
            return result

        with patch.object(hosted.app, "grade", side_effect=capture):
            hosted.grade(self.archive, [self.plan], DAY)
        return journal_copy

    def test_offline_export_cli_reproduces_original_grade_and_final(self):
        journal = self.copy_grade_journal()
        before = journal.read_bytes()
        dest = self.root / "review"
        cmd = [sys.executable, "-m", "scripts.v25_export_grade_evidence", "--journal-copy", str(journal),
               "--key", self.plan["key"], "--report-sha256", self.grade["report_sha256"], "--output", str(dest)]
        run = subprocess.run(cmd, capture_output=True, text=True, check=True)
        receipt = json.loads(run.stdout)
        self.assertEqual((dest / receipt["grade_path"]).read_bytes(), self.grade_path.read_bytes())
        ref = receipt["official_sources"][self.eid]
        self.assertEqual(audit.Evidence(dest).read(f"sources/{ref}.json", ref), self.final)
        subprocess.run(cmd, capture_output=True, check=True)
        self.assertEqual(journal.read_bytes(), before)
        self.assertFalse(Path(str(journal) + "-shm").exists())

    def test_source_retention_interrupted_before_grade_and_retried(self):
        journal = self.copy_grade_journal()
        dest = self.root / "review"
        real_put = hosted.Archive.put

        def interrupt(archive, path, body):
            if path.startswith("grades/"):
                raise OSError("fixture publication interrupted")
            return real_put(archive, path, body)

        with patch.object(hosted.Archive, "put", interrupt), self.assertRaises(OSError):
            export(journal, self.plan["key"], self.grade["report_sha256"], dest)
        self.assertTrue((dest / self.final_path).exists())
        self.assertFalse(list(dest.glob("grades/**/*.json")))
        receipt = export(journal, self.plan["key"], self.grade["report_sha256"], dest)
        self.assertTrue((dest / receipt["grade_path"]).is_file())

    def test_incomplete_original_and_corrupt_output_do_not_publish(self):
        journal = self.copy_grade_journal()
        dest = self.root / "review"
        ref = core.digest(self.final)
        with closing(sqlite3.connect(journal)) as db:
            db.execute("DELETE FROM sources WHERE id=?", (ref,))
            db.commit()
        with self.assertRaisesRegex(ValueError, "MISSING_JOURNAL_ENTRY"):
            export(journal, self.plan["key"], self.grade["report_sha256"], dest)
        self.assertFalse(list(dest.glob("grades/**/*.json")))
        self.copy_grade_journal()
        path = dest / self.final_path
        path.parent.mkdir(exist_ok=True)
        path.write_text("partial")
        with self.assertRaisesRegex(RuntimeError, "immutable collision"):
            export(journal, self.plan["key"], self.grade["report_sha256"], dest)
        self.assertEqual(path.read_text(), "partial")
        self.assertFalse(list(dest.glob("grades/**/*.json")))

    def test_export_refuses_non_review_destination_and_non_checkpointed_journal(self):
        journal = self.copy_grade_journal()
        with self.assertRaisesRegex(ValueError, "DESTINATION_MUST_BE_A_REVIEW_BUNDLE"):
            export(journal, self.plan["key"], self.grade["report_sha256"], self.root)
        Path(str(journal) + "-wal").write_bytes(b"fixture")
        with self.assertRaisesRegex(ValueError, "USE_A_CLOSED_CHECKPOINTED_COPY"):
            export(journal, self.plan["key"], self.grade["report_sha256"], self.root / "review")

    def test_independent_scores_match_actual_writer_and_detect_tampering(self):
        self.original_final()
        pair = self.sport()
        self.assertEqual((pair["officially_graded"], pair["verified_scores"]), (2, 2))
        self.grade["events"][self.eid]["rows"][0]["crps"] += 0.01
        self.update_grade()
        sport = self.sport()
        self.assertEqual((sport["officially_graded"], sport["verified_scores"]), (2, 1))
        self.assertEqual(sport["status"], "PARTIAL")

    def test_outside_support_and_unresolved_participation_stay_distinct(self):
        def changed_final(url):
            doc = source.decode(self.final)
            athletes = doc["boxscore"]["players"][0]["statistics"][0]["athletes"]
            athletes[0]["stats"][1] = "7"
            athletes[1].update(didNotPlay=True, stats=[])
            return source.source(url, json.dumps(doc).encode(), self.now)

        archive = hosted.Archive(self.root, clock=lambda: self.now, fetch=changed_final)
        self.grade_path.unlink()
        hosted.grade(archive, [self.plan], DAY)
        response = changed_final(self.final["url"])
        archive.put(f"sources/{core.digest(response)}.json", response)
        sport = self.sport()
        self.assertEqual((sport["verified_scores"], sport["verified_infinite_log_loss"], sport["known_unresolved"]),
                         (1, 1, 1))
        scored, unresolved = sport["scopes"][0]["events"][0]["rows"]
        self.assertEqual(scored["replayed_scores"], {"crps": 4.875, "log_loss": None, "infinite_log_loss": True})
        self.assertEqual(unresolved["status"], "NO_EXPLICIT_PLAYED_STAT")
        self.assertNotIn("replayed_scores", unresolved)

    def test_score_signed_support_and_bad_frozen_histogram(self):
        from v2.hosted_score_audit import replay_score

        self.assertEqual(replay_score({"sample_size": 2, "histogram": [[-2, 1], [2, 1]]}, -2),
                         {"crps": 1.0, "log_loss": 0.6931471805599453, "infinite_log_loss": False})
        for bins in ([[0, 1], [0, 1]], [[0, True]], [[0, 1]]):
            with self.subTest(bins=bins), self.assertRaises(ValueError):
                replay_score({"sample_size": 2, "histogram": bins}, 0)

    def test_prior_day_inventory_reads_original_envelopes_and_checks_raw_bytes(self):
        from datetime import date

        morning = (date.fromisoformat(DAY) + timedelta(days=1)).isoformat()
        self.original_final()
        ref = core.digest(self.final)
        record = source.final_rows("NBA", self.game, self.final)
        record["source"]["ref"] = ref
        path = f"finals/{DAY}/NBA_{self.eid}.json"
        self.archive.put(path, record)
        command = [sys.executable, "-m", "scripts.v25_final_inventory", "--root", str(self.root),
                   "--morning-day", morning]
        run = subprocess.run(command, capture_output=True, check=True, text=True)
        report = json.loads(run.stdout)
        self.assertTrue(report["complete"])
        self.assertEqual(report["sports"]["NBA"]["verified_finals"], 1)
        self.assertEqual(report["sports"]["NBA"]["events"][0]["source"]["observed_at"], self.final["observed_at"])
        self.assertEqual(report["sports"]["NFL"]["planned_events"], 0)
        self.assertIn(path, report["file_sha256"])

        self.replace(self.final_path, {**self.final, "body": "e30="})
        run = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("RECEIPT_HASH_MISMATCH", run.stdout)

    def detached_retention_fixture(self, label, fault=None, *, destination=None):
        destination = destination if destination is not None else self.root / label
        shutil.copytree(self.root, destination, ignore=shutil.ignore_patterns("grades", label))
        attempts, journals = [], []
        final_path = self.final_path
        real_grade = hosted.app.grade

        class DetachedArchive(hosted.Archive):
            def put(adapter, path, body):
                if path == final_path:
                    attempts.append("source")
                    if fault == "write":
                        raise OSError("synthetic detached write failure")
                    if fault == "readback":
                        return core.digest(body)  # Acknowledged write with no visible receipt.
                if path.startswith("grades/"):
                    attempts.append("grade")
                    self.assertTrue(journals[-1].is_file())
                    self.assertEqual(adapter.get(final_path), self.final)
                return super().put(path, body)

        def run():
            archive = DetachedArchive(destination, clock=lambda: self.now, fetch=self.fetch)

            def grading_with_hook(journal, key, fetch):
                result = real_grade(journal, key, fetch)
                journals.append(journal.path)
                self.assertTrue(journal.path.is_file())
                preserve_before_publication(archive, journal, self.plan, result)
                return result

            # Insert precisely between the owner function's app.grade and Archive.put.
            with patch.object(hosted.app, "grade", side_effect=grading_with_hook):
                return hosted.grade(archive, [self.plan], DAY)

        return destination, run, attempts, journals

    def test_live_journal_preservation_survives_cleanup_and_identical_retry(self):
        dest, run, attempts, journals = self.detached_retention_fixture("preserved")
        result = run()
        self.assertEqual(attempts, ["source", "grade"])
        self.assertFalse(journals[0].exists())
        grade_path, = (dest / "grades" / DAY).glob("*.json")
        original = grade_path.read_bytes()
        self.assertEqual(original, self.grade_path.read_bytes())
        # A fresh reader has no access to either temporary journal.
        detached_reader = hosted.Archive(dest)
        self.assertEqual(detached_reader.get(self.final_path), self.final)
        self.assertEqual(source.decode(detached_reader.get(self.final_path)), source.decode(self.final))
        self.assertEqual(run(), result)
        self.assertEqual(attempts, ["source", "grade", "source", "grade"])
        self.assertFalse(journals[-1].exists())
        self.assertEqual(list((dest / "grades" / DAY).glob("*.json")), [grade_path])
        self.assertEqual(grade_path.read_bytes(), original)
        self.assertEqual(audit.reconcile(dest, DAY)["gate"], "MATCHED")

    def test_live_journal_hook_blocks_grade_on_storage_faults_or_conflict(self):
        for fault, error, reason in (
            ("write", OSError, "synthetic detached write failure"),
            ("readback", ValueError, "MISSING_RECEIPT"),
            ("conflict", RuntimeError, "immutable collision"),
        ):
            with self.subTest(fault=fault):
                dest, run, attempts, journals = self.detached_retention_fixture(fault, fault)
                if fault == "conflict":
                    hosted.Archive(dest).put(self.final_path, {"conflict": True})
                with self.assertRaisesRegex(error, reason):
                    run()
                self.assertEqual(attempts, ["source"])
                self.assertFalse(journals[0].exists())
                self.assertFalse((dest / "grades").exists())
                if fault == "conflict":
                    self.assertEqual(hosted.Archive(dest).get(self.final_path), {"conflict": True})
