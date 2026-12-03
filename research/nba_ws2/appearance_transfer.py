"""Fixed former-club evidence transfer on a frozen appearance candidate frame."""

import argparse
from collections import Counter, defaultdict, deque
from datetime import date
import gzip
from hashlib import sha256
from itertools import groupby, zip_longest
import json
from pathlib import Path

from .appearance_replay import EVAL_FIRST, YEARS, read, season_data, summarize
from .early_count_tuning import game_records, source_hash
from .sequential_count_adapter import available_day
from .sequential_count_replay import encode

GRID = (0., .25, .5, .75)
RECENCY_DAYS = 365
ELIGIBLE = "recent_former_club"


def observations(root, manifest, years):
    for year in years:
        names = [f"{stem}_{year}.csv" for stem in ("player_box", "nba_schedule")]
        box, calendar = [read(root / name, manifest[name]["sha256"]) for name in names]
        for day, event, teams, labels in season_data(box, calendar, year, Counter()):
            yield day, event, teams, year, labels


class FormerClubHistory:
    def __init__(self):
        self.last_positive = {}
        self.positive_clubs = set()
        self.club_labels = defaultdict(lambda: deque(maxlen=10))
        self.chain = sha256(b"nba-former-club-appearance-v1").hexdigest()

    def update(self, day, games):
        settled = date.fromisoformat(day)
        observed = []
        for _, event, _, _, labels in games:
            for (team, player), value in sorted(labels.items()):
                if value is None:
                    continue
                played = value > 0
                self.club_labels[team, player].append((settled, played))
                if played:
                    self.positive_clubs.add((team, player))
                    self.last_positive[player] = team, settled
                observed.append([event, team, player, played])
        self.chain = sha256(bytes.fromhex(self.chain) + encode([day, observed])).hexdigest()

    def describe(self, day, team, player, role):
        if (team, player) in self.positive_clubs:
            if role == "unknown":
                raise ValueError("frozen role disagrees with settled club history")
            return "established", None, None
        if role != "unknown":
            raise ValueError("positive club role lacks settled source history")
        last = self.last_positive.get(player)
        if last is None:
            return "no_prior_positive", None, None
        former, last_day = last
        cutoff = date.fromisoformat(day)
        if not 0 < (cutoff - last_day).days <= RECENCY_DAYS:
            return "stale_former_club", None, None
        usable = [label for observed, label in self.club_labels[former, player]
                  if 0 < (cutoff - observed).days <= RECENCY_DAYS]
        return ELIGIBLE, sum(usable), len(usable)


def freeze(games, source, expected, output):
    if source_hash(source) != expected:
        raise ValueError("frozen appearance archive hash mismatch")
    prior, pending, digest, cohorts = FormerClubHistory(), deque(), sha256(), Counter()
    with gzip.open(source, "rt") as appearance, gzip.open(output, "xb", compresslevel=3) as dest:
        inputs = json.loads(next(appearance))["inputs"]

        def write(row):
            line = encode(row) + b"\n"
            digest.update(line)
            dest.write(line)

        write({"kind": "manifest", "appearance_sha256": expected, "inputs": inputs,
               "clock": "reconstructed_toronto_d_plus_two"})
        aligned = zip_longest(games, game_records(appearance))
        for day, slate in groupby(aligned, key=lambda pair: pair[0][0]):
            cutoff = date.fromisoformat(day)
            while pending and available_day(pending[0][0]) <= cutoff:
                settled, batch = pending.popleft()
                prior.update(settled, batch)
            batch = []
            for game, old in slate:
                _, event, _, season, _ = game
                if old is None or (day, event, season) != (old["day"], old["event"], old["season"]):
                    raise ValueError("appearance archive differs from static calendar")
                forecasts = []
                for team, player, role, _, p0, p1 in old["forecasts"]:
                    cohort, s, n = prior.describe(day, team, player, role)
                    forecasts.append([team, player, cohort, p0, p1, s, n])
                    cohorts[cohort] += 1
                write({"kind": "game", "day": day, "game_id": event, "season": season,
                       "appearance_state": old["state_sha256"], "transfer_state": prior.chain,
                       "confidence": None, "forecasts": forecasts})
                batch.append(game)
            pending.append((day, batch))
    return {"feature_sha256": digest.hexdigest(), "appearance_sha256": expected,
            "terminal_transfer_state": prior.chain, "cohorts_both_periods": dict(cohorts)}


def adjust(p0, played, total, weight):
    return (1 - weight) * p0 + weight * (played + 2 * p0) / (total + 2)


