"""Read pinned static NFL PBP and aggregate native eligible scrimmage plays."""

import argparse
from collections import Counter, defaultdict
from hashlib import file_digest
import json
from pathlib import Path

from nfl_context_data import PBP_FIELDS, no_play, normalize, one

from scripts.nfl_defense_source_feasibility import inspect, team_code
from scripts.nfl_qb_retrospective_2025 import games, load
from scripts.nfl_rolling_shadow import availability


def source_hash(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def read_pbp(path):
    import polars as pl

    scan = pl.scan_parquet(path)
    names = set(scan.collect_schema().names())
    required = set(PBP_FIELDS) - {"no_play", "play_type"}
    if not required <= names or not {"no_play", "play_type"} & names:
        raise ValueError("native play fields unavailable")
    return scan.select([f for f in PBP_FIELDS if f in names]).collect().to_dicts()


def aggregate(plays, opponents):
    counts, dropped, identities = Counter(), Counter(), {}
    for play in plays:
        game, offense = play["game_id"], play["posteam"]
        pair = game, offense
        if play["season_type"] != "REG":
            dropped["non_regular"] += 1
            continue
        if pair not in opponents:
            dropped["outside_completed_schedule_or_offense_unbound"] += 1
            continue
        if no_play(play):
            dropped["nullified_or_admin"] += 1
            continue
        if one(play["two_point_attempt"]):
            dropped["two_point_attempt"] += 1
            continue
        if not any(one(play[f]) for f in ("pass_attempt", "rush_attempt", "sack", "qb_dropback")):
            dropped["not_native_scrimmage"] += 1
            continue
        if play["defteam"] != opponents[pair]:
            raise ValueError(f"opponent identity mismatch: {pair}")
        play_id = play["play_id"]
        if play_id is None:
            raise ValueError(f"eligible play missing id: {pair}")
        identity = game, play_id
        if identity in identities:
            if identities[identity] != play:
                raise ValueError(f"conflicting PBP duplicate: {identity}")
            dropped["exact_duplicate"] += 1
            continue
        identities[identity] = play
        counts[pair] += 1
    missing = set(opponents) - counts.keys()
    if missing:
        raise ValueError(f"{len(missing)} completed team-games lack eligible PBP")
    return counts, dropped


def season_inputs(root, pbp_root, seasons, *, exclusion_strata=None):
    schedule = [g for g in games(root, max(seasons), first_season=min(seasons)) if g["season"] in seasons]
    defender_rows = []
    inventory = inspect(root, defender_rows=defender_rows, seasons=seasons)
    team_games, by_season, opponents = defaultdict(list), defaultdict(list), {}
    for game in schedule:
        game["available"] = availability(game["kickoff"])
        if game["final_recorded"]:
            by_season[game["season"]].append(game)
            team_games[game["event_id"]].append(game["team_id"])
    for event, teams in team_games.items():
        if len(teams) != 2 or teams[0] == teams[1]:
            raise ValueError(f"invalid finished game: {event}")
        for team, other in (teams, teams[::-1]):
            opponents[event, team] = other
    defense_volumes, report, hashes = {}, {}, {}
    original_schedule = load(root, "games.csv")
    for season in seasons:
        path = pbp_root / f"play_by_play_{season}.parquet"
        hashes[path.name] = source_hash(path)
        plays = read_pbp(path)
        scope = {(g["event_id"], g["team_id"]): opponents[g["event_id"], g["team_id"]]
                 for g in by_season[season]}
        aliases = {(game, team_code(team)): team for game, team in scope}
        alias_count = 0
        for play in plays:
            if play["season_type"] == "REG":
                for field in ("posteam", "defteam"):
                    source = play[field]
                    resolved = aliases.get((play["game_id"], team_code(source)), source)
                    if resolved != source:
                        play[field] = resolved
                        alias_count += 1
        counts, dropped = aggregate(plays, scope)
        # Check each full season against the actual native normalizer. Its player-stat join
        # is tested separately in the source adapter below; here use one dummy defender.
        native_schedule = [{**r, "home_score": int(r["home_score"]), "away_score": int(r["away_score"])}
                           for r in original_schedule if r["season"] == str(season) and r["game_type"] == "REG"
                           and r["home_score"] and r["away_score"]]
        if not native_schedule:
            raise ValueError(f"no completed schedule for {season}")
        native = native_counts(plays, native_schedule, season)
        if native != counts:
            raise ValueError(f"native normalizer volume mismatch: {season}")
        defense_volumes.update({(event, scope[event, team]): n for (event, team), n in counts.items()})
        report[season] = {"completed_team_games": len(scope), "eligible_plays": sum(counts.values()),
                          "native_exact_team_games": len(native), "dropped_pbp": dict(dropped),
                          "raw_rows": len(plays), "historical_team_code_alias_fields": alias_count, "min_volume": min(counts.values()),
                          "max_volume": max(counts.values()), "snap_above_pbp": 0, "qualified_after_pbp_bound": 0}
    game_map = {(g["event_id"], g["team_id"]): g for g in schedule}
    filtered = []
    for row in defender_rows:
        key = row["game_id"], row["team"]
        game = game_map[key]
        volume = defense_volumes.get(key)
        if volume is None:
            continue
        outside = row["player_defensive_snaps"] > volume
        if exclusion_strata is not None:
            for dimension, label in (("recorded_position", row["position"]),
                                     ("season_team", f"{game['season']}/{row['team']}")):
                bucket = exclusion_strata[dimension][label]
                bucket["pre_pbp_bound_rows"] += 1
                bucket["snap_above_pbp"] += outside
        if outside:
            report[game["season"]]["snap_above_pbp"] += 1
            continue
        report[game["season"]]["qualified_after_pbp_bound"] += 1
        filtered.append({**row, "team_defensive_plays": volume, "start_time": game["kickoff"].isoformat(),
                         "available_at": game["available"].isoformat()})
    return schedule, defense_volumes, filtered, {"seasons": report, "pbp_sha256": hashes,
                                                 "weekly_source_sha256": inventory["source_sha256"]}


def native_counts(plays, schedule, season):
    # Use native normalize's existing play loop, bypassing only the independent defender
    # join, which is irrelevant to team volume and is processed with the exact ID crosswalk.
    import nfl_context_data as context

    original = context.source.normalize_season
    first = schedule[0]
    try:
        context.source.normalize_season = lambda *_args, **_kwargs: ([
            {"game_id": first["game_id"], "stat": "tackles + assists"}
        ], {})
        rows = normalize({"pbp": plays, "schedule": schedule, "stats": [], "snaps": []},
                         season=season, until=f"{season + 1}-03-01T00:00:00Z")["teams"]
    finally:
        context.source.normalize_season = original
    return Counter({(t["game_id"], t["team"]): t["plays"] for t in rows})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weekly", type=Path)
    parser.add_argument("pbp", type=Path)
    parser.add_argument("seasons", nargs="+", type=int)
    args = parser.parse_args()
    seasons = sorted(set(args.seasons))
    _, _, _, report = season_inputs(args.weekly, args.pbp, seasons)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
