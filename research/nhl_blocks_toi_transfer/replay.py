"""Propagate a frozen NHL TOI law through the frozen blocks rate."""
from argparse import ArgumentParser
from collections import Counter, defaultdict, deque
from datetime import date
import gzip
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
from statistics import median

import numpy as np
from scipy.special import logsumexp

from research.nhl_sequential.adapter import BLOCKS, SOG, midnight, read_season, released_at
from research.nhl_sequential.archive_exercise import write
from research.nhl_sequential.report import interval
from research.nhl_sequential.scoring import POINTS, nb_analytical
from research.nhl_skater_toi.replay import State, cdf_arrays, seconds

WEIGHT = .25
CELLS = 16
MODELS = ("frozen_median", "toi_mean", "toi_mixture")
METRICS = ("crps", "log_loss", "zero", "three_plus")


def digest(raw):
    return sha256(raw).hexdigest()


def quantile_cell_means(cdf, cells=CELLS):
    """Represent each equal-probability rank cell by its exact conditional mean."""
    cdf = np.minimum(cdf,1.)
    if cdf[-1] != 1. or np.any(np.diff(cdf) < 0):
        raise ValueError("Invalid frozen TOI CDF")
    probabilities = np.diff(cdf,prepend=0.)
    points = np.arange(cdf.size)
    moment = np.r_[0.,np.cumsum(probabilities*points)]
    ranks = np.arange(cells+1)/cells
    indices = np.searchsorted(cdf,ranks)
    lower_ranks = np.r_[0.,cdf[:-1]][indices]
    integrals = moment[indices] + (ranks-lower_ranks)*indices
    means = np.diff(integrals)*cells
    tof_mean = moment[-1]
    variance = float(np.dot(probabilities,(points-tof_mean)**2))
    return means,tof_mean,variance


def freeze_laws(frozen, recent, cdf):
    if frozen.get("family") != "negative_binomial" or not 0 < frozen["p"] < 1:
        raise ValueError("Unexpected frozen blocks law")
    means, mean_toi, var = quantile_cell_means(cdf)
    median_toi = median(recent)
    p0 = frozen["p"]
    scale = (1-p0)/p0/median_toi
    return {"shape":frozen["shape"],"p_baseline":p0, "p_at_mean":1/(1+scale*mean_toi),
            "scenario_p":(1/(1+scale*means)).tolist(), "toi_median_sec":median_toi,
            "toi_mean_sec":mean_toi,"toi_variance_sec2":var,
            "toi_scenario_variance_sec2":float(np.var(means))}


def count_scores(laws, actual):
    if not 0 <= actual <= POINTS[-1]:
        raise ValueError("Blocks count outside CRPS bound")
    p = np.asarray([laws["p_baseline"],laws["p_at_mean"],*laws["scenario_p"]])
    survival, log_mass, bound = nb_analytical(np.full(len(p),laws["shape"]),p,actual)
    if max(bound[:2].max(),bound[2:].mean()) > 1e-9:
        raise ValueError("Blocks CRPS tail not bounded")
    all_survival = np.column_stack((survival[:,:2],survival[:,2:].mean(axis=1)))
    crps = np.sum((all_survival-(POINTS<actual)[:,None])**2,axis=0)
    loss = -np.r_[log_mass[:2],logsumexp(log_mass[2:])-np.log(len(p)-2)]
    return np.column_stack((crps,loss,1-all_survival[0],all_survival[2]))


def common_identity(shots, blocks):
    return shots.keys() == blocks.keys() and all(
        (row.team,row.opponent,row.role,row.toi,row.source) ==
        (blocks[player].team,blocks[player].opponent,blocks[player].role,blocks[player].toi,blocks[player].source)
        for player,row in shots.items())


def check_toi(candidate, lock):
    counts = candidate.peer_counts
    fingerprint = None if counts is None else digest(counts.astype("<i4",copy=False).tobytes())
    if ((candidate.team,candidate.role,candidate.bucket,list(candidate.recent),candidate.peer_source,fingerprint)
            != tuple(lock[k] for k in ("team","role","bucket","recent_seconds","peer_source","peer_histogram_sha256"))
            or lock["weights"] != [0.,WEIGHT]):
        raise ValueError("Reconstructed TOI differs from frozen forecast")


