"""NFL-only reconstructed rolling forecasts and separate locked-artifact scoring."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from hashlib import sha256
import json
import math
from pathlib import Path

from scripts.nfl_qb_opponent_volume_2025 import opportunity
from scripts.nfl_qb_retrospective_2025 import games, load
from scripts.nfl_qb_starter_volume import index, mixture, scores
from scripts.nfl_qb_zero_hurdle_2025 import zero_probability
from scripts.nfl_rb_committee_2025 import candidate_models, count, measures, outcome, rb_pool
from scripts.nfl_wr_te_target_pool_2025 import allocation, binomial_mixture, played_target, poisson_probs, target_pool
from zoneinfo import ZoneInfo

TORONTO = ZoneInfo("America/Toronto")
MODELS = {
    "qb_player": "reference", "qb_team": "reference", "qb_hurdle": "no_go",
    "qb_opponent": "no_go", "wr_recent": "reference", "wr_pool": "no_go",
    "wr_entry": "no_go_coverage_only", "rb_recent": "reference", "rb_committee": "no_go",
    "qb_completions_recent": "reference", "qb_completions_thinned": "new_shadow",
}


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return sha256(encoded(value)).hexdigest()


def availability(kickoff):
    day = kickoff.astimezone(TORONTO).date()
    return datetime.combine(day + timedelta(days=3), time.min, TORONTO)


def poisson(rate):
    return {"kind": "poisson_mixture", "components": [[rate, 1.0]]}


def scale(law, factor):
    return {"kind": law["kind"], "components": [[rate * factor, weight] for rate, weight in law["components"]]}


def read_source(root, through, *, include_carries=False):
    names = ["games.csv", "players.csv"]
    rejects = Counter()
    schedule = list(games(root, through, first_season=2013))
    schedule.sort(key=lambda g: (g["kickoff"], g["event_id"], g["team_id"]))
    match = {}
    for g in schedule:
        g["available"] = availability(g["kickoff"])
        g["day"] = g["kickoff"].astimezone(TORONTO).date().isoformat()
        group = g["event_id"], g["team_id"]
        if group in match:
            raise ValueError(f"duplicate team-game {group}")
        match[group] = g
    teams = defaultdict(list)
    for event, team in match:
        teams[event].append(team)
    for (event, team), g in match.items():
        if len(teams[event]) != 2:
            raise ValueError(f"invalid schedule event {event}")
        g["opponent"] = next(t for t in teams[event] if t != team)
    aliases = {"STL": "LA", "SD": "LAC", "OAK": "LV"}
    def current_team_code(team):
        return aliases.get(team, team)

    old_keys = index(schedule, lambda g: (str(g["season"]), int(g["week"][-2:]),
                                           current_team_code(g["team_id"]), current_team_code(g["opponent"])))
    snap_keys = index(schedule, lambda g: (g["event_id"], current_team_code(g["team_id"])))
    links, reverse = defaultdict(set), defaultdict(set)
    for row in load(root, "players.csv"):
        if row["gsis_id"] and row["pfr_id"]:
            links[row["pfr_id"]].add(row["gsis_id"])
            reverse[row["gsis_id"]].add(row["pfr_id"])
    boxes = defaultdict(dict)
    stats, snaps = {}, defaultdict(dict)
    for year in range(2013, through + 1):
        files = [f"stats_player_week_{year}.csv", f"stats_team_week_{year}.csv", f"snap_counts_{year}.csv"]
        if not (root / files[0]).exists() and year == 2019:
            files[0] = "player_stats_2019.csv"
        names.extend(name for name in files if (root / name).exists())
        def stat_group(row):
            if "game_id" in row:
                return row["game_id"], row["team"]
            g = old_keys.get((row["season"], int(row["week"]), current_team_code(row.get("team", row.get("recent_team"))),
                              current_team_code(row["opponent_team"])))
            return (g["event_id"], g["team_id"]) if g is not None else None

        for row in load(root, files[0]) if (root / files[0]).exists() else []:
            if row["season_type"] != "REG" or not row["player_id"]:
                continue
            group = stat_group(row)
            if group not in match:
                rejects[f"{year}_player_schedule_unmatched"] += 1
            if group in match:
                player = row["player_id"]
                if player in boxes[group]:
                    raise ValueError(f"duplicate player {group} {player}")
                boxes[group][player] = {k: row[k] for k in ("position", "carries", "attempts", "completions", "targets")}
        for row in load(root, files[1]) if (root / files[1]).exists() else []:
            if row["season_type"] != "REG":
                continue
            group = stat_group(row)
            if group not in match:
                rejects[f"{year}_team_schedule_unmatched"] += 1
            if group in match and group in stats:
                raise ValueError(f"duplicate team row {group}")
            if group in match:
                stats[group] = {k: row[k] for k in ("carries", "attempts", "targets")}
        for row in load(root, files[2]) if (root / files[2]).exists() else []:
            g = snap_keys.get((row["game_id"], current_team_code(row["team"])))
            if g is None:
                continue
            group = g["event_id"], g["team_id"]
            ids = links[row["pfr_player_id"]]
            if group in match and len(ids) == 1:
                player = next(iter(ids))
                if len(reverse[player]) == 1 and row["offense_snaps"]:
                    if player in snaps[group]:
                        raise ValueError(f"duplicate snap row {group} {player}")
                    snaps[group][player] = int(row["offense_snaps"]), row["position"]
    records = {}
    for group, game in match.items():
        rows, team, snap = boxes[group], stats.get(group), snaps[group]
        attempts = count(team, "attempts")
        passed = {p: count(r, "attempts") for p, r in rows.items()}
        reconciled = bool(rows and None not in passed.values() and sum(passed.values()) == attempts)
        records[group] = {
            "start": game["player_id"], "attempts": passed, "team_attempts": attempts,
            "reconciled_attempts": reconciled, "completions": {p: count(r, "completions") for p, r in rows.items()},
            "rb_pool": rb_pool(team, rows), "rb_labels": {
                p: outcome(rows.get(p), snap.get(p, (None, None))[0])
                for p in rows.keys() | snap.keys()
                if (p in rows and rows[p]["position"] == "RB") or snap.get(p, (None, None))[1] == "RB"},
            "target_pool": target_pool(team, rows.values()), "wr_labels": {
                p: played_target(r, snap.get(p, (None, None))[0]) for p, r in rows.items()
                if r["position"] in ("WR", "TE")},
            "snaps": snap,
        }
    if include_carries:
        for identity, record in records.items():
            record["rush"] = {p: count(row, "carries") for p, row in boxes[identity].items()}
            record["team_carries"] = count(stats.get(identity), "carries")
    return schedule, records, {name: sha256((root / name).read_bytes()).hexdigest() for name in names}, dict(rejects)


def group(game):
    return game["event_id"], game["team_id"]


def qb_identity(team_history, freeze):
    recent = [(g, row) for g, row in team_history if g["kickoff"] >= freeze - timedelta(days=365)][-2:]
    if not recent or not recent[-1][1]["start"]:
        return None, "uncertain"
    game, row = recent[-1]
    stable = len(recent) == 2 and recent[0][1]["start"] == row["start"] and freeze - game["kickoff"] <= timedelta(days=28)
    return row["start"], "stable" if stable else "uncertain"


def qb_labels(record, player):
    attempts = record["attempts"].get(player)
    if attempts is None and record["reconciled_attempts"]:
        attempts = 0
    completions = record["completions"].get(player)
    return attempts, 0 if attempts == 0 else completions


class NFLState:
    """Consume only outcomes already released by the replay's availability queue."""

    def __init__(self):
        self.teams = defaultdict(list)
        self.starts = defaultdict(list)
        self.opponents = defaultdict(list)
        self.snap_latest = defaultdict(list)
        self.snap_team = defaultdict(set)
        self.presume = {}
        self.totals = defaultdict(Counter)
        self.zeros = defaultdict(Counter)

    def settle(self, game, record):
        team = game["team_id"]
        self.teams[team].append((game, record))
        player = record["start"]
        if player and record["attempts"].get(player) is not None:
            a, c = qb_labels(record, player)
            self.starts[player].append((game, a, c))
        season = game["season"]
        if record["team_attempts"] is not None:
            self.opponents[season].append({"offense": team, "defense": game["opponent"], "week": game["week"],
                                           "available": game["available"], "attempts": record["team_attempts"]})
        for p, (snaps, position) in record["snaps"].items():
            self.snap_latest[p].append((game, snaps, position))
            self.snap_team[team].add(p)
        presumed = self.presume.pop(group(game), None)
        if presumed and presumed[0]:
            p, continuity = presumed
            a, _ = qb_labels(record, p)
            if a is not None:
                self.totals[season][continuity] += 1
                self.zeros[season][continuity] += int(a == 0)

    def predict(self, game, freeze):
        team, season = game["team_id"], game["season"]
        team_history = self.teams[team]
        player, continuity = qb_identity(team_history, freeze)
        self.presume[group(game)] = player, continuity
        results, coverage = [], Counter()

        def emit(model, p, law, **extra):
            results.append({"model": model, "player": p, "law": law, "selection_confidence": None,
                            "confidence_status": "no_authentic_as_of_line_or_side", **extra})

        cutoff = min(freeze, datetime(season, 9, 1, tzinfo=ZoneInfo("UTC")))
        # The initial run may only use 2013–2015 as pre-test player-start history.
        prior = [a for g, a, _ in self.starts[player] if g["season"] >= (2013 if season == 2016 else season - 2)
                 and g["available"] <= cutoff][-12:] if player else []
        recent = [r["attempts"][r["start"]] for g, r in team_history
                  if freeze - timedelta(days=365) <= g["kickoff"]
                  and r["start"] and r["attempts"].get(r["start"]) is not None][-6:]
        if player and len(prior) >= 4 and len(recent) >= 3:
            base = mixture(prior, recent)
            zero = sum(weight * math.exp(-rate) for rate, weight in base["components"])
            factor, support = opportunity(self.opponents[season], team, game["opponent"], game["week"], freeze)
            emit("qb_player", player, mixture(prior))
            emit("qb_team", player, base)
            emit("qb_hurdle", player, base, zero_mass=zero_probability(continuity, self.totals[season], self.zeros[season]))
            emit("qb_opponent", player, scale(base, factor), zero_mass=zero, opponent_support=support)
            eligible = [(a, c) for g, a, c in self.starts[player] if g["kickoff"] >= freeze - timedelta(days=365)
                        and c is not None and 0 <= c <= a][-12:]
            if len(eligible) >= 4:
                attempts, completions = map(sum, zip(*eligible))
                emit("qb_completions_recent", player, poisson((completions + .5) / len(eligible)))
                emit("qb_completions_thinned", player, scale(base, (completions + 12) / (attempts + 20)))
            else:
                coverage["completion_history_abstention"] += 1
        else:
            coverage["qb_unknown_presumed" if not player else "qb_insufficient_history"] += 1

        previous = [(g, r) for g, r in team_history if g["season"] == season and g["week"] < game["week"]]
        wr_games = [r for _, r in previous if r["target_pool"] is not None][-6:]
        samples = defaultdict(list)
        for r in wr_games:
            for p, y in r["wr_labels"].items():
                if y is not None:
                    samples[p].append((y, r["target_pool"]))
        shares, pools = allocation(samples, [r["target_pool"] for r in wr_games])
        if len(wr_games) < 3:
            coverage["wr_insufficient_history"] += 1
        old = set(shares) if len(wr_games) >= 3 else set()
        for p in sorted(old):
            ys = [y for y, _ in samples[p]]
            emit("wr_recent", p, poisson((sum(ys) + .5) / len(ys)))
            emit("wr_pool", p, {"kind": "finite", "pmf": binomial_mixture(shares[p], pools)})
        # Preserve the negative role-entry reference as a coverage-only policy.
        coverage["wr_original_coverage_candidates"] = len(samples)
        for p in sorted(self.snap_team[team] - samples.keys()):
            recent_snaps = [(g, n, pos) for g, n, pos in reversed(self.snap_latest[p])
                            if g["week"] < game["week"] and freeze - g["kickoff"] <= timedelta(days=84)]
            if recent_snaps:
                g, n, pos = recent_snaps[0]
                ambiguous = len(recent_snaps) > 1 and recent_snaps[1][0]["kickoff"] == g["kickoff"]
                if not ambiguous and g["team_id"] == team and pos in ("WR", "TE") and n >= 20:
                    emit("wr_entry", p, None)
        rb_games = [(g, r["rb_pool"], r["rb_labels"]) for g, r in previous if r["rb_pool"] is not None][-6:]
        control, states = candidate_models(rb_games)
        if not control:
            coverage["rb_insufficient_history"] += 1
        for p, rate in sorted(control.items()):
            emit("rb_recent", p, poisson(rate))
            emit("rb_committee", p, {"kind": "poisson_mixture", "components": [
                [team_rate * shares[p], weight] for weight, team_rate, shares, _ in states.values()]})
        return {"event": game["event_id"], "team": team, "week": game["week"],
                "kickoff": game["kickoff"].isoformat(), "presumed": player,
                "continuity": continuity, "coverage": dict(coverage), "wr_original": sorted(samples), "forecasts": results}


