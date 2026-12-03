"""Compute date-cluster calibration uncertainty from completed count locks."""
from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np
from scipy.special import betainc

from research.nhl_blocks_toi_transfer.replay import MODELS, digest
from research.nhl_sequential.adapter import BLOCKS, read_season
from research.nhl_sequential.report import interval


def calibration(assets, prior, locks):
    manifest = json.loads((locks/"manifest.json").read_bytes())
    date_blocks = {metric: {model: [] for model in MODELS} for metric in ("zero","three_plus")}
    games, dates = set(), set()
    paired = 0
    for year in range(2016,2026):
        warehouse = assets/"normalized" if year < 2018 else prior/"data/bayesian_warehouse/populations/nhl"
        schedule, outcomes, _ = read_season(warehouse,year)
        for day in sorted({day for day,_ in schedule}):
            raw = (locks/f"{day}.json").read_bytes()
            if digest(raw) != manifest[str(day)]:
                raise ValueError("Forecast lock differs")
            laws, counts = [], []
            for row in json.loads(raw):
                actual = outcomes[day,row["game"]].get(BLOCKS,{}).get(row["player"])
                if actual is None or actual.team != row["team"]:
                    continue
                games.add(row["game"])
                laws.append(row["laws"])
                counts.append(actual.count)
            if not counts:
                continue
            dates.add(day)
            paired += len(counts)
            k = np.asarray([row["shape"] for row in laws])[:,None]
            p = np.asarray([[row["p_baseline"],row["p_at_mean"],*row["scenario_p"]] for row in laws])
            actual = np.asarray(counts)
            for label,prob,indicator in (("zero",p**k,actual==0),
                                         ("three_plus",betainc(3,k,1-p),actual>=3)):
                forecast = np.column_stack((prob[:,:2],prob[:,2:].mean(axis=1)))
                errors = forecast-indicator[:,None]
                for i,model in enumerate(MODELS):
                    date_blocks[label][model].append({"n":len(counts),"error":float(errors[:,i].sum())})
    return {"pairs":paired,"games":len(games),"dates":len(dates),
            "errors":{label:{model:{"mean":sum(x["error"] for x in blocks)/paired,
                                     "date_95":interval(blocks,"error","n")}
                             for model,blocks in columns.items()} for label,columns in date_blocks.items()}}


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("assets","prior","locks"):
        parser.add_argument(key,type=Path)
    args = parser.parse_args()
    print(json.dumps(calibration(args.assets,args.prior,args.locks),indent=2,sort_keys=True))


if __name__ == "__main__":
    main()