def matched(root, manifest, frame, years, ledger):
    outcomes = {(day, event): labels
                for day, event, _, _, labels in observations(root, manifest, years)}
    with gzip.open(frame, "rt") as stream:
        if json.loads(next(stream))["inputs"] != manifest:
            raise ValueError("feature and outcome source manifests differ")
        for game in game_records(stream):
            if game["season"] not in years:
                continue
            day, event = game["day"], game["game_id"]
            labels = outcomes.pop((day, event))
            seen = set()
            for team, player, cohort, p0, p1, s, n, *selected in game["forecasts"]:
                key = team, player
                seen.add(key)
                row = ledger[cohort]
                row["named"] += 1
                if cohort != ELIGIBLE:
                    row["transfer_abstention" if cohort != "established" else "not_in_transfer_scope"] += 1
                value = labels.get(key)
                if value is None:
                    row["unknown_same_team_box" if key in labels else "missing_same_team_box"] += 1
                    continue
                row["played" if value > 0 else "DNP"] += 1
                yield day, cohort, int(value > 0), p0, p1, s, n, selected[0] if selected else None
            for key in labels.keys() - seen:
                value = labels[key]
                ledger["outside_frozen_proxy"]["unresolved" if value is None else "played" if value > 0 else "DNP"] += 1
    if outcomes:
        raise ValueError("outcome has no frozen game frame")


def select(root, manifest, frame):
    ledger, loss, eligible = defaultdict(Counter), Counter(), 0
    for _, cohort, y, p0, _, s, n, _ in matched(root, manifest, frame, range(2014, EVAL_FIRST), ledger):
        if cohort != ELIGIBLE:
            continue
        eligible += 1
        for weight in GRID:
            loss[weight] += (adjust(p0, s, n, weight) - y) ** 2
    if not eligible:
        raise ValueError("no labeled earlier former-club examples")
    scores = {w: loss[w] / eligible for w in GRID}
    best = min(scores.values())
    return {"weight": min(w for w, score in scores.items() if score <= best + 1e-10),
            "grid_brier": {str(w): score for w, score in scores.items()},
            "eligible_labeled_rows": eligible, "season_end_years": list(range(2014, EVAL_FIRST)),
            "ledger": ledger}


def lock_selection(frame, selection, output):
    """Freeze chosen forecasts and abstentions without opening outcome files."""
    weight = selection["weight"]
    if weight not in GRID or selection["season_end_years"] != list(range(2014, EVAL_FIRST)):
        raise ValueError("invalid frozen early selection")
    digest = sha256()
    with gzip.open(frame, "rt") as prior, gzip.open(output, "xb", compresslevel=3) as dest:
        def write(row):
            payload = encode(row) + b"\n"
            digest.update(payload)
            dest.write(payload)

        write({**json.loads(next(prior)), "selection": selection})
        for game in game_records(prior):
            if game["season"] < EVAL_FIRST:
                continue
            rows = []
            for row in game["forecasts"]:
                _, _, cohort, p0, _, s, n = row
                probability = adjust(p0, s, n, weight) if cohort == ELIGIBLE else None
                rows.append([*row, probability])
            write({**game, "forecasts": rows})
    return digest.hexdigest()


def evaluate(root, manifest, frame, weight):
    ledger, frozen, against_base, against_challenger = defaultdict(Counter), defaultdict(list), [], []
    for day, cohort, y, p0, p1, _, _, transfer in matched(
            root, manifest, frame, range(EVAL_FIRST, 2027), ledger):
        frozen[cohort].append((day, y, p0, p1))
        if cohort == ELIGIBLE:
            if transfer is None:
                raise ValueError("eligible transfer forecast missing in the locked frame")
            against_base.append((day, y, p0, transfer))
            against_challenger.append((day, y, p1, transfer))
    return {"weight": weight, "ledger": ledger,
            "frozen_controls_by_cohort": {cohort: summarize(rows) for cohort, rows in frozen.items()},
            "transfer_vs_frozen_baseline": summarize(against_base) if against_base else None,
            "transfer_vs_frozen_challenger": summarize(against_challenger) if against_challenger else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("freeze", "select", "evaluate"))
    parser.add_argument("static_root", type=Path)
    parser.add_argument("static_manifest", type=Path)
    parser.add_argument("frame", type=Path)
    parser.add_argument("--appearance", type=Path)
    parser.add_argument("--appearance-report", type=Path)
    parser.add_argument("--frame-report", type=Path)
    parser.add_argument("--selection", type=Path)
    parser.add_argument("--selected-output", type=Path)
    args = parser.parse_args()
    manifest = json.loads(args.static_manifest.read_bytes())
    if args.phase == "freeze":
        report = json.loads(args.appearance_report.read_bytes())
        games = sorted(observations(args.static_root, manifest, YEARS))
        result = freeze(games, args.appearance, report["forecast"]["forecast_sha256"], args.frame)
    else:
        expected = json.loads(args.frame_report.read_bytes())["feature_sha256"]
        if source_hash(args.frame) != expected:
            raise ValueError("former-club feature lock hash mismatch")
        if args.phase == "select":
            result = select(args.static_root, manifest, args.frame)
        else:
            selection = json.loads(args.selection.read_bytes())
            if selection["feature_sha256"] != expected:
                raise ValueError("early selection used a different feature lock")
            lock_hash = lock_selection(args.frame, selection, args.selected_output)
            if source_hash(args.selected_output) != lock_hash:
                raise ValueError("selected forecast readback hash mismatch")
            result = evaluate(args.static_root, manifest, args.selected_output, selection["weight"])
            result["selected_forecast_sha256"] = lock_hash
        result["feature_sha256"] = expected
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
