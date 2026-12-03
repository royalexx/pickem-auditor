"""Tune and replay signed WR/TE yardage using locked reception laws."""

import argparse
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import fmean

import numpy as np

from scripts.nfl_qb_retrospective_2025 import load
from scripts.nfl_reception_conversion import WARMUP_WEEK, code_hashes, read_receptions
from scripts.nfl_reception_unpriced import archived_reports
from scripts.nfl_rolling_shadow import digest, group, write_once
from scripts.phase15_diagnostics import bootstrap_interval

GRID = (12, 36, 72)
PROTOCOL = "8717d54"
ALIASES = {"OAK": "LV", "SD": "LAC", "STL": "LA"}


def provenance():
    return {**code_hashes(), Path(__file__).name: sha256(Path(__file__).read_bytes()).hexdigest(),
            "numpy_version": np.__version__}


def signed_labels(root, through):
    schedule, _, receptions, sources, audit = read_receptions(root, through)
    events = defaultdict(list)
    for game in schedule:
        events[game["event_id"]].append(game["team_id"])
    legacy = {}
    for game in schedule:
        event, team = group(game)
        opp = next(other for other in events[event] if other != team)
        key = str(game["season"]), int(game["week"][-2:]), ALIASES.get(team, team), ALIASES.get(opp, opp)
        if key in legacy:
            raise ValueError("ambiguous historical schedule")
        legacy[key] = event, team
    yard_labels, exclusions = defaultdict(dict), defaultdict(set)
    counts = Counter(audit)
    for year in range(2013, through + 1):
        file = f"stats_player_week_{year}.csv"
        if year == 2019 and file not in sources:
            file = "player_stats_2019.csv"
        for row in load(root, file):
            player, role = row["player_id"], row["position"]
            if not player or row["season_type"] != "REG" or role not in ("WR", "TE"):
                continue
            team, opp = row.get("team", row.get("recent_team")), row["opponent_team"]
            key = ((row["game_id"], team) if "game_id" in row else
                   legacy.get((row["season"], int(row["week"]), ALIASES.get(team, team), ALIASES.get(opp, opp))))
            y = int(row["receiving_yards"]) if row["receiving_yards"] else None
            if row["receptions"] == "0" and y not in (None, 0):
                counts["raw_zero_catches_nonzero_yards"] += 1
                if key is not None:
                    exclusions[key].add(player)
                continue
            rec = receptions.get(key, {}).get(player)
            if rec is None:
                continue
            if y is None:
                counts["played_missing_yards"] += 1
                continue
            if player in yard_labels[key]:
                raise ValueError("duplicate signed outcome")
            yard_labels[key][player] = (rec[1], y, role)
    return schedule, yard_labels, exclusions, sources, dict(counts)


def marks(catches, yards):
    if catches == 0:
        if yards:
            raise ValueError("zero catches with nonzero yards cannot create per-catch marks")
        return Counter()
    lower, remainder = divmod(yards, catches)
    result = Counter({lower: catches - remainder})
    if remainder:
        result[lower + 1] = remainder
    return result


def dense(weights):
    low, high = min(weights), max(weights)
    pmf = np.zeros(high - low + 1)
    for y, weight in weights.items():
        pmf[y - low] = weight
    return low, pmf / pmf.sum()


def control_pmf(history):
    weights = Counter()
    for total in history:
        for jitter in range(-15, 16):
            weights[total + jitter] += 16 - abs(jitter)
    return dense(weights)


def compound(receptions, mark_weights):
    low, mark_pmf = dense(mark_weights)
    high = low + len(mark_pmf) - 1
    nmax = len(receptions) - 1
    start, stop = min(0, low * nmax), max(0, high * nmax)
    result = np.zeros(stop - start + 1)
    conditional = np.array([1.])
    for n, p in enumerate(receptions):
        i = n * low - start
        result[i:i + len(conditional)] += p * conditional
        if n < nmax:
            conditional = np.convolve(conditional, mark_pmf)
    return start, result / result.sum()


def signed_score(law, actual):
    low, pmf = law
    cdf = np.cumsum(pmf)
    idx = actual - low
    count = len(pmf)
    tail_gap = max(0, -idx, idx - count)
    residual = cdf - (np.arange(count) >= idx)
    p_actual = pmf[idx] if 0 <= idx < count else 0.
    zero = pmf[-low] if 0 <= -low < count else 0.
    q10, q90 = (low + int(np.searchsorted(cdf, p)) for p in (.1, .9))
    return {"crps": float(residual @ residual + tail_gap),
            "log_loss": -math.log(p_actual) if p_actual else None,
            "bias": float(pmf @ np.arange(low, low + count) - actual),
            "p_zero": float(zero), "zero_brier": float((zero - (actual == 0))**2),
            "coverage_80": int(q10 <= actual <= q90), "width_80": q90 - q10,
            "above_p90": int(actual > q90)}


