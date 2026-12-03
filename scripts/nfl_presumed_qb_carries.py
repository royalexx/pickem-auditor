"""Prequential official carries for prior-only presumed quarterbacks."""

import argparse
from collections import Counter, defaultdict, deque
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
from statistics import fmean

from scripts.nfl_qb_completion_tuning import WARMUP_WEEK, dates, fingerprint
from scripts.nfl_rolling_shadow import count_metrics, digest, group, poisson, qb_identity, read_source, write_once
from scripts.phase15_diagnostics import bootstrap_interval

GRID = (8, 24, 72)
PROTOCOL = "6a2feb9"
METRICS = ("crps", "log_loss", "bias", "p_zero", "zero_brier", "central_80_width",
           "central_80_covered", "above_p90")


def code_hashes():
    paths = (Path(__file__), Path(__file__).with_name("nfl_qb_retrospective_2025.py"))
    return {**fingerprint(), **{p.name: sha256(p.read_bytes()).hexdigest() for p in paths}}


def carry_label(record, player):
    rows, team = record["rush"], record["team_carries"]
    if player in rows:
        value = rows[player]
        return ("explicit" if value is not None else "missing_player_count"), value
    if team is not None and team > 0 and rows and None not in rows.values() and sum(rows.values()) == team:
        return "team_reconciled_absence", 0
    return "unreconciled_missing_player", None


class CarriesState:
    def __init__(self):
        self.teams = defaultdict(lambda: deque(maxlen=2))
        self.starts = defaultdict(lambda: deque(maxlen=8))
        self.pending = {}
        self.totals = defaultdict(Counter)
        self.zeros = defaultdict(Counter)

    def settle(self, game, record):
        self.teams[game["team_id"]].append((game, record))
        starter = record["start"]
        if starter:
            _, actual = carry_label(record, starter)
            if actual is not None:
                self.starts[starter].append((game["kickoff"], actual))
        presumed, continuity = self.pending.pop(group(game), (None, None))
        if presumed:
            _, actual = carry_label(record, presumed)
            if actual is not None:
                self.totals[game["season"]][continuity] += 1
                self.zeros[game["season"]][continuity] += int(actual == 0)

    def predict(self, game, cutoff, grid):
        season = game["season"]
        player, continuity = qb_identity(list(self.teams[game["team_id"]]), cutoff)
        self.pending[group(game)] = (player, continuity)
        row = {"identity": group(game), "player": player, "continuity": continuity,
               "week": game["week"], "selection_confidence": None}
        if not player:
            return {**row, "status": "unknown_presumed_qb"}
        prior = [n for began, n in self.starts.get(player, ()) if cutoff - timedelta(days=365) <= began]
        if len(prior) < 4:
            return {**row, "status": "insufficient_starter_history", "prior": len(prior)}
        totals, zeros = self.totals[season], self.zeros[season]
        pool = (zeros.total() + .5) / (totals.total() + 1)
        return {**row, "status": "issued", "prior": len(prior), "rate": (sum(prior) + .5)/len(prior),
                "prior_resolved_presumptions": totals.total(),
                "zero_mass": {str(k): (zeros[continuity] + k*pool)/(totals[continuity] + k) for k in grid}}


def forecast_run(schedule, records, sources, output, grid, tuning, selection_hash):
    output.mkdir(parents=True, exist_ok=True)
    write_once(output / "manifest.json", {"protocol": PROTOCOL, "source_hashes": sources, "grid": grid,
                                         "code": code_hashes(), "selection_sha256": selection_hash})
    slates = dates(schedule, True)
    if not tuning:
        slates.update(dates(schedule, False))
    released = sorted((g for g in schedule if g["final_recorded"]),
                      key=lambda g: (g["available"], g["kickoff"], *group(g)))
    state = CarriesState()
    cursor, tip, settled_hash = 0, None, digest([])
    for day, games in sorted(slates.items()):
        cutoff = min(g["kickoff"] for g in games) - timedelta(hours=1)
        while cursor < len(released) and released[cursor]["available"] < cutoff:
            game = released[cursor]
            record = records[group(game)]
            state.settle(game, record)
            settled_hash = digest([settled_hash, group(game), record])
            cursor += 1
        state_hash = digest([settled_hash, sorted(state.pending.items()), state.totals, state.zeros])
        prior_only = not tuning and games[0]["season"] <= 2015
        rows = []
        fields = ("event_id", "team_id", "week", "season")
        for game in games:
            row = state.predict({k: game[k] for k in fields}, cutoff, grid)
            if tuning and game["week"] < WARMUP_WEEK:
                row = {**row, "status": "warmup"}
            rows.append(row)
        if not prior_only:
            tip = write_once(output / (day + ".json"), {"previous": tip, "as_of": cutoff.isoformat(),
                                                       "state_sha256": state_hash, "rows": rows})
    return tip


