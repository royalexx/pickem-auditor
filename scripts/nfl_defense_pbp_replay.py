"""Local count-law replay for the native NFL defensive snap-share model."""

import argparse
from collections import Counter, defaultdict, deque
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import fmean
from datetime import timedelta

from nfl_tackle_snap_share import ALPHA, VERSION, index_research_history, predict

from scripts.nfl_defense_pbp_volume import season_inputs
from scripts.nfl_qb_completion_tuning import WARMUP_WEEK, dates
from scripts.nfl_rolling_shadow import TORONTO, digest, group, write_once
from scripts.phase15_diagnostics import bootstrap_interval

MODES = ("constant_v1", "evidence_adaptive_v2")
PROTOCOL = "4a62c0e"
METRICS = ("crps", "log_loss", "bias", "p_zero", "zero_brier", "coverage_80", "width_80", "above_p90")


def hashes():
    root = Path(__file__).parent
    files = (Path(__file__), *(root / f for f in ("nfl_defense_source_feasibility.py", "nfl_defense_pbp_volume.py",
                                                  "nfl_tackle_snap_share.py", "nfl_context_data.py")))
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in files}


def nb_metrics(mean, actual):
    if not 0 <= actual or not math.isfinite(mean) or mean < 0:
        raise ValueError("invalid tackle score")
    success = ALPHA / (ALPHA + mean)
    failure = mean / (ALPHA + mean)
    first = p = success**ALPHA
    cdf = crps = 0.
    low = high = None
    k = 0
    while True:
        cdf = min(1., cdf + p)
        crps += (cdf - (k >= actual))**2
        if low is None and cdf >= .1:
            low = k
        if high is None and cdf >= .9:
            high = k
        ratio = (k + ALPHA) / (k + 1) * failure
        if k >= actual and high is not None and ratio < 1 and p * ratio / (1 - ratio) < 1e-12:
            break
        p *= ratio
        k += 1
    if mean == 0:
        log_loss = None if actual else 0.
    else:
        log_loss = -(math.lgamma(actual + ALPHA) - math.lgamma(ALPHA) - math.lgamma(actual + 1)
                     + ALPHA * math.log(success) + actual * math.log(failure))
    return {"crps": crps, "log_loss": log_loss, "bias": mean - actual, "p_zero": first,
            "zero_brier": (first - (actual == 0))**2, "coverage_80": int(low <= actual <= high),
            "width_80": high - low, "above_p90": int(actual > high)}


def research_index(defenders):
    history = index_research_history({"schema": VERSION, "rows": defenders,
                                      "time_provenance": "third_toronto_day_reconstruction"})
    # Native predict uses position buckets only for cumulative totals, not rows.
    for key, bucket in history["_index"].items():
        if key[0] in ("position", "position_player"):
            bucket["rows"] = []
    return history


def make_context(schedule, defenders):
    event_teams = defaultdict(list)
    lookup = defaultdict(dict)
    for game in schedule:
        event_teams[game["event_id"]].append(game["team_id"])
    for row in defenders:
        lookup[row["game_id"], row["team"]][row["player_id"]] = row
    opponent = {(event, a): b for event, (t1, t2) in event_teams.items() for a, b in ((t1, t2), (t2, t1))}
    return opponent, lookup


def forecast_run(schedule, volumes, defenders, sources, output, modes, tuning, selection_sha):
    output.mkdir(parents=True, exist_ok=True)
    write_once(output / "manifest.json", {"protocol": PROTOCOL, "code": hashes(), "modes": modes,
                                         "inputs": sources, "selection_sha256": selection_sha})
    phases = dates(schedule, True)
    if not tuning:
        phases.update(dates(schedule, False))
    opponent, rosters = make_context(schedule, defenders)
    history = research_index(defenders)
    ready = sorted((g for g in schedule if group(g) in volumes), key=lambda g: (
        g["available"], g["kickoff"], *group(g)))
    defensive, offensive = (defaultdict(lambda: deque(maxlen=6)) for _ in range(2))
    members = defaultdict(lambda: deque(maxlen=2))
    cursor, tip, settled = 0, None, digest([])
    for day, batch in sorted(phases.items()):
        if not tuning and batch[0]["season"] <= 2015:
            continue
        cutoff = min(g["kickoff"] for g in batch) - timedelta(hours=1)
        strict_cutoff = cutoff - timedelta(microseconds=1)
        while cursor < len(ready) and ready[cursor]["available"] < cutoff:
            game = ready[cursor]
            event, team = group(game)
            raw_volume = volumes[event, team]
            defensive[team].append(raw_volume)
            offensive[opponent[event, team]].append(raw_volume)
            members[team].append(set(rosters[event, team]))
            settled = digest([settled, [event, team], raw_volume, rosters[event, team]])
            cursor += 1
        rows = []
        for game in batch:
            event, team = group(game)
            opp = opponent[event, team]
            row = {"identity": [event, team], "week": game["week"], "status": "issued", "candidates": []}
            rows.append(row)
            if tuning and game["week"] < WARMUP_WEEK:
                row["status"] = "prior_only_warmup"
                continue
            if min(len(defensive[team]), len(offensive[opp])) < 3:
                row["status"] = "insufficient_prior_team_volumes"
                continue
            volume = (fmean(defensive[team]) + fmean(offensive[opp])) / 2
            row["volume"] = volume
            for player in sorted(set().union(*members[team])):
                forecasts = [predict(history, player_id=player, team=team, forecast_at=strict_cutoff.isoformat(),
                                     event_start=game["kickoff"].isoformat(), expected_defensive_plays=volume,
                                     line=0., game_id=event, share_prior_mode=mode) for mode in modes]
                first = forecasts[0]
                if first["status"] != "research_forecast":
                    row["candidates"].append({"player": player, "status": first["reason"]})
                    continue
                components = first["projection_components"]
                models = {"control": components["team_play_rate_control_expected_tackles"]}
                models.update({mode: f["projection_components"]["expected_tackles_assists"]
                               for mode, f in zip(modes, forecasts, strict=True)})
                row["candidates"].append({"player": player, "position": first["position"], "means": models,
                                          "history_games": first["player_games"], "selection_confidence": None})
        tip = write_once(output / (day + ".json"), {"previous": tip, "state_sha256": settled,
                                                   "as_of": cutoff.isoformat(), "rows": rows})
    return tip


