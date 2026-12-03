"""NHL-only official-archive exercise for the sport adapter."""

from argparse import ArgumentParser
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path

from research.nhl_sequential.adapter import NHLState, read_season, midnight, released_at, SOG
from research.nhl_sequential.scoring import score


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def write(path, data):
    raw = canonical(data)
    path.with_suffix(".tmp").write_bytes(raw)
    path.with_suffix(".tmp").replace(path)
    return hashlib.sha256(raw).hexdigest()


def exercise(root, directory, season, max_slates=None):
    schedule, outcomes, inventory = read_season(root, season)
    output = directory / str(season)
    output.mkdir(parents=True)
    state = NHLState()
    pending, report = [], {}
    coverage = defaultdict(Counter)
    summary = defaultdict(Counter)
    dates, games = defaultdict(set), defaultdict(set)
    clusters = defaultdict(Counter)
    for day, grouped in groupby(sorted(schedule), key=lambda key: key[0]):
        if max_slates is not None and len(report) >= max_slates:
            break
        cutoff = midnight(day)
        while pending and released_at(pending[0][0]) <= cutoff:
            prior_day, keys = pending.pop(0)
            state.update(prior_day, [outcomes[k] for k in keys], cutoff)
        keys = list(grouped)
        forecasts = list(state.predict(day, [(k[1], schedule[k]) for k in keys]))
        raw = canonical(forecasts)
        target = output / f"{day}.json.gz"
        target.with_suffix(".tmp").write_bytes(gzip.compress(raw, compresslevel=1, mtime=0))
        target.with_suffix(".tmp").replace(target)
        report[str(day)] = {"forecast_sha256": hashlib.sha256(raw).hexdigest(), "forecast_rows":len(forecasts),
                            "available_through":state.latest_release.isoformat() if state.latest_release else None}
        paired = Counter()
        for fore in json.loads(gzip.decompress(target.read_bytes())):
            stat, pid, gid = (fore[k] for k in ("stat", "player_id", "event_id"))
            cov = coverage[stat]
            cov["attempted"]+= 1
            if not fore["laws"]:
                cov["abstained"]+= 1
                continue
            cov["forecast_no_authentic_line"]+= 1
            outcome = outcomes[day, gid].get(stat, {}).get(pid)
            if outcome is None or outcome.team != fore["team"]:
                cov["unmatched_play_unknown"]+= 1
                continue
            cov["scored"]+= 1
            paired[gid, stat]+= 1
            dates[stat].add(day)
            games[stat].add(gid)
            tail = 5 if stat == SOG else 3
            cov["observed_zero"]+= outcome.count == 0
            cov["observed_upper"]+= outcome.count >= tail
            scored_laws = {name: score(law, outcome.count, tail) for name, law in fore["laws"].items()}
            reference = {SOG: "empirical", "blocked shots": "empirical", "hits": "position"}[stat]
            baseline = scored_laws[reference]
            for name, (crps, nll, zero, upper) in scored_laws.items():
                for axis, key in (("game", gid), ("date", str(day))):
                    block = clusters[stat, name, axis, key]
                    block.update(crps=crps-baseline[0], n=1)
                    if max(nll, baseline[1]) != float("inf"):
                        block.update(nll=nll-baseline[1], finite=1)
                item = summary[stat, name]
                item.update(crps=crps, zero=zero, upper=upper, n=1)
                if nll == float("inf"):
                    item["infinite"]+= 1
                else:
                    item.update(log_loss=nll, finite=1)
        for key in keys:
            for stat, rows in outcomes[key].items():
                coverage[stat]["explicit_rows_without_score"]+= len(rows) - paired[key[1], stat]
        if len(report) % 30 == 0:
            report[str(day)]["state_sha256"] = write(output / f"state-{day}.json",state.snapshot())
            write(output / "daily.json",report)
        pending.append((day,keys))
    if report:
        report[next(reversed(report))]["state_sha256"] = write(output / "state-final.json",state.snapshot())
    write(output / "daily.json",report)
    result = dict(inventory=inventory, coverage=coverage,
                  summary=[[stat, model, counts] for (stat, model), counts in summary.items()],
                  paired={stat: [len(games[stat]), len(dates[stat])] for stat in games}, dates=len(report))
    write(output / "clusters.json", [[*key, value] for key,value in sorted(clusters.items())])
    write(output / "result.json", result)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source_root", type=Path)
    parser.add_argument("output_root", type=Path)
    parser.add_argument("season", type=int, choices=range(2018, 2026))
    parser.add_argument("--max-slates", type=int)
    args = parser.parse_args()
    exercise(args.source_root, args.output_root, args.season, args.max_slates)


if __name__ == "__main__":
    main()
