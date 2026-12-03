"""Calibrate separate NFL count families on 2013–2015 and replay their frozen winners."""

import argparse
from collections import Counter, defaultdict
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path

from scripts.nfl_qb_completion_tuning import WARMUP_WEEK, attempt_law, dates, fingerprint
from scripts.nfl_rb_committee_2025 import candidate_models, is_committee
from scripts.nfl_rolling_shadow import NFLState, count_metrics, digest, group, qb_labels, read_source, write_once
from scripts.nfl_wr_te_target_pool_2025 import binomial_mixture

GRID = {"qb": ((6, 12), (6, 48), (18, 12), (18, 48)),
        "wr": ((12,), (24,), (48,)), "rb": ((1,), (4,), (12,))}
CONTROLS = {
    "qb": ("qb_player", "qb_team", "qb_hurdle", "qb_opponent"),
    "wr": ("wr_recent", "wr_pool"),
    "rb": ("rb_recent", "rb_committee"),
}
PROTOCOL = "592fb13"


def name(settings):
    return "-".join(map(str, settings))


def code_hashes():
    files = [Path(__file__), *(Path(__file__).with_name(n) for n in
                               ("nfl_wr_te_target_pool_2025.py", "nfl_rb_committee_2025.py",
                                "nfl_qb_zero_hurdle_2025.py", "nfl_qb_opponent_volume_2025.py"))]
    return {**fingerprint(), **{p.name: sha256(p.read_bytes()).hexdigest() for p in files}}


def wr_shares(samples, denominator):
    raw = {p: (sum(y for y, _ in rows) + .5) / (sum(pool for _, pool in rows) + denominator)
           for p, rows in samples.items() if len(rows) >= 3}
    normalizer = max(1, sum(raw.values()))
    return {p: share / normalizer for p, share in raw.items()}


def rb_smoothed_share(share, state_carries, candidate_count, strength):
    return (share * (state_carries + 12) + strength / (candidate_count + 1)) / (state_carries + 12 + strength)


class VolumeState(NFLState):
    def forecast_families(self, game, freeze, grids, tuning):
        row = self.predict(game, freeze)
        payload = {"event": row["event"], "team": row["team"], "week": row["week"], "rows": [],
                   "coverage": row["coverage"], "selection_confidence": None}
        if tuning and row["week"] < WARMUP_WEEK:
            payload["coverage"]["prior_only_warmup"] = 1
            return payload
        controls = defaultdict(dict)
        for f in row["forecasts"]:
            model = f["model"]
            if model in CONTROLS.get(model.split("_")[0], ()):
                controls[f["player"]][model] = [f["law"], f.get("zero_mass")]

        def add(family, player, laws):
            if not tuning:
                laws.update({m: controls[player][m] for m in CONTROLS[family]})
            payload["rows"].append({"family": family, "player": player, "laws": laws})

        season, team = game["season"], game["team_id"]
        player, continuity = row["presumed"], row["continuity"]
        history = self.teams[team]
        start = freeze - timedelta(days=365)
        past = [a for g, a, _ in self.starts.get(player, ()) if g["kickoff"] >= start][-12:]
        recent = [r["attempts"][r["start"]] for g, r in history if g["kickoff"] >= start
                  and r["start"] and r["attempts"].get(r["start"]) is not None][-6:]
        if player and len(past) >= 4 and len(recent) >= 3 and (tuning or "qb_team" in controls[player]):
            pooled = (self.zeros[season].total() + .5) / (self.totals[season].total() + 1)
            add("qb", player, {name((k, g)): [
                attempt_law(past, recent, k),
                (self.zeros[season][continuity] + g * pooled) / (self.totals[season][continuity] + g),
            ] for k, g in grids["qb"]})
        else:
            payload["coverage"]["qb_no_common_forecast"] = 1

        previous = [(g, r) for g, r in history if g["season"] == season and g["week"] < game["week"]]
        wr = [r for _, r in previous if r["target_pool"] is not None][-6:]
        if len(wr) >= 3:
            samples = defaultdict(list)
            for r in wr:
                for p, y in r["wr_labels"].items():
                    if y is not None:
                        samples[p].append((y, r["target_pool"]))
            pools = [r["target_pool"] for r in wr]
            shares = {name(params): wr_shares(samples, params[0]) for params in grids["wr"]}
            for p in sorted(next(iter(shares.values()))):
                add("wr", p, {key: [{"kind": "finite", "pmf": binomial_mixture(values[p], pools)}, None]
                              for key, values in shares.items()})
        rb = [(g, r["rb_pool"], r["rb_labels"]) for g, r in previous if r["rb_pool"] is not None][-6:]
        candidates, states = candidate_models(rb)
        state_carries = Counter()
        for _, pool, _ in rb:
            state_carries[is_committee(pool)] += sum(pool.values())
        for p in sorted(candidates):
            add("rb", p, {name(params): [{"kind": "poisson_mixture", "components": [
                [rate * rb_smoothed_share(shares[p], state_carries[state], len(candidates), params[0]), weight]
                for state, (weight, rate, shares, _) in states.items()]}, None] for params in grids["rb"]})
        return payload


