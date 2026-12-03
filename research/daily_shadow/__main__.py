"""Opt-in detached coordinator. Read hosted artifacts, write only to a separate pool."""

import argparse
from collections import Counter
from datetime import date, timedelta
import json
from pathlib import Path
import re
from statistics import fmean

from research.nhl_daily_sog import adapter
from scripts.v25_deadline_hosted import Archive, name
from v2 import freeze_pipeline as core


BLOCKED = {"NBA": "ADAPTER_PENDING", "NFL": "ADAPTER_PENDING", "NHL_OTHER": "NO_ENABLED_ADAPTER"}
PREFIX = "research/nhl-sog-80-20/"


class Gap(ValueError):
    """An unavailable or contradictory input."""


def require(condition, reason):
    if not condition:
        raise Gap(reason)


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "DUPLICATE_JSON_KEY")
        result[key] = value
    return result


class SidecarArchive:
    """Expose only the existing plan/seal/grade readers and isolated output writes."""

    def __init__(self, hosted, pool, clock):
        self.hosted = Archive(hosted.resolve(), clock=clock)
        self.pool = Archive(pool.resolve(), clock=clock)
        self.clock = clock
        require(not self.pool.root.is_relative_to(self.hosted.root)
                and not self.hosted.root.is_relative_to(self.pool.root), "POOL_ARCHIVE_OVERLAP")

    def get(self, path):
        if path.startswith(PREFIX):
            location = self.pool.path(path)
        else:
            require(path.startswith(("days/", "seals/", "grades/", "models/")), "UNSUPPORTED_HOSTED_PATH")
            location = self.hosted.path(path)
        try:
            envelope = json.loads(location.read_bytes(), object_pairs_hook=unique_fields)
        except FileNotFoundError:
            return None
        body = envelope["body"]
        require(envelope["sha256"] == core.digest(body), "ARCHIVE_DIGEST_MISMATCH")
        return body

    def put(self, path, body):
        require(path.startswith(PREFIX) and self.pool.path(path).is_relative_to(self.pool.root / "research"),
                "SIDE_CAR_WRITE_OUTSIDE_NAMESPACE")
        return self.pool.put(path, body)


def day_plans(store, day):
    require(date.fromisoformat(day).isoformat() == day, "INVALID_TORONTO_DATE")
    bundle = store.get(f"days/{day}.json")
    require(bundle is not None, "NORMAL_DAY_PLAN_MISSING")
    require(bundle["day"] == day, "PLAN_DAY_MISMATCH")
    plans = {}
    for plan in bundle["plans"]:
        if plan["sport"] != "NHL":
            continue
        event, = plan["events"]
        event_id = event["id"]
        require(re.fullmatch(r"[0-9]+", event_id) and event_id not in plans
                and plan["key"] == f"{day}:NHL:{event_id}" and plan["day"] == day
                and core.instant(event["start"]).astimezone(core.TORONTO).date().isoformat() == day,
                "INVALID_OR_DUPLICATE_NHL_SCOPE")
        plans[event_id] = plan
    return plans, bundle["sports"].get("NHL", {}).get("status", "UNAVAILABLE")


def guard_history(store, seal, plan):
    event, = plan["events"]
    require(set(seal["events"]) == {event["id"]}, "SEALED_EVENT_SET_MISMATCH")
    packet = seal["events"][event["id"]]
    rows = packet["result"]["rows"]
    if not rows:
        return
    worker = core.instant(packet["at"])
    require(core.instant(plan["opens_at"]) <= worker < core.instant(plan["stop_at"])
            <= core.instant(seal["sealed_at"]), "WORKER_CLOCK_OUTSIDE_WINDOW")
    opens = core.instant(plan["opens_at"])
    model_ref = packet["result"]["model_sha256"]
    require(re.fullmatch(r"[0-9a-f]{64}", model_ref), "INVALID_EMPIRICAL_MODEL_REF")
    model = store.get(f"models/{model_ref}.json")
    require(model is not None and model["model"] == core.MODEL and core.digest(model) == model_ref,
            "WRONG_EMPIRICAL_MODEL")
    prepared = core.instant(model["prepared_at"])
    require(opens - timedelta(days=2) <= prepared <= opens, "EMPIRICAL_MODEL_OUTSIDE_WINDOW")
    require(core.forecast(event, plan, model) == rows, "EMPIRICAL_ROWS_DO_NOT_REPRODUCE")
    for row in rows:
        require(re.fullmatch(r"[0-9]+", row["player"]) and row["team"] in (event["home"], event["away"]),
                "INVALID_CANDIDATE_IDENTITY")
        if row["stat"] != adapter.SOG or row["status"] != "FORECAST" or row["sample_size"] < 5:
            continue
        history = row["history"]
        require(len(history) == len({item["event"] for item in history}) == row["sample_size"],
                "MISSING_OR_DUPLICATE_DATED_HISTORY")
        for item in history:
            start, received = core.instant(item["start"]), core.instant(item["observed_at"])
            require(item["event"] != event["id"] and item["team"] == row["team"]
                    and prepared - timedelta(days=60) <= start < received <= prepared
                    and start.astimezone(core.TORONTO).date().isoformat() < plan["day"]
                    and type(item["value"]) is int and item["value"] >= 0, "HISTORY_OUTSIDE_SCOPE")
        require(sorted(Counter(item["value"] for item in history).items())
                == [tuple(item) for item in row["histogram"]], "HISTORY_HISTOGRAM_MISMATCH")


