"""Prerecorded NBA appearance experiment using settled static evidence."""

import argparse
from collections import Counter, defaultdict, deque
from datetime import date, datetime, timedelta
import gzip
from hashlib import sha256
from itertools import groupby, zip_longest
import json
import math
from pathlib import Path
from statistics import mean

import numpy as np

from .early_static import TORONTO, read
from .early_count_tuning import paired_interval, source_hash
from .prior_assist_pool import FRANCHISES
from .sequential_count_adapter import available_day
from .sequential_count_replay import CUP_FINAL_IDS, encode

YEARS = range(2014, 2027)
EVAL_FIRST = 2017
LR = .15
L2 = .01
CAP = 2.


def evidence(row):
    """Return positive played workload, zero for explicit DNP, or unknown."""
    flag, raw = row["did_not_play"].casefold(), row["minutes"]
    if not raw:
        return 0. if flag == "true" else None
    try:
        if ":" in raw:
            whole, seconds = raw.split(":")
            second = int(seconds)
            if not 0 <= second < 60:
                return None
            minutes = int(whole) + second / 60
        else:
            minutes = float(raw)
    except ValueError:
        return None
    if flag == "true" and minutes == 0:
        return 0.
    return minutes if flag == "false" and 0 < minutes <= 65 else None


def season_data(box, calendar, season, exclusions):
    games = {}
    for row in calendar:
        sides = {row["home_id"]: row["home_abbreviation"], row["away_id"]: row["away_abbreviation"]}
        event = row["game_id"]
        if (row["season_type"] != "2" or not set(sides.values()) <= FRANCHISES
                or event in CUP_FINAL_IDS):
            continue
        if row["status_type_name"] == "STATUS_POSTPONED":
            exclusions["postponed_calendar_rows"] += 1
            continue
        start = datetime.fromisoformat(row["date"])
        if (start.utcoffset() is None or len(set(sides.values())) != 2 or event in games
                or row["status_type_name"] != "STATUS_FINAL" or row["season"] != str(season)):
            raise ValueError("invalid final franchise calendar identity")
        games[event] = (start.astimezone(TORONTO).date().isoformat(), sides, {})
    for row in box:
        event = row["game_id"]
        if event not in games:
            continue
        _, sides, labels = games[event]
        player = row["athlete_id"]
        team = sides.get(row["team_id"])
        if (team is None or row["season"] != str(season)
                or row["season_type"] != "2" or (team, player) in labels):
            raise ValueError("box row identity conflicts with final schedule")
        if not player.isdigit():
            exclusions["unidentified_box_rows"] += 1
            continue
        labels[team, player] = evidence(row)
    for event, (day, sides, labels) in games.items():
        if len(labels) != len({player for _, player in labels}):
            raise ValueError("player identity listed on both sides of one game")
        yield day, event, tuple(sorted(sides.values())), labels


def load(root, manifest):
    result, exclusions = [], {}
    for year in YEARS:
        names = [f"{stem}_{year}.csv" for stem in ("player_box", "nba_schedule")]
        sources = [read(root / name, manifest[name]["sha256"]) for name in names]
        counts = Counter()
        for day, event, teams, labels in season_data(*sources, year, counts):
            result.append((day, event, teams, year, labels))
        exclusions[year] = dict(counts)
    if len({event for _, event, *_ in result}) != len(result):
        raise ValueError("duplicate game across NBA seasons")
    return sorted(result), exclusions


def logit(p):
    return math.log(p / (1. - p))


def sigmoid(z):
    return 1. / (1. + math.exp(-z))


class AppearanceHistory:
    def __init__(self):
        self.latest = {}
        self.labels = defaultdict(lambda: deque(maxlen=10))
        self.workload = defaultdict(lambda: deque(maxlen=5))
        self.last_play = {}
        self.rosters = defaultdict(lambda: deque(maxlen=3))
        self.role_count = Counter()
        self.role_play = Counter()
        self.weights = np.zeros(6)
        self.chain = sha256(b"nba-appearance-v1").hexdigest()

    def predict(self, day, team, b2b):
        names = {player for roster in self.rosters[team] for player in roster}
        cutoff = date.fromisoformat(day)
        rows = []
        for player in sorted(names):
            latest_team, latest_day = self.latest[player]
            if latest_team != team or (cutoff - date.fromisoformat(latest_day)).days > 30:
                continue
            key = team, player
            minutes = mean(self.workload[key]) if self.workload[key] else 0.
            role = "unknown" if not minutes else "low" if minutes < 14 else "mid" if minutes < 28 else "high"
            recent = self.labels[key]
            prior = (3 + self.role_play[role]) / (4 + self.role_count[role])
            p0 = (sum(recent) + 4 * prior) / (len(recent) + 4)
            gap = (cutoff - self.last_play[key]).days if key in self.last_play else 14
            run = 0
            for played in reversed(recent):
                if played:
                    break
                run += 1
            x = [1., float(b2b), min(14, gap) / 14, min(3, run) / 3,
                 min(48., minutes) / 48, float(b2b and role == "high")]
            p1 = sigmoid(logit(p0) + float(self.weights @ x))
            rows.append([team, player, role, x, p0, p1])
        return rows

    def update(self, day, games):
        gradient, n = np.zeros(6), 0
        observed = []
        for event, labels, forecasts in games:
            rosters = defaultdict(set)
            for team, player, role, x, _, p in forecasts:
                outcome = labels.get((team, player))
                if outcome is not None:
                    played = outcome > 0
                    gradient += (played - p) * np.asarray(x)
                    self.role_count[role] += 1
                    self.role_play[role] += played
                    n += 1
            for (team, player), value in sorted(labels.items()):
                if value is None:
                    continue
                key = team, player
                rosters[team].add(player)
                self.latest[player] = team, day
                self.labels[key].append(value > 0)
                if value > 0:
                    self.workload[key].append(value)
                    self.last_play[key] = date.fromisoformat(day)
                observed.append([event, team, player, value])
            for team, roster in rosters.items():
                self.rosters[team].append(roster)
        if n:
            self.weights = np.clip(self.weights + LR * (gradient / n - L2 * self.weights), -CAP, CAP)
        snapshot = [day, observed, self.weights.tolist(), dict(self.role_count), dict(self.role_play)]
        self.chain = sha256(bytes.fromhex(self.chain) + encode(snapshot)).hexdigest()


