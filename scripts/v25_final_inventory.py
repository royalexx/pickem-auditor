"""Inventory archived prior-day official FINAL receipts in a local evidence copy."""
from __future__ import annotations

import argparse
from datetime import timedelta
import json
from pathlib import Path

from scripts.v25_freeze_pipeline import SPORTS, day_value
from scripts.v25_shadow_reconcile import read_official_final
from v2 import freeze_pipeline as core
from v2.hosted_audit_evidence import ERRORS, Evidence, fail_reason, require


def inventory(root, morning_day):
    day = (day_value(morning_day) - timedelta(days=1)).isoformat()
    evidence = Evidence(root)
    result = {"schema": "v25-final-inventory/1", "toronto_day": day, "sports": {},
              "file_sha256": evidence.files, "complete": False, "issues": []}
    try:
        bundle = evidence.read(f"days/{day}.json")
        require(bundle["day"] == day, "DAY_MISMATCH")
        require(all(plan["sport"] in SPORTS for plan in bundle["plans"]), "INVALID_PLAN_SPORT")
    except ERRORS as exc:
        result["issues"].append(fail_reason(exc))
        return result
    for sport in SPORTS:
        summary = {"events": [], "issues": [], "normalized_receipts": 0, "verified_finals": 0}
        result["sports"][sport] = summary
        try:
            state = bundle["sports"][sport]
            require(state["status"] == "VERIFIED", "SCHEDULE_UNVERIFIED")
            plans = [p for p in bundle["plans"] if p["sport"] == sport]
            require(len(plans) <= 1 if sport == "NBA" else all(len(p["events"]) == 1 for p in plans),
                    "WRONG_SPORT_SCOPE")
            for plan in plans:
                expected, = core.plans(day, sport, plan["events"], plan["schedule"], core.instant(plan["planned_at"]))
                # Collection can be audited across revisions of worker margins.
                # Preserve the original clocks and bind the stable event scope.
                require(all(plan[field] == expected[field] for field in ("key", "day", "events")),
                        "PLAN_EVENT_SCOPE_MISMATCH")
            events = [event for plan in plans for event in plan["events"]]
            require(len(events) == state["events"] - state["canceled"], "PLANNED_DENOMINATOR_MISMATCH")
            require(len({e["id"] for e in events}) == len(events), "DUPLICATE_PLANNED_EVENT")
            summary["planned_events"] = len(events)
            summary["canceled_events"] = state["canceled"]
            for event in events:
                path = f"finals/{day}/{sport}_{event['id']}.json"
                entry = {"event_id": event["id"], "path": path}
                summary["events"].append(entry)
                try:
                    saved = evidence.read(path)
                    require(saved["sport"] == sport and core.same_event(saved["event"], event),
                            "ARCHIVED_FINAL_EVENT_MISMATCH")
                    link = saved["source"]
                    entry["normalized_receipt_source"] = link
                    summary["normalized_receipts"] += 1
                    decoded = read_official_final(evidence, sport, event, link)
                    require(saved["rows"] == decoded["rows"], "ARCHIVED_FINAL_ROWS_MISMATCH")
                    entry.update(status="VERIFIED_FINAL", source=link, official_stat_rows=len(decoded["rows"]))
                    summary["verified_finals"] += 1
                except ERRORS as exc:
                    entry.update(status="UNRESOLVED", reason=fail_reason(exc))
        except ERRORS as exc:
            summary["issues"].append(fail_reason(exc))
    result["complete"] = any(s.get("planned_events") for s in result["sports"].values()) and all(
        not s["issues"] and s["verified_finals"] == s["planned_events"] for s in result["sports"].values()
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--morning-day", required=True, help="Toronto date; inventory covers the previous date")
    args = parser.parse_args()
    try:
        result = inventory(args.root, args.morning_day)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))
    return int(not result["complete"])


if __name__ == "__main__":
    raise SystemExit(main())