def participation(record, player):
    if record["start"] == player:
        return "actual_starter"
    if record["start"] is None or record["start"] == "":
        return "starter_identity_unavailable"
    snaps = record["snaps"].get(player)
    if snaps:
        return "other_starter_presumed_qb_offense" if snaps[0] > 0 else "other_starter_explicit_zero_offense_snaps"
    return "other_starter_presumed_qb_snaps_unavailable"


def score_run(schedule, records, output, tuning, tip):
    expected = dates(schedule, tuning)
    if {p.stem for p in output.glob("????-??-??.json")} != set(expected):
        raise ValueError("forecast slate population differs")
    previous, state = None, None
    weeks, paired, coverage = defaultdict(Counter), [], Counter()
    for day, batch in sorted(expected.items()):
        raw = (output / (day + ".json")).read_bytes()
        locked = json.loads(raw)
        scheduled = {group(g): g for g in batch}
        if locked["previous"] != previous or sorted(tuple(r["identity"]) for r in locked["rows"]) != sorted(scheduled):
            raise ValueError("forecast chain or game identity differs")
        previous, state = sha256(raw).hexdigest(), locked["state_sha256"]
        for row in locked["rows"]:
            week = weeks[row["week"]]
            week.update({"scheduled_team_games": 1, row["status"]: 1})
            if row["status"] != "issued":
                continue
            key = tuple(row["identity"])
            if not scheduled[key]["final_recorded"]:
                week["unresolved_final"] += 1
                continue
            record, player = records[key], row["player"]
            reason, actual = carry_label(record, player)
            week[reason] += 1
            status = participation(record, player)
            week[status] += 1
            if actual is None:
                continue
            week.update({"scored": 1, "observed_zero": int(actual == 0),
                         f"{row['continuity']}_scored": 1, f"{row['continuity']}_zero": int(actual == 0)})
            law = poisson(row["rate"])
            metrics = {"control": count_metrics(law, actual, None)}
            metrics.update({m: count_metrics(law, actual, zero) for m, zero in row["zero_mass"].items()})
            paired.append({"week": row["week"], "continuity": row["continuity"], "scores": metrics})
    if previous != tip or not paired:
        raise ValueError("unverified chain tip or empty scoring cohort")
    for result in weeks.values():
        coverage.update(result)
    metrics = {m: {k: fmean(r["scores"][m][k] for r in paired) for k in METRICS}
               for m in paired[0]["scores"]}
    report = {"counts": coverage, "weeks": weeks, "metrics": metrics, "forecast_tip_sha256": tip,
              "last_state_sha256": state, "manifest": json.loads((output / "manifest.json").read_bytes()),
              "selection_confidence": None}
    if tuning:
        report["selected"] = winner(metrics)
    else:
        selected = next(m for m in metrics if m != "control")
        report["week_cluster_hurdle_minus_control"] = {m: bootstrap_interval(
            paired, lambda r: r["scores"][selected][m] - r["scores"]["control"][m],
            cluster="week", replicates=1000, seed=20261203) for m in METRICS}
        report["continuity_metrics"] = {}
        for band in ("stable", "uncertain"):
            rows = [r for r in paired if r["continuity"] == band]
            if rows:
                report["continuity_metrics"][band] = {m: {
                    k: fmean(r["scores"][m][k] for r in rows) for k in METRICS} for m in metrics}
    return report


def winner(metrics):
    return min(enumerate(GRID), key=lambda i: (round(metrics[str(i[1])]["log_loss"], 12), i[0]))[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("tune", "test"))
    parser.add_argument("sources", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--selection", type=Path)
    args = parser.parse_args()
    tuning = args.mode == "tune"
    if tuning == bool(args.selection):
        parser.error("test requires --selection")
    schedule, records, sources, rejects = read_source(args.sources, 2015 if tuning else 2025, include_carries=True)
    grid, selection_hash = GRID, None
    if not tuning:
        raw = args.selection.read_bytes()
        selected = json.loads(raw)
        manifest = selected["manifest"]
        if (manifest["protocol"] != PROTOCOL or manifest["code"] != code_hashes() or manifest["grid"] != list(GRID)
                or manifest["selection_sha256"] is not None or selected["selected"] != winner(selected["metrics"])
                or any(sources[name] != h for name, h in manifest["source_hashes"].items())):
            raise ValueError("selection artifact differs from calibration contract")
        grid, selection_hash = (selected["selected"],), sha256(raw).hexdigest()
    tip = forecast_run(schedule, records, sources, args.output, grid, tuning, selection_hash)
    result = score_run(schedule, records, args.output, tuning, tip)
    result["source_rejects"] = rejects
    print(write_once(args.output / ("selection.json" if tuning else "test_report.json"), result))


if __name__ == "__main__":
    main()