def freeze(games, manifest, output):
    model, pending, last_team_date = AppearanceHistory(), deque(), {}
    game_counts = Counter()
    digest = sha256()
    with gzip.open(output, "xb", compresslevel=3) as stream:
        def write(row):
            line = encode(row) + b"\n"
            digest.update(line)
            stream.write(line)

        write({"kind": "manifest", "inputs": manifest, "clock": "reconstructed_toronto_d_plus_two",
               "confidence": None, "eval_first": EVAL_FIRST})
        for day, slate in groupby(games, key=lambda event: event[0]):
            cutoff = date.fromisoformat(day)
            yesterday = (cutoff - timedelta(days=1)).isoformat()
            while pending and available_day(pending[0][0]) <= cutoff:
                old, boxes = pending.popleft()
                model.update(old, boxes)
            batch, sides = [], set()
            for _, event, teams, season, labels in slate:
                forecasts = [row for team in teams for row in model.predict(
                    day, team, last_team_date.get(team) == yesterday)]
                batch.append((event, labels, forecasts))
                sides.update(teams)
                game_counts[season] += 1
                write({"kind": "game", "day": day, "event": event, "season": season,
                       "confidence": None, "state_sha256": model.chain, "forecasts": forecasts})
            pending.append((day, batch))
            last_team_date.update(dict.fromkeys(sides, day))
    return {"forecast_sha256": digest.hexdigest(), "state_sha256": model.chain,
            "games_by_season": dict(game_counts),
            "terminal_coefficients_before_pending": model.weights.tolist()}


def summarize(rows):
    actual = np.asarray([row[1] for row in rows])
    predictions = np.asarray([row[2:] for row in rows])
    brier = (predictions - actual[:, None]) ** 2
    loss = -np.log(np.where(actual[:, None], predictions, 1 - predictions))
    pairs = {}
    for name, values in (("brier", brier), ("log_loss", loss)):
        dates = defaultdict(lambda: np.zeros(2))
        for row, delta in zip(rows, values[:, 1] - values[:, 0]):
            dates[row[0]] += [delta, 1]
        pairs[name] = {"baseline": float(values[:, 0].mean()), "challenger": float(values[:, 1].mean()),
                       "difference": float((values[:, 1] - values[:, 0]).mean()),
                       "date_block_ci95": paired_interval(dates)}
    pairs.update(rows=len(rows), dates=len(dates), played_rate=float(actual.mean()),
                 baseline_mean=float(predictions[:, 0].mean()),
                 challenger_mean=float(predictions[:, 1].mean()))
    return pairs


def score(games, manifest, artifact, expected):
    if source_hash(artifact) != expected:
        raise ValueError("appearance forecast hash mismatch")
    source, matched = defaultdict(Counter), defaultdict(list)
    by_year = defaultdict(list)
    with gzip.open(artifact, "rt") as stream:
        if json.loads(next(stream))["inputs"] != manifest:
            raise ValueError("appearance source manifest mismatch")
        for game, forecast in zip_longest(games, map(json.loads, stream)):
            day, event, _, season, labels = game
            if (day, event, season) != (forecast["day"], forecast["event"], forecast["season"]):
                raise ValueError("appearance forecast chronology mismatch")
            ledger = source[season]
            ledger["calendar_games"] += 1
            ledger["games_without_box"] += not labels
            named = set()
            listed = {player for _, player in labels}
            for team, player, role, x, p0, p1 in forecast["forecasts"]:
                key = team, player
                named.add(key)
                ledger["named_candidates"] += 1
                value = labels.get(key)
                if value is None:
                    if key in labels:
                        ledger["explicit_box_row_unknown"] += 1
                    elif player in listed:
                        ledger["candidate_box_on_other_team"] += 1
                    else:
                        ledger["missing_candidate_box_row"] += 1
                    continue
                ledger["matched_played" if value > 0 else "matched_dnp"] += 1
                scored_row = (day, int(value > 0), p0, p1)
                if season >= EVAL_FIRST:
                    by_year[season].append(scored_row)
                    matched["all"].append(scored_row)
                    matched["team_b2b" if x[1] else "team_other_rest"].append(scored_row)
                    matched[f"role_{role}"].append(scored_row)
            for key in labels.keys() - named:
                value = labels[key]
                state = "unknown" if value is None else "played" if value > 0 else "dnp"
                ledger[f"outside_proxy_{state}"] += 1
    return {"by_season": {year: dict(ledger) for year, ledger in sorted(source.items())},
            "decade": {key: summarize(rows) for key, rows in matched.items()},
            "test_season_scores": {year: summarize(rows) for year, rows in sorted(by_year.items())
                                   if year >= EVAL_FIRST},
            "forecast_sha256": expected}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("forecast", "score"))
    parser.add_argument("root", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--forecast-sha256")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_bytes())
    games, exclusions = load(args.root, manifest)
    result = freeze(games, manifest, args.artifact) if args.phase == "forecast" else score(
        games, manifest, args.artifact, args.forecast_sha256)
    result["source_exclusions"] = exclusions
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
