"""Forecast-only SOG pairs from one already admitted hosted NHL seal."""

import argparse
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path

from research.nhl_sog_tail.model import forecast as empirical_sog_law
from v2.freeze_pipeline import TORONTO, instant, now, plans, stamp
from v2.hosted_audit_evidence import require, unique_fields

SCHEMA = "nhl-sog-hosted-count-pair/1"
SOG = "shots on goal"
MODEL = "nhl-sog-empirical-gamma-poisson-80-20-v1"
TAIL_WEIGHT = 0.20


def forecast(row):
    """Reuse the frozen count prior with the 2013–15-selected pilot weight."""
    return replace(empirical_sog_law(row), tail_weight=TAIL_WEIGHT)


def paired_row(row, event, as_of, day):
    identity = {"player": row["player"], "team": row["team"]}
    try:
        require(row["stat"] == SOG, "UNSUPPORTED_STAT")
        require(row["team"] in (event["home"], event["away"]), "TEAM_OUTSIDE_EVENT")
        if row["status"] != "FORECAST":
            return {**identity, "status": "ABSTAIN", "reason": "UPSTREAM_" + row["status"]}
        law = forecast(row)
        history = row.get("history")
        require(isinstance(history, list), "MISSING_DATED_HISTORY")
        require(len(history) == law.sample_size >= 5, "INSUFFICIENT_DATED_HISTORY")
        require(len({item["event"] for item in history}) == len(history), "DUPLICATE_PRIOR_EVENT")
        dates = []
        for item in history:
            start, observed = instant(item["start"]), instant(item["observed_at"])
            local_date = start.astimezone(TORONTO).date()
            require(item["team"] == row["team"] and item["event"] != event["id"], "PRIOR_IDENTITY_MISMATCH")
            require(as_of - timedelta(days=60) <= start < observed <= as_of
                    and local_date < day, "PRIOR_OUTSIDE_WINDOW")
            require(type(item["value"]) is int and item["value"] >= 0, "INVALID_PRIOR_COUNT")
            dates.append(local_date)
        require(day - max(dates) <= timedelta(days=21), "STALE_PLAYER_HISTORY")
        require(tuple(sorted(Counter(item["value"] for item in history).items())) == law.histogram,
                "BASELINE_COUNTS_MISMATCH")
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        return {**identity, "status": "ABSTAIN", "reason": str(exc)}
    shape, rate = law.parameters
    return {**identity, "status": "FORECAST",
            "comparator": {"family": "empirical", "histogram": law.histogram, "sample_size": law.sample_size},
            "challenger": {"family": MODEL, "empirical_weight": 1 - TAIL_WEIGHT,
                           "tail_weight": TAIL_WEIGHT, "nb_shape": shape, "nb_p": rate / (rate + 1)}}


def validate_locked_game(plan, day, locked_game):
    event, = plan["events"]
    start = instant(event["start"])
    deadline = start - timedelta(minutes=15)
    require(plan["day"] == day and plan["sport"] == "NHL"
            and plan["key"] == f"{day}:NHL:{locked_game['id']}"
            and all(event[key] == locked_game[key] for key in ("id", "start", "home", "away")),
            "LOCKED_PLAN_EVENT_MISMATCH")
    require(instant(plan["deadline"]) == instant(locked_game["deadline"]) == deadline,
            "LOCKED_PLAN_DEADLINE_MISMATCH")
    canonical, = plans(day, "NHL", [event], None, instant(plan["planned_at"]))
    require(all(instant(plan[key]) == instant(canonical[key]) for key in ("opens_at", "stop_at", "seal_at")),
            "LOCKED_PLAN_WINDOW_MISMATCH")


def emit(seal, *, day, issued_at, locked_game):
    plan = seal["plan"]
    validate_locked_game(plan, day, locked_game)
    event, = plan["events"]
    start = instant(event["start"])
    date = start.astimezone(TORONTO).date()
    require(plan["sport"] == "NHL" and plan["day"] == day == date.isoformat(), "NHL_SCOPE_MISMATCH")
    require(plan["key"] == f"{day}:NHL:{event['id']}" and set(seal["events"]) == {event["id"]},
            "PLAN_EVENT_MISMATCH")
    sealed = instant(seal["sealed_at"])
    require(seal["shadow_only"] is True and seal["deadline_missed"] is False
            and instant(plan["seal_at"]) <= sealed < instant(plan["deadline"]) < start,
            "SEAL_OUTSIDE_ISSUANCE_WINDOW")
    require(sealed <= issued_at < instant(plan["deadline"]), "RESEARCH_ISSUANCE_OUTSIDE_PREGAME")
    packet = seal["events"][event["id"]]
    result = packet["result"]
    rows = result["rows"]
    identities = [row["player"] for row in rows]
    require(len(set(identities)) == len(identities), "DUPLICATE_PLAYER")
    forecasts = []
    if rows:
        as_of = instant(packet["at"])
        require(instant(plan["opens_at"]) <= as_of < instant(plan["stop_at"]) <= sealed,
                "WORKER_OUTSIDE_WINDOW")
        forecasts = [paired_row(row, event, as_of, date) for row in rows]
    return {"schema": SCHEMA, "day": day, "scope": plan["key"], "stat": SOG,
            "event": {key: event[key] for key in ("id", "start", "home", "away")}, "sealed_at": seal["sealed_at"], "worker_at": packet.get("at"),
            "issued_at": stamp(issued_at),
            "conditioning": "played_with_explicit_stat", "participation_probability": None,
            "upstream_status": result["status"], "worker_rows": len(rows),
            "dispositions": dict(Counter(row["status"] for row in forecasts)), "rows": forecasts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--day", required=True, help="Locked Toronto cohort date")
    parser.add_argument("--locked-plan", required=True, type=Path)
    parser.add_argument("--locked-plan-sha256", required=True)
    parser.add_argument("seal", type=Path, help="Authorized #217 NHL seal envelope for one event")
    args = parser.parse_args()
    try:
        locked_raw = args.locked_plan.read_bytes()
        require(sha256(locked_raw).hexdigest() == args.locked_plan_sha256, "LOCKED_PLAN_HASH_MISMATCH")
        locked = json.loads(locked_raw, object_pairs_hook=unique_fields)
        require(locked["day"] == args.day, "LOCKED_PLAN_DAY_MISMATCH")
        games = {game["id"]: game for game in locked["games"]}
        require(len(games) == len(locked["games"]), "LOCKED_PLAN_DUPLICATE_GAME")
        raw = args.seal.read_bytes()
        seal = json.loads(raw, object_pairs_hook=unique_fields)["body"]
        event, = seal["plan"]["events"]
        require(event["id"] in games, "EVENT_NOT_IN_LOCKED_PLAN")
        result = emit(seal, day=args.day, issued_at=now(), locked_game=games[event["id"]])
        result["input_file_sha256"] = sha256(raw).hexdigest()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(1, f"FORECAST_INPUT_BLOCKED: {exc}\n")
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
