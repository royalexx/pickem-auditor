"""Standalone exact-second, played-conditional NHL skater TOI replay."""
from argparse import ArgumentParser
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
from statistics import median

import numpy as np

from research.nhl_sequential.adapter import SOG, midnight, read_season, released_at
from research.nhl_sequential.archive_exercise import write
from research.nhl_sequential.report import interval

MAX_SECONDS = 3900
GRID = (0., .1, .25, .5)
INITIAL = (2013, 2014, 2015)
TEST = tuple(range(2016, 2026))
SECONDS = np.arange(MAX_SECONDS)


def seconds(minutes):
    actual = round(minutes*60)
    if not 1 <= actual <= MAX_SECONDS or abs(minutes*60-actual) > .00004:
        raise ValueError("TOI violates archived second resolution or regular-season support")
    return actual


@dataclass(frozen=True)
class Candidate:
    game: str
    team: str
    player: str
    role: str
    bucket: str
    recent: tuple
    peer_source: str
    peer_counts: np.ndarray | None


class State:
    def __init__(self):
        self.history = defaultdict(lambda: deque(maxlen=8))
        self.peer = {}
        self.personal = defaultdict(Counter)
        self.watermark = None

    def push(self, day, dated_observations, cutoff):
        when = released_at(day)
        if when > cutoff or (self.watermark is not None and when <= self.watermark):
            raise ValueError("TOI update violates embargo/freshness")
        for player,row,toi,bucket in dated_observations:
            self.history[player].append((day,row.team,row.role,toi))
            if bucket is None:
                continue
            role, workload = bucket
            for key in ((row.team,role,workload),("league",role,workload)):
                if key not in self.peer:
                    self.peer[key] = np.zeros(MAX_SECONDS+1,dtype=np.int32)
                self.peer[key][toi] += 1
                self.personal[key,player][toi] += 1
        self.watermark = when

    def slate(self, day, fixtures):
        if self.watermark is not None and self.watermark > midnight(day):
            raise ValueError("Future TOI state")
        team_games = {}
        for gid, teams in fixtures:
            for team in teams:
                if team in team_games:
                    raise ValueError("Duplicate team fixture on reconstructed Toronto date")
                team_games[team] = gid
        for player, past in self.history.items():
            date, team, role, _ = past[-1]
            if team not in team_games or day-date > timedelta(days=21):
                continue
            recent = tuple(toi for _,club,pos,toi in past if (club,pos)==(team,role))
            if len(recent) < 5:
                yield team_games[team], player, None
                continue
            low,high = (720,1020) if role == "F" else (1020,1320)
            mid = median(recent)
            bucket = "low" if mid < low else "high" if mid >= high else "mid"
            peer_source, counts = "unavailable", None
            for key, minimum, source in (((team,role,bucket),50,"team"),(("league",role,bucket),150,"league")):
                original = self.peer.get(key)
                if original is None:
                    continue
                own = self.personal.get((key,player), {})
                if int(original.sum())-sum(own.values()) < minimum:
                    continue
                counts = original.copy()
                for toi, count in own.items():
                    counts[toi] -= count
                peer_source = source
                break
            yield team_games[team],player,Candidate(team_games[team],team,player,role,bucket,recent,peer_source,counts)


def cdf_arrays(candidate):
    personal = np.bincount(candidate.recent,minlength=MAX_SECONDS+1)
    own = personal.cumsum()/len(candidate.recent)
    if candidate.peer_counts is None:
        return own,own
    return own,candidate.peer_counts.cumsum()/candidate.peer_counts.sum()


def forecast_summary(cdf):
    lo, hi = np.searchsorted(cdf,[.1,.9])
    return {"mean": float(MAX_SECONDS-cdf[:-1].sum())/60, "lo":int(lo), "hi":int(hi),
            "width": float(hi-lo)/60}


def crps(cdf,actual):
    return float(np.sum((cdf[:-1]-(SECONDS>=actual))**2))/60


def score(cdf,actual,summary=None):
    values = forecast_summary(cdf) if summary is None else summary
    return {"crps":crps(cdf,actual),"bias":values["mean"]-actual/60,
            "coverage_80":float(values["lo"]<=actual<=values["hi"]),"width_80":values["width"]}