def run(assets, prior, toi_locks, output):
    output.mkdir(parents=True)
    forecast_manifest, coverage, inputs = {}, {}, {}
    totals = np.zeros((3,4))
    observed = Counter()
    moments = Counter()
    clustered = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    for year in range(2016,2026):
        warehouse = assets/"normalized" if year < 2018 else prior/"data/bayesian_warehouse/populations/nhl"
        folder = (assets/"replay" if year < 2018 else prior/"full")/str(year)
        scope, final, inventory = read_season(warehouse,year)
        # Verify identical underlying participation and workload streams.
        for data in final.values():
            if not common_identity(data.get(SOG,{}),data.get(BLOCKS,{})):
                raise ValueError("Frozen blocks and TOI historical appearance streams differ")
        manifest_bytes = (folder/"daily.json").read_bytes()
        frozen_manifest = json.loads(manifest_bytes)
        state = State()
        pending, counts = deque(),Counter()
        for day, grouped in groupby(sorted(scope),key=lambda key:key[0]):
            cutoff = midnight(day)
            while pending and released_at(pending[0][0]) <= cutoff:
                previous,annotations = pending.popleft()
                state.push(previous,annotations,cutoff)
            keys = list(grouped)
            candidates = {(gid,player):candidate for gid,player,candidate
                          in state.slate(day,[(gid,scope[day,gid]) for _,gid in keys]) if candidate}
            toi_rows = json.loads((toi_locks/f"{day}.json").read_bytes())
            toi_index = {(row["game"],row["player"]):row for row in toi_rows}
            if len(toi_index) != len(toi_rows) or toi_index.keys() != candidates.keys():
                raise ValueError("Different frozen TOI candidate universe")
            raw = gzip.decompress((folder/f"{day}.json.gz").read_bytes())
            if digest(raw) != frozen_manifest[str(day)]["forecast_sha256"]:
                raise ValueError("Different frozen count forecast")
            rows = []
            for row in json.loads(raw):
                if row["stat"] != BLOCKS:
                    continue
                counts["blocks_candidates"] += 1
                if not row["laws"]:
                    continue
                counts["blocks_forecasts"] += 1
                key = row["event_id"],row["player_id"]
                candidate = candidates.get(key)
                if candidate is None or row["team"] != candidate.team:
                    counts["blocks_without_toi_forecast"] += 1
                    continue
                check_toi(candidate,toi_index[key])
                own,peer = cdf_arrays(candidate)
                laws = freeze_laws(row["laws"]["gamma_poisson"],candidate.recent,(1-WEIGHT)*own+WEIGHT*peer)
                rows.append({"game":key[0],"player":key[1],"team":candidate.team,
                             "peer_source":candidate.peer_source,"laws":laws})
            path = output/f"{day}.json"
            forecast_manifest[str(day)] = write(path,rows)
            counts["matched_forecasts"] += len(rows)
            for row in json.loads(path.read_bytes()):
                actual = final[day,row["game"]].get(BLOCKS,{}).get(row["player"])
                if actual is None or actual.team != row["team"]:
                    counts["unmatched_played_outcome"] += 1
                    continue
                counts["pairs"] += 1
                counts["paired_peer_"+row["peer_source"]] += 1
                y = actual.count
                values = count_scores(row["laws"],y)
                totals += values
                observed.update(n=1,zero=y==0,three_plus=y>=3)
                moments.update(variance=row["laws"]["toi_variance_sec2"],
                               scenario_variance=row["laws"]["toi_scenario_variance_sec2"])
                for first,second in ((1,0),(2,0),(2,1)):
                    label = MODELS[first]+"_minus_"+MODELS[second]
                    for index,metric in enumerate(METRICS[:2]):
                        delta = float(values[first,index]-values[second,index])
                        for axis,key in (("game",row["game"]),("date",str(day))):
                            clustered[label,metric][axis][key].update(n=1,delta=delta)
            annotations = []
            for day_key,gid in keys:
                for player,row in final[day_key,gid].get(SOG,{}).items():
                    candidate = candidates.get((gid,player))
                    bucket = ((candidate.role,candidate.bucket) if candidate and candidate.team==row.team else None)
                    annotations.append((player,row,seconds(row.toi),bucket))
            pending.append((day,annotations))
        coverage[year] = counts
        inputs[year] = {"frozen_count_forecasts":digest(manifest_bytes),
                        "observation_sha256":{stat:inventory[stat]["sha256"] for stat in (SOG,BLOCKS)}}
    return {"coverage":coverage,"inputs":inputs,"models":{name:dict(zip(METRICS,(totals[i]/observed["n"]).tolist()))
                                                          for i,name in enumerate(MODELS)},
            "observed":dict(pairs=observed["n"],zero=observed["zero"]/observed["n"],
                            three_plus=observed["three_plus"]/observed["n"]),
            "variance_retained":moments["scenario_variance"]/moments["variance"],
            "differences":{f"{label}/{metric}":{
                axis+"_95":interval(group.values(),"delta","n") for axis,group in groups.items()}
                for (label,metric),groups in clustered.items()},
            "manifest_sha256":write(output/"manifest.json",forecast_manifest)}


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("assets","prior","toi_locks","output"):
        parser.add_argument(key,type=Path)
    args = parser.parse_args()
    result = run(args.assets,args.prior,args.toi_locks,args.output)
    print(json.dumps(result,indent=2,sort_keys=True,allow_nan=False))


if __name__ == "__main__":
    main()
