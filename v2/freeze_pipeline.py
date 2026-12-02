"""Single-host, create-once journal for the V2.5 deadline shadow."""
from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

TORONTO = ZoneInfo("America/Toronto")
MODEL = "PA-V25-FINAL-BOX-EMPIRICAL-1"
# Offsets from the earliest tip for NBA and the individual start for NFL/NHL.
WINDOW_MINUTES = {"NBA": (120, 60), "NFL": (60, 30), "NHL": (65, 15)}
STOP_MARGIN = timedelta(minutes=17)
SEAL_MARGIN = timedelta(minutes=15)
MIN_GAMES = 4
MAX_GAMES = 8
LOOKBACK = timedelta(days=60)


def now():
    return datetime.now(timezone.utc)


def instant(raw):
    value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if value.utcoffset() is None:
        raise ValueError("timezone required")
    return value.astimezone(timezone.utc)


def stamp(value):
    if value.utcoffset() is None:
        raise ValueError("timezone required")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def same_event(left, right):
    return all(left[key] == right[key] for key in ("id", "start", "home", "away"))


def plans(day, sport, events, source, planned_at):
    """A common job for NBA and independent jobs for NFL and NHL."""
    ids = [event["id"] for event in events]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate schedule event")
    for event in events:
        start = instant(event["start"])
        if (start.astimezone(TORONTO).date().isoformat() != day or not event["id"].isdigit()
                or not event["home"] or not event["away"] or event["home"] == event["away"]):
            raise ValueError("invalid schedule event")
    events = sorted(events, key=lambda event: (event["start"], event["id"]))
    batches = ([events] if events else []) if sport == "NBA" else [[event] for event in events]
    opening, freeze = WINDOW_MINUTES[sport]
    result = []
    for batch in batches:
        start = min(instant(event["start"]) for event in batch)
        deadline = start - timedelta(minutes=freeze)
        key = f"{day}:{sport}:{'slate' if sport == 'NBA' else batch[0]['id']}"
        result.append({
            "key": key, "day": day, "sport": sport, "events": batch,
            "planned_at": stamp(planned_at), "schedule": source,
            "opens_at": stamp(start - timedelta(minutes=opening)),
            "stop_at": stamp(deadline - STOP_MARGIN),
            "seal_at": stamp(deadline - SEAL_MARGIN), "deadline": stamp(deadline),
        })
    return result


def parameters(finals, prepared_at):
    """Prepare an auditable empirical baseline from explicit played stats."""
    observations = defaultdict(dict)
    for final in finals:
        start, received = instant(final["event"]["start"]), instant(final["source"]["observed_at"])
        if not prepared_at - LOOKBACK <= start < received <= prepared_at:
            continue
        for row in final["rows"]:
            key = (final["sport"], row["player"], row["stat"])
            record = {
                "start": stamp(start), "event": final["event"]["id"], "team": row["team"],
                "value": row["value"], "source": final["source"]["sha256"],
                "observed_at": stamp(received), "source_ref": final["source"].get("ref"),
            }
            previous = observations[key].setdefault(record["event"], record)
            if previous != record:
                raise ValueError("conflicting observations for one player-game")
    candidates = []
    for (sport, player, stat), records in sorted(observations.items()):
        ordered = sorted(records.values(), key=lambda row: (row["start"], row["event"]))
        candidates.append({
            "sport": sport, "player": player, "stat": stat, "team": ordered[-1]["team"],
            "observations": ordered[-MAX_GAMES:],
        })
    return {"model": MODEL, "prepared_at": stamp(prepared_at), "candidates": candidates}


def forecast(event, plan, model):
    bounds = min(instant(plan["opens_at"]), instant(event["start"]))
    prepared = instant(model["prepared_at"])
    if model["model"] != MODEL or not bounds - timedelta(days=2) <= prepared <= bounds:
        raise ValueError("parameters missing, stale, or prepared after window opening")
    ended = instant(event["start"])
    candidates = []
    for item in model["candidates"]:
        if item["sport"] != plan["sport"] or item["team"] not in (event["home"], event["away"]):
            continue
        rows = [row for row in item["observations"] if row["team"] == item["team"]
                and prepared - LOOKBACK <= instant(row["start"]) < instant(row["observed_at"]) <= prepared
                and instant(row["start"]) < ended
                and row["event"] != event["id"]]
        details = {"player": item["player"], "team": item["team"], "stat": item["stat"]}
        if len(rows) < MIN_GAMES:
            candidates.append({**details, "status": "INSUFFICIENT_PLAYED_HISTORY"})
            continue
        counts = Counter(row["value"] for row in rows)
        candidates.append({
            **details, "status": "FORECAST", "conditioning": "played_with_explicit_stat",
            "participation_probability": None, "betting_eligible": False,
            # Integer counts encode exact probability fractions, including signed yardage.
            "histogram": sorted([value, count] for value, count in counts.items()),
            "sample_size": len(rows), "history": rows,
        })
    return candidates


