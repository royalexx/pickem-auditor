"""Admit static fastRhockey NHL box data to the frozen skater replay."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
from datetime import date
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

from research.nhl_sequential.adapter import STATS, read_season

FIELDS = {"shots on goal": "shots_on_goal", "blocked shots": "blocked_shots", "hits": "hits"}
RELEASE = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download"
ASSETS = {"skater_box": "nhl_skater_boxscores", "nhl_schedule": "nhl_schedules", "goalie_box": "nhl_goalie_boxscores"}


def workload(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{1,2}:[0-5]\d", value):
        return None
    minutes, seconds = map(int, value.split(":"))
    total = minutes + seconds / 60
    return round(total, 6) if 0 < total <= 65 else None


def exact_count(value):
    try:
        n = int(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return n if value == n and 0 <= n <= 100 else None


def load_asset(root, kind, end):
    import pyreadr

    path = root / f"{kind}_{end}.rds"
    return pyreadr.read_r(str(path))[None], {
        "url": f"{RELEASE}/{ASSETS[kind]}/{path.name}",
        "sha256": sha256(path.read_bytes()).hexdigest(),
    }


def fixtures_from(rows, season):
    fixtures = {}
    for row in rows.itertuples(index=False):
        gid = str(row.game_id)
        if row.game_type != "R":
            continue
        if not gid.startswith(f"{season}02") or row.game_state not in ("OFF", "FINAL") or gid in fixtures:
            raise ValueError("Invalid regular-season identity")
        day = date.fromisoformat(row.game_date).isoformat()
        if row.home_team_abbr == row.away_team_abbr:
            raise ValueError("Invalid home away pair")
        fixtures[gid] = day, row.home_team_abbr, row.away_team_abbr
    expected = 1271 if season in (2017, 2018) else 1230
    if len(fixtures) != expected:
        raise ValueError(f"Incomplete schedule for {season}: {len(fixtures)}")
    return fixtures


def verify_join(row, fixtures):
    gid = str(row.game_id)
    day, home, away = fixtures[gid]
    pair = (home, away) if row.home_away == "home" else (away, home)
    if row.home_away not in ("home", "away") or row.team_abbrev != pair[0] or row.game_date != day:
        raise ValueError(f"Box/schedule disagreement for {gid}")
    return gid, day, pair


def audit_goalies(rows, fixtures):
    counts, starters = Counter(), Counter()
    for row in rows.itertuples(index=False):
        if str(row.game_id) not in fixtures:
            continue
        gid, _, (team, _) = verify_join(row, fixtures)
        toi, saves, shots = workload(row.toi), exact_count(row.saves), exact_count(row.shots_against)
        if row.starter is True or row.starter == True:  # R logical may be numpy.bool_
            counts["starter_rows"] += 1
            if toi is not None and saves is not None and shots is not None and saves <= shots:
                starters[gid, team] += 1
            else:
                counts["incomplete_starters"] += 1
        elif toi is not None:
            counts["other_played_goalies"] += 1
    counts["games_two_valid_starters"] = sum(
        starters[gid, home] == starters[gid, away] == 1 for gid, (_, home, away) in fixtures.items())
    return counts


def convert(root, output, season):
    schedule, schedule_pin = load_asset(root, "nhl_schedule", season + 1)
    skaters, skater_pin = load_asset(root, "skater_box", season + 1)
    fixtures = fixtures_from(schedule, season)
    tables = defaultdict(list)
    rejects, seen = Counter(), set()
    for row in skaters.itertuples(index=False):
        if str(row.game_id) not in fixtures:
            continue
        gid, day, (team, opponent) = verify_join(row, fixtures)
        player = str(row.player_id)
        if (gid, player) in seen:
            raise ValueError("Duplicate static skater-game")
        seen.add((gid, player))
        if not player.isdigit() or row.position not in ("C", "L", "R", "F", "D"):
            rejects["invalid_identity_or_role"] += 1
            continue
        toi = workload(row.toi)
        if toi is None:
            rejects["zero_or_unavailable_toi"] += 1
            continue
        common = dict(sport="NHL", game_id=gid, game_date=day, season=str(season), team=team,
                      opponent=opponent, position="D" if row.position == "D" else "F",
                      player_id=player, workload=toi, workload_unit="minutes",
                      source_sha256=skater_pin["sha256"], source_url=skater_pin["url"])
        for stat, field in FIELDS.items():
            count = exact_count(getattr(row, field))
            if count is None:
                rejects[f"missing_or_invalid_{field}"] += 1
                continue
            tables[stat].append(dict(common, stat=stat, value=count))
    for stat, rows in tables.items():
        if {r["game_id"] for r in rows} != set(fixtures):
            raise ValueError(f"Incomplete {stat} fixture coverage for {season}")
        folder = output / STATS[stat]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{season}.jsonl.gz"
        raw = b"".join((json.dumps(row, sort_keys=True) + "\n").encode()
                       for row in sorted(rows, key=lambda row: (row["game_date"], row["game_id"], row["player_id"])))
        path.write_bytes(gzip.compress(raw, mtime=0))
    result = {"source_assets": {"schedule": schedule_pin, "skaters": skater_pin}, "rejected": rejects,
              "fixtures": len(fixtures), "rows": {stat: len(rows) for stat, rows in tables.items()}}
    if (root / f"goalie_box_{season + 1}.rds").is_file():
        goalies, goalie_pin = load_asset(root, "goalie_box", season + 1)
        result["source_assets"]["goalies"] = goalie_pin
        result["goalie_inventory"] = audit_goalies(goalies, fixtures)
    return result


def compare(restored, official):
    counts = {}
    stats = ("shots on goal", "blocked shots", "hits")
    for stat in stats:
        a = {(day, gid, pid): row for (day, gid), markets in restored.items() for pid, row in markets.get(stat, {}).items()}
        b = {(day, gid, pid): row for (day, gid), markets in official.items() for pid, row in markets.get(stat, {}).items()}
        common = a.keys() & b.keys()
        counts[stat] = {"matches": len(common), "external_only": len(a.keys()-b.keys()),
                        "warehouse_only": len(b.keys()-a.keys()),
                        "count_mismatches": sum(a[k].count != b[k].count for k in common),
                        "toi_mismatches": sum(abs(a[k].toi-b[k].toi) > .0000011 for k in common),
                        "role_mismatches": sum(a[k].role != b[k].role for k in common),
                        "team_mismatches": sum((a[k].team, a[k].opponent) != (b[k].team, b[k].opponent) for k in common)}
    return counts


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--warehouse", type=Path)
    args = parser.parse_args()
    seasons = {season: convert(args.assets, args.output, season) for season in range(2013, 2019)}
    result = {"seasons": seasons}
    if args.warehouse:
        _, restored, _ = read_season(args.output, 2018)
        _, official, _ = read_season(args.warehouse, 2018)
        result["overlap_2018"] = compare(restored, official)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
