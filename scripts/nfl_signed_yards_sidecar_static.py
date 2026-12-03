"""Make reconstructed predate and separate settlement bundles from local CSVs."""

import argparse
from collections import defaultdict
import csv
from datetime import datetime, timedelta
from hashlib import file_digest
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.nfl_reception_conversion import read_receptions
from scripts.nfl_rolling_shadow import TORONTO, availability, group, write_once
from scripts.nfl_signed_receiving_yards import signed_labels
from scripts.nfl_signed_yards_sidecar import BUNDLE, WEEKLY, validate_event


def rows(path):
    with path.open(newline="", encoding="utf-8-sig") as stream:
        yield from csv.DictReader(stream)


def select(source, destination, include):
    with source.open(newline="", encoding="utf-8-sig") as inp, destination.open("w", newline="") as out:
        reader = csv.DictReader(inp)
        writer = csv.DictWriter(out, fieldnames=reader.fieldnames)
        writer.writeheader()
        writer.writerows(row for row in reader if include(row))


def start_time(row):
    return datetime.fromisoformat(f"{row['gameday']}T{row['gametime']}").replace(tzinfo=TORONTO)


def verify_schedule(root, event):
    matching = [row for row in rows(root / "games.csv") if row["game_id"] == event["event_id"]]
    if len(matching) != 1:
        raise ValueError("target schedule identity missing or duplicate")
    row = matching[0]
    _, kickoff = validate_event(event)
    if (row["game_type"] != "REG" or set(event["teams"]) != {row["home_team"], row["away_team"]}
            or str(event["espn_event_id"]) != row["espn"] or event["season"] != int(row["season"])
            or event["week"] != int(row["week"]) or kickoff != start_time(row)):
        raise ValueError("target metadata differs from saved schedule")
    return row


def predate(root, event):
    verify_schedule(root, event)
    cutoff, _ = validate_event(event)
    season = event["season"]
    with TemporaryDirectory(prefix="nfl-yards-predate-") as temp:
        filtered = Path(temp)
        past_games = set()

        def include(row):
            if (row["game_type"] != "REG" or row["game_id"] == event["event_id"]
                    or not 2013 <= int(row["season"]) <= season or availability(start_time(row)) > cutoff
                    or not row["home_score"] or not row["away_score"]):
                return False
            if int(row["season"]) == season:
                past_games.add(row["game_id"])
            return True

        select(root / "games.csv", filtered / "games.csv", include)
        (filtered / "players.csv").symlink_to((root / "players.csv").resolve())
        for path in root.glob("*.csv"):
            if path.name in ("games.csv", "players.csv"):
                continue
            if path.stem.endswith(f"_{season}"):
                select(path, filtered / path.name, lambda row: row["game_id"] in past_games)
            elif path.stem.rsplit("_", 1)[-1].isdigit() and int(path.stem.rsplit("_", 1)[-1]) < season:
                (filtered / path.name).symlink_to(path.resolve())
        schedule, records, receptions, sources, _ = read_receptions(filtered, season)
        _, yards, _, _, _ = signed_labels(filtered, season)
    history = []
    for game in schedule:
        key = group(game)
        players = []
        # Eligible target rows can affect the frozen target allocation even if catches are missing.
        previous = records[key]["wr_labels"]
        roles = {p: role for p, (_, _, role) in receptions[key].items()}
        for player, targets in sorted(previous.items()):
            if targets is None:
                continue
            catch_row = receptions[key].get(player)
            yard_row = yards[key].get(player)
            # Role has no effect on target allocation for missing catches.
            players.append({"player_id": player, "role": roles.get(player), "targets": targets,
                            "receptions": catch_row[1] if catch_row else None,
                            "receiving_yards": yard_row[1] if yard_row else None})
        history.append({"event_id": key[0], "team": key[1], "season": game["season"],
                        "week": int(game["week"][-2:]), "kickoff_at": game["kickoff"].isoformat(),
                        "available_at": game["available"].isoformat(), "pool": records[key]["target_pool"],
                        "players": players})
    bridge = sorted({(r["gsis_id"], r["espn_id"]) for r in rows(root / "players.csv")
                     if r["gsis_id"] and r["espn_id"]})
    return {"schema": BUNDLE, "mode": "reconstructed", "observed_at": cutoff.isoformat(), "sources": sources,
            "event": event, "history": history, "players": [
                {"player_id": player, "espn_player_id": espn} for player, espn in bridge]}


def weekly(root, event):
    fixture = verify_schedule(root, event)
    if not fixture["home_score"] or not fixture["away_score"]:
        raise ValueError("target schedule final unavailable")
    _, kickoff = validate_event(event)
    season = event["season"]
    path = root / f"stats_player_week_{season}.csv"
    snaps_path = root / f"snap_counts_{season}.csv"
    gsis_to_pfr, pfr_to_gsis, espn = defaultdict(set), defaultdict(set), defaultdict(set)
    for r in rows(root / "players.csv"):
        if r["gsis_id"] and r["pfr_id"]:
            gsis_to_pfr[r["gsis_id"]].add(r["pfr_id"])
            pfr_to_gsis[r["pfr_id"]].add(r["gsis_id"])
        if r["gsis_id"] and r["espn_id"]:
            espn[r["gsis_id"]].add(r["espn_id"])
    snaps = {}
    for snap in rows(snaps_path):
        if snap["game_id"] == event["event_id"] and snap["offense_snaps"]:
            k = snap["team"], snap["pfr_player_id"]
            if k in snaps:
                raise ValueError("duplicate target snap row")
            snaps[k] = int(snap["offense_snaps"])
    observed_rows = []
    for row in rows(path):
        if row["game_id"] != event["event_id"] or row["position"] not in ("WR", "TE"):
            continue
        p = row["player_id"]
        pfr = gsis_to_pfr[p]
        unique = next(iter(pfr)) if len(pfr) == 1 and len(pfr_to_gsis[next(iter(pfr))]) == 1 else None
        observed_rows.append({"team": row["team"], "player_id": p,
                              "espn_player_id": next(iter(espn[p])) if len(espn[p]) == 1 else None,
                              "role": row["position"], "offense_snaps": snaps.get((row["team"], unique)),
                              **{field: int(row[field]) if row[field] else None
                                 for field in ("targets", "receptions", "receiving_yards")}})
    with path.open("rb") as source:
        source_sha = file_digest(source, "sha256").hexdigest()
    return {"schema": WEEKLY, "mode": "reconstructed", "event_id": event["event_id"],
            "espn_event_id": event["espn_event_id"], "teams": event["teams"],
            "completed_at": (kickoff + timedelta(hours=6)).isoformat(),
            "observed_at": availability(kickoff).isoformat(), "source_sha256": source_sha, "rows": observed_rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("predate", "weekly"))
    parser.add_argument("existing_static", type=Path)
    parser.add_argument("event", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    event = json.loads(args.event.read_bytes())
    if args.output.resolve().is_relative_to(args.existing_static.resolve()):
        parser.error("artifact must be outside source directory")
    build = predate if args.mode == "predate" else weekly
    print(write_once(args.output, build(args.existing_static, event)))


if __name__ == "__main__":
    main()