class Journal:
    """Use one durable local filesystem shared by worker and finalizer processes.

    SQLite WAL supplies cross-process serialization and recovery for local files.
    Deployments on a multi-executor network mount require a different backend.
    """

    def __init__(self, path, clock=now):
        self.path = Path(path)
        self.clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=5)
        try:
            if db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                raise ValueError("local SQLite WAL storage is required")
        finally:
            db.close()
        with self.transaction() as db:
            for table in ("plans", "claims", "staged", "seals", "seal_checks", "sources", "models", "finals"):
                db.execute(f"CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, body TEXT NOT NULL)")

    @contextmanager
    def transaction(self, *, write=True):
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        finally:
            db.close()

    @staticmethod
    def get(db, table, key):
        row = db.execute(f"SELECT body FROM {table} WHERE id=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    @staticmethod
    def insert(db, table, key, body):
        db.execute(f"INSERT INTO {table} VALUES (?, ?)", (key, canonical(body)))

    def save_evidence(self, table, evidence):
        if table not in {"sources", "models"}:
            raise ValueError("unsupported evidence")
        key = digest(evidence)
        with self.transaction() as db:
            if self.get(db, table, key) is None:
                self.insert(db, table, key, evidence)
        return key

    def register(self, plan):
        """Refresh a future revision before claim, with an immutable prior copy."""
        key = plan["key"]
        revision = digest(plan)
        with self.transaction() as db:
            current = self.get(db, "plans", key)
            if current == plan:
                return revision
            if self.get(db, "claims", key) or self.get(db, "seals", key):
                if current is None:
                    raise ValueError("missing original plan")
                return digest(current)
            at = self.clock()
            if at >= instant(plan["stop_at"]) and current:
                return digest(current)
            if current and instant(current["planned_at"]) >= instant(plan["planned_at"]):
                return digest(current)
            # Versioned copies remain available for audit and exact timer comparison.
            if self.get(db, "plans", revision) is None:
                self.insert(db, "plans", revision, plan)
            db.execute("INSERT OR REPLACE INTO plans VALUES (?, ?)", (key, canonical(plan)))
        return revision

    def claim(self, key, revision):
        with self.transaction() as db:
            plan = self.get(db, "plans", key)
            if plan is None or digest(plan) != revision:
                return None, "STALE_TIMER"
            at = self.clock()
            if not instant(plan["opens_at"]) <= at < instant(plan["stop_at"]):
                return None, "OUTSIDE_WORK_WINDOW"
            if self.get(db, "claims", key) or self.get(db, "seals", key):
                return None, "ALREADY_CLAIMED_OR_SEALED"
            self.insert(db, "claims", key, {"plan_sha256": revision, "at": stamp(at)})
        return plan, "CLAIMED"

    def stage(self, plan, event_id, result):
        key = plan["key"]
        with self.transaction() as db:
            now_at = self.clock()
            if now_at >= instant(plan["stop_at"]) or self.get(db, "seals", key):
                return "WRITE_WINDOW_CLOSED"
            claim = self.get(db, "claims", key)
            if not claim or claim["plan_sha256"] != digest(plan):
                raise ValueError("stage without matching claim")
            if event_id not in {event["id"] for event in plan["events"]}:
                raise ValueError("event outside plan")
            self.insert(db, "staged", f"{key}/{event_id}", {
                "at": stamp(now_at), "plan_sha256": digest(plan), "result": result,
            })
        return "STAGED"

    def seal(self, key, revision):
        """Run independently of dispatch. Late finalization creates a failure receipt."""
        with self.transaction() as db:
            plan = self.get(db, "plans", key)
            if plan is None or digest(plan) != revision:
                return {"status": "STALE_TIMER"}
            sealed = self.get(db, "seals", key)
            if sealed is None:
                at = self.clock()
                if at < instant(plan["seal_at"]):
                    return {"status": "NOT_DUE"}
                late = at >= instant(plan["deadline"])
                results = {}
                claim = self.get(db, "claims", key)
                for event in plan["events"]:
                    event_id = event["id"]
                    item = self.get(db, "staged", f"{key}/{event_id}")
                    if item and not late and instant(item["at"]) < instant(plan["stop_at"]):
                        results[event_id] = item
                    else:
                        reason = ("FINALIZER_MISSED_DEADLINE" if late else
                                  "WORKER_NO_RESULT" if claim else "WORKER_NEVER_STARTED")
                        results[event_id] = {"result": {"status": reason, "rows": []}}
                sealed = {"plan": plan, "plan_sha256": revision, "sealed_at": stamp(at),
                          "deadline_missed": late, "events": results, "shadow_only": True}
                self.insert(db, "seals", key, sealed)
        with self.transaction() as db:
            committed = self.get(db, "seals", key)
            if committed != sealed:
                raise ValueError("committed seal readback mismatch")
            checked = self.get(db, "seal_checks", key)
            if checked is None:
                checked_at = self.clock()
                checked = {"sha256": digest(sealed), "observed_at": stamp(checked_at),
                           "on_time": checked_at < instant(plan["deadline"])}
                self.insert(db, "seal_checks", key, checked)
            if checked["sha256"] != digest(sealed):
                raise ValueError("seal readback digest mismatch")
        return {"status": "SEALED" if checked["on_time"] else "MISSED_DEADLINE",
                "receipt": sealed, "readback": checked}
