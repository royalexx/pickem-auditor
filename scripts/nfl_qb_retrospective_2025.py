"""Locked 2025 nflverse replay. Presumed starter is selected from prior games only."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from scripts.nfl_qb_starter_volume import evaluate, forecast, index, key, summary
from scripts.phase15_diagnostics import mean

EASTERN = ZoneInfo("America/New_York")
LAG = timedelta(hours=48)


def load(root, name):
    with (root / name).open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def games(root, season=2025, through=None, *, first_season=None):
    first = season - 2 if first_season is None else first_season
    seasons = {str(year) for year in range(first, season + 1)}
    for row in load(root, "games.csv"):
        if row["game_type"] != "REG" or row["season"] not in seasons:
            continue
        if through and row["gameday"] > through:
            continue
        kickoff = datetime.fromisoformat(row["gameday"] + "T" + row["gametime"]).replace(tzinfo=EASTERN).astimezone(timezone.utc)
        for side in ("home", "away"):
            yield {"event_id": row["game_id"], "team_id": row[side + "_team"],
                   "player_id": row[side + "_qb_id"], "coach": row[side + "_coach"],
                   "season": int(row["season"]), "final_recorded": bool(row["home_score"] and row["away_score"]), "week": f'{row["season"]}-{int(row["week"]):02}',
                   "kickoff": kickoff, "available": kickoff + LAG}


def locked_targets(schedule, season=2025):
    by_team = defaultdict(list)
    for game in schedule:
        by_team[game["team_id"]].append(game)
    targets, sources, prior = [], [], {}
    for game in schedule:
        if game["season"] != season:
            continue
        freeze = game["kickoff"] - timedelta(hours=1)
        earlier = [g for g in by_team[game["team_id"]]
                   if freeze - timedelta(days=365) <= g["kickoff"] and g["available"] <= freeze]
        previous = max(earlier, key=lambda g: g["kickoff"], default=None)
        player = previous["player_id"] if previous and previous["player_id"] else "unknown-presumed-qb"
        last_two = sorted(earlier, key=lambda g: g["kickoff"])[-2:]
        stable = (len(last_two) == 2 and player != "unknown-presumed-qb"
                  and last_two[0]["player_id"] == player
                  and freeze - previous["kickoff"] <= timedelta(days=28))
        target = {"continuity": "stable" if stable else "uncertain", "event_id": game["event_id"], "team_id": game["team_id"], "player_id": player,
                  "week": game["week"], "kickoff_at": game["kickoff"].isoformat(),
                  "freeze_at": freeze.isoformat()}
        targets.append(target)
        prior[key(target)] = previous
        if player != "unknown-presumed-qb":
            sources.append({**target, "prior_event_id": previous["event_id"]})
    return targets, sources, prior


def calibration(rows):
    paired = [r for r in rows if "scores" in r]
    zeros = [r for r in paired if r["actual"] == 0]
    report = {"n": len(paired), "observed_zero_count": len(zeros),
              "observed_zero_rate": mean([int(r["actual"] == 0) for r in paired])}
    for model in ("baseline", "challenger"):
        ps = [r["scores"][model]["p_zero"] for r in paired]
        report[model] = {
            "mean_p_zero": mean(ps), "expected_zero_count": sum(ps),
            "zero_brier": mean([(p - (r["actual"] == 0)) ** 2 for p, r in zip(ps, paired)]),
            "zero_actual_log_loss": mean([r["scores"][model]["log_loss"] for r in zeros]),
            "central_80_coverage": mean([int(r["scores"][model]["central_80_covered"]) for r in paired])}
    return report


def run(root, *, season=2025, through=None, first_scored_week=None):
    schedule = sorted(games(root, season, through), key=lambda g: (g["kickoff"], g["event_id"], g["team_id"]))
    targets, sources, prior = locked_targets(schedule, season)
    stats = {}
    for year in range(season - 2, season + 1):
        rows = load(root, f"stats_player_week_{year}.csv")
        for k, row in index((r for r in rows if r["attempts"] != ""),
                            lambda r: (r["game_id"], r["team"], r["player_id"])).items():
            stats[k] = int(float(row["attempts"]))
    history = [{"event_id": g["event_id"], "team_id": g["team_id"], "player_id": g["player_id"],
                "kickoff_at": g["kickoff"].isoformat(), "available_at": g["available"].isoformat(),
                "pass_attempts": stats[key(g)], "started": True}
               for g in schedule if g["player_id"] and key(g) in stats]
    bundle = {"schema": "nfl-qb-starter-volume-1", "baseline_cutoff_at": f"{season}-09-01T00:00:00Z",
              "history": history, "targets": targets, "starter_receipts": sources}
    ledger = forecast(bundle, root, starter_resolver=lambda source, *_: source["player_id"])

    finals = {(g["event_id"], g["team_id"]): g for g in schedule if g["season"] == season}
    attempts = Counter()
    for (event_id, team_id, _), y in stats.items():
        if event_id.startswith(f"{season}_"):
            attempts[event_id, team_id] += y
    team_stats = index(load(root, f"stats_team_week_{season}.csv"), lambda r: (r["game_id"], r["team"]))
    pfr = defaultdict(set)
    for row in load(root, "players.csv"):
        if row["gsis_id"] and row["pfr_id"]:
            pfr[row["gsis_id"]].add(row["pfr_id"])
    snaps = index((r for r in load(root, f"snap_counts_{season}.csv") if r["pfr_player_id"]),
                  lambda r: (r["game_id"], r["team"], r["pfr_player_id"]))
    if first_scored_week is not None:
        scored = [g for g in finals.values() if g["week"] >= first_scored_week]
        if not scored or any(not g["final_recorded"] or (g["event_id"], g["team_id"]) not in team_stats
                             for g in scored):
            raise ValueError("static schedule or team results incomplete for locked window")
    outcomes = []
    continuity = {key(target): target["continuity"] for target in targets}
    for row in ledger:
        identity = key(row)
        row["continuity"] = continuity[identity]
        group, qb = identity[:2], identity[2]
        observed = finals[group]
        previous = prior[identity]
        row["prior_game_id"] = previous["event_id"] if previous else None
        row["actual_start_status"] = ("unknown" if not observed["player_id"] or qb == "unknown-presumed-qb"
                                      else "started" if observed["player_id"] == qb else "did_not_start")
        row["coach_status"] = ("unknown" if not previous or not previous["coach"] or not observed["coach"]
                               else "unchanged" if previous["coach"] == observed["coach"] else "changed")
        pfr_ids = pfr[qb]
        snap = snaps.get((*group, next(iter(pfr_ids)))) if len(pfr_ids) == 1 else None
        row["snap_status"] = ("unmatched" if not snap or snap["offense_snaps"] == "" else
                              "positive_offense_snaps" if int(float(snap["offense_snaps"])) > 0
                              else "explicit_zero_offense_snaps")
        row["short_appearance_proxy"] = (float(snap["offense_pct"]) < .5
                                         if row["actual_start_status"] == "started" and snap and snap["offense_pct"] != ""
                                         else None)
        y = stats.get(identity)
        info = team_stats.get(group)
        reconciles = bool(info and info["attempts"] != "" and attempts[group] == int(float(info["attempts"])))
        if y is None and reconciles and qb != "unknown-presumed-qb":
            y = 0
            row["actual_basis"] = "zero_reconciled_team_total"
        else:
            row["actual_basis"] = "missing" if y is None else "explicit_player_row"
        if y is not None:
            outcomes.append({"event_id": identity[0], "team_id": identity[1], "player_id": qb,
                             "available_at": observed["available"].isoformat(), "pass_attempts": y})
    scoring = evaluate(ledger, outcomes, first_scored_week=first_scored_week)
    scoring["calibration"] = calibration(ledger)
    scoring["calibration_by_week"] = {w: calibration([r for r in ledger if r["week"] == w])
                                       for w in scoring["by_week"]}
    scoring["subgroups"] = {}
    for field in ("actual_start_status", "coach_status", "snap_status", "short_appearance_proxy", "actual_basis"):
        scoring["subgroups"][field] = {
            str(v): summary([r for r in ledger if r[field] == v])
            for v in sorted({r[field] for r in ledger}, key=str)}
    return {"mode": "retrospective_prior_only_presumed_starter", "scoring": scoring, "ledger": ledger}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path)
    parser.add_argument("--compact", action="store_true", help="omit the per-team-game ledger")
    args = parser.parse_args()
    result = run(args.source_directory)
    result["sha256"] = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(args.source_directory.glob("*.csv"))}
    if args.compact:
        del result["ledger"]
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