def score_run(schedule, volumes, defenders, output, tuning, tip):
    _, outcomes = make_context(schedule, defenders)
    expected = dates(schedule, tuning)
    if {p.stem for p in output.glob("????-??-??.json")} != set(expected):
        raise ValueError("forecast slate population differs")
    previous, last_state, paired = None, None, []
    years, weeks, coverage = defaultdict(Counter), defaultdict(Counter), Counter()
    volume_errors = []
    for day, batch in sorted(expected.items()):
        raw = (output / (day + ".json")).read_bytes()
        locked = json.loads(raw)
        if locked["previous"] != previous or sorted(tuple(r["identity"]) for r in locked["rows"]) != sorted(map(group, batch)):
            raise ValueError("forecast chain or schedule mismatch")
        previous, last_state = sha256(raw).hexdigest(), locked["state_sha256"]
        for row in locked["rows"]:
            key = tuple(row["identity"])
            valid = outcomes[key]
            counts = Counter({"scheduled_team_games": 1, row["status"] + "_team_status": 1})
            observed = set()
            if "volume" in row and key in volumes:
                volume_errors.append(row["volume"] - volumes[key])
            for candidate in row["candidates"]:
                player = candidate["player"]
                counts["precutoff_candidates"] += 1
                if "means" not in candidate:
                    counts[candidate["status"]] += 1
                else:
                    counts["issued"] += 1
                    target = valid.get(player)
                    if target is None:
                        counts["missing_qualified_outcome"] += 1
                    else:
                        counts["scored"] += 1
                        actual = target["tackles_assists"]
                        counts["observed_zeros"] += int(actual == 0)
                        observed.add(player)
                        paired.append({"week": row["week"], "scores": {
                            arm: nb_metrics(mean, actual) for arm, mean in candidate["means"].items()}})
            counts["qualified_outcomes_outside_scored_cohort"] += len(valid.keys() - observed)
            coverage.update(counts)
            years[row["week"][:4]].update(counts)
            weeks[row["week"]].update(counts)
    if previous != tip or not paired:
        raise ValueError("unverified chain tip or empty cohort")
    metrics = {}
    for arm in paired[0]["scores"]:
        values = [r["scores"][arm] for r in paired]
        metrics[arm] = {m: fmean(v[m] for v in values) if all(v[m] is not None for v in values) else None
                        for m in METRICS}
        metrics[arm]["infinite_log_loss"] = sum(v["log_loss"] is None for v in values)
    result = {"metrics": metrics, "coverage": coverage, "years": years, "weeks": weeks,
              "forecast_tip_sha256": previous, "state_tip_sha256": last_state, "slates": len(expected),
              "manifest": json.loads((output / "manifest.json").read_bytes()),
              "volume_diagnostic": {"team_games": len(volume_errors), "signed_bias": fmean(volume_errors),
                                    "mean_absolute_error": fmean(abs(x) for x in volume_errors)},
              "selection_confidence": None}
    if tuning:
        result["selected"] = winner(metrics)
    else:
        mode = next(m for m in metrics if m != "control")
        result["week_cluster_native_minus_control"] = {m: bootstrap_interval(
            paired, lambda r: r["scores"][mode][m] - r["scores"]["control"][m], cluster="week",
            replicates=1000, seed=20261203) for m in METRICS if all(metrics[a][m] is not None for a in metrics)}
    return result


def winner(metrics):
    return min(enumerate(MODES), key=lambda i: (round(metrics[i[1]]["log_loss"], 12), i[0]))[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("tune", "test"))
    parser.add_argument("weekly", type=Path)
    parser.add_argument("pbp", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--selection", type=Path)
    args = parser.parse_args()
    tuning = args.mode == "tune"
    if tuning == bool(args.selection):
        parser.error("test requires --selection")
    schedule, volumes, defenders, sources = season_inputs(args.weekly, args.pbp, list(range(2013, 2016 if tuning else 2026)))
    # Use the same Toronto date representation used by the other NFL replays.
    for game in schedule:
        game["day"] = game["kickoff"].astimezone(TORONTO).date().isoformat()
    modes, selection_sha = MODES, None
    if not tuning:
        raw = args.selection.read_bytes()
        selection = json.loads(raw)
        manifest = selection["manifest"]
        if (manifest["protocol"] != PROTOCOL or manifest["code"] != hashes() or manifest["modes"] != list(MODES)
                or manifest["selection_sha256"] is not None or selection["selected"] != winner(selection["metrics"])
                or any(sources[key][name] != value for key in ("pbp_sha256", "weekly_source_sha256")
                       for name, value in manifest["inputs"][key].items())):
            raise ValueError("selection source or policy mismatch")
        modes, selection_sha = (selection["selected"],), sha256(raw).hexdigest()
    tip = forecast_run(schedule, volumes, defenders, sources, args.output, modes, tuning, selection_sha)
    result = score_run(schedule, volumes, defenders, args.output, tuning, tip)
    print(write_once(args.output / ("selection.json" if tuning else "test_report.json"), result))


if __name__ == "__main__":
    main()
