"""Normalize pinned hoopR static box and final calendar exports for NBA research."""
import argparse
from collections import Counter
import csv
from datetime import datetime
import gzip
from hashlib import sha256
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from .prior_assist_pool import FRANCHISES
from .sequential_count_adapter import STATS

TORONTO = ZoneInfo("America/Toronto")
YEARS = range(2014, 2019)


def read(path, expected):
    if sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"static release hash mismatch: {path.name}")
    with path.open(newline="", encoding="utf-8") as source:
        return list(csv.DictReader(source))


def normalize(boxes, schedule, season):
    games, seen = {}, set()
    ledger = Counter()
    for row in schedule:
        if row["season_type"] != "2" or not {row["home_abbreviation"], row["away_abbreviation"]} <= FRANCHISES:
            continue
        event = row["game_id"]
        if event in games or row["season"] != str(season) or row["status_type_name"] != "STATUS_FINAL":
            raise ValueError("invalid regular-season final calendar")
        start = datetime.fromisoformat(row["date"])
        if start.utcoffset() is None:
            raise ValueError("schedule start lacks explicit timezone")
        day = start.astimezone(TORONTO).date().isoformat()
        games[event] = day, row["home_id"], row["away_id"], row["home_abbreviation"], row["away_abbreviation"]

    output = []
    for row in boxes:
        event, player = row["game_id"], row["athlete_id"]
        if event not in games:
            ledger["outside_final_franchise_calendar"] += 1
            continue
        identity = event, player
        if identity in seen or not player.isdigit() or row["season"] != str(season) or row["season_type"] != "2":
            raise ValueError("bad player game identity")
        seen.add(identity)
        day, home_id, away_id, home, away = games[event]
        team, opponent = (home, away) if row["team_id"] == home_id else (away, home)
        if (row["team_id"] not in (home_id, away_id) or row["team_abbreviation"] != team
                or row["opponent_team_abbreviation"] != opponent):
            raise ValueError("box team disagrees with final calendar")
        if row["did_not_play"] == "TRUE":
            ledger["explicit_dnp"] += 1
            continue
        raw = row["minutes"]
        if ":" in raw:
            whole, seconds = raw.split(":")
            if not whole.isdigit() or not seconds.isdigit() or not 0 <= int(seconds) < 60:
                raise ValueError("invalid minute clock")
            minutes = int(whole) + int(seconds) / 60
        else:
            minutes = float(raw) if raw else 0
        if row["did_not_play"] != "FALSE" or not 0 < minutes <= 65:
            ledger["unknown_or_nonpositive_minutes"] += 1
            continue
        stats = {stat: int(row[stat]) for stat in STATS if row[stat].isdigit()}
        if len(stats) != len(STATS):
            ledger["missing_one_or_more_counts"] += 1
        output.append({"game_date": day, "game_id": event, "season": str(season),
                       "player_id": player, "team": team, "opponent": opponent,
                       "home": team == home, "position": row["athlete_position_abbreviation"],
                       "workload": minutes, "stats": stats})
    covered = {row["game_id"] for row in output}
    ledger.update(calendar_games=len(games), played_box_games=len(covered), played_rows=len(output))
    gaps = [{"game_id": event, "game_date": games[event][0]} for event in sorted(games.keys() - covered)]
    return sorted(output, key=lambda row: (row["game_date"], row["game_id"], row["player_id"])), ledger, gaps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("static_directory", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    for stat in STATS:
        (args.output / stat).mkdir(parents=True, exist_ok=True)
    summary = {}
    for season in YEARS:
        names = [f"{stem}_{season}.csv" for stem in ("player_box", "nba_schedule")]
        files = [read(args.static_directory / name, manifest[name]["sha256"]) for name in names]
        rows, ledger, gaps = normalize(*files, season)
        summary[season] = dict(ledger, calendar_without_played_box=gaps)
        for stat in STATS:
            with (args.output / stat / f"{season}.jsonl.gz").open("xb") as dest:
                with gzip.GzipFile(fileobj=dest, mode="wb", mtime=0, filename="") as stream:
                    for row in rows:
                        if stat in row["stats"]:
                            fields = {key: val for key, val in row.items() if key != "stats"}
                            fields.update(sport="NBA", stat=stat, value=row["stats"][stat])
                            stream.write((json.dumps(fields, sort_keys=True) + "\n").encode())
    print(json.dumps(summary, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
