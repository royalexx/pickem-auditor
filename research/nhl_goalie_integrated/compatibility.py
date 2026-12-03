"""Describe lock compatibility without claiming a signed prospective cohort."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import mean

from research.nhl_early_bulk.goalies import goalie_rows
from research.nhl_early_bulk.normalize import load_asset
from research.nhl_goalie_start.replay import explicit_labels
from research.nhl_sequential.adapter import read_season

from .model import IntegratedStart, read_arm


def inventory(assets, prior, starts, counts, years):
    totals = {}
    for year in years:
        warehouse = assets/"normalized" if year < 2018 else prior/"data/bayesian_warehouse/populations/nhl"
        schedule, _, _ = read_season(warehouse, year)
        boxes, source = load_asset(assets,"goalie_box",year+1)
        labels = explicit_labels(schedule, boxes)
        starter_counts, _ = goalie_rows(boxes, schedule)
        count_locks = counts/str(year)
        dates = sorted({day for day,_ in schedule})
        coverage, partitions = Counter(), []
        for day in dates:
            starts_today = json.loads((starts/f"{day}.json").read_bytes())
            counts_today = json.loads(gzip.decompress((count_locks/f"{day}.json.gz").read_bytes()))
            count_index = {(row["gid"],row["team"],row["player"]): row for row in counts_today}
            if len(count_index) != len(counts_today):
                raise ValueError("Duplicate conditional arm")
            for row in starts_today:
                gid, team = row["game"], row["team"]
                if team not in schedule[day,gid]:
                    raise ValueError("Start lock outside reconstructed schedule")
                probabilities = row["models"]["0.0"]
                arms = {}
                for player in row["named_candidates"]:
                    joint = count_index.get((gid,team,player))
                    if joint is not None:
                        if joint["conditioning"] != "starter":
                            raise ValueError("Incompatible count conditioning")
                        arms[player] = [read_arm(m) for m in joint["models"]]
                law = IntegratedStart(probabilities, arms)
                partitions.append(law.partition())
                coverage.update(team_games=1, named_branches=len(row["named_candidates"]), branches_with_counts=len(arms))
                actual = labels.get((gid,team))
                if actual is None:
                    coverage["start_outcome_unknown"] += 1
                elif actual not in row["named_candidates"]:
                    coverage["other_starter"] += 1
                    if not row["named_candidates"]:
                        coverage["other_cold_start"] += 1
                elif actual not in arms:
                    coverage["named_start_arm_unavailable"] += 1
                elif not any(r.team == team and r.player == actual for r in starter_counts.get(gid, [])):
                    coverage["named_start_count_outcome_unknown"] += 1
                else:
                    coverage["reconstructed_complete_path"] += 1
        if coverage["team_games"] != 2*len(schedule):
            raise ValueError("Incomplete team-game starts")
        totals[year] = {"coverage": coverage, "source": source, "dates":len(dates),
                        "mean_forecast_mass": {key: mean(p[key] for p in partitions) for key in partitions[0]}}
    return {"scope": "reconstructed_compatibility_only", "joint_score_status": "NO_SIGNED_PREGAME_CANDIDATE_SCHEDULE",
            "seasons": totals}


def main():
    p = ArgumentParser(description=__doc__)
    for name in ("assets","prior","starts","counts"):
        p.add_argument(name,type=Path)
    p.add_argument("--initial",action="store_true")
    args = p.parse_args()
    result = inventory(args.assets,args.prior,args.starts,args.counts,
                       range(2013,2016) if args.initial else range(2016,2026))
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__ == "__main__":
    main()