def predict(locked_row, history, role_marks, freeze, settings):
    recent = [label for g, label in history if g["kickoff"] >= freeze - timedelta(days=365)]
    player_marks = Counter()
    for c, y, _ in recent:
        player_marks.update(marks(c, y))
    role = recent[-1][2] if recent else None
    if len(recent) < 3 or not player_marks or not role_marks.get(role):
        return None
    pooled = role_marks[role]
    pooled_mass = pooled.total()
    variants = {}
    for setting in settings:
        weights = {m: player_marks[m] + setting * count / pooled_mass for m, count in pooled.items()}
        variants[str(setting)] = sorted(weights.items())
    law = locked_row["variants"]["24"]
    if law["kind"] != "finite" or abs(sum(law["pmf"]) - 1) > 1e-10:
        raise ValueError("invalid frozen reception law")
    return {"control_game_totals": [y for _, y, _ in recent], "receptions_pmf": law["pmf"],
            "variants": variants, "history_games": len(recent), "role": role,
            "selection_confidence": None}


def run_forecasts(schedule, labels, sources, lock_dir, output, settings, tuning, selection_hash):
    phase = "initial" if tuning else "evaluation"
    source_report = archived_reports()[phase]
    native = json.loads((lock_dir / "manifest.json").read_bytes())
    if source_report["manifest"] != native or native["sources"] != sources:
        raise ValueError("frozen reception inputs differ")
    paths = sorted(lock_dir.glob("????-??-??.json"))
    if {p.stem for p in paths} != set(source_report["daily"]):
        raise ValueError("frozen reception slate population differs")
    output.mkdir(parents=True, exist_ok=True)
    write_once(output / "manifest.json", {"sources": sources, "settings": settings, "protocol": PROTOCOL,
                                         "code": provenance(), "selection_sha256": selection_hash,
                                         "reception_tip_sha256": source_report["forecast_tip_sha256"]})
    releases = sorted((g for g in schedule if g["final_recorded"]),
                      key=lambda g: (g["available"], g["kickoff"], *group(g)))
    histories = defaultdict(lambda: deque(maxlen=6))
    role_marks = defaultdict(Counter)
    cursor, prev_native, prev_forecast, state = 0, None, None, digest([])
    for path in paths:
        raw = path.read_bytes()
        lock = json.loads(raw)
        if lock["previous"] != prev_native:
            raise ValueError("reception chain mismatch")
        prev_native = sha256(raw).hexdigest()
        freeze = datetime.fromisoformat(lock["as_of"])
        while cursor < len(releases) and releases[cursor]["available"] <= freeze:
            game = releases[cursor]
            outcomes = labels[group(game)]
            for p, (c, y, role) in outcomes.items():
                histories[game["team_id"], p].append((game, (c, y, role)))
                role_marks[role].update(marks(c, y))
            state = digest([state, group(game), outcomes])
            cursor += 1
        rows, coverage = [], Counter()
        for team_row in lock["rows"]:
            event, team = team_row["identity"]
            coverage["scheduled_team_games"] += 1
            if tuning and team_row["week"] < WARMUP_WEEK:
                coverage["prior_only_warmup"] += 1
            for row in team_row["forecasts"]:
                coverage["frozen_reception_candidates"] += 1
                p = row["player"]
                forecast = predict(row, histories.get((team, p), ()), role_marks, freeze, settings)
                if forecast is None:
                    coverage["insufficient_efficiency_history"] += 1
                    continue
                rows.append({"identity": [event, team, p], "week": team_row["week"], **forecast})
        prev_forecast = write_once(output / path.name, {"previous": prev_forecast, "state_sha256": state,
                                                        "reception_lock_sha256": prev_native,
                                                        "coverage": coverage, "rows": rows})
    if prev_native != source_report["forecast_tip_sha256"]:
        raise ValueError("frozen reception chain tip mismatch")
    return prev_forecast


