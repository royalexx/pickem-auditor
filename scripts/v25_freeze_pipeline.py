"""Run the roster-free V2.5 shadow on a single supervised Linux host."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, timedelta
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import time

from v2.evaluation import crps_ensemble
from v2 import freeze_pipeline as core
from v2 import freeze_sources as source

SPORTS = ("NBA", "NHL", "NFL")
UPCOMING = {"STATUS_SCHEDULED", "FUT", "PRE"}
FINALS = {"STATUS_FINAL", "FINAL", "OFF"}
CANCELED = {"STATUS_POSTPONED", "STATUS_CANCELED", "PPD", "CANCELLED"}
INPUT_ERRORS = (OSError, ValueError, TypeError, KeyError)
DAY_FORMAT = re.compile(r"\d{4}-\d{2}-\d{2}")


def day_value(raw):
    if not DAY_FORMAT.fullmatch(raw):
        raise ValueError("use a Toronto date in YYYY-MM-DD format")
    return date.fromisoformat(raw)


def schedule(journal, day, sport, fetch):
    receipt = fetch(source.board_url(sport, day))
    ref = journal.save_evidence("sources", receipt)
    events = source.all_events(sport, day, receipt)
    link = {"ref": ref, "sha256": receipt["sha256"], "observed_at": receipt["observed_at"]}
    return events, link


def plan_day(journal, day, fetch=source.fetch):
    result = {"day": day, "sports": {}, "timers": []}
    for sport in SPORTS:
        try:
            rows, link = schedule(journal, day, sport, fetch)
            # Pin the earliest game even if it already started. A planner that
            # ran late cannot move a common NBA cutoff to a later game.
            active = [row for row in rows if row["status"] in UPCOMING | FINALS |
                      {"STATUS_IN_PROGRESS", "STATUS_HALFTIME", "LIVE", "CRIT"}]
            unsupported = [row for row in rows if row not in active and row["status"] not in CANCELED]
            if unsupported:
                raise ValueError("unrecognized official schedule status")
            plans = core.plans(day, sport, active, link, core.instant(link["observed_at"]))
            result["sports"][sport] = {
                "status": "SCHEDULE_VERIFIED", "games": len(rows), "eligible_jobs": len(plans),
                "excluded": [row for row in rows if row not in active], "schedule_sha256": link["sha256"],
            }
            for job in plans:
                revision = journal.register(job)
                with journal.transaction(write=False) as db:
                    current = journal.get(db, "plans", job["key"])
                result["timers"].append(timer(current, revision))
        except INPUT_ERRORS as exc:
            result["sports"][sport] = {"status": "SCHEDULE_BLOCKED", "reason": type(exc).__name__ + ":" + str(exc)}
    journal.save_evidence("sources", {"kind": "daily_planning_receipt", **result})
    return result


def timer(plan, revision):
    return {"key": plan["key"], "revision": revision, "dispatch": plan["opens_at"],
            "stop_at": plan["stop_at"], "finalize": plan["seal_at"], "deadline": plan["deadline"]}


def ingest_final(journal, sport, event, receipt):
    final = source.final_rows(sport, event, receipt)
    final["source"]["ref"] = journal.save_evidence("sources", receipt)
    key = f"{sport}/{event['id']}"
    with journal.transaction() as db:
        existing = journal.get(db, "finals", key)
        if existing is None:
            journal.insert(db, "finals", key, final)
        elif existing["rows"] != final["rows"] or not core.same_event(existing["event"], final["event"]):
            raise ValueError("conflicting official final, first snapshot preserved")
    return final


def load_final(journal, sport, event, fetch):
    key = f"{sport}/{event['id']}"
    with journal.transaction(write=False) as db:
        saved = journal.get(db, "finals", key)
        if saved:
            ref = saved["source"]["ref"]
            receipt = journal.get(db, "sources", ref)
            if core.digest(receipt) != ref:
                raise ValueError("archived final source digest mismatch")
    if saved is None:
        return ingest_final(journal, sport, event, fetch(source.box_url(sport, event["id"])))
    verified = source.final_rows(sport, event, receipt)
    verified["source"]["ref"] = ref
    if not core.same_event(saved["event"], verified["event"]) or verified["rows"] != saved["rows"]:
        raise ValueError("archived normalized final disagrees with source")
    return verified


def collect_day(journal, day, fetch=source.fetch):
    """Collect completed-game observations outside the forecasting window."""
    report = {"day": day, "sports": {}, "rejected": []}
    for sport in SPORTS:
        try:
            events, link = schedule(journal, day, sport, fetch)
        except INPUT_ERRORS as exc:
            report["rejected"].append({"sport": sport, "stage": "schedule", "reason": str(exc)})
            continue
        counts = Counter(event["status"] for event in events)
        report["sports"][sport] = {"schedule_sha256": link["sha256"], "games": len(events),
                                   "schedule_states": dict(counts), "captured": 0}
        for event in events:
            if event["status"] not in FINALS:
                continue
            try:
                load_final(journal, sport, event, fetch)
                report["sports"][sport]["captured"] += 1
            except INPUT_ERRORS as exc:
                report["rejected"].append({"sport": sport, "event": event["id"], "reason": str(exc)})
    journal.save_evidence("sources", {"kind": "daily_finals_receipt", **report})
    return report


def prepare(journal):
    prepared_at = journal.clock()
    with journal.transaction(write=False) as db:
        finals = [json.loads(row[0]) for row in db.execute("SELECT body FROM finals")]
    model = core.parameters(finals, prepared_at)
    ref = journal.save_evidence("models", model)
    return {"parameters_sha256": ref, "prepared_at": model["prepared_at"],
            "candidates": len(model["candidates"]), "finals_available": len(finals)}


def select_model(journal, plan):
    with journal.transaction(write=False) as db:
        models = db.execute("SELECT id, body FROM models ORDER BY json_extract(body, '$.prepared_at') DESC, id")
        for ref, body in models:
            model = json.loads(body)
            when = core.instant(model["prepared_at"])
            opened = core.instant(plan["opens_at"])
            if opened - timedelta(days=2) <= when <= opened:
                if core.digest(model) != ref:
                    raise ValueError("model artifact digest mismatch")
                return ref, model
    return None, None


def load_plan(journal, key, revision):
    with journal.transaction(write=False) as db:
        plan = journal.get(db, "plans", key)
    return plan if plan and core.digest(plan) == revision else None


def dispatch(journal, key, revision, fetch=source.fetch):
    plan = load_plan(journal, key, revision)
    if not plan:
        return {"status": "STALE_TIMER"}
    at = journal.clock()
    if not core.instant(plan["opens_at"]) <= at < core.instant(plan["stop_at"]):
        return {"status": "OUTSIDE_WORK_WINDOW"}
    try:
        rows, link = schedule(journal, plan["day"], plan["sport"], fetch)
        initially = {event["id"]: event for event in plan["events"]}
        visible = {event["id"]: event for event in rows if event["status"] in UPCOMING}
    except INPUT_ERRORS as exc:
        link = None
        reason = "SCHEDULE_RECHECK_BLOCKED:" + type(exc).__name__
    else:
        if plan["sport"] == "NBA":
            # A moved earlier game or already active game can invalidate the
            # whole common slate even when other starts are unchanged.
            due = [row for row in rows if row["status"] not in CANCELED]
        else:
            due = [
                item for item in visible.values() if item["id"] in initially]
        changed = (set(initially) != {row["id"] for row in due} or
                   any(row["id"] not in initially or not core.same_event(initially[row["id"]], row)
                       for row in due))
        if (changed and due and set(initially) <= {row["id"] for row in rows}
                and all(row["status"] in UPCOMING for row in due)):
            replacement, = core.plans(plan["day"], plan["sport"], due, link, core.instant(link["observed_at"]))
            new_revision = journal.register(replacement)
            if new_revision != revision:
                current = load_plan(journal, key, new_revision)
                return {"status": "RESCHEDULED", "timer": timer(current, new_revision) if current else None}
        reason = ("OFFICIAL_SCHEDULE_CHANGED" if changed else
                  "OFFICIAL_EVENT_NOT_PREGAME" if any(row["status"] not in UPCOMING for row in due) else None)
    plan, status = journal.claim(key, revision)
    if plan is None:
        return {"status": status}
    model_ref, model = select_model(journal, plan)
    event_status = {}
    for event in plan["events"]:
        if reason or model is None or event.get("status") not in UPCOMING:
            result = {"status": reason or ("MODEL_UNAVAILABLE" if model is None else "NOT_PREGAME"), "rows": []}
        else:
            rows = core.forecast(event, plan, model)
            result = {"status": "FORECAST" if any(r["status"] == "FORECAST" for r in rows)
                      else "NO_QUALIFIED_CANDIDATES", "rows": rows}
        result.update({"recheck": link, "model_sha256": model_ref})
        event_status[event["id"]] = {"disposition": result["status"],
                                     "write": journal.stage(plan, event["id"], result)}
    return {"status": "WORKER_FINISHED", "events": event_status}


def verified_seal(journal, key):
    with journal.transaction(write=False) as db:
        seal = journal.get(db, "seals", key)
        readback = journal.get(db, "seal_checks", key)
    if (not seal or seal["deadline_missed"] or not readback or not readback["on_time"]
            or readback["sha256"] != core.digest(seal)
            or not core.instant(seal["sealed_at"]) <= core.instant(readback["observed_at"])
                   < core.instant(seal["plan"]["deadline"])):
        return None, None
    return seal, readback


def verify(journal, key):
    seal, readback = verified_seal(journal, key)
    if seal is None:
        return {"status": "NO_VERIFIED_ON_TIME_SEAL"}
    plan = seal["plan"]
    if core.digest(plan) != seal["plan_sha256"]:
        raise ValueError("plan digest mismatch")
    counts = Counter()
    with journal.transaction(write=False) as db:
        for event in plan["events"]:
            staged = seal["events"][event["id"]]
            packet = staged["result"]
            counts[packet["status"]] += 1
            if "at" not in staged:
                continue
            if (staged["plan_sha256"] != seal["plan_sha256"]
                    or not core.instant(plan["opens_at"]) <= core.instant(staged["at"]) < core.instant(plan["stop_at"])):
                raise ValueError("staged receipt outside its original plan or window")
            if not packet["rows"]:
                continue
            schedule_ref = packet["recheck"]
            receipt = journal.get(db, "sources", schedule_ref["ref"])
            if (core.digest(receipt) != schedule_ref["ref"] or receipt["sha256"] != schedule_ref["sha256"]
                    or not core.instant(plan["opens_at"]) <= core.instant(receipt["observed_at"]) <= core.instant(staged["at"])):
                raise ValueError("schedule receipt lineage mismatch")
            rows = source.all_events(plan["sport"], plan["day"], receipt)
            if not any(core.same_event(row, event) and row["status"] in UPCOMING for row in rows):
                raise ValueError("event not confirmed by the recheck")
            model_ref = packet["model_sha256"]
            model = journal.get(db, "models", model_ref)
            if core.digest(model) != model_ref or core.forecast(event, plan, model) != packet["rows"]:
                raise ValueError("frozen rows do not match prepared parameters")
    return {"status": "VERIFIED_SHADOW_SEAL", "sha256": readback["sha256"],
            "event_states": dict(counts)}


def grade(journal, key, fetch=source.fetch):
    verification = verify(journal, key)
    if verification["status"] != "VERIFIED_SHADOW_SEAL":
        return verification
    seal, readback = verified_seal(journal, key)
    report = {"status": "GRADED", "seal_sha256": readback["sha256"], "events": {}}
    sport = seal["plan"]["sport"]
    for event in seal["plan"]["events"]:
        packet = seal["events"][event["id"]]["result"]
        rows = [row for row in packet["rows"] if row["status"] == "FORECAST"]
        item = {"forecast_rows": len(rows), "rows": [], "status": packet["status"]}
        report["events"][event["id"]] = item
        if not rows:
            continue
        try:
            final = load_final(journal, sport, event, fetch)
        except INPUT_ERRORS as exc:
            item.update(status="FINAL_BLOCKED", reason=str(exc))
            continue
        item.update(status="FINAL", final_source=final["source"])
        actuals = {(row["player"], row["team"], row["stat"]): row["value"] for row in final["rows"]}
        for row in rows:
            ident = tuple(row[field] for field in ("player", "team", "stat"))
            actual = actuals.get(ident)
            result = {"player": ident[0], "team": ident[1], "stat": ident[2],
                      "status": "NO_EXPLICIT_PLAYED_STAT" if actual is None else "SCORED"}
            if actual is not None:
                samples = [value for value, count in row["histogram"] for _ in range(count)]
                frequency = samples.count(actual)
                result.update(actual=actual, crps=crps_ensemble(samples, actual),
                              log_loss=-math.log(frequency / len(samples)) if frequency else None,
                              infinite_log_loss=frequency == 0)
            item["rows"].append(result)
    ref = journal.save_evidence("sources", {"kind": "shadow_grade", **report})
    return {**report, "report_sha256": ref}


def morning(journal, day, fetch=source.fetch):
    """Once a day, eliminate provider calls from the actual deadline closer."""
    planning = plan_day(journal, day.isoformat(), fetch)
    previous = day - timedelta(days=1)
    collected = collect_day(journal, previous.isoformat(), fetch)
    artifact = prepare(journal)
    with journal.transaction(write=False) as db:
        old_jobs = [key for key, in db.execute("SELECT id FROM seals WHERE substr(id, 1, 10) = ?",
                                              (previous.isoformat(),))]
    grades = {}
    for key in old_jobs:
        report = grade(journal, key, fetch)
        grades[key] = {"status": report["status"], "report_sha256": report.get("report_sha256"),
                       "states": {event: value["status"] for event, value in report.get("events", {}).items()}}
    return {"plan": planning, "collection": collected, "parameters": artifact, "grades": grades}


def registered_timers(journal, role):
    timers = []
    with journal.transaction(write=False) as db:
        for key, body in db.execute("SELECT id, body FROM plans WHERE instr(id, ':') > 0"):
            marker = "claims" if role == "dispatch" else "seal_checks"
            if journal.get(db, marker, key) or journal.get(db, "seals", key) and role == "dispatch":
                continue
            plan = json.loads(body)
            timers.append(timer(plan, core.digest(plan)))
    return timers


def supervise(journal, role, until):
    """Independent local timer process. Checks SQLite only, never the providers."""
    children = {}
    while journal.clock() < until:
        at = journal.clock()
        for identity, (child, expires) in tuple(children.items()):
            if child.poll() is not None:
                del children[identity]
            elif at >= expires:
                child.kill()
                child.wait()
                del children[identity]
        for entry in registered_timers(journal, role):
            identity = (entry["key"], entry["revision"])
            if identity in children or at < core.instant(entry[role]):
                continue
            expires = core.instant(entry["stop_at" if role == "dispatch" else "deadline"])
            if role == "dispatch" and at >= expires:
                continue
            if role == "finalize":
                # Even after an outage the finalizer must leave a failure receipt.
                expires = max(expires, at + timedelta(seconds=20))
            cmd = [sys.executable, "-m", "scripts.v25_freeze_pipeline", "--db", str(journal.path),
                   role, *identity]
            children[identity] = (subprocess.Popen(cmd), expires)
        time.sleep(1)
    for child, _ in children.values():
        if child.poll() is None:
            child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    modes = parser.add_subparsers(dest="mode", required=True)
    for name in ("plan", "collect", "morning"):
        modes.add_parser(name).add_argument("day", type=day_value)
    for name in ("dispatch", "finalize", "grade", "verify"):
        mode = modes.add_parser(name)
        mode.add_argument("key")
        if name in ("dispatch", "finalize"):
            mode.add_argument("revision")
    modes.add_parser("prepare")
    watcher = modes.add_parser("supervise")
    watcher.add_argument("role", choices=("dispatch", "finalize"))
    watcher.add_argument("until", type=core.instant)
    args = parser.parse_args(argv)
    journal = core.Journal(args.db)
    if args.mode == "plan":
        result = plan_day(journal, args.day.isoformat())
    elif args.mode == "collect":
        result = collect_day(journal, args.day.isoformat())
    elif args.mode == "morning":
        if args.day != journal.clock().astimezone(core.TORONTO).date():
            parser.error("morning requires the current Toronto date")
        result = morning(journal, args.day)
    elif args.mode == "prepare":
        result = prepare(journal)
    elif args.mode == "dispatch":
        result = dispatch(journal, args.key, args.revision)
    elif args.mode == "finalize":
        result = journal.seal(args.key, args.revision)
        if "receipt" in result:
            result = {"status": result["status"], "key": args.key, "readback": result["readback"],
                      "event_states": {key: value["result"]["status"]
                                       for key, value in result["receipt"]["events"].items()}}
    elif args.mode == "grade":
        result = grade(journal, args.key)
    elif args.mode == "verify":
        result = verify(journal, args.key)
    else:
        supervise(journal, args.role, args.until)
        return
    print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
