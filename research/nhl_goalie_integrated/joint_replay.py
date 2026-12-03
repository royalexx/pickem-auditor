"""Reconstructed day-by-day score of frozen NHL starter/count branches."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import gzip
import json
from math import log
from pathlib import Path

from research.nhl_early_bulk.goalies import goalie_rows
from research.nhl_early_bulk.normalize import load_asset
from research.nhl_goalie_start.replay import explicit_labels
from research.nhl_sequential.adapter import read_season
from research.nhl_sequential.archive_exercise import write
from research.nhl_sequential.report import interval

from .model import OTHER, IntegratedStart, read_arm

MODELS = ("history", "joint_50_50")


def integrate_slate(fixtures, start_rows, count_rows):
    """Accept only forecast inputs. Preserve every named start branch."""
    count_index = {}
    for row in count_rows:
        key = row["gid"], row["team"], row["player"]
        if key in count_index or key[:2] not in fixtures or row["conditioning"] != "starter":
            raise ValueError("Invalid goalie count forecast identity")
        count_index[key] = row["models"]
    combined = []
    seen = set()
    for row in start_rows:
        game, team = row["game"], row["team"]
        if (game, team) not in fixtures or (game, team) in seen:
            raise ValueError("Invalid start forecast identity")
        seen.add((game, team))
        probabilities = row["models"]["0.0"]
        if set(probabilities) != set(row["named_candidates"]) | {OTHER}:
            raise ValueError("Start law and candidate universe differ")
        named = {player: count_index.get((game, team, player)) for player in row["named_candidates"]}
        combined.append({"game": game, "team": team, "starts": probabilities, "named_counts": named})
    if seen != fixtures:
        raise ValueError("Incomplete start slate")
    return combined


def observed_score(law, starter, counts):
    if starter is None:
        return "START_OUTCOME_UNKNOWN", {}
    category = starter if starter in law.starts else OTHER
    start_loss = -log(law.starts[category])
    values = {"start": {model: start_loss for model in MODELS}}
    if category == OTHER or category not in law.arms:
        # The forecast defines this branch as an atomic outcome.
        status = "OTHER_STARTER" if category == OTHER else "CONDITIONAL_ARM_UNAVAILABLE"
        values["coarsened_joint"] = values["start"].copy()
        return status, values
    if counts is None:
        # The count-bearing branch exists, but its realized count is unobserved.
        return "COUNT_OUTCOME_UNKNOWN", values
    metrics = defaultdict(dict)
    for model in MODELS:
        terms = law.score(starter, counts, model)
        metrics["coarsened_joint"][model] = terms["joint_log_loss"]
        metrics["complete_joint"][model] = terms["joint_log_loss"]
        metrics["complete_start"][model] = terms["start_log_loss"]
        metrics["conditional_joint"][model] = terms["conditional_log_loss"]
        for index, (stat, score) in enumerate(law.conditional_diagnostics(starter, counts, model).items()):
            for name in ("crps", "log_loss", "zero", "upper"):
                metrics[f"{stat}_{name}"][model] = score[name]
            metrics[f"{stat}_observed_zero"][model] = float(counts[index] == 0)
            metrics[f"{stat}_observed_upper"][model] = float(counts[index] >= score["threshold"])
            metrics[f"{stat}_zero_error"][model] = score["zero"] - float(counts[index] == 0)
            metrics[f"{stat}_upper_error"][model] = score["upper"] - float(counts[index] >= score["threshold"])
    return "COMPLETE", {**values, **metrics}


def summarize(sums, clusters, calibration):
    result = {}
    for name, values in sorted(sums.items()):
        row = {"pairs": values["n"], **{model: values[model]/values["n"] for model in MODELS}}
        if name in clusters:
            row["challenger_minus_history"] = row[MODELS[1]] - row[MODELS[0]]
            for axis, groups in clusters[name].items():
                row[f"{axis}_95"] = interval(groups.values(), "delta", "n")
                row[f"{axis}_clusters"] = len(groups)
        if name in calibration:
            row["error_95"] = {
                model: {axis: interval(groups.values(), "error", "n") for axis,groups in grouped.items()}
                for model,grouped in calibration[name].items()
            }
        result[name] = row
    return result


def run(assets, prior, starts, counts, output, years):
    output.mkdir(parents=True)
    sums = defaultdict(Counter)
    clusters = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    calibration = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(Counter))))
    seasons, manifest = {}, {}
    for year in years:
        warehouse = assets/"normalized" if year < 2018 else prior/"data/bayesian_warehouse/populations/nhl"
        schedule, _, files = read_season(warehouse, year)
        fixtures = defaultdict(set)
        for (day, gid), teams in schedule.items():
            fixtures[day].update((gid, team) for team in teams)
        boxes, source = load_asset(assets, "goalie_box", year+1)
        coverage = Counter()
        # Emit all slates for this season before inspecting any target labels.
        for day, keys in sorted(fixtures.items()):
            start_rows = json.loads((starts/f"{day}.json").read_bytes())
            count_rows = json.loads(gzip.decompress((counts/str(year)/f"{day}.json.gz").read_bytes()))
            combined = integrate_slate(keys, start_rows, count_rows)
            manifest[str(day)] = write(output/f"{day}.json", combined)
        labels = explicit_labels(schedule, boxes)
        goalie_counts, _ = goalie_rows(boxes, schedule)
        count_index = {(gid, row.team, row.player):(row.shots, row.saves)
                       for gid, rows in goalie_counts.items() for row in rows}
        for day, keys in sorted(fixtures.items()):
            for row in json.loads((output/f"{day}.json").read_bytes()):
                game, team = row["game"], row["team"]
                arms = {p: [read_arm(m) for m in models] for p,models in row["named_counts"].items()
                        if models is not None}
                law = IntegratedStart(row["starts"], arms)
                actual = labels.get((game,team))
                status, scores = observed_score(law, actual, count_index.get((game,team,actual)))
                coverage.update(team_games=1, named_branches=len(row["named_counts"]), branches_with_counts=len(arms))
                coverage[status] += 1
                if status == "OTHER_STARTER" and not row["named_counts"]:
                    coverage["other_cold_start"] += 1
                for metric, values in scores.items():
                    sums[metric].update(n=1, **values)
                    for axis, key in (("date",str(day)), ("game",game)):
                        if metric.endswith("_error"):
                            for model,value in values.items():
                                calibration[metric][model][axis][key].update(n=1,error=value)
                        elif metric.endswith(("_crps","_log_loss")) or metric in (
                                "coarsened_joint","complete_joint","conditional_joint"):
                            delta = values[MODELS[1]]-values[MODELS[0]]
                            clusters[metric][axis][key].update(n=1,delta=delta)
        seasons[year] = {"dates":len(fixtures), "coverage":coverage, "goalie_asset":source,
                         "fixture_inputs": {stat:data["sha256"] for stat,data in files.items()}}
    return {"scope":"reconstructed_prior_only_coarsened_team_start_and_counts",
            "seasons":seasons, "scores":summarize(sums, clusters, calibration),
            "manifest_sha256":write(output/"manifest.json",manifest)}


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("assets","prior","starts","counts","output"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--initial",action="store_true")
    args = parser.parse_args()
    report = run(args.assets,args.prior,args.starts,args.counts,args.output,
                 range(2013,2016) if args.initial else range(2016,2026))
    print(json.dumps(report,indent=2,sort_keys=True,allow_nan=False))


if __name__ == "__main__":
    main()
