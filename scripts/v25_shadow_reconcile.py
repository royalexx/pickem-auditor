"""Read-only reconciliation of a local copy of the V2.5 hosted receipt archive.

Run with python -m scripts.v25_shadow_reconcile --root ARCHIVE --day YYYY-MM-DD.
Exit 0 for a fully matched nonempty cohort, 1 for incomplete evidence, 2 for
invalid arguments. The JSON report is written only to stdout.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from scripts.v25_freeze_pipeline import CANCELED, SPORTS, UPCOMING, day_value
from v2 import freeze_pipeline as core, freeze_sources as source
from v2.hosted_audit_evidence import ERRORS, Evidence, fail_reason, require
from v2.hosted_score_audit import replay_score, reported_score_matches


def row_key(row):
    fields = tuple(row[k] for k in ("player", "team", "stat"))
    require(all(isinstance(v, str) and v for v in fields), "INVALID_ROW_IDENTITY")
    return fields


def verified_seal(evidence, plan):
    key = plan["key"].replace(":", "_")
    seal = evidence.read(f"seals/{key}.json")
    check = evidence.read(f"seals/{key}.check.json")
    require(seal["plan"] == plan and seal["plan_sha256"] == core.digest(plan), "PLAN_HASH_MISMATCH")
    require(check["sha256"] == core.digest(seal), "SEAL_READBACK_HASH_MISMATCH")
    require(seal["shadow_only"] is True and check["on_time"] is True and seal["deadline_missed"] is False
            and core.instant(plan["seal_at"]) <= core.instant(seal["sealed_at"])
            <= core.instant(check["observed_at"]) < core.instant(plan["deadline"]), "SEAL_OUTSIDE_WINDOW")
    require(set(seal["events"]) == {e["id"] for e in plan["events"]}, "SEAL_EVENT_SET_MISMATCH")
    return seal


def grade_bundle(evidence, plan, seal):
    key = plan["key"].replace(":", "_")
    directory = Path("grades") / plan["day"]
    folder = evidence.root / directory
    require(folder.resolve().is_relative_to(evidence.root), "ARCHIVE_PATH_ESCAPE")
    paths = sorted(folder.glob(f"{key}-*.json"))
    require(paths, "MISSING_GRADE_RECEIPT")
    require(len(paths) == 1, "AMBIGUOUS_GRADE_RECEIPTS " + " ".join(p.name for p in paths))
    path, = paths
    digest = path.stem[len(key) + 1:]
    require(re.fullmatch(r"[a-f0-9]{64}", digest), "GRADE_FILENAME_HASH_INVALID")
    grade = evidence.read(directory / path.name, digest)
    require(grade["status"] == "GRADED" and grade["seal_sha256"] == core.digest(seal), "GRADE_SEAL_MISMATCH")
    report_body = {k: v for k, v in grade.items() if k != "report_sha256"}
    require(grade["report_sha256"] == core.digest({"kind": "shadow_grade", **report_body}), "GRADE_REPORT_HASH_MISMATCH")
    require(isinstance(grade["events"], dict), "GRADE_EVENTS_INVALID")
    require(set(grade["events"]) <= set(seal["events"]), "UNPLANNED_GRADE_EVENT")
    return grade["events"]


def read_official_final(evidence, sport, event, link):
    ref = link["ref"]
    require(isinstance(ref, str) and re.fullmatch(r"[a-f0-9]{64}", ref), "INVALID_FINAL_REFERENCE")
    raw = evidence.read(f"sources/{ref}.json", ref)
    require(all(link[field] == raw[field] for field in ("sha256", "url", "observed_at")),
            "FINAL_SOURCE_LINK_MISMATCH")
    if sport in ("NBA", "NFL"):
        # The shared decoder verifies the competition ID. Also bind the header
        # when the archived ESPN document supplies it.
        header = source.decode(raw)["header"]
        require(str(header.get("id", event["id"])) == event["id"], "FINAL_HEADER_EVENT_MISMATCH")
    return source.final_rows(sport, event, raw)


def official_actuals(evidence, sport, event, grade):
    require(grade["status"] == "FINAL", "OFFICIAL_FINAL_UNAVAILABLE")
    final = read_official_final(evidence, sport, event, grade["final_source"])
    return {row_key(row): row["value"] for row in final["rows"]}


def verify_dispatch(evidence, plan, event, packet):
    key = plan["key"].replace(":", "_")
    claim = evidence.read(f"claims/{key}.json")
    require(claim["plan"] == core.digest(plan), "CLAIM_PLAN_MISMATCH")
    link = packet["result"]["recheck"]
    ref = link["ref"]
    require(isinstance(ref, str) and re.fullmatch(r"[0-9a-f]{64}", ref), "INVALID_SCOREBOARD_REFERENCE")
    board = evidence.read(f"sources/{ref}.json", ref)
    require(board["observed_at"] == link["observed_at"] and board["sha256"] == link["sha256"],
            "SCOREBOARD_LINK_MISMATCH")
    require(core.instant(plan["opens_at"]) <= core.instant(claim["started_at"])
            <= core.instant(board["observed_at"]) <= core.instant(packet["at"]), "SCOREBOARD_OUTSIDE_CLAIM_STAGE_WINDOW")
    active = {e["id"]: e for e in source.all_events(plan["sport"], plan["day"], board) if e["status"] not in CANCELED}
    expected = plan["events"] if plan["sport"] == "NBA" else [event]
    if plan["sport"] == "NBA":
        require(set(active) == {e["id"] for e in expected}, "SCOREBOARD_SLATE_MISMATCH")
    require(all(e["id"] in active and active[e["id"]]["status"] in UPCOMING and core.same_event(e, active[e["id"]])
                for e in expected), "SCOREBOARD_EVENT_MISMATCH")


def reconcile_event(evidence, bundle, plan, event, packet, grades, grade_error):
    forecasts = []
    out = {"event": event["id"], "issues": [], "sealed_forecasts": None,
           "officially_graded": 0, "unresolved": None, "rows": []}
    try:
        result = packet["result"]
        rows = result["rows"]
        require(isinstance(rows, list), "INVALID_SEALED_ROWS")
        out["stage_status"] = result["status"]
        if rows:
            key = plan["key"].replace(":", "_")
            ready = evidence.read(f"stages/{key}/{event['id']}.ready.json")
            require(ready["packet_sha256"] == core.digest(packet) and packet["plan_sha256"] == core.digest(plan)
                    and result["model_sha256"] == bundle["model"], "STAGE_BINDING_MISMATCH")
            require(core.instant(plan["opens_at"]) <= core.instant(packet["at"])
                    <= core.instant(ready["observed_at"]) < core.instant(plan["stop_at"]), "STAGE_OUTSIDE_WINDOW")
        forecasts = [row for row in rows if row["status"] == "FORECAST"]
        require(bool(forecasts) == (result["status"] == "FORECAST"), "STAGE_STATUS_MISMATCH")
        out["other_sealed_rows"] = dict(Counter(row["status"] for row in rows if row["status"] != "FORECAST"))
        out["sealed_forecasts"] = len(forecasts)
        out["unresolved"] = len(forecasts)
    except ERRORS as exc:
        out["issues"].append(fail_reason(exc))
        return out

    actuals, by_identity = {}, defaultdict(list)
    reason = grade_error
    if forecasts:
        try:
            verify_dispatch(evidence, plan, event, packet)
            out["dispatch_lineage"] = "VERIFIED"
        except ERRORS as exc:
            reason = fail_reason(exc)
            out["dispatch_lineage"] = reason
    try:
        if not reason:
            item = grades.get(event["id"])
            require(item is not None, "MISSING_GRADE_EVENT")
            require(type(item["forecast_rows"]) is int and item["forecast_rows"] == len(forecasts),
                    "GRADE_FORECAST_DENOMINATOR_MISMATCH")
            require(isinstance(item["rows"], list), "INVALID_GRADE_ROWS")
            for row in item["rows"]:
                by_identity[row_key(row)].append(row)
            if forecasts:
                actuals = official_actuals(evidence, plan["sport"], event, item)
    except ERRORS as exc:
        reason = fail_reason(exc)
    if reason:
        out["issues"].append(reason)
    keys = []
    for row in forecasts:
        try:
            keys.append(row_key(row))
        except ERRORS:
            keys.append(None)
    counts = Counter(keys)
    extras = sorted(set(by_identity) - counts.keys())
    if extras:
        out["unmatched_grade_identities"] = [list(k) for k in extras]
        out["issues"].append("ORPHAN_GRADE_ROWS")
    for index, key in enumerate(keys):
        issue = reason
        if key is None or counts[key] != 1:
            issue = "INVALID_FORECAST_IDENTITY" if key is None else "DUPLICATE_FORECAST_IDENTITY"
        elif not issue:
            candidates = by_identity[key]
            if len(candidates) != 1:
                issue = "MISSING_GRADE_ROW" if not candidates else "DUPLICATE_GRADE_IDENTITY"
            else:
                row, = candidates
                actual = actuals.get(key)
                if actual is None:
                    issue = "NO_EXPLICIT_PLAYED_STAT" if row.get("status") == "NO_EXPLICIT_PLAYED_STAT" else "UNSUPPORTED_GRADE_ACTUAL"
                elif row.get("status") != "SCORED" or type(row.get("actual")) is not int or row["actual"] != actual:
                    issue = "GRADE_ACTUAL_MISMATCH"
        entry = {"forecast_index": index, "identity": key, "status": issue or "OFFICIALLY_GRADED"}
        if not issue:
            entry["actual"] = actuals[key]
            out["officially_graded"] += 1
            out["unresolved"] -= 1
            try:
                scores = replay_score(forecasts[index], entry["actual"])
                entry["replayed_scores"] = scores
                entry["score_status"] = "VERIFIED" if reported_score_matches(row, scores) else "SCORE_MISMATCH"
            except ERRORS as exc:
                entry["score_status"] = fail_reason(exc)
            if entry["score_status"] != "VERIFIED":
                out["issues"].append(f"FORECAST_INDEX_{index} {entry['score_status']}")
        out["rows"].append(entry)
    return out


def audit_scope(evidence, bundle, plan):
    out = {"key": plan["key"], "issues": [], "events": []}
    try:
        seal = verified_seal(evidence, plan)
    except ERRORS as exc:
        out["issues"].append(fail_reason(exc))
        return out
    try:
        grades, error = grade_bundle(evidence, plan, seal), None
    except ERRORS as exc:
        grades, error = {}, fail_reason(exc)
        out["issues"].append(error)
    for event in plan["events"]:
        packet = seal["events"][event["id"]]
        out["events"].append(reconcile_event(evidence, bundle, plan, event, packet, grades, error))
    return out


def unexpected_receipts(evidence, day, sport, plans):
    keys = {plan["key"].replace(":", "_") for plan in plans}
    seals = {key + suffix for key in keys for suffix in (".json", ".check.json")}
    unexpected = []
    for directory in (Path("seals"), Path("grades") / day):
        folder = evidence.root / directory
        require(folder.resolve().is_relative_to(evidence.root), "ARCHIVE_PATH_ESCAPE")
        for path in folder.glob(f"{day}_{sport}_*.json"):
            if directory == Path("seals"):
                expected = path.name in seals
            else:
                expected = path.stem.rpartition("-")[0] in keys
            if not expected:
                unexpected.append(str(directory / path.name))
    return sorted(unexpected)


def audit_sport(evidence, bundle, day, sport):
    plans = [p for p in bundle["plans"] if p["sport"] == sport]
    summary = {"status": "BLOCKED", "issues": [], "scopes": [], "known_sealed_forecasts": 0,
               "officially_graded": 0, "verified_scores": 0, "verified_infinite_log_loss": 0,
               "known_unresolved": 0, "events_with_unknown_seals": None}
    try:
        schedule = bundle["sports"][sport]
        require(schedule["status"] == "VERIFIED", "SCHEDULE_UNVERIFIED")
        events = [e for p in plans for e in p["events"]]
        require(type(schedule["events"]) is int and type(schedule["canceled"]) is int
                and 0 <= schedule["canceled"] <= schedule["events"]
                and len(events) == schedule["events"] - schedule["canceled"], "PLANNED_DENOMINATOR_MISMATCH")
        require(len({e["id"] for e in events}) == len(events), "DUPLICATE_PLANNED_EVENT")
        require(len(plans) <= 1 if sport == "NBA" else all(len(p["events"]) == 1 for p in plans), "WRONG_SPORT_SCOPE")
        for plan in plans:
            expected = core.plans(day, sport, plan["events"], plan["schedule"], core.instant(plan["planned_at"]))
            require(expected == [plan], "PLAN_BOUNDARY_MISMATCH")
        summary["planned_events"] = len(events)
        summary["canceled_events"] = schedule["canceled"]
        summary["events_with_unknown_seals"] = len(events)
        unexpected = unexpected_receipts(evidence, day, sport, plans)
        if unexpected:
            summary["unexpected_paths"] = unexpected
            summary["issues"].append("UNPLANNED_RECEIPTS")
        if not events:
            if not unexpected:
                summary["status"] = "NO_PLANNED_EVENTS"
            return summary
        for plan in plans:
            scope = audit_scope(evidence, bundle, plan)
            summary["scopes"].append(scope)
            for item in scope["events"]:
                if item["sealed_forecasts"] is not None:
                    summary["events_with_unknown_seals"] -= 1
                    summary["known_sealed_forecasts"] += item["sealed_forecasts"]
                    summary["known_unresolved"] += item["unresolved"]
                    summary["officially_graded"] += item["officially_graded"]
                    for row in item["rows"]:
                        if row.get("score_status") == "VERIFIED":
                            summary["verified_scores"] += 1
                            summary["verified_infinite_log_loss"] += row["replayed_scores"]["infinite_log_loss"]
        complete = (not summary["issues"] and not summary["events_with_unknown_seals"] and not summary["known_unresolved"]
                    and all(not s["issues"] and all(not e["issues"] for e in s["events"]) for s in summary["scopes"]))
        if complete and summary["officially_graded"]:
            summary["status"] = "MATCHED"
        elif summary["known_sealed_forecasts"]:
            summary["status"] = "PARTIAL"
    except ERRORS as exc:
        summary["issues"].append(fail_reason(exc))
    return summary


def reconcile(root, day):
    day_value(day)
    evidence = Evidence(root)
    report = {"schema": "v25-hosted-seal-grade-audit/2", "day": day, "gate": "BLOCKED",
              "sports": {}, "issues": [], "file_sha256": evidence.files}
    try:
        bundle = evidence.read(f"days/{day}.json")
        require(bundle["day"] == day, "DAY_MISMATCH")
        require(isinstance(bundle["plans"], list) and all(p["sport"] in SPORTS for p in bundle["plans"]),
                "INVALID_PLAN_LIST")
        for sport in SPORTS:
            report["sports"][sport] = audit_sport(evidence, bundle, day, sport)
        statuses = {s["status"] for s in report["sports"].values()}
        if "MATCHED" in statuses and statuses <= {"MATCHED", "NO_PLANNED_EVENTS"}:
            report["gate"] = "MATCHED"
    except ERRORS as exc:
        report["issues"].append(fail_reason(exc))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--day", required=True)
    parser.add_argument("--close-run", type=Path, action="append", default=[],
                        help="exported Deepnote get_run block snapshot (repeat per finalizer run)")
    parser.add_argument("--coordinator-notebook", help="expected notebook ID for the exported runs")
    args = parser.parse_args()
    if bool(args.close_run) != bool(args.coordinator_notebook):
        parser.error("supply both --close-run and --coordinator-notebook")
    try:
        report = reconcile(args.root, args.day)
    except ValueError as exc:
        parser.error(str(exc))
    if args.close_run:
        from scripts.v25_close_run_evidence import compare_runs
        report["close_outputs"] = compare_runs(args.root, args.day, report, args.close_run, args.coordinator_notebook)
        if not report["close_outputs"]["complete"]:
            report["gate"] = "BLOCKED"
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return int(report["gate"] != "MATCHED")


if __name__ == "__main__":
    raise SystemExit(main())
