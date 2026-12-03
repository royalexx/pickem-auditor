"""Calibrate and replay conditional NFL reception counts on frozen target laws."""

import argparse
from collections import Counter, defaultdict
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
from statistics import fmean

from scripts.nfl_qb_completion_tuning import WARMUP_WEEK, dates, fingerprint
from scripts.nfl_qb_retrospective_2025 import load
from scripts.nfl_rolling_shadow import count_metrics, digest, group, poisson, read_source, write_once
from scripts.nfl_wr_te_target_pool_2025 import allocation, binomial_mixture
from scripts.phase15_diagnostics import bootstrap_interval

GRID = (8, 24, 64)
ROLE_MEAN = {"WR": .65, "TE": .70}
PROTOCOL = "3d09024"


def code_hashes():
    files = (Path(__file__), Path(__file__).with_name("nfl_wr_te_target_pool_2025.py"))
    return {**fingerprint(), **{file.name: sha256(file.read_bytes()).hexdigest() for file in files}}


def conversion_mass(targets, success, failure):
    """Marginalize beta-binomial catches conditional on every possible target count."""
    catch_pmf = [0.] * len(targets)
    zero = 1.
    for n, target_mass in enumerate(targets):
        if n:
            zero *= (failure + n - 1) / (success + failure + n - 1)
        probability = zero
        for k in range(n + 1):
            catch_pmf[k] += target_mass * probability
            if k < n:
                probability *= (n-k) * (success+k) / ((k+1) * (failure+n-k-1))
    return catch_pmf


def read_receptions(root, through):
    schedule, records, sources, rejects = read_source(root, through)
    events = defaultdict(list)
    for game in schedule:
        events[game["event_id"]].append(game)
    aliases = {"OAK": "LV", "SD": "LAC", "STL": "LA"}
    legacy, direct = {}, {}
    for game in schedule:
        event, team = group(game)
        opponent = next(g["team_id"] for g in events[event] if g["team_id"] != team)
        key = str(game["season"]), int(game["week"][-2:]), aliases.get(team, team), aliases.get(opponent, opponent)
        if key in legacy:
            raise ValueError(f"ambiguous schedule key {key}")
        legacy[key] = event, team
        direct[event, team] = event, team
    catches = defaultdict(dict)
    audit = Counter()
    for year in range(2013, through + 1):
        path = f"stats_player_week_{year}.csv"
        if year == 2019 and path not in sources:
            path = "player_stats_2019.csv"
        if path not in sources:
            raise ValueError(f"missing reception history: {year}")
        for row in load(root, path):
            player, pos = row["player_id"], row["position"]
            if not player or pos not in ROLE_MEAN or row["season_type"] != "REG":
                continue
            team, opp = row.get("team", row.get("recent_team")), row["opponent_team"]
            if "game_id" in row:
                identity = direct.get((row["game_id"], team))
            else:
                identity = legacy.get((row["season"], int(row["week"]), aliases.get(team, team), aliases.get(opp, opp)))
            if identity is None:
                audit["wr_te_unbound_weekly_row"] += 1
                continue
            targets = records[identity]["wr_labels"].get(player)
            value = int(row["receptions"]) if row["receptions"] else None
            if targets is None:
                audit["wr_te_unresolved_played_targets"] += 1
            elif value is None or not 0 <= value <= targets:
                audit["wr_te_invalid_or_missing_catches"] += 1
            else:
                if player in catches[identity]:
                    raise ValueError(f"duplicate reception outcome: {identity} {player}")
                catches[identity][player] = targets, value, pos
    return schedule, records, catches, sources, {**rejects, **audit}


