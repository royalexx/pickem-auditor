"""Bridge detached Deepnote stages with immutable, hash-checked receipts."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import json
from pathlib import Path
import re
import tempfile
from uuid import uuid4

from scripts import v25_freeze_pipeline as app
from scripts.deepnote_diagnostic_report import EvidenceError, _publish_bytes
from v2 import freeze_pipeline as core, freeze_sources as source


class Archive:
    def __init__(self, root, clock=core.now, fetch=source.fetch):
        self.root = Path(root)
        self.clock = clock
        self.fetch = fetch

    def path(self, relative):
        target = (self.root / relative).resolve()
        if not target.is_relative_to(self.root.resolve()):
            raise ValueError("archive path escape")
        return target

    def put(self, relative, body):
        path = self.path(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        envelope = {"sha256": core.digest(body), "body": body}
        _publish_bytes(path, (core.canonical(envelope) + "\n").encode())
        return envelope["sha256"]

    def get(self, relative):
        path = self.path(relative)
        try:
            envelope = json.loads(path.read_bytes())
        except FileNotFoundError:
            return None
        body = envelope["body"]
        if core.digest(body) != envelope["sha256"]:
            raise ValueError("archive integrity mismatch")
        return body


def name(plan):
    return plan["key"].replace(":", "_")


def schedule(archive, day, sport):
    board = archive.fetch(source.board_url(sport, day))
    events = source.all_events(sport, day, board)
    ref = core.digest(board)
    archive.put(f"sources/{ref}.json", board)
    return events, {"ref": ref, "sha256": board["sha256"], "observed_at": board["observed_at"]}


def collect(archive, day, sport):
    games, _ = schedule(archive, day, sport)
    statuses = Counter()
    for game in games:
        relative = f"finals/{day}/{sport}_{game['id']}.json"
        try:
            if game["status"] not in app.FINALS:
                statuses["not_final"] += 1
                continue
            old = archive.get(relative)
            if old is None:
                receipt = archive.fetch(source.box_url(sport, game["id"]))
                final = source.final_rows(sport, game, receipt)
                ref = core.digest(receipt)
                archive.put(f"sources/{ref}.json", receipt)
                final["source"]["ref"] = ref
                archive.put(relative, final)
            statuses["final"] += 1
        except (EvidenceError, *app.INPUT_ERRORS) as exc:
            statuses["blocked_" + type(exc).__name__] += 1
    return {"day": day, "sport": sport, **statuses}


def prepare(archive, day, bootstrap=False):
    day_start = date.fromisoformat(day)
    lookback = [(day_start - timedelta(days=1), sport) for sport in app.SPORTS]
    if bootstrap:
        lookback += [(day_start - timedelta(days=n), sport)
                     for n in range(2, 11) for sport in ("NBA", "NHL")]
        lookback += [(day_start - timedelta(days=n), "NFL") for n in range(2, 36)
                     if (day_start - timedelta(days=n)).weekday() in (0, 3, 5, 6)]
    def job(item):
        slate, sport = item
        try:
            return collect(archive, slate.isoformat(), sport)
        except (EvidenceError, *app.INPUT_ERRORS) as exc:
            return {"sport": sport, "day": slate.isoformat(), "blocked_" + type(exc).__name__: 1}
    with ThreadPoolExecutor(max_workers=6) as pool:
        collected = list(pool.map(job, lookback))
    at = archive.clock()
    finals = []
    for path in archive.root.glob("finals/*/*.json"):
        if path.parent.name < (day_start - timedelta(days=60)).isoformat():
            continue
        final = archive.get(path.relative_to(archive.root))
        if final:
            finals.append(final)
    model = core.parameters(finals, at)
    model_hash = core.digest(model)
    archive.put(f"models/{model_hash}.json", model)
    return model_hash, len(model["candidates"]), collected


def plan_day(archive, day, bootstrap=False):
    stored = archive.get(f"days/{day}.json")
    if stored:
        return stored
    scopes, states = [], {}
    for sport in app.SPORTS:
        try:
            games, link = schedule(archive, day, sport)
            eligible = [row for row in games if row["status"] not in app.CANCELED]
            scopes.extend(core.plans(day, sport, eligible, link, core.instant(link["observed_at"])))
            states[sport] = {"status": "VERIFIED", "events": len(games),
                             "canceled": len(games) - len(eligible)}
        except (EvidenceError, *app.INPUT_ERRORS) as exc:
            states[sport] = {"status": "SCHEDULE_BLOCKED", "reason": type(exc).__name__ + ":" + str(exc)}
    ref, candidates, collected = prepare(archive, day, bootstrap)
    bundle = {"day": day, "plans": scopes, "sports": states, "model": ref,
              "candidates": candidates, "collected": collected}
    archive.put(f"days/{day}.json", bundle)
    return bundle


def get_valid(archive, section, ref):
    if not re.fullmatch(r"[0-9a-f]{64}", ref):
        raise ValueError("invalid content reference")
    body = archive.get(f"{section}/{ref}.json")
    if body is None or core.digest(body) != ref:
        raise ValueError("missing or invalid content reference")
    return body


def dispatch(archive, plan, model_ref):
    key = name(plan)
    at = archive.clock()
    if not core.instant(plan["opens_at"]) <= at < core.instant(plan["stop_at"]):
        return "OUTSIDE_WORK_WINDOW"
    try:
        archive.put(f"claims/{key}.json", {"plan": core.digest(plan), "started_at": core.stamp(at),
                                         "attempt": uuid4().hex})
    except EvidenceError:
        if archive.get(f"claims/{key}.json") is not None:
            return "ALREADY_CLAIMED"
        raise
    try:
        seen, link = schedule(archive, plan["day"], plan["sport"])
        schedule_at = core.instant(link["observed_at"])
        active = [row for row in seen if row["status"] not in app.CANCELED]
        expected = {row["id"]: row for row in plan["events"]}
        checked = {row["id"]: row for row in active if row["id"] in expected}
        valid = (set(checked) == set(expected) and (plan["sport"] != "NBA" or len(active) == len(expected))
                 and all(row["status"] in app.UPCOMING and core.same_event(row, expected[eid])
                         for eid, row in checked.items()))
        blocker = None if valid else "OFFICIAL_SCHEDULE_CHANGED"
    except (EvidenceError, *app.INPUT_ERRORS):
        link, blocker = None, "SCHEDULE_RECHECK_BLOCKED"
    model = get_valid(archive, "models", model_ref)
    states = Counter()
    for event in plan["events"]:
        now_at = archive.clock()
        if now_at >= core.instant(plan["stop_at"]):
            break
        rows = []
        reason = blocker
        if reason is None and not at <= schedule_at <= now_at:
            reason = "SCOREBOARD_OUTSIDE_CLAIM_STAGE_WINDOW"
        if reason is None:
            try:
                rows = core.forecast(event, plan, model)
            except ValueError:
                reason = "NO_PREPARED_MODEL_AT_WINDOW_OPEN"
        status = reason or ("FORECAST" if any(row["status"] == "FORECAST" for row in rows)
                            else "NO_QUALIFIED_CANDIDATES")
        packet = {"plan_sha256": core.digest(plan), "at": core.stamp(now_at),
                  "result": {"status": status, "rows": rows,
                             "model_sha256": model_ref, "recheck": link}}
        ident = event["id"]
        prefix = f"stages/{key}/{ident}"
        receipt = archive.put(prefix + ".json", packet)
        # A slow archive write cannot become an eligible completed forecast.
        verified_at = archive.clock()
        if verified_at < core.instant(plan["stop_at"]):
            archive.put(prefix + ".ready.json",
                        {"packet_sha256": receipt, "observed_at": core.stamp(verified_at)})
            states[status] += 1
    return dict(states)


def finalize(archive, plan):
    key = name(plan)
    timestamp = archive.clock()
    deadline = core.instant(plan["deadline"])
    if timestamp < core.instant(plan["seal_at"]):
        return {"status": "NOT_DUE"}
    final = archive.get(f"seals/{key}.json")
    readback = archive.get(f"seals/{key}.check.json")
    if final is None:
        claimed = archive.get(f"claims/{key}.json")
        late = timestamp >= deadline
        events = {}
        for event in plan["events"]:
            eid = event["id"]
            prefix = f"stages/{key}/{eid}"
            try:
                ready = archive.get(prefix + ".ready.json")
                staged = archive.get(prefix + ".json") if ready else None
                admitted = (staged and not late and ready["packet_sha256"] == core.digest(staged)
                            and staged["plan_sha256"] == core.digest(plan)
                            and core.instant(plan["opens_at"]) <= core.instant(staged["at"])
                            <= core.instant(ready["observed_at"]) < core.instant(plan["stop_at"]))
            except (EvidenceError, *app.INPUT_ERRORS):
                events[eid] = {"result": {"status": "STAGED_RECEIPT_UNVERIFIED", "rows": []}}
                continue
            if admitted:
                events[eid] = staged
            else:
                reason = ("FINALIZER_MISSED_DEADLINE" if late else
                          "WORKER_NO_RESULT" if claimed else "WORKER_NEVER_STARTED")
                events[eid] = {"result": {"status": reason, "rows": []}}
        final = {"plan": plan, "plan_sha256": core.digest(plan), "sealed_at": core.stamp(timestamp),
                 "deadline_missed": late, "events": events, "shadow_only": True}
        try:
            archive.put(f"seals/{key}.json", final)
            if archive.get(f"seals/{key}.json") != final:
                raise ValueError("seal could not be independently read back")
        except EvidenceError:
            final = archive.get(f"seals/{key}.json")
            if final is None:
                raise
    if final["plan_sha256"] != core.digest(plan):
        raise ValueError("seal references a different plan")
    if readback is None:
        observed = archive.clock()
        readback = {"sha256": core.digest(final), "observed_at": core.stamp(observed),
                    "on_time": observed < deadline and not final["deadline_missed"]}
        try:
            archive.put(f"seals/{key}.check.json", readback)
        except EvidenceError:
            readback = archive.get(f"seals/{key}.check.json")
            if readback is None:
                raise
    if readback["sha256"] != core.digest(final):
        raise ValueError("seal readback mismatch")
    counts, states, examples = Counter(), Counter(), []
    for event_id, staged in final["events"].items():
        states[staged["result"]["status"]] += 1
        for row in staged["result"]["rows"]:
            counts[row["status"]] += 1
            if readback["on_time"] and row["status"] == "FORECAST" and len(examples) < 6:
                histogram = row["histogram"]
                examples.append({"event": event_id, "player": row["player"], "team": row["team"],
                                 "stat": row["stat"], "mean": round(sum(v * n for v, n in histogram)
                                                                   / row["sample_size"], 3)})
    return {"status": "SEALED" if readback["on_time"] else "MISSED_DEADLINE",
            "readback": readback, "events": dict(states), "rows": dict(counts), "examples": examples,
            "receipt_path": f"seals/{key}.json"}


def grade(archive, plans, day):
    report = {}
    with tempfile.TemporaryDirectory() as temporary:
        journal = core.Journal(Path(temporary) / "grade.db", archive.clock)
        for plan in plans:
            key = name(plan)
            if archive.get(f"seals/{key}.check.json") is None:
                finalize(archive, plan)
            sealed = archive.get(f"seals/{key}.json")
            checked = archive.get(f"seals/{key}.check.json")
            if sealed is None or checked is None or not checked["on_time"]:
                report[plan["key"]] = {"status": "NO_VERIFIED_ON_TIME_SEAL"}
                continue
            for event in sealed["events"].values():
                packet = event["result"]
                if packet["rows"]:
                    journal.save_evidence("sources", get_valid(archive, "sources", packet["recheck"]["ref"]))
                    journal.save_evidence("models", get_valid(archive, "models", packet["model_sha256"]))
            with journal.transaction() as db:
                journal.insert(db, "seals", plan["key"], sealed)
                journal.insert(db, "seal_checks", plan["key"], checked)
            result = app.grade(journal, plan["key"], archive.fetch)
            archive.put(f"grades/{day}/{key}-{core.digest(result)}.json", result)
            grades = Counter(row["status"] for item in result.get("events", {}).values()
                             for row in item["rows"])
            report[plan["key"]] = {"status": result["status"], "rows": dict(grades),
                                   "events": {eid: item["status"] for eid, item in result.get("events", {}).items()},
                                   "report_sha256": core.digest(result)}
    return report


def run(archive, mode, occurrence=None):
    now_at = archive.clock()
    when = core.instant(occurrence) if occurrence else now_at
    day = when.astimezone(core.TORONTO).date().isoformat()
    if abs(now_at - when) > timedelta(hours=2):
        raise ValueError("stale scheduled occurrence")
    if mode in {"morning", "bootstrap"}:
        bundle = plan_day(archive, day, mode == "bootstrap")
        old_day = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
        old = archive.get(f"days/{old_day}.json")
        grades = grade(archive, old["plans"], old_day) if old and mode == "morning" else {}
        ticks = sorted({point for p in bundle["plans"] for point in (p["opens_at"], p["seal_at"])
                        if core.instant(point) > archive.clock()})
        return {"day": day, "sports": bundle["sports"], "candidates": bundle["candidates"],
                "archive_counts": bundle["collected"], "model_sha256": bundle["model"],
                "ticks": ticks, "grades": grades}
    if mode != "tick":
        raise ValueError("unknown operation")
    bundle = archive.get(f"days/{day}.json")
    if bundle is None:
        return {"status": "DAILY_PLAN_MISSING", "day": day}
    results = {}
    # Finalization takes precedence when the close of one slate coincides with
    # the start of another. A worker failure cannot prevent a later close tick.
    for plan in bundle["plans"]:
        if core.instant(plan["seal_at"]) == when:
            try:
                results["seal:" + plan["key"]] = finalize(archive, plan)
            except (EvidenceError, *app.INPUT_ERRORS) as exc:
                results["seal:" + plan["key"]] = {"status": "SEAL_BLOCKED", "error": type(exc).__name__}
    for plan in bundle["plans"]:
        if core.instant(plan["opens_at"]) == when:
            try:
                results["dispatch:" + plan["key"]] = dispatch(archive, plan, bundle["model"])
            except (EvidenceError, *app.INPUT_ERRORS) as exc:
                results["dispatch:" + plan["key"]] = {"status": "DISPATCH_BLOCKED", "error": type(exc).__name__}
    return {"day": day, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("mode", choices=("bootstrap", "morning", "tick"))
    parser.add_argument("--occurrence")
    args = parser.parse_args()
    print(json.dumps(run(Archive(args.root), args.mode, args.occurrence), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
