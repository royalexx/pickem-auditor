"""NFL-only presumption replay, tuning 2013–2015 then testing 2016–2025."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from statistics import fmean

from scripts.nfl_qb_starter_volume import mixture
from scripts.nfl_rolling_shadow import (
    NFLState, count_metrics, digest, group, poisson, qb_identity, qb_labels,
    read_source, scale, write_once,
)
from scripts.phase15_diagnostics import bootstrap_interval

GRID = tuple(product((6, 18), (20, 80), (12, 48)))
WARMUP_WEEK = "2013-08"
REFERENCES = ("recent_frozen", "anchored_thinned", "daily_thinned", "daily_hurdle")
PROTOCOL = "856e7ad"


def attempt_law(player, team, shrink):
    law = mixture(player, team)
    if shrink == 6:
        return law
    amounts = defaultdict(float)
    team_weight = len(team) / (len(team) + shrink)
    for values, weight in ((player, 1 - team_weight), (team, team_weight)):
        for value in values:
            amounts[value + .5] += weight / len(values)
    return {"kind": law["kind"], "components": [[rate, weight] for rate, weight in sorted(amounts.items())]}


class CompletionState:
    def __init__(self):
        self.volume = NFLState()
        self.presumptions = {}
        self.totals = defaultdict(Counter)
        self.zeros = defaultdict(Counter)

    def settle(self, game, record):
        presumed, continuity = self.presumptions.pop(group(game), (None, "uncertain"))
        if presumed:
            _, actual = qb_labels(record, presumed)
            if actual is not None:
                self.totals[game["season"]][continuity] += 1
                self.zeros[game["season"]][continuity] += int(actual == 0)
        self.volume.settle(game, record)

    def predict(self, game, freeze, settings, tuning):
        season, team = game["season"], game["team_id"]
        history = self.volume.teams[team]
        chronological, continuity = qb_identity(history, freeze)
        self.presumptions[group(game)] = chronological, continuity
        start = freeze - timedelta(days=365)
        team_attempts = [record["attempts"][record["start"]] for g, record in history
                         if g["kickoff"] >= start and record["start"]
                         and record["attempts"].get(record["start"]) is not None][-6:]
        observed = self.volume.starts.get(chronological, ())
        eligible = [(a, c) for g, a, c in observed
                    if g["kickoff"] >= start and c is not None and 0 <= c <= a][-12:]
        row = {"event": game["event_id"], "team": team, "week": game["week"],
               "player": chronological, "continuity": continuity,
               "n_player": len(eligible), "n_team": len(team_attempts), "selection_confidence": None}
        if tuning and game["week"] < WARMUP_WEEK:
            return {**row, "status": "prior_only_warmup"}
        if not chronological:
            return {**row, "status": "unknown_presumed_qb"}
        if len(team_attempts) < 3 or len(eligible) < 4:
            return {**row, "status": "insufficient_daily_history"}
        attempts, completions = map(sum, zip(*eligible))
        laws = {}
        row["n_prior_presumptions"] = self.totals[season].total()
        if not tuning:
            cutoff = min(freeze, datetime(season, 9, 1, tzinfo=timezone.utc))
            anchored = [a for g, a, _ in observed
                        if g["season"] >= (2013 if season == 2016 else season - 2)
                        and g["available"] <= cutoff][-12:]
            if len(anchored) < 4:
                return {**row, "status": "insufficient_anchored_history"}
            laws["recent_frozen"] = [poisson((completions + .5) / len(eligible)), None]
            laws["anchored_thinned"] = [
                scale(mixture(anchored, team_attempts), (completions + 12) / (attempts + 20)), None]
        for k, b, g in settings:
            pooled = (self.zeros[season].total() + .5) / (self.totals[season].total() + 1)
            zero = (self.zeros[season][continuity] + g * pooled) / (self.totals[season][continuity] + g)
            law = scale(attempt_law([a for a, _ in eligible], team_attempts, k),
                        (completions + .6 * b) / (attempts + b))
            if tuning:
                laws[f"{k}-{b}-{g}"] = [law, zero]
            else:
                laws.update(daily_thinned=[law, None], daily_hurdle=[law, zero])
        return {**row, "status": "issued", "laws": laws}


def fingerprint():
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in
            (Path(__file__), Path(__file__).with_name("nfl_rolling_shadow.py"),
             Path(__file__).with_name("nfl_qb_starter_volume.py"))}


def dates(schedule, tuning):
    slates = defaultdict(list)
    for game in schedule:
        if (game["season"] <= 2015) is tuning:
            slates[game["day"]].append(game)
    return slates


def forecast_run(schedule, records, sources, folder, settings, *, tuning, selection_sha256=None):
    folder.mkdir(parents=True, exist_ok=True)
    write_once(folder / "manifest.json", {"protocol": PROTOCOL, "sources": sources, "code": fingerprint(),
                                         "settings": settings, "selection_sha256": selection_sha256})
    state = CompletionState()
    released = sorted((g for g in schedule if g["final_recorded"]),
                      key=lambda g: (g["available"], g["kickoff"], *group(g)))
    cursor, last, history_hash = 0, None, digest([])
    # Rebuild the identical daily presumption state for warmup before opening the test.
    all_slates = dates(schedule, True)
    if not tuning:
        all_slates.update(dates(schedule, False))
    for day, games in sorted(all_slates.items()):
        freeze = min(game["kickoff"] for game in games) - timedelta(hours=1)
        while cursor < len(released) and released[cursor]["available"] <= freeze:
            game = released[cursor]
            record = records[group(game)]
            state.settle(game, record)
            history_hash = digest([history_hash, group(game), record])
            cursor += 1
        state_sha = digest([history_hash, sorted(state.presumptions.items()), state.totals, state.zeros])
        prior_only = not tuning and games[0]["season"] <= 2015
        rows = [state.predict({k: game[k] for k in ("event_id", "team_id", "season", "week")},
                              freeze, () if prior_only else settings, tuning or prior_only)
                for game in games]
        if not prior_only:
            last = write_once(folder / f"{day}.json", {
                "as_of": freeze.isoformat(), "state_sha256": state_sha, "previous": last, "rows": rows,
            })
    return last


def score_run(schedule, records, folder, sources, tuning, expected_tip, selection_sha256=None):
    manifest = json.loads((folder / "manifest.json").read_bytes())
    if (manifest["sources"] != sources or manifest["code"] != fingerprint()
            or manifest["selection_sha256"] != selection_sha256):
        raise ValueError("score source, selection or code manifest mismatch")
    scored, daily = [], {}
    previous, last_state = None, None
    slates = dates(schedule, tuning)
    if {path.stem for path in folder.glob("????-??-??.json")} != set(slates):
        raise ValueError("missing or extra forecast lock")
    for day, games in sorted(slates.items()):
        raw = (folder / f"{day}.json").read_bytes()
        lock = json.loads(raw)
        scheduled = {group(g): g for g in games}
        if lock["previous"] != previous or sorted((r["event"], r["team"]) for r in lock["rows"]) != sorted(scheduled):
            raise ValueError("forecast chain or schedule mismatch")
        previous, last_state = sha256(raw).hexdigest(), lock["state_sha256"]
        counts = daily[day] = Counter()
        for row in lock["rows"]:
            counts[row["status"]] += 1
            if row["status"] != "issued":
                continue
            key = row["event"], row["team"]
            _, actual = qb_labels(records[key], row["player"])
            if actual is None or not scheduled[key]["final_recorded"]:
                counts["unresolved"] += 1
                continue
            counts["scored"] += 1
            counts["observed_zero"] += int(actual == 0)
            outcomes = {model: count_metrics(law, actual, zero) for model, (law, zero) in row["laws"].items()}
            scored.append({"week": row["week"], "actual": actual, "continuity": row["continuity"], "scores": outcomes})
    if previous != expected_tip or not scored:
        raise ValueError("unverified chain tip or no scoreable rows")
    results = {}
    for model in scored[0]["scores"]:
        results[model] = {m: fmean(row["scores"][model][m] for row in scored)
                          for m in ("crps", "log_loss", "bias", "p_zero", "zero_brier",
                                    "central_80_width", "central_80_covered", "above_p90")}
    report = {"metrics": results, "pairs": len(scored), "daily": daily, "slates": len(slates),
              "observed_zero": sum(row["actual"] == 0 for row in scored),
              "uncertain": sum(row["continuity"] == "uncertain" for row in scored),
              "forecast_chain_tip_sha256": previous, "last_state_sha256": last_state, "manifest": manifest,
              "confidence_status": "no_authentic_as_of_line_or_side"}
    if tuning:
        names = [f"{k}-{b}-{g}" for k, b, g in GRID]
        winner = min(range(len(names)), key=lambda i: (round(results[names[i]]["log_loss"], 12), i))
        report["selected"] = GRID[winner]
        report["selected_index"] = winner
    else:
        report["paired_hurdle_deltas"] = {ref: {
            metric: bootstrap_interval(scored, lambda row: row["scores"]["daily_hurdle"][metric] - row["scores"][ref][metric],
                                       cluster="week", replicates=1000, seed=20261203)
            for metric in ("log_loss", "crps", "bias", "zero_brier", "central_80_width")
        } for ref in REFERENCES[:-1]}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("tune", "test"))
    parser.add_argument("sources", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--selection", type=Path)
    args = parser.parse_args()
    if (args.mode == "test") != bool(args.selection):
        parser.error("test requires --selection written by tune")
    tuning = args.mode == "tune"
    schedule, records, sources, _ = read_source(args.sources, 2015 if tuning else 2025)
    settings, selection_sha256 = GRID, None
    if not tuning:
        raw = args.selection.read_bytes()
        selected = json.loads(raw)
        selection_sha256 = sha256(raw).hexdigest()
        settings = (tuple(selected["selected"]),)
        calibration = selected["manifest"]
        if (settings[0] not in GRID or calibration["settings"] != [list(c) for c in GRID]
                or calibration["code"] != fingerprint() or calibration["selection_sha256"] is not None
                or any(sources[name] != sha for name, sha in calibration["sources"].items())):
            raise ValueError("not the pinned initial-tuning artifact")
    tip = forecast_run(schedule, records, sources, args.output, settings,
                       tuning=tuning, selection_sha256=selection_sha256)
    report = score_run(schedule, records, args.output, sources, tuning, tip, selection_sha256)
    write_once(args.output / ("selection.json" if tuning else "test_report.json"), report)
    print(json.dumps({k: v for k, v in report.items() if k != "daily"}, sort_keys=True))


if __name__ == "__main__":
    main()