def predict(history, game, strengths):
    available = [(r, observed) for g, r, observed in history
                 if g["season"] == game["season"] and g["week"] < game["week"]
                 and r["target_pool"] is not None][-6:]
    if len(available) < 3:
        return [], {"insufficient_team_history": 1}
    target_samples, catch_samples = defaultdict(list), defaultdict(list)
    pools = []
    for record, catches in available:
        pool = record["target_pool"]
        pools.append(pool)
        for player, value in record["wr_labels"].items():
            if value is not None:
                target_samples[player].append((value, pool))
        for player, observation in catches.items():
            catch_samples[player].append(observation)
    shares, _ = allocation(target_samples, pools)
    forecasts, coverage = [], Counter()
    for player, share in sorted(shares.items()):
        rows = catch_samples[player]
        if len(rows) < 3:
            coverage["insufficient_player_conversion_history"] += 1
            continue
        attempts = sum(t for t, _, _ in rows)
        caught = sum(c for _, c, _ in rows)
        target_pmf = binomial_mixture(share, pools)
        role = rows[-1][2]
        priors = {}
        for strength in strengths:
            success = caught + ROLE_MEAN[role] * strength
            failure = attempts - caught + (1 - ROLE_MEAN[role]) * strength
            priors[str(strength)] = {"kind": "finite", "pmf": conversion_mass(target_pmf, success, failure)}
        forecasts.append({"player": player, "role": role, "control": poisson((caught + .5) / len(rows)),
                          "variants": priors, "target_mean": sum(i*p for i, p in enumerate(target_pmf)),
                          "eligible_history": len(rows), "selection_confidence": None})
    return forecasts, dict(coverage)


def forecast_run(schedule, records, catches, sources, folder, strengths, tuning, selection_sha):
    folder.mkdir(parents=True, exist_ok=True)
    write_once(folder / "manifest.json", {"protocol": PROTOCOL, "sources": sources,
                                         "code": code_hashes(), "strengths": strengths,
                                         "selection_sha256": selection_sha})
    slates = dates(schedule, tuning)
    matured = sorted((g for g in schedule if g["final_recorded"]),
                     key=lambda g: (g["available"], g["kickoff"], *group(g)))
    teams = defaultdict(list)
    cursor, previous, chain = 0, None, digest([])
    for day, batch in sorted(slates.items()):
        freeze = min(g["kickoff"] for g in batch) - timedelta(hours=1)
        while cursor < len(matured) and matured[cursor]["available"] <= freeze:
            game = matured[cursor]
            identity = group(game)
            record, labels = records[identity], catches[identity]
            teams[game["team_id"]].append((game, record, labels))
            chain = digest([chain, identity, record, labels])
            cursor += 1
        rows = []
        for game in batch:
            if tuning and game["week"] < WARMUP_WEEK:
                laws, counts = [], {"prior_only_warmup": 1}
            else:
                laws, counts = predict(teams[game["team_id"]], {k: game[k] for k in ("season", "week")}, strengths)
            rows.append({"identity": group(game), "week": game["week"], "coverage": counts, "forecasts": laws})
        previous = write_once(folder / f"{day}.json", {"as_of": freeze.isoformat(), "state_sha256": chain,
                                                       "previous": previous, "rows": rows})
    return previous


