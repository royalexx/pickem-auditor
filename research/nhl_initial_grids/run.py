"""Fixed-grid NHL law mixtures on separate initialization and test seasons."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from datetime import date
import gzip
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.stats import binom

from research.nhl_early_bulk.goalies import goalie_rows
from research.nhl_early_bulk.normalize import load_asset
from research.nhl_sequential.adapter import BLOCKS, read_season
from research.nhl_sequential.archive_exercise import canonical, write
from research.nhl_sequential.report import interval
from research.nhl_sequential.scoring import POINTS, analytical

EARLY = (2013, 2014, 2015)
TEST = tuple(range(2016, 2026))
GRID = (0., .5, 1.)
FAMILIES = (BLOCKS, "hits", "goalie")
OBJECTIVES = {BLOCKS: ("count", "crps"), "hits": ("count", "crps"), "goalie": ("joint", "log_loss")}
SKATERS = {BLOCKS: ("opponent_neutral", "gamma_poisson"), "hits": ("position", "prior_toi_no_go")}


def digest(raw):
    return sha256(raw).hexdigest()


def verified_rows(folder, day, entry):
    raw = gzip.decompress((folder / f"{day}.json.gz").read_bytes())
    if digest(raw) != entry["forecast_sha256"]:
        raise ValueError("Frozen forecast manifest mismatch")
    return json.loads(raw)


def mixtures(laws, actual, weights, tail):
    (left, llog, lb), (right, rlog, rb) = (analytical(law, actual) for law in laws)
    if not 0 <= actual <= POINTS[-1] or max(lb, rb) > 1e-9:
        raise ValueError("Count score remainder or outcome outside supported range")
    w = np.asarray(weights)
    survival = (1-w[:, None])*left + w[:, None]*right
    residual = survival - (POINTS < actual)
    with np.errstate(divide="ignore"):
        loss = -np.logaddexp(np.log1p(-w)+llog, np.log(w)+rlog)
    return np.column_stack((np.sum(residual**2, axis=1), loss,
                            1-survival[:, 0], survival[:, tail-1]))


def skater_cases(rows, stat, day, outcomes, coverage):
    for row in rows:
        if row["stat"] != stat:
            continue
        coverage["attempted"] += 1
        if not row["laws"]:
            coverage["abstained"] += 1
            continue
        gid = row["event_id"]
        target = outcomes[day, gid].get(stat, {}).get(row["player_id"])
        if target is None or row["team"] != target.team:
            coverage["unmatched"] += 1
            continue
        first, second = (row["laws"][name] for name in SKATERS[stat])
        yield (gid, ((first, second, target.count, 3, "count"),), None)


def goalie_cases(rows, day, schedule, starters, coverage):
    candidates = {(row["gid"], row["team"], row["player"]): row for row in rows}
    coverage["attempted"] += len(candidates)
    for (game_day, gid), teams in schedule.items():
        if game_day != day:
            continue
        actual = starters.get(gid, ())
        if len(actual) != 2 or {row.team for row in actual} != set(teams):
            coverage["games_without_two_valid_starters"] += 1
            continue
        for target in actual:
            row = candidates.get((gid, target.team, target.player))
            if row is None:
                coverage["starter_without_forecast"] += 1
                continue
            left, right = row["models"]
            save = left["conditional_save_probability"]
            if save != right["conditional_save_probability"]:
                raise ValueError("Goalie joint loss requires shared save conversion")
            conditional_loss = -float(binom.logpmf(target.saves, target.shots, save))
            yield gid, ((left["shots"], right["shots"], target.shots, 30, "shots"),
                        (left["saves"], right["saves"], target.saves, 25, "saves")), conditional_loss


class Metrics:
    def __init__(self, weights):
        self.weights = weights
        self.sums = defaultdict(Counter)
        self.blocks = defaultdict(Counter)

    def add(self, key, gid, day, values, actual=None, tail=None):
        if actual is not None:
            values = np.column_stack((values, np.repeat(float(actual == 0), len(values)),
                                      np.repeat(float(actual >= tail), len(values))))
            names = ("crps", "log_loss", "zero", "upper", "observed_zero", "observed_upper")
        else:
            names = ("log_loss",)
        if not np.isfinite(values).all():
            raise ValueError("Grid law unexpectedly lacks mass")
        for i, row in enumerate(values):
            sample = dict(zip(names, map(float, row)))
            self.sums[key, i].update(n=1, **sample)
            for axis, cluster in (("game", gid), ("date", day)):
                block = self.blocks[key, i, axis, cluster]
                block["n"] += 1
                for j, name in enumerate(names[:2]):
                    block[name+"_delta"] += float(values[i,j]-values[0,j])
                if actual is not None:
                    block["zero_error"] += sample["zero"] - sample["observed_zero"]
                    block["upper_error"] += sample["upper"] - sample["observed_upper"]

    def summary(self, uncertainty):
        rows = {}
        for (key, i), sums in sorted(self.sums.items()):
            row = {k: v/sums["n"] for k, v in sums.items() if k != "n"}
            row["pairs"] = sums["n"]
            if uncertainty:
                grouped = {axis: [b for (k,j,a,_),b in self.blocks.items() if (k,j,a)==(key,i,axis)]
                           for axis in ("game", "date")}
                row["intervals"] = {metric: {axis: interval(items, metric, "n") for axis,items in grouped.items()}
                                    for metric in ("crps_delta","log_loss_delta","zero_error","upper_error")
                                    if any(metric in b for b in grouped["game"])}
            rows.setdefault(key,{})[str(self.weights[i])] = row
        return rows


def run(root, old, work, seasons, weights, output=None):
    metrics = {family: Metrics(weights[family]) for family in FAMILIES}
    coverage = {}
    locks = {}
    if output is not None:
        output.mkdir()
    for season in seasons:
        warehouse = (root/"normalized" if season < 2018 else old/"data/bayesian_warehouse/populations/nhl")
        folder = (root/"replay" if season < 2018 else old/"full")/str(season)
        goalie_folder = (work/"goalie-initial" if season in EARLY else root/"goalie-replay")/str(season)
        schedule, outcomes, source = read_season(warehouse, season)
        raw_goalies, goalie_source = load_asset(root, "goalie_box", season+1)
        starters, rejected = goalie_rows(raw_goalies, schedule)
        skater_manifest = (folder/"daily.json").read_bytes()
        goalie_manifest = (goalie_folder/"manifest.json").read_bytes()
        skater_days, goalie_days = map(json.loads, (skater_manifest, goalie_manifest))
        if skater_days.keys() != goalie_days.keys():
            raise ValueError("Skater and goalie schedules disagree")
        counts = {family: Counter() for family in FAMILIES}
        counts["goalie"].update(rejected)
        for day_text, entry in sorted(skater_days.items()):
            day = date.fromisoformat(day_text)
            goalie_entry = goalie_days[day_text]
            skaters = verified_rows(folder, day_text, entry)
            goalies = verified_rows(goalie_folder, day_text, goalie_entry)
            if output is not None:
                lock = {"day": day_text, "weights": weights, "schema": "endpoint-mixtures-v1",
                        "skater_forecasts_sha256": entry["forecast_sha256"],
                        "goalie_forecasts_sha256": goalie_entry["forecast_sha256"]}
                locks[day_text] = write(output/f"{day_text}.json",lock)
            for family in FAMILIES:
                cases = (goalie_cases(goalies, day, schedule, starters, counts[family]) if family == "goalie"
                         else skater_cases(skaters, family, day, outcomes, counts[family]))
                for gid, parts, conditional in cases:
                    counts[family]["pairs"] += 1
                    for first, second, actual, tail, target in parts:
                        values = mixtures((first,second), actual, weights[family], tail)
                        metrics[family].add(target,gid,day_text,values,actual,tail)
                        if target == "shots":
                            metrics[family].add("joint",gid,day_text,values[:,1:2]+conditional)
        coverage[season] = {"coverage": counts, "goalie_source": goalie_source, "skater_source": source,
                            "skater_manifest_sha256": digest(skater_manifest),
                            "goalie_manifest_sha256": digest(goalie_manifest)}
    return {"seasons": coverage, "models": {family: metric.summary(output is not None)
                                           for family,metric in metrics.items()},
            **({"lock_manifest_sha256":write(output/"manifest.json",locks)} if output is not None else {})}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("fit","evaluate"))
    for name in ("assets","prior_replay","work","selection"):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    if args.phase == "fit":
        if args.selection.exists():
            raise ValueError("Selection is already frozen")
        result = run(args.assets,args.prior_replay,args.work,EARLY,dict.fromkeys(FAMILIES,GRID))
        result["selected"] = {}
        result["grid"] = GRID
        for family, (target, criterion) in OBJECTIVES.items():
            if any(season["coverage"][family]["pairs"] < 500 for season in result["seasons"].values()):
                raise ValueError(f"Insufficient initialization pairs for {family}")
            result["selected"][family] = min(
                GRID, key=lambda w:(result["models"][family][target][str(w)][criterion],w))
        write(args.selection,result)
    else:
        raw = args.selection.read_bytes()
        selection = json.loads(raw)
        if set(selection["seasons"]) != {str(y) for y in EARLY} or tuple(selection["grid"]) != GRID:
            raise ValueError("Invalid initialization scope")
        chosen = selection["selected"]
        if set(chosen) != set(FAMILIES) or any(w not in GRID for w in chosen.values()):
            raise ValueError("Invalid frozen weights")
        weights = {family: tuple(dict.fromkeys((0.,1.,chosen[family]))) for family in FAMILIES}
        result = run(args.assets,args.prior_replay,args.work,TEST,weights,args.work/"test-locks")
        result.update(selected=chosen, selection_sha256=digest(raw))
    print(json.dumps(result,indent=2,sort_keys=True,allow_nan=False))


if __name__ == "__main__":
    main()