def issue(store, plan):
    key = name(plan)
    deadline = core.instant(plan["deadline"])
    at = store.clock()
    if at >= deadline:
        return {"status": "DEADLINE_PASSED"}
    checked = store.get(f"seals/{key}.check.json")
    if checked is None:
        return {"status": "WAITING_ON_NORMAL_READBACK"}
    seal = store.get(f"seals/{key}.json")
    require(seal is not None and seal["plan"] == plan and checked["sha256"] == core.digest(seal)
            and checked["on_time"] is True
            and core.instant(plan["seal_at"]) <= core.instant(seal["sealed_at"])
            <= core.instant(checked["observed_at"]) <= at < deadline
            < core.instant(plan["events"][0]["start"]), "NORMAL_READBACK_OUTSIDE_WINDOW")
    guard_history(store, seal, plan)
    status = adapter.freeze_archive(store, plan)
    if status in {"FROZEN", "EXISTING_SIDECAR"}:
        sidecar = store.get(PREFIX + key + ".json")
        ready = store.get(PREFIX + key + ".ready.json")
        require(ready is not None and ready["sha256"] == core.digest(sidecar)
                and sidecar["empirical_seal_sha256"] == checked["sha256"]
                and core.instant(checked["observed_at"]) <= core.instant(sidecar["frozen_at"])
                <= core.instant(ready["read_at"]) < deadline, "UNCONFIRMED_SHADOW_PUBLICATION")
        return {"status": status, "coverage": sidecar["coverage"]}
    return {"status": status}


def settle(store, plan, grade_ref):
    if grade_ref is None or grade_ref.get("status") != "GRADED":
        return {"status": "NO_COMPLETED_NORMAL_GRADE"}, []
    digest = grade_ref["report_sha256"]
    require(re.fullmatch(r"[0-9a-f]{64}", digest), "INVALID_GRADE_REF")
    key = name(plan)
    grade = store.get(f"grades/{plan['day']}/{key}-{digest}.json")
    require(grade is not None and core.digest(grade) == digest, "NORMAL_GRADE_REF_MISMATCH")
    sidecar = store.get(PREFIX + key + ".json")
    if sidecar is None:
        return {"status": "SIDECAR_UNAVAILABLE"}, []
    ready = store.get(PREFIX + key + ".ready.json")
    if ready is None:
        return {"status": "SIDECAR_UNAVAILABLE"}, []
    require(core.digest(sidecar) == ready["sha256"]
            and core.instant(plan["seal_at"]) <= core.instant(sidecar["frozen_at"])
            <= core.instant(ready["read_at"]) < core.instant(plan["deadline"])
            and sidecar["model"] == adapter.forecast_schema()
            and sidecar["model_sha256"] == core.digest(sidecar["model"]), "INVALID_FROZEN_SIDECAR")
    require(set(grade["events"]) == {plan["events"][0]["id"]}, "NORMAL_GRADE_EVENT_SET_MISMATCH")
    item = grade["events"][plan["events"][0]["id"]]
    if item["status"] != "FINAL":
        require(not any(row["status"] == "SCORED" for row in item["rows"]), "SCORED_ROW_IN_NONFINAL_EVENT")
        return {"status": "NORMAL_EVENT_UNRESOLVED", "reason": item["status"],
                "coverage": sidecar["coverage"]}, []
    result = adapter.grade_archive(store, plan, grade)
    if "rows" not in result:
        return result, []
    return {"status": "COMPARED", **{key: result[key] for key in ("coverage", "summary", "official_grade_sha256")}}, result["rows"]


def daily_metrics(rows):
    common = [row for row in rows if all(row[arm]["log_loss"] is not None for arm in ("reference", "challenger"))]
    return {adapter.SPEC[model]: {"paired_n": len(rows), "common_finite_n": len(common),
                                  "crps": fmean(row[arm]["crps"] for row in rows) if rows else None,
                                  "infinite_log_loss": sum(row[arm]["infinite_log_loss"] for row in rows),
                                  "common_finite_log_loss": fmean(row[arm]["log_loss"] for row in common) if common else None}
            for model, arm in (("reference", "reference"), ("model", "challenger"))}


def run(store, day, mode, morning=None):
    plans, normal_status = day_plans(store, day)
    events, scores = {}, []
    grades = {}
    if mode == "score":
        require(morning is not None and date.fromisoformat(morning["day"]) - timedelta(days=1)
                == date.fromisoformat(day), "WRONG_NORMAL_MORNING")
        grades = morning["grades"]
    for eid, plan in plans.items():
        try:
            if mode == "emit":
                events[eid] = issue(store, plan)
            else:
                events[eid], rows = settle(store, plan, grades.get(plan["key"]))
                scores.extend(rows)
        except Exception as exc:
            # A research failure never calls or changes the primary runner.
            events[eid] = {"status": "BLOCKED", "reason": str(exc) if isinstance(exc, Gap) else type(exc).__name__}
    summary = {"day": day, "phase": mode, "normal_nhl_plan_status": normal_status,
               "planned_events": len(plans), "events": events, "blocked_families": BLOCKED,
               "pick_confidence": None, "confidence_status": "NO_AUTHENTIC_AS_OF_CONTRACT"}
    if mode == "score":
        summary["models"] = daily_metrics(scores)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("emit", "score"))
    parser.add_argument("--day", required=True)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--pool", required=True, type=Path)
    parser.add_argument("--normal-morning", type=Path)
    parser.add_argument("--enable-nhl-sog", action="store_true", help="Explicitly opt in to the isolated research family")
    args = parser.parse_args()
    if (args.mode == "score") != (args.normal_morning is not None):
        parser.error("--normal-morning is required only for score")
    if not args.enable_nhl_sog:
        print(json.dumps({"status": "DISABLED", "blocked_families": BLOCKED}))
        return
    morning = (json.loads(args.normal_morning.read_bytes(), object_pairs_hook=unique_fields)
               if args.normal_morning else None)
    print(json.dumps(run(SidecarArchive(args.archive, args.pool, core.now), args.day,
                         args.mode, morning), sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