def write_once(path, value):
    raw = encoded(value) + b"\n"
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError(f"checkpoint mismatch: {path}")
    else:
        temp = path.with_suffix(".tmp")
        temp.write_bytes(raw)
        temp.replace(path)
    return sha256(raw).hexdigest()


def run_forecasts(schedule, records, inputs, output, start):
    output.mkdir(parents=True, exist_ok=True)
    write_once(output / "manifest.json", {"input_sha256": inputs, "start": start, "models": MODELS,
                                         "code_sha256": sha256(Path(__file__).read_bytes()).hexdigest()})
    groups = defaultdict(list)
    for game in schedule:
        if game["season"] >= 2016:
            groups[game["day"]].append(game)
    matured = sorted((g for g in schedule if g["final_recorded"]),
                     key=lambda g: (g["available"], g["kickoff"], *group(g)))
    state = NFLState()
    cursor = 0
    state_hash = digest([])
    checkpoint = None
    for day, batch in groups.items():
        freeze = min(g["kickoff"] for g in batch) - timedelta(hours=1)
        while cursor < len(matured) and matured[cursor]["available"] <= freeze:
            historic = matured[cursor]
            record = records[group(historic)]
            state.settle(historic, record)
            state_hash = digest([state_hash, group(historic), record])
            cursor += 1
        state_payload = {"settled_chain": state_hash, "pending": sorted((k, v) for k, v in state.presume.items()),
                         "hurdle_totals": dict(state.totals), "hurdle_zeros": dict(state.zeros)}
        rows = [state.predict(g, freeze) for g in batch]
        if batch[0]["season"] >= start:
            checkpoint = write_once(output / f"{day}.json", {
                "as_of": freeze.isoformat(), "state_sha256": digest(state_payload), "settled_prefix": cursor,
                "previous_forecast_sha256": checkpoint, "rows": rows,
            })


