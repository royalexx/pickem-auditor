"""Categorical goalie-start forecasting on reconstructed historical slates."""
from argparse import ArgumentParser
from collections import Counter, defaultdict, deque
from datetime import timedelta
from hashlib import sha256
from itertools import groupby
import json
from math import fsum, log
from pathlib import Path

from research.nhl_early_bulk.normalize import load_asset
from research.nhl_sequential.adapter import midnight, read_season, released_at
from research.nhl_sequential.archive_exercise import write
from research.nhl_sequential.report import interval

GRID = (0., .25, .5, .75)
INITIAL = (2013, 2014, 2015)
TEST = tuple(range(2016, 2026))
OTHER = "other"


def explicit_labels(schedule, rows):
    games = {gid: (day, opponents) for (day, gid), opponents in schedule.items()}
    labels, seen = defaultdict(list), set()
    for row in rows.itertuples(index=False):
        gid, team, player = str(row.game_id), row.team_abbrev, str(row.player_id)
        if gid not in games:
            continue
        day, opponents = games[gid]
        key = gid, team, player
        if team not in opponents or row.game_date != str(day) or not player.isdigit() or key in seen:
            raise ValueError(f"Goalie identity disagrees with pinned fixture: {gid}")
        seen.add(key)
        if row.starter == True:
            labels[gid, team].append(player)
    return {key: starters[0] for key, starters in labels.items() if len(starters) == 1}


class Rotation:
    def __init__(self):
        self.latest_team = {}
        self.sequence = defaultdict(lambda: deque(maxlen=20))
        self.misses = defaultdict(lambda: deque(maxlen=30))
        self.previous = {}
        self.released = None

    def update(self, day, results, cutoff):
        when = released_at(day)
        if when > cutoff or (self.released is not None and self.released >= when):
            raise ValueError("Starter results outside chronological release")
        for team, player, forecast_names in results:
            if forecast_names:
                self.misses[team].append(player not in forecast_names)
            self.latest_team[player] = team
            self.sequence[team].append((day, player))
        self.released = when

    def forecast_slate(self, day, fixtures, strengths):
        if self.released is not None and self.released > midnight(day):
            raise ValueError("Future goalie state")
        if any(value < 0 or value >= 1 for value in strengths):
            raise ValueError("Unsafe rotation strength")
        output, closing = [], {}
        for gid, teams in fixtures:
            for team in sorted(teams):
                if team in closing:
                    raise ValueError("Duplicate team on reconstructed date")
                seq = self.sequence.get(team, ())
                counts = Counter(player for played, player in seq
                                 if (day - played).days <= 30 and self.latest_team[player] == team)
                names = sorted(counts)
                previous_day, prior = self.previous.get(team, (None, {}))
                consecutive = previous_day == day - timedelta(days=1)
                miss = self.misses.get(team, ())
                other = (1+sum(miss))/(10+len(miss)) if names else 1.
                latest = seq[-1][1] if seq else None

                def law(strength):
                    weights = {}
                    for player in names:
                        factor = (1-strength*prior.get(player, 0.) if consecutive
                                  else 1+strength*(player == latest))
                        weights[player] = (counts[player]+.5)*factor
                    total = fsum(weights.values())
                    return {OTHER: other, **{p: (1-other)*v/total for p,v in weights.items()}}

                forecasts = {str(strength): law(strength) for strength in strengths}
                closing[team] = day, forecasts["0.0"]
                output.append({"game": gid, "team": team, "back_to_back": consecutive,
                               "named_candidates": names, "models": forecasts})
        self.previous.update(closing)
        return output


def brier_log(law, outcome):
    return fsum((p-(key == outcome))**2 for key,p in law.items()), -log(law[outcome])


