"""Coverage-only comparison of the frozen receiver pool and a prior-snap entry rule."""

import argparse
from collections import Counter, defaultdict
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path

from scripts.nfl_wr_te_target_pool_2025 import load_recorded


def entry_candidates(history, game, freeze):
    added = set()
    for player, records in history.items():
        available = [(prior, snaps, position) for prior, snaps, position in records
                     if prior["week"] < game["week"] and prior["available"] <= freeze]
        if not available:
            continue
        most_recent = max(prior["kickoff"] for prior, _, _ in available)
        latest = [(prior, snaps, position) for prior, snaps, position in available
                  if prior["kickoff"] == most_recent]
        if len(latest) != 1:
            continue
        prior, snaps, position = latest[0]
        if (prior["team_id"] == game["team_id"] and position in ("WR", "TE")
                and snaps >= 20 and freeze - most_recent <= timedelta(days=84)):
            added.add(player)
    return added


def classify(candidates, outcomes, current_snaps):
    counts = Counter()
    for player in candidates:
        value = outcomes.get(player)
        snaps = current_snaps.get(player)
        if value is not None:
            counts["observed_played_target"] += 1
            counts["observed_played_zero_target"] += int(value == 0)
        elif snaps is None:
            counts["unmatched_participation_or_target"] += 1
        elif snaps == 0:
            counts["explicit_zero_offense_snaps"] += 1
        else:
            counts["positive_snaps_without_target_observation"] += 1
    counts["candidates"] = len(candidates)
    return counts


def evaluate(root):
    schedule, recorded, snap_rows, links = load_recorded(root)
    games = {(g["event_id"], g["team_id"]): g for g in schedule}
    reverse = defaultdict(set)
    for player, ids in links.items():
        for identity in ids:
            reverse[identity].add(player)
    history, actual_snaps = defaultdict(list), defaultdict(dict)
    for (event, team, pid), row in snap_rows.items():
        gsis = reverse[pid]
        if len(gsis)!=1 or (event,team) not in games or row["offense_snaps"] == "":
            continue
        player = next(iter(gsis))
        if len(links[player]) != 1:
            continue
        snaps = int(row["offense_snaps"])
        history[player].append((games[event,team], snaps, row["position"]))
        actual_snaps[event, team][player] = snaps

    weeks = defaultdict(Counter)
    for game in schedule:
        event, team = game["event_id"], game["team_id"]
        freeze = game["kickoff"] - timedelta(hours=1)
        prior = [g for g in schedule if g["team_id"] == team and g["week"] < game["week"]
                 and g["available"] <= freeze and recorded[g["event_id"],team][0] is not None][-6:]
        old = {p for g in prior for p,y in recorded[g["event_id"],team][1].items() if y is not None}
        added = entry_candidates(history, game, freeze) - old
        outcomes = recorded[event,team][1]
        snap_outcomes = actual_snaps[event,team]
        row = weeks[game["week"]]
        row["team_games"] += 1
        row["observed_played_target_denominator"] += sum(y is not None for y in outcomes.values())
        for group, candidates in (("old", old), ("added", added), ("new", old | added)):
            row.update({group+"_"+name: n for name,n in classify(candidates, outcomes, snap_outcomes).items()})
    totals = Counter()
    for week in weeks.values():
        totals.update(week)
    denom = totals["observed_played_target_denominator"]
    missed = denom - totals["old_observed_played_target"]
    gains = totals["added_observed_played_target"]
    rate = gains / missed if missed else None
    precision = gains / totals["added_candidates"] if totals["added_candidates"] else None
    return {"mode": "2025_development_coverage_only", "totals": dict(totals),
            "weekly": {w: dict(c) for w,c in sorted(weeks.items())},
            "old_missed": missed, "recovery_rate": rate, "added_precision_proxy": precision,
            "old_recall": totals["old_observed_played_target"]/denom,
            "new_recall": totals["new_observed_played_target"]/denom,
            "old_precision_proxy": totals["old_observed_played_target"]/totals["old_candidates"],
            "new_precision_proxy": totals["new_observed_played_target"]/totals["new_candidates"],
            "advance": rate is not None and precision is not None and rate >= .05 and precision >= .5}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source_directory", type=Path)
    args = p.parse_args()
    result = evaluate(args.source_directory)
    result["inputs_sha256"] = {n:sha256((args.source_directory/n).read_bytes()).hexdigest() for n in
                                ("games.csv","players.csv","stats_player_week_2025.csv",
                                 "stats_team_week_2025.csv","snap_counts_2025.csv")}
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