def run(assets, prior, years, weights, output=None):
    coverage, sources, locks = {}, {}, {}
    totals = defaultdict(Counter)
    clusters = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    if output is not None:
        output.mkdir(parents=True)
    for year in years:
        warehouse = assets/"normalized" if year < 2018 else prior/"data/bayesian_warehouse/populations/nhl"
        schedule,outcomes,inventory = read_season(warehouse,year)
        state = State()
        pending = deque()
        counts = Counter()
        sources[year] = inventory[SOG]
        for day, items in groupby(sorted(schedule),key=lambda key:key[0]):
            cutoff = midnight(day)
            while pending and released_at(pending[0][0]) <= cutoff:
                known, annotations = pending.popleft()
                state.push(known,annotations,cutoff)
            keys = list(items)
            predictions, manifest = {}, []
            for gid,player,candidate in state.slate(day,[(gid,schedule[day,gid]) for _,gid in keys]):
                counts["candidate"] += 1
                if candidate is None:
                    counts["thin_history"] += 1
                    continue
                counts["forecast"] += 1
                counts["forecast_peer_"+candidate.peer_source] += 1
                own,peer = cdf_arrays(candidate)
                laws = [(1-w)*own+w*peer for w in weights]
                predictions[gid,player] = candidate,laws
                if output is not None:
                    hist = candidate.peer_counts
                    manifest.append({"game":gid,"player":player,"team":candidate.team,"role":candidate.role,
                                     "bucket":candidate.bucket,"recent_seconds":candidate.recent,
                                     "peer_source":candidate.peer_source,
                                     "peer_histogram_sha256": None if hist is None else
                                     sha256(hist.astype("<i4",copy=False).tobytes()).hexdigest(),
                                     "weights":weights})
            if output is not None:
                locks[str(day)] = write(output/f"{day}.json",manifest)
            released = []
            for key in keys:
                gid = key[1]
                for player,row in outcomes[key].get(SOG,{}).items():
                    toi = seconds(row.toi)
                    forecast = predictions.get((gid,player))
                    if forecast is None or forecast[0].team != row.team:
                        counts["played_without_pair"] += 1
                        released.append((player,row,toi,None))
                        continue
                    candidate,laws = forecast
                    counts["paired"] += 1
                    released.append((player,row,toi,(candidate.role,candidate.bucket)))
                    if output is None:
                        for w,cdf in zip(weights,laws):
                            totals["all",w].update(n=1,crps=crps(cdf,toi))
                        continue
                    scored = [score(cdf,toi) for cdf in laws]
                    strata = ("all",candidate.role+"_"+candidate.bucket,"peer_"+candidate.peer_source)
                    for stratum in strata:
                        for w,result in zip(weights,scored):
                            totals[stratum,w].update(n=1,**result)
                        delta = scored[-1]["crps"]-scored[0]["crps"]
                        for axis,value in (("game",gid),("date",str(day))):
                            clusters[stratum][axis][value].update(n=1,delta=delta)
            pending.append((day,released))
        counts["forecast_without_played_pair"] = counts["forecast"]-counts["paired"]
        coverage[year] = counts
    results = defaultdict(dict)
    for (stratum,w),values in sorted(totals.items()):
        results[stratum][str(w)] = {"pairs":values["n"],**{k:v/values["n"] for k,v in values.items() if k!="n"}}
    result = {"years":list(years),"coverage":coverage,"inputs":sources,"scores":results,"weights":weights}
    if output is not None:
        result["paired_crps"] = {
            stratum:{axis+"_95":interval(group.values(),"delta","n") for axis,group in buckets.items()}
            for stratum,buckets in clusters.items()}
        result["manifest_sha256"] = write(output/"manifest.json",locks)
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=("fit","evaluate"))
    for key in ("assets","prior","selection","output"):
        parser.add_argument(key,type=Path)
    args = parser.parse_args()
    if args.phase == "fit":
        if args.selection.exists():
            raise ValueError("TOI selection already frozen")
        result = run(args.assets,args.prior,INITIAL,GRID)
        if any(row["paired"] < 500 for row in result["coverage"].values()):
            raise ValueError("Insufficient initialization pair support")
        result["selected"] = min(GRID,key=lambda w:(result["scores"]["all"][str(w)]["crps"],w))
        write(args.selection,result)
    else:
        raw = args.selection.read_bytes()
        selection = json.loads(raw)
        if tuple(selection["years"]) != INITIAL or tuple(selection["weights"]) != GRID:
            raise ValueError("Invalid TOI initialization cohort")
        choice = min(GRID,key=lambda w:(selection["scores"]["all"][str(w)]["crps"],w))
        if choice != selection["selected"]:
            raise ValueError("Frozen selection disagrees with initial objective")
        weights = (0.,choice) if choice else (0.,)
        result = run(args.assets,args.prior,TEST,weights,args.output)
        result.update(selected=choice,selection_sha256=sha256(raw).hexdigest())
    print(json.dumps(result,indent=2,sort_keys=True,allow_nan=False))


if __name__ == "__main__":
    main()