def score_run(schedule, catches, folder, tuning, tip):
    expected = dates(schedule, tuning)
    if {p.stem for p in folder.glob("????-??-??.json")} != set(expected):
        raise ValueError("unexpected forecast lock population")
    previous, last_state = None, None
    daily, paired = {}, []
    exclusions = Counter()
    for day, batch in sorted(expected.items()):
        raw = (folder / f"{day}.json").read_bytes()
        lock = json.loads(raw)
        scheduled = {group(g): g for g in batch}
        if lock["previous"] != previous or sorted(tuple(r["identity"]) for r in lock["rows"]) != sorted(scheduled):
            raise ValueError(f"forecast hash chain or population mismatch: {day}")
        previous, last_state = sha256(raw).hexdigest(), lock["state_sha256"]
        counts = daily[day] = Counter()
        for team in lock["rows"]:
            counts["scheduled_team_games"] += 1
            counts.update(team["coverage"])
            identity = tuple(team["identity"])
            if scheduled[identity]["final_recorded"]:
                labels = catches.get(identity, {})
                counts["observed_played_population"] += len(labels)
            else:
                labels = {}
            forecast_players = {r["player"] for r in team["forecasts"]}
            counts["observed_played_outside_cohort"] += len(labels.keys() - forecast_players)
            for row in team["forecasts"]:
                counts["issued"] += 1
                label = labels.get(row["player"])
                if label is None:
                    counts["unresolved"] += 1
                    continue
                targets, receptions, _ = label
                counts["scored"] += 1
                counts["observed_zeros"] += int(receptions == 0)
                results = {m: count_metrics(law, receptions, None) for m, law in
                           {"control": row["control"], **row["variants"]}.items()}
                paired.append({"week": team["week"], "actual": receptions, "target": targets,
                               "target_bias": row["target_mean"] - targets, "metrics": results})
        exclusions.update(counts)
    if previous != tip or not paired:
        raise ValueError("unverified forecast chain or empty cohort")
    metrics = {}
    for model in paired[0]["metrics"]:
        keys = ("crps", "log_loss", "bias", "p_zero", "zero_brier", "central_80_width",
                "central_80_covered", "above_p90")
        metrics[model] = {}
        for key in keys:
            values = [row["metrics"][model][key] for row in paired]
            metrics[model][key] = fmean(values) if None not in values else None
        metrics[model]["infinite_log_loss"] = sum(row["metrics"][model]["log_loss"] is None for row in paired)
    report = {"metrics": metrics, "daily": daily, "counts": exclusions,
              "forecast_tip_sha256": previous, "last_state_sha256": last_state,
              "target_bias": fmean(r["target_bias"] for r in paired),
              "mean_observed_targets": fmean(r["target"] for r in paired),
              "manifest": json.loads((folder / "manifest.json").read_bytes()),
              "confidence_status": "no_authentic_as_of_line_or_side"}
    if tuning:
        report["selected"] = min(enumerate(GRID), key=lambda item: (
            round(metrics[str(item[1])]["crps"], 12), item[0]))[1]
    else:
        variant = next(m for m in metrics if m != "control")
        report["week_cluster_intervals"] = {}
        for metric in ("crps", "log_loss", "bias", "zero_brier", "central_80_width", "above_p90"):
            if metrics[variant][metric] is not None:
                report["week_cluster_intervals"][metric] = bootstrap_interval(
                    paired, lambda r: r["metrics"][variant][metric] - r["metrics"]["control"][metric],
                    cluster="week", replicates=1000, seed=20261203)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("tune", "test"))
    parser.add_argument("sources", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--selection", type=Path)
    args = parser.parse_args()
    tuning = args.mode == "tune"
    if tuning == bool(args.selection):
        parser.error("only test requires --selection")
    schedule, records, catches, sources, rejects = read_receptions(args.sources, 2015 if tuning else 2025)
    strengths, selection_sha = GRID, None
    if not tuning:
        raw = args.selection.read_bytes()
        saved = json.loads(raw)
        manifest = saved["manifest"]
        if (manifest["strengths"] != list(GRID) or manifest["protocol"] != PROTOCOL
                or manifest["selection_sha256"] is not None or manifest["code"] != code_hashes()
                or any(sources[f] != h for f, h in manifest["sources"].items())):
            raise ValueError("selection artifact provenance mismatch")
        winner = min(enumerate(GRID), key=lambda item: (
            round(saved["metrics"][str(item[1])]["crps"], 12), item[0]))[1]
        if saved["selected"] != winner:
            raise ValueError("selection differs from locked rule")
        strengths, selection_sha = (winner,), sha256(raw).hexdigest()
    tip = forecast_run(schedule, records, catches, sources, args.output, strengths, tuning, selection_sha)
    report = score_run(schedule, catches, args.output, tuning, tip)
    report["source_rejects"] = rejects
    write_once(args.output / ("selection.json" if tuning else "test_report.json"), report)
    print(json.dumps({k: v for k, v in report.items() if k != "daily"}, sort_keys=True))


if __name__ == "__main__":
    main()