class Scores:
    def __init__(self):
        self.totals = defaultdict(Counter)
        self.calibration = defaultdict(Counter)
        self.clusters = defaultdict(Counter)

    def add(self, day, row, actual):
        bucket = actual if actual in row["named_candidates"] else OTHER
        strata = ("all", "back_to_back" if row["back_to_back"] else "other_rest")
        base_brier, base_log = brier_log(row["models"]["0.0"], bucket)
        for name, law in row["models"].items():
            brier, nll = brier_log(law, bucket)
            top = min(law, key=lambda key: (-law[key], key))
            for stratum in strata:
                self.totals[stratum,name].update(n=1, brier=brier, log_loss=nll)
                for market, prob, value in (("top_label", law[top], top == bucket),
                                            ("other", law[OTHER], bucket == OTHER)):
                    bin_id = min(9, int(10*prob))
                    self.calibration[stratum,name,market,bin_id].update(n=1, predicted=prob, actual=value)
                for axis, key in (("game", row["game"]), ("date", day)):
                    self.clusters[stratum,name,axis,key].update(n=1, brier=brier-base_brier,
                                                                log_loss=nll-base_log)

    def summary(self, intervals):
        result = defaultdict(dict)
        for (stratum, name), values in sorted(self.totals.items()):
            model = {"n": values["n"], **{k:v/values["n"] for k,v in values.items() if k != "n"}}
            model["calibration"] = {}
            for target in ("top_label", "other"):
                bins = [(bucket, data) for (s,w,t,bucket),data in self.calibration.items()
                        if (s,w,t) == (stratum,name,target)]
                model["calibration"][target] = [
                    {"bin": k, "n": v["n"], "predicted": v["predicted"]/v["n"], "observed": v["actual"]/v["n"]}
                    for k,v in sorted(bins)]
            if intervals:
                for metric in ("brier", "log_loss"):
                    contrasts = {}
                    for axis in ("game", "date"):
                        blocks = [value for (s,w,a,_),value in self.clusters.items()
                                  if (s,w,a) == (stratum,name,axis)]
                        contrasts[axis+"_95"] = interval(blocks, metric, "n")
                        contrasts[axis+"_clusters"] = len(blocks)
                    parts = [value for (s,w,a,_),value in self.clusters.items()
                             if (s,w,a) == (stratum,name,"game")]
                    model[metric+"_delta"] = {"mean": sum(v[metric] for v in parts)/values["n"], **contrasts}
            result[stratum][name] = model
        return result


def replay_season(schedule, labels, strengths, scores, locks=None):
    state = Rotation()
    pending = deque()
    coverage = Counter()
    fingerprints = {}
    for day, group in groupby(sorted(schedule), key=lambda key: key[0]):
        cutoff = midnight(day)
        while pending and released_at(pending[0][0]) <= cutoff:
            dated, final = pending.popleft()
            state.update(dated,final,cutoff)
        keys = list(group)
        rows = state.forecast_slate(day, [(gid,schedule[day,gid]) for _,gid in keys], strengths)
        if locks is not None:
            fingerprints[str(day)] = write(locks/f"{day}.json", rows)
        results = []
        for row in rows:
            coverage["team_games"] += 1
            actual = labels.get((row["game"],row["team"]))
            if actual is None:
                coverage["unmatched_or_ambiguous_label"] += 1
                continue
            names = row["named_candidates"]
            results.append((row["team"],actual,names))
            if not names:
                coverage["cold_start_other_only"] += 1
                continue
            coverage.update(pairs=1, named_start=actual in names, other_start=actual not in names,
                            back_to_back=row["back_to_back"], named_candidates=len(names))
            scores.add(str(day),row,actual)
        pending.append((day,results))
    return coverage, fingerprints


def run(assets, prior, seasons, strengths, locks=None):
    stats, sources, all_hashes = Scores(), {}, {}
    if locks is not None:
        locks.mkdir(parents=True)
    for season in seasons:
        warehouse = assets/"normalized" if season < 2018 else prior/"data/bayesian_warehouse/populations/nhl"
        schedule, _, inventory = read_season(warehouse, season)
        goalies, source = load_asset(assets, "goalie_box", season+1)
        labels = explicit_labels(schedule, goalies)
        counts, hashes = replay_season(schedule, labels, strengths, stats, locks)
        sources[season] = {"source": source, "fixtures": len(schedule), "coverage": counts,
                           "fixture_sources_sha256": {stat: data["sha256"] for stat,data in inventory.items()}}
        all_hashes.update(hashes)
    return {"seasons": sources, "models": stats.summary(locks is not None), "grid": strengths,
            "conditioning": "team_game_start_category", "clock": "reconstructed_toronto_two_date_embargo",
            **({"manifest_sha256": write(locks/"manifest.json",all_hashes)} if locks is not None else {})}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("fit","evaluate"))
    for key in ("assets", "prior", "selection", "locks"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    if args.phase == "fit":
        if args.selection.exists():
            raise ValueError("Selection already frozen")
        result = run(args.assets,args.prior,INITIAL,GRID)
        if anyseason := [year for year, row in result["seasons"].items() if row["coverage"]["pairs"] < 500]:
            raise ValueError(f"Insufficient explicit starter outcomes: {anyseason}")
        result["selected"] = min(GRID,key=lambda w:(result["models"]["all"][str(w)]["log_loss"],w))
        write(args.selection,result)
    else:
        raw = args.selection.read_bytes()
        selected = json.loads(raw)
        if set(selected["seasons"]) != {str(y) for y in INITIAL} or tuple(selected["grid"]) != GRID:
            raise ValueError("Invalid initial selection")
        choice = selected["selected"]
        if choice != min(GRID,key=lambda w:(selected["models"]["all"][str(w)]["log_loss"],w)):
            raise ValueError("Selection does not agree with the frozen objective")
        result = run(args.assets,args.prior,TEST,tuple(dict.fromkeys((0.,choice))),args.locks)
        result.update(selected=choice, selection_sha256=sha256(raw).hexdigest())
    print(json.dumps(result,indent=2,sort_keys=True,allow_nan=False))


if __name__ == "__main__":
    main()
