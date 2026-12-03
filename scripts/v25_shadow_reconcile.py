"""Read-only reconciliation of a local copy of the V2.5 hosted receipt archive.

Run with python -m scripts.v25_shadow_reconcile --root ARCHIVE --day YYYY-MM-DD.
Exit 0 for a fully matched nonempty cohort, 1 for incomplete evidence, 2 for
invalid arguments. The JSON report is written only to stdout.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re

from scripts.v25_freeze_pipeline import SPORTS, day_value
from v2 import freeze_pipeline as core, freeze_sources as source


class Gap(ValueError):
    """A missing or contradictory piece of evidence."""


def require(condition, reason):
    if not condition:
        raise Gap(reason)


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "DUPLICATE_JSON_KEY")
        result[key] = value
    return result


class Evidence:
    def __init__(self, root):
        self.root = root.resolve()
        self.files = {}

    def read(self, relative, expected=None):
        path = self.root / relative
        require(path.resolve().is_relative_to(self.root), "ARCHIVE_PATH_ESCAPE")
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            raise Gap(f"MISSING_RECEIPT {relative}") from None
        file_hash = hashlib.sha256(raw).hexdigest()
        old = self.files.setdefault(str(relative), file_hash)
        require(old == file_hash, f"RECEIPT_CHANGED {relative}")
        data = json.loads(raw, object_pairs_hook=unique_fields)
        body = data["body"]
        digest = core.digest(body)
        require(data["sha256"] == digest and expected in (None, digest),
                f"RECEIPT_HASH_MISMATCH {relative}")
        return body


ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError)


def fail_reason(exc):
    return str(exc) if isinstance(exc, Gap) else f"INVALID_RECEIPT {type(exc).__name__}: {exc}"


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


def official_actuals(evidence, sport, event, grade):
    require(grade["status"] == "FINAL", "OFFICIAL_FINAL_UNAVAILABLE")
    link = grade["final_source"]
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
    final = source.final_rows(sport, event, raw)
    return {row_key(row): row["value"] for row in final["rows"]}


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
                    issue = "NO_EXPLICIT_PLAYED_STAT" if row["status"] == "NO_EXPLICIT_PLAYED_STAT" else "UNSUPPORTED_GRADE_ACTUAL"
                elif row["status"] != "SCORED" or type(row.get("actual")) is not int or row["actual"] != actual:
                    issue = "GRADE_ACTUAL_MISMATCH"
        entry = {"forecast_index": index, "identity": key, "status": issue or "OFFICIALLY_GRADED"}
        if not issue:
            entry["actual"] = actuals[key]
            out["officially_graded"] += 1
            out["unresolved"] -= 1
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


def audit_sport(evidence, bundle, day, sport):
    plans = [p for p in bundle["plans"] if p["sport"] == sport]
    summary = {"status": "BLOCKED", "issues": [], "scopes": [], "known_sealed_forecasts": 0,
               "officially_graded": 0, "known_unresolved": 0, "events_with_unknown_seals": None}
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
        if not events:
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
        complete = (not summary["events_with_unknown_seals"] and not summary["known_unresolved"]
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
    report = {"schema": "v25-hosted-seal-grade-audit/1", "day": day, "gate": "BLOCKED",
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
    args = parser.parse_args()
    try:
        report = reconcile(args.root, args.day)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return int(report["gate"] != "MATCHED")


if __name__ == "__main__":
    raise SystemExit(main())