def score_run(schedule, labels, exclusions, output, tip, tuning):
    calendar = {g["day"] for g in schedule if (g["season"] <= 2015) is tuning}
    paths = sorted(output.glob("????-??-??.json"))
    if {p.stem for p in paths} != calendar:
        raise ValueError("invalid yard forecast slate population")
    finals = {group(g) for g in schedule if g["final_recorded"]}
    paired, daily, total = [], {}, Counter()
    previous, state = None, None
    for path in paths:
        raw = path.read_bytes()
        locked = json.loads(raw)
        if locked["previous"] != previous:
            raise ValueError("yard forecast chain mismatch")
        previous, state = sha256(raw).hexdigest(), locked["state_sha256"]
        counts = daily[path.stem] = Counter(locked["coverage"])
        for row in locked["rows"]:
            event, team, player = row["identity"]
            identity = event, team
            counts["issued"] += 1
            if player in exclusions[identity]:
                counts["excluded_zero_catches_nonzero_yards"] += 1
                continue
            label = labels[identity].get(player)
            if label is None or identity not in finals:
                counts["unresolved"] += 1
                continue
            catches, actual, _ = label
            counts.update({"scored": 1, "observed_zeros": int(actual == 0), "observed_negative": int(actual < 0)})
            results = {"control": signed_score(control_pmf(row["control_game_totals"]), actual)}
            for candidate, weights in row["variants"].items():
                results[candidate] = signed_score(compound(row["receptions_pmf"], dict(weights)), actual)
            paired.append({"week": row["week"], "scores": results,
                           "catches_error": sum(i*p for i, p in enumerate(row["receptions_pmf"])) - catches})
        total.update(counts)
    if previous != tip or not paired:
        raise ValueError("unverified yard forecast tip or no matched rows")
    metrics = {}
    for model in paired[0]["scores"]:
        values = [r["scores"][model] for r in paired]
        metrics[model] = {k: fmean(v[k] for v in values) if all(v[k] is not None for v in values) else None
                          for k in values[0]}
        metrics[model]["infinite_log_loss_count"] = sum(v["log_loss"] is None for v in values)
    comparisons = {}
    for model in metrics.keys() - {"control"}:
        finite = [r for r in paired if all(r["scores"][m]["log_loss"] is not None for m in (model, "control"))]
        comparisons[model] = {"common_finite_rows": len(finite),
                              "common_finite_log_loss": {m: fmean(r["scores"][m]["log_loss"] for r in finite)
                                                         if finite else None for m in ("control", model)}}
        if not tuning:
            comparisons[model]["week_crps_interval"] = bootstrap_interval(
                paired, lambda r: r["scores"][model]["crps"] - r["scores"]["control"]["crps"],
                cluster="week", replicates=1000, seed=20261203)
            comparisons[model]["week_common_finite_log_loss_interval"] = bootstrap_interval(
                finite, lambda r: r["scores"][model]["log_loss"] - r["scores"]["control"]["log_loss"],
                cluster="week", replicates=1000, seed=20261203)
    report = {"metrics": metrics, "comparisons": comparisons, "counts": total, "daily": daily,
              "mean_reception_forecast_error": fmean(r["catches_error"] for r in paired),
              "forecast_tip_sha256": tip, "last_state_sha256": state,
              "manifest": json.loads((output / "manifest.json").read_bytes()),
              "selection_confidence": None}
    if tuning:
        report["selected"] = winner(metrics)
    return report


def winner(metrics):
    return min(enumerate(GRID), key=lambda i: (round(metrics[str(i[1])]["crps"], 12), i[0]))[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("tune", "test"))
    parser.add_argument("sources", type=Path)
    parser.add_argument("reception_locks", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--selection", type=Path)
    args = parser.parse_args()
    tuning = args.mode == "tune"
    if tuning == bool(args.selection) or args.output.resolve().is_relative_to(args.reception_locks.resolve()):
        parser.error("test requires --selection; output must be separate from reception locks")
    schedule, labels, exclusions, sources, audit = signed_labels(args.sources, 2015 if tuning else 2025)
    settings, selection_hash = GRID, None
    if not tuning:
        raw = args.selection.read_bytes()
        selected = json.loads(raw)
        prior = selected["manifest"]
        if (prior["settings"] != list(GRID) or prior["protocol"] != PROTOCOL or prior["code"] != provenance()
                or prior["selection_sha256"] is not None or selected["selected"] != winner(selected["metrics"])
                or any(sources[f] != h for f, h in prior["sources"].items())):
            raise ValueError("selection provenance mismatch")
        settings, selection_hash = (selected["selected"],), sha256(raw).hexdigest()
    tip = run_forecasts(schedule, labels, sources, args.reception_locks, args.output, settings, tuning, selection_hash)
    report = score_run(schedule, labels, exclusions, args.output, tip, tuning)
    report["source_accounting"] = audit
    write_once(args.output / ("selection.json" if tuning else "test_report.json"), report)
    print(json.dumps({k: v for k, v in report.items() if k != "daily"}, sort_keys=True))


if __name__ == "__main__":
    main()
