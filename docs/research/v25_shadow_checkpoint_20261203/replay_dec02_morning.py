"""Replay the pinned December 2 grading handoff from an authorized local copy."""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import fmean

from scripts.v25_shadow_reconcile import row_key, verified_seal, verify_dispatch, read_official_final
from v2 import freeze_pipeline as core
from v2.hosted_audit_evidence import Evidence, unique_fields
from v2.hosted_score_audit import verified_support_gap

if not __debug__:
    raise SystemExit("Run with assertions enabled")

root = Path(sys.argv[1])
anchor = Path(__file__).with_name("dec02_morning_aggregate.json").read_bytes()
assert hashlib.sha256(anchor).hexdigest() == (
    "d2d8d989c7d3bf965d1701f0d4b237be55a7c8edad9c39225e3ae6471025f3e3"
), "CHECKPOINT_METADATA_HASH_MISMATCH"
expected = json.loads(anchor)
required = expected["audit_file_sha256"]
entries = list(root.rglob("*"))
assert not any(path.is_symlink() for path in entries), "ARCHIVE_SYMLINK"
observed_paths = {path.relative_to(root).as_posix() for path in entries if not path.is_dir()}
assert observed_paths == required.keys() | {"morning-run.json"}, "ARCHIVE_INVENTORY_MISMATCH"
for path, digest in required.items():
    assert hashlib.sha256((root / path).read_bytes()).hexdigest() == digest, f"ARCHIVE_FILE_HASH_MISMATCH {path}"
run = json.loads((root / "morning-run.json").read_bytes(), object_pairs_hook=unique_fields)
block, = [b for b in run["snapshotBlocks"] if b["id"] == "c8b690f09e37412fb155b59b51d6a212"]
assert (run["runId"], run["notebookId"], run["status"], block["contentHash"]) == (
    "bd9c63c3-e015-4faa-b393-ec0780fa92ca", "1d5e062bd3a64a8db441069f971a046d", "success",
    "sha256:7239887630c062bb90ebb66c4cfb42c4a282a71109c92c74fb80d5b3e7427ef8")
output, = block["outputs"]
assert output["name"] == "stdout" and not output.get("truncated")
assert hashlib.sha256(output["text"].encode()).hexdigest() == expected["stdout_sha256"], "STDOUT_HASH_MISMATCH"
summary = json.loads(output["text"], object_pairs_hook=unique_fields)
assert summary["day"] == "2026-12-03"
expected_dispositions = {
    "2026-12-02:NBA:slate": (656, 96, 11),
    "2026-12-02:NHL:2026020445": (26, 4, 1),
    "2026-12-02:NHL:2026020446": (30, 2, 1),
    "2026-12-02:NHL:2026020447": (33, 3, 1),
}
assert summary["grades"].keys() == expected_dispositions.keys(), "GRADE_SUMMARY_SCOPE_MISMATCH"
for key, (scored, unresolved, finals) in expected_dispositions.items():
    item = summary["grades"][key]
    assert item["status"] == "GRADED" and list(item["events"].values()) == ["FINAL"] * finals
    assert item["rows"] == {"SCORED": scored, "NO_EXPLICIT_PLAYED_STAT": unresolved}, "GRADE_DISPOSITION_MISMATCH"
start, end = (core.instant(run[field]) for field in ("createdAt", "completedAt"))
e = Evidence(root)
day = "2026-12-02"
bundle = e.read(f"days/{day}.json")
report = {"run": {k: run[k] for k in ("runId", "notebookId", "status", "createdAt", "completedAt")},
          "block_id": block["id"], "block_content_hash": block["contentHash"],
          "stdout_sha256": hashlib.sha256(output["text"].encode()).hexdigest(),
          "run_archive_counts": summary["archive_counts"], "run_grade_summary": summary["grades"],
          "nba_collector": {}, "nhl": {}, "audit_file_sha256": e.files,
          "bounded_read_limits": {
              "nba_grade_envelope": "64 KiB connector limit on its single line",
              "nba_collector_sources": "64 KiB connector limit on all 11 single-line envelopes",
              "unreadable_seal_bodies": ["2026-12-02:NBA:slate", "2026-12-02:NHL:2026020447"],
              "nhl_grader_source_envelopes": "File not found on each of the three original reference paths",
          }}
