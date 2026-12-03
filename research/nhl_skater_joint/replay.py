"""Frozen-margin NHL SOG/blocks joint forecast and reconstructed scoring."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from datetime import date
import gzip
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import betainc

from research.nhl_sequential.adapter import BLOCKS, SOG, read_season
from research.nhl_sequential.archive_exercise import write
from research.nhl_sequential.report import interval
from research.nhl_sequential.scoring import POINTS, analytical

INITIAL = (2013, 2014, 2015)
TEST = tuple(range(2016, 2026))
METRICS = ("combo_crps", "joint_log_loss", "both_zero_brier", "both_upper_brier", "sum_upper_brier")


def digest(raw):
    return sha256(raw).hexdigest()


def survival(law, points):
    family = law["family"]
    if family == "mixture":
        return sum(weight*survival(part, points) for weight,part in zip(law["weights"],law["components"]))
    if family == "empirical":
        return sum((points < count)*freq for count,freq in law["histogram"])/law["sample_size"]
    if family == "negative_binomial":
        return np.where(points < 0, 1., betainc(points+1,law["shape"],1-law["p"]))
    raise ValueError("Unexpected frozen marginal law")


def first_upper(law, threshold):
    family = law["family"]
    if family == "mixture":
        return sum(w*first_upper(part, threshold) for w,part in zip(law["weights"],law["components"]))
    if family == "empirical":
        return sum(k*n for k,n in law["histogram"] if k > threshold)/law["sample_size"]
    if family == "negative_binomial":
        k,p = law["shape"],law["p"]
        return k*(1-p)/p*float(betainc(threshold,k+1,1-p))
    raise ValueError("Unexpected frozen marginal law")


def fit_factor(law, actual):
    ranks = survival(law, np.array([actual-1,actual]))
    return float(ranks.sum()-1)


def estimate(factors):
    data = np.asarray(factors)
    if not data.size:
        raise ValueError("No initialization pairs")

    def loss(theta):
        with np.errstate(divide="ignore"):
            return -float(np.mean(np.log1p(theta*data)))

    opt = minimize_scalar(loss, bounds=(-1.,1.), method="bounded", options={"xatol":1e-10})
    return min((0.,opt.x,-1.,1.), key=lambda x:(loss(x),abs(x)))


def joint_scores(left, right, x, y, theta):
    if not (-1 <= theta <= 1 and x >= 0 and y >= 0 and x+y <= POINTS[-1]):
        raise ValueError("Outcome or dependence coefficient outside scorer")
    sx, lx, _ = analytical(left, x)
    sy, ly, _ = analytical(right, y)
    half = len(POINTS)//2
    bound = 4*(sx[half]*first_upper(left,half)+sy[half]*first_upper(right,half))
    if bound > 1e-9:
        raise ValueError("Compound-count CRPS tail not bounded")
    prev_x, prev_y = np.r_[1.,sx[:-1]], np.r_[1.,sy[:-1]]
    px, py = prev_x-sx, prev_y-sy
    rank_x, rank_y = prev_x+sx-1, prev_y+sy-1
    base = np.convolve(px,py)[:len(POINTS)].cumsum()
    adjustment = np.convolve(px*rank_x,py*rank_y)[:len(POINTS)].cumsum()
    zeros = (1-sx[0])*(1-sy[0])
    upper = sx[2]*sy[1]
    actual_sum = x+y
    observed = (float(not x and not y),float(x>=3 and y>=2),float(actual_sum>=5))
    results = []
    for parameter in (0.,theta):
        cdf = base + parameter*adjustment
        combo_crps = float(np.sum((cdf-(POINTS>=actual_sum))**2))
        log_loss = -lx-ly-float(np.log1p(parameter*rank_x[x]*rank_y[y]))
        forecast = (zeros*(1+parameter*sx[0]*sy[0]),
                    upper*(1+parameter*(1-sx[2])*(1-sy[1])),
                    float(1-cdf[4]))
        brier = [(p-o)**2 for p,o in zip(forecast,observed)]
        results.append((combo_crps,log_loss,*brier,*forecast))
    return results, observed


def pair_rows(rows, coverage):
    grouped = defaultdict(dict)
    for row in rows:
        if row["stat"] not in (SOG,BLOCKS):
            continue
        key = row["event_id"],row["team"],row["player_id"]
        if row["stat"] in grouped[key]:
            raise ValueError("Duplicate candidate stat")
        grouped[key][row["stat"]] = row["laws"]
    pairs = []
    for (gid,team,pid), observed in grouped.items():
        coverage["unique_candidates"] += 1
        left,right = observed.get(SOG),observed.get(BLOCKS)
        if not (left and right):
            coverage["missing_both_laws" if not left and not right else
                     "only_sog_law" if left else "only_blocks_law"] += 1
            continue
        sog = {**left["90_10"],"weights":[.8,.2]}
        pairs.append({"game":gid,"team":team,"player":pid,"sog":sog,"blocks":right["gamma_poisson"]})
    return pairs


def matched_counts(row, day, outcomes):
    data = outcomes[day,row["game"]]
    first, second = (data.get(stat,{}).get(row["player"]) for stat in (SOG,BLOCKS))
    if first is None or second is None or first.team != row["team"] or second.team != row["team"]:
        return None
    if (first.role, first.toi, first.source, first.opponent) != (second.role,second.toi,second.source,second.opponent):
        return None
    return first.count,second.count


def run(assets, prior, years, output=None, theta=None):
    coverage, provenance, hashes = {}, {}, {}
    factors = []
    sums = np.zeros((2,8))
    anchors = np.zeros(3)
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    n = 0
    if output is not None:
        output.mkdir(parents=True)
    for year in years:
        warehouse = assets/"normalized" if year < 2018 else prior/"data/bayesian_warehouse/populations/nhl"
        folder = (assets/"replay" if year < 2018 else prior/"full")/str(year)
        _, outcomes, inventory = read_season(warehouse,year)
        raw_manifest = (folder/"daily.json").read_bytes()
        manifest = json.loads(raw_manifest)
        provenance[year] = {"forecast_manifest":digest(raw_manifest),
                            "sources":{stat:inventory[stat]["sha256"] for stat in (SOG,BLOCKS)}}
        current = Counter()
        for day_text, entry in sorted(manifest.items()):
            day = date.fromisoformat(day_text)
            raw = gzip.decompress((folder/f"{day}.json.gz").read_bytes())
            if digest(raw) != entry["forecast_sha256"]:
                raise ValueError("Frozen candidate forecast changed")
            candidates = pair_rows(json.loads(raw),current)
            current["joint_forecasts"] += len(candidates)
            if output is not None:
                lock = {"input_sha256": entry["forecast_sha256"], "theta":theta, "forecast_rows":candidates}
                path = output/f"{day}.json"
                hashes[day_text] = write(path,lock)
                candidates = json.loads(path.read_bytes())["forecast_rows"]
            for row in candidates:
                observed = matched_counts(row,day,outcomes)
                if observed is None:
                    current["unmatched_or_misaligned_outcome"] += 1
                    continue
                current["paired"] += 1
                if theta is None:
                    factors.append(fit_factor(row["sog"],observed[0])*fit_factor(row["blocks"],observed[1]))
                    continue
                values, hit = joint_scores(row["sog"],row["blocks"],*observed,theta)
                sums += values
                anchors += hit
                for index, metric in enumerate(METRICS):
                    delta = values[1][index]-values[0][index]
                    for axis,key in (("game",row["game"]),("date",day_text)):
                        groups[metric][axis][key].update(n=1,delta=delta)
                n += 1
        coverage[year] = current
    result = {"years":list(years),"coverage":coverage,"inputs":provenance}
    if theta is None:
        if any(row["paired"] < 500 for row in coverage.values()):
            raise ValueError("Insufficient initialization pairs")
        result.update(theta=float(estimate(factors)),fit_pairs=len(factors))
    else:
        result.update(theta=theta,pairs=n, observed_anchors=(anchors/n).tolist(),
                      predicted_anchors={name:(sums[i,5:]/n).tolist() for i,name in enumerate(("independence","dependence"))},
                      manifest_sha256=write(output/"manifest.json",hashes))
        result["scores"] = {
            metric: {"independence":float(sums[0,i]/n), "dependence":float(sums[1,i]/n),
                     "difference":float((sums[1,i]-sums[0,i])/n),
                     **{axis+"_95":interval(clusters.values(),"delta","n") for axis,clusters in groups[metric].items()},
                     **{axis+"_clusters":len(clusters) for axis,clusters in groups[metric].items()}}
            for i,metric in enumerate(METRICS)}
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=("fit","evaluate"))
    for key in ("assets","prior","selection","output"):
        parser.add_argument(key,type=Path)
    args = parser.parse_args()
    if args.phase == "fit":
        if args.selection.exists():
            raise ValueError("Dependence choice already frozen")
        result = run(args.assets,args.prior,INITIAL)
        write(args.selection,result)
    else:
        raw = args.selection.read_bytes()
        fit = json.loads(raw)
        if tuple(fit["years"]) != INITIAL or not -1 <= fit["theta"] <= 1:
            raise ValueError("Invalid frozen dependence fit")
        result = run(args.assets,args.prior,TEST,args.output,fit["theta"])
        result["selection_sha256"] = digest(raw)
    print(json.dumps(result,indent=2,sort_keys=True,allow_nan=False))


if __name__ == "__main__":
    main()
