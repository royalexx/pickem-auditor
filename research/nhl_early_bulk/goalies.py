"""Run the frozen NHL joint count pair on known starters, after forecasting."""

from argparse import ArgumentParser
from collections import Counter, defaultdict, deque
import gzip
from hashlib import sha256
from itertools import groupby
import json
import math
from pathlib import Path

import numpy as np
from scipy.stats import binom

from research.nhl_early_bulk.normalize import exact_count, load_asset, verify_join, workload
from research.nhl_goalie_phase7.matchup_replay import Starter, predict
from research.nhl_sequential.adapter import SOG, midnight, read_season, released_at
from research.nhl_sequential.archive_exercise import canonical, write
from research.nhl_sequential.report import interval
from research.nhl_sequential.scoring import score


def goalie_rows(raw, schedule):
    fixtures = {gid: (day.isoformat(), *list(teams)) for (day, gid), teams in schedule.items()}
    shots = defaultdict(list)
    sides = {}
    for row in raw.itertuples(index=False):
        gid = str(row.game_id)
        if gid not in fixtures:
            continue
        if row.home_away == "home":
            sides[gid] = row.team_abbrev
    for gid, home in sides.items():
        day, a, b = fixtures[gid]
        if home not in (a, b):
            raise ValueError("Goalie home team disagrees with fixture")
        fixtures[gid] = day, home, b if home == a else a
    rejected = Counter()
    for row in raw.itertuples(index=False):
        gid = str(row.game_id)
        if gid not in fixtures or row.starter != True:
            continue
        _, _, (team, _) = verify_join(row, fixtures)
        toi, sa, saves = workload(row.toi), exact_count(row.shots_against), exact_count(row.saves)
        goals = exact_count(row.goals_against)
        if toi is None or sa is None or saves is None or goals is None or sa != saves + goals:
            rejected["invalid_starter_count_or_exposure"] += 1
            continue
        shots[gid].append(Starter(team, str(row.player_id), round(toi*60), sa, saves))
    return shots, rejected


def law_parameters(law):
    scenario, = law._scenarios
    return {"shots": {"family": "negative_binomial", "shape": scenario.dispersion,
                      "p": scenario.shots_nb_probability},
            "saves": {"family": "negative_binomial", "shape": scenario.dispersion,
                      "p": scenario.saves_nb_probability},
            "conditional_save_probability": scenario.save_probability}