def forecast(schedule, records, sources, folder, grids, tuning, selection_sha):
    folder.mkdir(parents=True, exist_ok=True)
    write_once(folder / "manifest.json", {"sources": sources, "code": code_hashes(), "grids": grids,
                                         "selection_sha256": selection_sha, "protocol": PROTOCOL})
    all_slates = dates(schedule, True)
    if not tuning:
        all_slates.update(dates(schedule, False))
    available = sorted((g for g in schedule if g["final_recorded"]),
                       key=lambda g: (g["available"], g["kickoff"], *group(g)))
    state = VolumeState()
    cursor, tip, chain = 0, None, digest([])
    for day, games in sorted(all_slates.items()):
        freeze = min(g["kickoff"] for g in games) - timedelta(hours=1)
        while cursor < len(available) and available[cursor]["available"] <= freeze:
            game = available[cursor]
            record = records[group(game)]
            state.settle(game, record)
            chain = digest([chain, group(game), record])
            cursor += 1
        if not tuning and games[0]["season"] <= 2015:
            continue
        state_sha = digest([chain, sorted(state.presume.items()), state.totals, state.zeros])
        sanitized = ("event_id", "team_id", "week", "season", "kickoff", "opponent")
        rows = [state.forecast_families({k: g[k] for k in sanitized}, freeze, grids, tuning) for g in games]
        tip = write_once(folder / f"{day}.json", {"previous": tip, "state_sha256": state_sha,
                                                 "as_of": freeze.isoformat(), "rows": rows})
    return tip


def outcome_for(family, record, player):
    if family == "qb":
        return qb_labels(record, player)[0]
    if family == "wr" and record["target_pool"] is not None:
        return record["wr_labels"].get(player)
    if family == "rb" and record["rb_pool"] is not None:
        return record["rb_labels"].get(player, (None, None))[1]
    return None


def score(schedule, records, folder, tuning, tip):
    weekly = defaultdict(lambda: defaultdict(Counter))
    accum, support = defaultdict(Counter), defaultdict(Counter)
    daily, counts, all_coverage = {}, defaultdict(Counter), Counter()
    expected = dates(schedule, tuning)
    if {p.stem for p in folder.glob("????-??-??.json")} != set(expected):
        raise ValueError("forecast lock population mismatch")
    previous, last_state = None, None
    keys = ("crps", "log_loss", "bias", "p_zero", "zero_brier", "central_80_width",
            "central_80_covered", "above_p90", "zero_mass_actual")
    for day, games in sorted(expected.items()):
        raw = (folder / f"{day}.json").read_bytes()
        lock = json.loads(raw)
        lookup = {group(g): g for g in games}
        if lock["previous"] != previous or sorted((r["event"], r["team"]) for r in lock["rows"]) != sorted(lookup):
            raise ValueError("forecast chain or schedule mismatch")
        previous, last_state = sha256(raw).hexdigest(), lock["state_sha256"]
        per_day = daily[day] = Counter()
        for team in lock["rows"]:
            key = team["event"], team["team"]
            per_day["scheduled_team_games"] += 1
            all_coverage.update(team["coverage"])
            if team["coverage"].get("prior_only_warmup"):
                per_day["prior_only_warmup"] += 1
            for row in team["rows"]:
                family = row["family"]
                counts[family]["issued"] += 1
                per_day[family + "_issued"] += 1
                actual = outcome_for(family, records[key], row["player"])
                if actual is None or not lookup[key]["final_recorded"]:
                    counts[family]["unresolved"] += 1
                    per_day[family + "_unresolved"] += 1
                    continue
                counts[family]["scored"] += 1
                per_day[family + "_scored"] += 1
                counts[family]["zeros"] += int(actual == 0)
                for label, (law, zero) in row["laws"].items():
                    model = family + "/" + label
                    values = count_metrics(law, actual, zero)
                    for metric in keys:
                        value = values[metric]
                        if value is not None:
                            accum[model][metric] += value
                            support[model][metric] += 1
                    week = weekly[team["week"]][model]
                    week.update({"n": 1, "crps_sum": values["crps"]})
    if previous != tip:
        raise ValueError("scored forecast chain tip differs")
    results = {}
    for model in accum:
        n = counts[model.split("/")[0]]["scored"]
        results[model] = {k: accum[model][k] / n if support[model][k] == n else None for k in keys}
        results[model]["log_loss_infinite_count"] = n - support[model]["log_loss"]
    report = {"manifest": json.loads((folder / "manifest.json").read_bytes()), "counts": counts,
              "metrics": results, "daily": daily, "weekly": weekly, "coverage": all_coverage,
              "forecast_tip_sha256": previous, "last_state_sha256": last_state,
              "confidence_status": "no_authentic_as_of_line_or_side"}
    if tuning:
        report["selected"] = {family: min(enumerate(grid), key=lambda item: (
            round(results[f"{family}/{name(item[1])}"]["crps"], 12), item[0]))[1] for family, grid in GRID.items()}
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
    schedule, records, sources, rejects = read_source(args.sources, 2015 if tuning else 2025)
    grids, selection_sha = GRID, None
    if not tuning:
        raw = args.selection.read_bytes()
        doc = json.loads(raw)
        manifest = doc["manifest"]
        if (manifest["protocol"] != PROTOCOL or manifest["code"] != code_hashes()
                or manifest["grids"] != {f: [list(p) for p in grid] for f, grid in GRID.items()}
                or manifest["selection_sha256"] is not None
                or any(sources[file] != sha for file, sha in manifest["sources"].items())):
            raise ValueError("selection manifest mismatch")
        grids = {}
        for family, grid in GRID.items():
            expected = min(enumerate(grid), key=lambda item: (
                round(doc["metrics"][f"{family}/{name(item[1])}"]["crps"], 12), item[0]))[1]
            if tuple(doc["selected"][family]) != expected:
                raise ValueError("selection does not match tuning scores")
            grids[family] = (expected,)
        selection_sha = sha256(raw).hexdigest()
    tip = forecast(schedule, records, sources, args.output, grids, tuning, selection_sha)
    report = score(schedule, records, args.output, tuning, tip)
    report["source_rejects"] = rejects
    write_once(args.output / ("selection.json" if tuning else "test_report.json"), report)
    print(json.dumps({k: v for k, v in report.items() if k not in ("daily", "weekly")}, sort_keys=True))


if __name__ == "__main__":
    main()
