"""Inventory static NFL tackle credits and participation for the native shadow model."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from scripts.nfl_qb_retrospective_2025 import games, load
from scripts.nfl_qb_starter_volume import index

COMPONENTS = ("def_tackles_solo", "def_tackles_with_assist", "def_tackle_assists")
NATIVE_ROLES = {"LB", "MLB", "OLB", "ILB", "DE", "DT", "NT", "CB", "DB", "S", "FS", "SS"}
ALIASES = {"STL": "LA", "SD": "LAC", "OAK": "LV"}


def team_code(team):
    return ALIASES.get(team, team)


def tackle_credits(row):
    parts = [row.get(field) for field in COMPONENTS]
    if any(value in (None, "") for value in parts):
        return None
    values = [int(value) for value in parts]
    return sum(values) if all(value >= 0 for value in values) else None


def defensive_volume_proxy(row):
    parts = [row.get(field) for field in ("attempts", "carries", "sacks_suffered")]
    if any(value in (None, "") for value in parts):
        return None
    values = [int(value) for value in parts]
    return sum(values) if all(value >= 0 for value in values) else None


def inspect(root, *, defender_rows=None, seasons=range(2013, 2026)):
    schedule = [g for g in games(root, max(seasons), first_season=min(seasons)) if g["season"] in seasons]
    events = defaultdict(list)
    for game in schedule:
        events[game["event_id"]].append(game["team_id"])
    for event, teams in events.items():
        if len(teams) != 2 or teams[0] == teams[1]:
            raise ValueError(f"invalid schedule: {event}")
    key = lambda g: (g["event_id"], team_code(g["team_id"]))
    direct = index(schedule, key)
    weekly = index(schedule, lambda g: (g["season"], int(g["week"][-2:]), team_code(g["team_id"])))
    crosswalk, reverse = defaultdict(set), defaultdict(set)
    for player in load(root, "players.csv"):
        if player["pfr_id"] and player["gsis_id"]:
            crosswalk[player["pfr_id"]].add(player["gsis_id"])
            reverse[player["gsis_id"]].add(player["pfr_id"])
    years, sources = {}, {}
    for year in seasons:
        counters = years[year] = Counter()
        counters["scheduled_team_games"] = sum(g["season"] == year for g in schedule)
        snap_file = f"snap_counts_{year}.csv"
        player_file = f"stats_player_week_{year}.csv"
        if year == 2019 and not (root / player_file).exists():
            player_file = "player_stats_def_2019.csv"
        team_file = f"stats_team_week_{year}.csv"
        file_ok = {name: (root / name).is_file() for name in (snap_file, player_file, team_file)}
        for name, available in file_ok.items():
            if available:
                sources[name] = sha256((root / name).read_bytes()).hexdigest()
        counters["missing_static_files"] = sum(not ok for ok in file_ok.values())
        if not file_ok[player_file] or not file_ok[snap_file]:
            continue
        joined_snaps = {}
        for row in load(root, snap_file):
            if row["game_type"] != "REG" or not row["defense_snaps"]:
                continue
            game_key = row["game_id"], team_code(row["team"])
            if game_key not in direct:
                counters["snap_rows_unbound"] += 1
                continue
            ids = crosswalk[row["pfr_player_id"]]
            player = next(iter(ids)) if len(ids) == 1 else None
            if not player or len(reverse[player]) != 1:
                counters["snap_rows_unresolved_identity"] += 1
                continue
            full_key = *game_key, player
            if full_key in joined_snaps:
                raise ValueError(f"duplicate snap identity: {full_key}")
            joined_snaps[full_key] = int(row["defense_snaps"])
        counters["linked_positive_defensive_snap_rows"] = sum(n > 0 for n in joined_snaps.values())
        proxies = {}
        if file_ok[team_file]:
            for row in load(root, team_file):
                if row["season_type"] != "REG":
                    continue
                game = weekly.get((year, int(row["week"]), team_code(row["team"])))
                if game is None:
                    continue
                if key(game) in proxies:
                    raise ValueError(f"duplicate team proxy: {key(game)}")
                proxies[key(game)] = defensive_volume_proxy(row)
        observed, observed_games, mismatched_games = set(), set(), set()
        matched_weekly = set()
        for row in load(root, player_file):
            if row["season_type"] != "REG" or row["position"] not in NATIVE_ROLES:
                continue
            counters["native_position_weekly_rows"] += 1
            team = team_code(row["team"])
            game = (direct.get((row["game_id"], team)) if "game_id" in row else
                    weekly.get((year, int(row["week"]), team)))
            if game is None or not row["player_id"]:
                counters["weekly_rows_unbound"] += 1
                continue
            opponent = next(t for t in events[game["event_id"]] if t != game["team_id"])
            if row.get("opponent_team") and team_code(row["opponent_team"]) != team_code(opponent):
                counters["weekly_rows_unbound"] += 1
                continue
            full_key = *key(game), row["player_id"]
            if full_key in matched_weekly:
                raise ValueError(f"duplicate defensive outcome identity: {full_key}")
            matched_weekly.add(full_key)
            count = tackle_credits(row)
            if count is None:
                counters["missing_or_invalid_credit_components"] += 1
                continue
            if row.get("def_tackles") not in (None, ""):
                counters["provider_total_comparable_rows"] += 1
                counters["provider_total_differs_from_three_credits"] += int(row["def_tackles"]) != count
            snaps = joined_snaps.get(full_key)
            if snaps is None:
                counters["weekly_credit_missing_linked_snap_row"] += 1
                continue
            if snaps <= 0:
                counters["weekly_credit_zero_defense_snaps"] += 1
                counters["positive_credit_zero_defense_snaps"] += count > 0
                continue
            if count > snaps:
                counters["credits_exceed_defensive_snaps"] += 1
                continue
            observed.add(full_key)
            if defender_rows is not None:
                defender_rows.append({"game_id": game["event_id"], "team": game["team_id"],
                                      "player_id": row["player_id"], "position": row["position"],
                                      "player_defensive_snaps": snaps, "tackles_assists": count})
            observed_games.add(key(game))
            counters["explicit_zero_credits_positive_defense_snaps"] += count == 0
            proxy = proxies.get((game["event_id"], team_code(opponent)))
            if proxy is not None and snaps > proxy:
                counters["defense_snaps_exceed_opponent_weekly_play_proxy"] += 1
                mismatched_games.add(key(game))
        counters["positive_snap_rows_without_native_position_weekly_row"] = sum(
            n > 0 and k not in matched_weekly for k, n in joined_snaps.items())
        counters["qualified_observed_defender_games"] = len(observed)
        counters["team_games_with_qualified_observed_defender"] = len(observed_games)
        counters["team_games_with_snap_above_proxy"] = len(mismatched_games)
    for name in ("games.csv", "players.csv"):
        sources[name] = sha256((root / name).read_bytes()).hexdigest()
    return {"years": years, "source_sha256": sources, "estimand": "weekly_three_credit_sum_observed_defense",
            "native_team_defense_pbp_denominator_in_input_set": False, "forecast_count": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(inspect(args.source_directory), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