def exercise(assets, warehouse, output, season):
    schedule, outcomes, _ = read_season(warehouse, season)
    raw, source = load_asset(assets, "goalie_box", season+1)
    starters, coverage = goalie_rows(raw, schedule)
    output.mkdir(parents=True)
    prior_goalies = defaultdict(lambda: deque(maxlen=10))
    team_history = defaultdict(lambda: deque(maxlen=10))
    pooled = Counter()
    queue = deque()
    manifest = {}
    results, clusters = defaultdict(Counter), defaultdict(Counter)
    games, dates = set(), set()
    for day, grouped in groupby(sorted(schedule), key=lambda key: key[0]):
        while queue and released_at(queue[0][0]) <= midnight(day):
            _, prior_keys = queue.popleft()
            for key in prior_keys:
                gid = key[1]
                club_counts = Counter()
                for row in outcomes[key].get(SOG, {}).values():
                    club_counts[row.team] += row.count
                if set(club_counts) == set(schedule[key]):
                    for team, opponent in schedule[key].items():
                        pooled.update(teams=1, team_shots=club_counts[team])
                        team_history[team].append((club_counts[team], club_counts[opponent]))
                for row in starters.get(gid, ()):
                    prior_goalies[row.player].append(row)
                    pooled.update(faced=row.shots, seconds=row.seconds)
        keys = list(grouped)
        rows = []
        for _, gid in keys:
            for player, prior in prior_goalies.items():
                team = prior[-1].team
                opponent = schedule[day, gid].get(team)
                if opponent is None or min(len(team_history[team]), len(team_history[opponent])) < 2:
                    continue
                laws = predict(list(prior), [sa for _, sa in team_history[team]],
                               [sf for sf, _ in team_history[opponent]], pooled["team_shots"]/pooled["teams"],
                               60*pooled["faced"]/pooled["seconds"])
                rows.append({"gid": gid, "team": team, "player": player, "conditioning": "starter",
                             "models": [law_parameters(law) for law in laws], "confidence": None})
        raw = canonical(rows)
        path = output / f"{day}.json.gz"
        path.write_bytes(gzip.compress(raw, compresslevel=1, mtime=0))
        manifest[str(day)] = {"count": len(rows), "forecast_sha256": sha256(raw).hexdigest()}
        locked = {(r["gid"], r["team"], r["player"]): r for r in json.loads(gzip.decompress(path.read_bytes()))}
        coverage["forecasts"] += len(locked)
        for _, gid in keys:
            actuals = starters.get(gid, ())
            if len(actuals) != 2 or {r.team for r in actuals} != set(schedule[day, gid]):
                coverage["games_without_two_verified_starters"] += 1
                continue
            for actual in actuals:
                row = locked.get((gid, actual.team, actual.player))
                if row is None:
                    coverage["starter_without_forecast"] += 1
                    continue
                coverage["paired_starts"] += 1
                games.add(gid)
                dates.add(str(day))
                scored = {}
                for model, laws in zip(("prior_history", "matchup"), row["models"]):
                    joint = 0.
                    for stat, threshold in (("shots", 30), ("saves", 25)):
                        value = getattr(actual, stat)
                        crps, nll, zero, upper = score(laws[stat], value, threshold)
                        scored[model, stat] = crps, nll
                        results[model, stat].update(crps=crps, log_loss=nll, predicted_zero=zero,
                                                   predicted_upper=upper, observed_upper=value >= threshold,
                                                   observed_zero=value == 0, n=1)
                        if stat == "shots":
                            joint += nll
                    joint -= float(binom.logpmf(actual.saves, actual.shots, laws["conditional_save_probability"]))
                    results[model, "joint"].update(log_loss=joint, n=1)
                    scored[model, "joint"] = 0., joint
                for stat in ("shots", "saves", "joint"):
                    crps, nll = np.subtract(scored["matchup", stat], scored["prior_history", stat])
                    for axis, key in (("game", gid), ("date", str(day))):
                        clusters[stat, axis, key].update(n=1, log_loss=float(nll), crps=float(crps))
        queue.append((day, keys))
    return {"season": season, "source": source, "coverage": coverage, "games": len(games), "dates": len(dates),
            "manifest_sha256": write(output / "manifest.json", manifest),
            "results": [[*key, value] for key, value in sorted(results.items())],
            "clusters": [[*key, value] for key, value in sorted(clusters.items())]}


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("assets", "early", "late", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    records = []
    args.output.mkdir(parents=True)
    for season in range(2016, 2026):
        path = args.assets / f"goalie_box_{season+1}.rds"
        if path.is_file():
            record = exercise(args.assets, args.early if season < 2018 else args.late,
                              args.output / str(season), season)
            write(args.output / str(season) / "result.json", record)
            records.append(record)
    totals, clusters, coverage = defaultdict(Counter), defaultdict(list), Counter()
    seasons = {}
    for record in records:
        for model, stat, values in record.pop("results"):
            totals[model, stat].update(values)
        for stat, axis, _, values in record.pop("clusters"):
            clusters[stat, axis].append(values)
        coverage.update(record["coverage"])
        seasons[record["season"]] = record
    deltas = {}
    for stat in ("shots", "saves", "joint"):
        deltas[stat] = {}
        for metric in (("log_loss",) if stat == "joint" else ("crps", "log_loss")):
            game = clusters[stat, "game"]
            deltas[stat][metric] = {"mean": sum(x[metric] for x in game)/sum(x["n"] for x in game),
                                    **{ax+"_95": interval(clusters[stat, ax], metric, "n") for ax in ("game", "date")}}
    result = {"estimand": "known_starter_conditional", "coverage": coverage, "seasons": seasons, "deltas": deltas,
              "results": [[*key, {k: v/counts["n"] for k, v in counts.items() if k != "n"}]
                          for key, counts in sorted(totals.items())]}
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
