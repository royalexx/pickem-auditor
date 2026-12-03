"""Emit the frozen assist shape comparison from a local normalized-finals export."""

import argparse
from collections import defaultdict, deque
import hashlib
import json
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

from .offline_forecast import clock, fields, identity, integer, mixture, poisson
from .prior_assist_pool import pool_share


TORONTO = ZoneInfo("America/Toronto")


def forecast(bundle):
    fields(bundle, "plan game_id as_of regular_season_event_ids finals")
    plan = bundle["plan"]
    game = identity(bundle["game_id"])
    cutoff = clock(bundle["as_of"])
    if plan["sport"] != "NBA" or not clock(plan["planned_at"]) <= cutoff <= clock(plan["opens_at"]):
        raise ValueError("expected an NBA plan available by the pre-opening cutoff")
    target, = [event for event in plan["events"] if event["id"] == game]
    tip = clock(target["start"])
    day = tip.astimezone(TORONTO).date().isoformat()
    if day != plan["day"] or cutoff >= tip:
        raise ValueError("target is not a pregame event on the planned date")
    regular = set(map(identity, bundle["regular_season_event_ids"]))
    if game not in regular:
        raise ValueError("target requires explicit regular-season scope")

    available, seen = [], set()
    for final in bundle["finals"]:
        if final["sport"] != "NBA":
            continue
        event = final["event"]
        key = identity(event["id"])
        if key not in regular or key == game:
            continue
        start = clock(event["start"])
        if start.astimezone(TORONTO).date().isoformat() >= day:
            continue
        observed = clock(final["source"]["observed_at"])
        if observed > cutoff:
            continue
        if event["status"] != "STATUS_FINAL" or not start < observed or key in seen:
            raise ValueError("invalid or duplicate eligible final")
        seen.add(key)
        available.append((start, key, final))

    player_history = defaultdict(lambda: deque(maxlen=5))
    team_history = defaultdict(lambda: deque(maxlen=5))
    latest_team = {}
    ineligible = []
    for _, key, final in sorted(available):
        event = final["event"]
        sides = {identity(event["home"]): {}, identity(event["away"]): {}}
        if len(sides) != 2:
            raise ValueError("expected two distinct prior teams")
        players = set()
        for row in final["rows"]:
            if row["stat"] != "assists":
                continue
            player, team = identity(row["player"]), row["team"]
            if player in players or team not in sides:
                raise ValueError("duplicate player or invalid prior team")
            players.add(player)
            sides[team][player] = integer(row["value"])
            latest_team[player] = team
        if min(map(len, sides.values())) < 5:
            ineligible.append(key)
            continue
        for team, members in sides.items():
            pool = sum(members.values())
            team_history[team].append(pool)
            for player, count in members.items():
                player_history[team, player].append((count, pool))

    records = []
    for player, team in sorted(latest_team.items()):
        if team not in (target["home"], target["away"]):
            continue
        history, pools = player_history[team, player], team_history[team]
        laws = {}
        record = {"player_id": player, "team": team, "stat": "assists", "laws": laws}
        records.append(record)
        if len(history) < 5 or len(pools) < 5:
            record["abstention"] = "insufficient_prior_history"
            continue
        counts, historical_pools = zip(*history)
        share = pool_share(counts, historical_pools)
        rates = tuple(share * pool for pool in pools)
        laws.update(prior_pool=mixture(rates), same_mean_poisson=poisson(mean(rates)))

    return {"schema": "nba_phase7_assist_finals_v1", "status": "UNCERTIFIED/SHADOW",
            "game_id": game, "game_date": day, "tipoff": tip.isoformat(),
            "as_of": cutoff.isoformat(), "conditioning": "played",
            "forecasts": records, "ineligible_prior_pool_games": ineligible}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    payload = args.bundle.read_bytes()
    result = forecast(json.loads(payload))
    result["input_sha256"] = hashlib.sha256(payload).hexdigest()
    encoded = json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    with args.output.open("x", encoding="utf-8") as output:
        output.write(encoded)


if __name__ == "__main__":
    main()