assert {p["key"] for p in bundle["plans"]} == set(summary["grades"])
assert bundle["sports"]["NFL"]["events"] == 0
for plan in bundle["plans"]:
    sport = plan["sport"]
    key = plan["key"]
    results = summary["grades"][key]
    for event in plan["events"]:
        eid = event["id"]
        final = e.read(f"finals/{day}/{sport}_{eid}.json")
        assert final["sport"] == sport and core.same_event(event, final["event"])
        assert start <= core.instant(final["source"]["observed_at"]) <= end
        if sport == "NBA":
            report["nba_collector"][eid] = final["source"]
            continue

        storage_key = key.replace(":", "_")
        grade_digest = results["report_sha256"]
        grade = e.read(f"grades/{day}/{storage_key}-{grade_digest}.json", grade_digest)
        assert grade["status"] == results["status"] == "GRADED"
        body = {k: v for k, v in grade.items() if k != "report_sha256"}
        assert grade["report_sha256"] == core.digest({"kind": "shadow_grade", **body})
        seal_check = e.read(f"seals/{storage_key}.check.json")
        assert seal_check["on_time"] is True and seal_check["sha256"] == grade["seal_sha256"]
        assert core.instant(seal_check["observed_at"]) < core.instant(plan["deadline"])
        item = grade["events"][eid]
        assert set(grade["events"]) == {eid} and item["status"] == "FINAL"
        assert Counter(row["status"] for row in item["rows"]) == results["rows"]
        assert item["forecast_rows"] == len(item["rows"])
        grade_source, collector_source = item["final_source"], final["source"]
        assert grade_source["sha256"] == collector_source["sha256"]
        assert grade_source["url"] == collector_source["url"] and grade_source["ref"] != collector_source["ref"]
        assert start <= core.instant(collector_source["observed_at"]) < core.instant(grade_source["observed_at"]) <= end
        official = read_official_final(e, sport, event, collector_source)
        assert official["rows"] == final["rows"]
        actuals = {row_key(row): row["value"] for row in official["rows"]}
        grade_rows = {row_key(row): row for row in item["rows"]}
        assert len(grade_rows) == len(item["rows"])
        for ident, row in grade_rows.items():
            if ident in actuals:
                assert row["status"] == "SCORED" and type(row["actual"]) is int and row["actual"] == actuals[ident]
            else:
                assert row["status"] == "NO_EXPLICIT_PLAYED_STAT"
                assert all(k not in row for k in ("actual", "crps", "log_loss", "infinite_log_loss"))
        event_report = {"grade_body_sha256": grade_digest, "inner_grade_sha256": grade["report_sha256"],
                        "seal_sha256": grade["seal_sha256"], "collector_source": collector_source,
                        "grade_source_reference_only": grade_source,
                        "verified_actual_status_counts": dict(Counter(r["status"] for r in item["rows"])),
                        "score_replay": None}
        report["nhl"][eid] = event_report
        if not (root / f"seals/{storage_key}.json").is_file():
            continue
        seal = verified_seal(e, plan)
        packet = seal["events"][eid]
        ready = e.read(f"stages/{storage_key}/{eid}.ready.json")
        assert ready["packet_sha256"] == core.digest(packet) and packet["plan_sha256"] == core.digest(plan)
        assert packet["result"]["model_sha256"] == bundle["model"]
        assert core.instant(plan["opens_at"]) <= core.instant(packet["at"]) <= core.instant(
            ready["observed_at"]) < core.instant(plan["stop_at"])
        verify_dispatch(e, plan, event, packet)
        forecasts = [row for row in packet["result"]["rows"] if row["status"] == "FORECAST"]
        assert len(forecasts) == len(grade_rows) and {row_key(row) for row in forecasts} == set(grade_rows)
        scores = []
        gaps = {cause: Counter() for cause in ("below_support", "above_support", "internal_zero_mass")}
        for forecast in forecasts:
            ident = row_key(forecast)
            if ident in actuals:
                score, gap = verified_support_gap(forecast, grade_rows[ident], actuals[ident])
                scores.append(score)
                if gap is not None:
                    cause, signed_gap = gap
                    gaps[cause][signed_gap] += 1
        finite = [score["log_loss"] for score in scores if not score["infinite_log_loss"]]
        event_report["score_replay"] = {
            "infinite_log_loss_by_cause": {cause: {"count": sum(counts.values()), "signed_gap_counts": dict(counts)}
                                           for cause, counts in gaps.items()},
            "scores_verified": len(scores), "no_explicit_played_stat": len(forecasts)-len(scores),
            "outside_support": len(scores)-len(finite), "finite_log_loss_rows": len(finite),
            "mean_crps": round(fmean(score["crps"] for score in scores), 12),
            "mean_finite_log_loss": round(fmean(finite), 12) if finite else None,
        }

assert len(report["nba_collector"]) == 11 and len(report["nhl"]) == 3
assert json.loads(json.dumps(report)) == expected, "CHECKPOINT_REPLAY_MISMATCH"
print(json.dumps(report, indent=2, sort_keys=True))