def count_metrics(law, actual, zero_mass):
    if law["kind"] == "finite":
        probs = law["pmf"]
    elif zero_mass is None and any(rate == 0 for rate, _ in law["components"]):
        probs = [0.]
        for rate, weight in law["components"]:
            for y, p in enumerate(poisson_probs(rate, actual) if rate > 0 else [1.]):
                if y == len(probs):
                    probs.append(0.)
                probs[y] += p * weight
    else:
        result = scores(law, actual, zero_mass=zero_mass)
        # Compute the tail via the frozen law, independently of the scored outcome.
        p0 = sum(w * math.exp(-rate) for rate, w in law["components"])
        cdf = sum(w * sum(poisson_probs(rate, 0)[:actual]) for rate, w in law["components"]) if actual else 0.
        if zero_mass is not None and actual:
            cdf = zero_mass + (1 - zero_mass) * max(0., (cdf - p0) / (1 - p0))
        return {**result, "zero_brier": (result["p_zero"] - (actual == 0))**2,
                "above_p90": cdf >= .9, "zero_mass_actual": 0}
    m = measures(probs, actual)
    return {**m, "central_80_covered": m["coverage_80"], "central_80_width": m["width_80"]}


def score_run(schedule, records, inputs, output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    if (manifest["input_sha256"] != inputs or manifest["models"] != MODELS
            or manifest["code_sha256"] != sha256(Path(__file__).read_bytes()).hexdigest()):
        raise ValueError("different replay source or candidate inventory")
    expected = defaultdict(set)
    for game in schedule:
        if game["season"] >= manifest["start"]:
            expected[game["day"]].add(group(game))
    if {p.stem for p in output.glob("????-??-??.json")} != set(expected):
        raise ValueError("forecast batch set incomplete or unexpected")
    finals = {group(g) for g in schedule if g["final_recorded"]}
    counts, totals, support = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    coverage, yearly = Counter(), defaultdict(Counter)
    previous = None
    last_state = None
    week_metrics = defaultdict(lambda: defaultdict(Counter))
    for day in sorted(expected):
        raw = (output / f"{day}.json").read_bytes()
        batch = json.loads(raw)
        if batch["previous_forecast_sha256"] != previous or {(r["event"], r["team"]) for r in batch["rows"]} != expected[day]:
            raise ValueError(f"forecast chain or identities mismatch: {day}")
        previous = sha256(raw).hexdigest()
        last_state = batch["state_sha256"]
        for row in batch["rows"]:
            key = row["event"], row["team"]
            record = records[key]
            year = row["week"].split("-")[0]
            yearly[year]["scheduled_team_games"] += 1
            coverage.update(row["coverage"])
            observed_wr = {p for p, y in record["wr_labels"].items() if y is not None}
            coverage["wr_observed_played"] += len(observed_wr)
            coverage["wr_original_covered_played"] += len(observed_wr.intersection(row["wr_original"]))
            for forecast in row["forecasts"]:
                model, player = forecast["model"], forecast["player"]
                counts[model]["forecast"] += 1
                if key not in finals:
                    counts[model]["unresolved_final"] += 1
                    continue
                if model.startswith("qb_"):
                    a, c = qb_labels(record, player)
                    actual = c if model.startswith("qb_completions") else a
                elif model == "wr_entry":
                    if player in observed_wr:
                        counts[model]["covered_played"] += 1
                    else:
                        n = record["snaps"].get(player, (None, None))[0]
                        counts[model]["missing" if n is None else "zero_snaps" if n == 0 else "snaps_missing_count"] += 1
                    continue
                elif model.startswith("wr_"):
                    actual = record["wr_labels"].get(player) if record["target_pool"] is not None else None
                else:
                    actual = record["rb_labels"].get(player, (None, None))[1] if record["rb_pool"] is not None else None
                if actual is None:
                    counts[model]["missing_outcome"] += 1
                    continue
                metrics = count_metrics(forecast["law"], actual, forecast.get("zero_mass"))
                counts[model]["scored"] += 1
                counts[model]["actual_zeros"] += int(actual == 0)
                counts[model]["zero_mass_outcome"] += metrics["zero_mass_actual"]
                week_metrics[row["week"]][model].update({"n": 1, "crps_sum": metrics["crps"]})
                if metrics["log_loss"] is not None:
                    week_metrics[row["week"]][model].update({"log_loss_n": 1, "log_loss_sum": metrics["log_loss"]})
                yearly[year][model] += 1
                for metric in ("crps", "log_loss", "bias", "p_zero", "zero_brier", "central_80_covered",
                               "central_80_width", "above_p90", "zero_mass_actual"):
                    value = metrics[metric]
                    if value is not None:
                        totals[model][metric] += value
                        support[model][metric] += 1
    metrics = {model: {metric: val / support[model][metric] if support[model][metric] == counts[model]["scored"] else None
                       for metric, val in totals[model].items()} for model in MODELS}
    return {"forecast_chain_tip_sha256": previous, "last_pre_slate_state_sha256": last_state,
            "weekly_metrics": week_metrics, "slates": len(expected), "coverage": dict(coverage),
            "inputs_sha256": inputs, "counts": counts, "metrics": metrics, "yearly": yearly, "models": MODELS,
            "selection_confidence": None, "confidence_status": "no_authentic_as_of_line_or_side"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("forecast", "score"))
    parser.add_argument("sources", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--start", type=int, default=2016, choices=range(2016, 2026))
    parser.add_argument("--through", type=int, default=2025, choices=range(2016, 2026))
    args = parser.parse_args()
    if args.start > args.through:
        parser.error("start after through")
    schedule, records, inputs, source_rejects = read_source(args.sources, args.through)
    if args.mode == "forecast":
        run_forecasts(schedule, records, inputs, args.output, args.start)
    else:
        report = score_run(schedule, records, inputs, args.output)
        report["source_rejects"] = source_rejects
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
