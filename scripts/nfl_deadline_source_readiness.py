"""Read-only audit of archived NFL schedule evidence for the deadline shadow."""

import argparse
from datetime import date
import json
import re

from scripts import v25_deadline_hosted as hosted, v25_freeze_pipeline as pipeline
from v2 import freeze_pipeline as core, freeze_sources as source


def _require_document(archive, path):
    document = archive.get(path)
    if not isinstance(document, dict):
        raise ValueError(f"missing or invalid archive document: {path}")
    return document


def _scoreboard_event(archive, day, event_id, link, label):
    if not isinstance(link, dict):
        raise ValueError(f"missing {label} scoreboard link")
    receipt = hosted.get_valid(archive, "sources", link["ref"])
    if any(receipt[field] != link[field] for field in ("sha256", "observed_at")):
        raise ValueError(f"{label} scoreboard link mismatch")
    # all_events checks the product URL, raw SHA-256, Toronto day, and duplicate IDs.
    events = source.all_events("NFL", day, receipt)
    event = next((item for item in events if item["id"] == event_id), None)
    if event is None:
        raise ValueError(f"{label} event missing")
    if event["status"] not in pipeline.UPCOMING:
        raise ValueError(f"{label} event is not pregame")
    # The shared schedule projection keeps team abbreviations. Recover each
    # side's provider ID from the exact event in the verified source bytes.
    raw_event, = [item for item in source.decode(receipt)["events"]
                  if str(item["id"]) == event_id
                  and core.stamp(core.instant(item["date"])) == event["start"]]
    competition, = raw_event["competitions"]
    team_ids = {item["homeAway"]: str(item["team"]["id"]) for item in competition["competitors"]}
    if any(not re.fullmatch(r"[0-9]+", team_id) for team_id in team_ids.values()):
        raise ValueError(f"{label} scoreboard has an invalid official team ID")
    return event, team_ids


def review(root, day, event_id):
    """Verify the planned and staged NFL event against its two stored scoreboards."""
    if date.fromisoformat(day).isoformat() != day or not re.fullmatch(r"[0-9]{6,12}", event_id):
        raise ValueError("expected a Toronto YYYY-MM-DD date and official NFL event ID")
    archive = hosted.Archive(root)
    bundle = _require_document(archive, f"days/{day}.json")
    key = f"{day}:NFL:{event_id}"
    matches = [plan for plan in bundle["plans"] if plan["key"] == key]
    if bundle["day"] != day or len(matches) != 1:
        raise ValueError("expected one archived NFL event plan for the Toronto date")
    plan, = matches
    planning = plan["schedule"]
    event, team_ids = _scoreboard_event(archive, day, event_id, planning, "planning")
    planned_at = core.instant(planning["observed_at"])
    expected, = core.plans(day, "NFL", [event], planning, planned_at)
    if expected != plan:
        raise ValueError("NFL event plan differs from its archived scoreboard")

    name = hosted.name(plan)
    stage = f"stages/{name}/{event_id}"
    claim = _require_document(archive, f"claims/{name}.json")
    staged = _require_document(archive, stage + ".json")
    ready = _require_document(archive, stage + ".ready.json")
    plan_digest = core.digest(plan)
    staged_digest = core.digest(staged)
    if claim["plan"] != plan_digest or staged["plan_sha256"] != plan_digest:
        raise ValueError("claim or stage refers to another event plan")
    if ready["packet_sha256"] != staged_digest:
        raise ValueError("ready receipt refers to another staged packet")

    opens = core.instant(plan["opens_at"])
    claimed_at = core.instant(claim["started_at"])
    staged_at = core.instant(staged["at"])
    ready_at = core.instant(ready["observed_at"])
    if not planned_at <= opens <= claimed_at <= staged_at <= ready_at < core.instant(plan["stop_at"]):
        raise ValueError("plan, claim, stage or ready timestamp outside NFL worker window")
    result = staged["result"]
    recheck = result.get("recheck")
    current, current_team_ids = _scoreboard_event(archive, day, event_id, recheck, "recheck")
    if not core.same_event(event, current):
        raise ValueError("recheck event identity changed")
    if current_team_ids != team_ids:
        raise ValueError("recheck official team IDs changed")
    if not claimed_at <= core.instant(recheck["observed_at"]) <= staged_at:
        raise ValueError("recheck observation outside claim-to-stage interval")

    return {"status": "NFL_SCHEDULE_EVIDENCE_VERIFIED", "event": event, "team_ids": team_ids,
            "plan_sha256": plan_digest,
            "staged_sha256": staged_digest, "planning": planning, "recheck": recheck,
            "claimed_at": claim["started_at"], "staged_at": staged["at"],
            "ready_at": ready["observed_at"], "worker_status": result["status"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", help="Read-only copy of the hosted evidence root")
    parser.add_argument("day", help="Toronto slate date in YYYY-MM-DD")
    parser.add_argument("event_id", help="Official ESPN NFL event ID")
    args = parser.parse_args()
    try:
        report = review(args.archive, args.day, args.event_id)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(json.dumps({"status": "NFL_SCHEDULE_EVIDENCE_BLOCKED", "reason": str(exc)}, sort_keys=True))
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
