"""Phase 7 rolling-origin comparison of NHL skater hits count distributions."""

import argparse
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import date
import gzip
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
from statistics import mean

import numpy as np
from scipy.special import logsumexp
from scipy.stats import nbinom


SOURCE = "97a8bb566826afe5a3e5a7b8c632043d8a1dca24"
SOURCE_DIGEST = "168311df28371904c2a66a99b14e60f30f7c27bb3d3c622e292cab8ab0916468"
START, END = date(2026, 1, 6), date(2026, 4, 16)
TAIL = 3
POINTS = np.arange(256)


@dataclass(frozen=True)
class Appearance:
    team: str
    opponent: str
    role: str
    hits: int
    minutes: float


def load_games(path):
    raw = Path(path).read_bytes()
    if sha256(raw).hexdigest() != SOURCE_DIGEST:
        raise ValueError("Unexpected NHL hits archive")
    games = defaultdict(dict)
    for line in gzip.decompress(raw).splitlines():
        row = json.loads(line)
        day = date.fromisoformat(row["game_date"])
        if day > END:
            continue
        hits, minutes = row["value"], row["workload"]
        if (row["sport"] != "NHL" or row["stat"] != "hits" or row["position"] not in ("F", "D")
                or row["workload_unit"] != "minutes" or not 0 < minutes <= 65
                or type(hits) is not int or not 0 <= hits < len(POINTS)):
            raise ValueError("Invalid archived skater hit observation")
        game = games[day, row["game_id"]]
        if row["player_id"] in game:
            raise ValueError("Duplicate NHL hit observation")
        game[row["player_id"]] = Appearance(row["team"], row["opponent"], row["position"], hits, minutes)
    return games


@dataclass(frozen=True)
class CountLaw:
    shape: float
    probabilities: tuple[float, ...]

    def score(self, actual):
        p = np.asarray(self.probabilities)
        upper = nbinom.sf(POINTS[:, None], self.shape, p)
        # For each NB, bound omitted squared survival by the tail at the
        # scoring boundary times its truncated first moment. Jensen extends it
        # to the equal-weight mixture without clipping predictive support.
        first = nbinom.mean(self.shape, p) * nbinom.sf(POINTS[-1] - 1, self.shape + 1, p)
        if not 0 <= actual <= POINTS[-1] or (upper[-1] * first).mean() > 1e-9:
            raise ValueError("Count CRPS support or tail exceeds numerical bound")
        survival = upper.mean(axis=1)
        crps = np.sum((survival - (POINTS < actual)) ** 2)
        log_mass = logsumexp(nbinom.logpmf(actual, self.shape, p)) - np.log(p.size)
        return float(crps), -float(log_mass), float(nbinom.pmf(0, self.shape, p).mean()), float(survival[TAIL - 1])


def forecast(prior, role):
    """Use the frozen context baseline's shape and convert its exposure to minutes."""
    shape = sum(row.hits for row in prior) + 5 * (role["hits"] + .5) / (role["games"] + .5)
    count_rate = len(prior) + 5
    time_rate = sum(row.minutes for row in prior) + 5 * role["minutes"] / role["games"]
    return (
        CountLaw(shape, (count_rate / (count_rate + 1),)),
        CountLaw(shape, tuple(time_rate / (time_rate + row.minutes) for row in prior)),
    )


def replay(games, *, start=START):
    history = defaultdict(lambda: deque(maxlen=8))
    roles = defaultdict(Counter)
    coverage = Counter()
    scored = []
    for day, keys in groupby(sorted(games), key=lambda key: key[0]):
        games_today = list(keys)
        for key in games_today:
            _, event = key
            rows = games[key]
            teams = {row.team for row in rows.values()}
            if len(teams) != 2 or any({row.team, row.opponent} != teams for row in rows.values()):
                raise ValueError("Invalid NHL hit matchup")
            if day < start:
                continue
            predictions = {}
            for player, past in history.items():
                last_day, latest = past[-1]
                if latest.team not in teams or (day - last_day).days > 21:
                    continue
                coverage["candidates"] += 1
                prior = [row for _, row in past if (row.team, row.role) == (latest.team, latest.role)]
                if len(prior) < 5:
                    coverage["insufficient_history"] += 1
                    continue
                predictions[player] = latest.team, forecast(prior, roles[latest.role])
            paired_players = set()
            for player, (team, laws) in predictions.items():
                target = rows.get(player)
                if target is None or target.team != team:
                    coverage["no_matched_explicit_played_hit_result"] += 1
                    continue
                paired_players.add(player)
                scored.append((event, day, target.hits, tuple(law.score(target.hits) for law in laws)))
            coverage["explicit_played_rows_without_pair"] += len(rows) - len(paired_players)
        # Apply updates only after predicting every game on the calendar date.
        for key in games_today:
            for player, row in games[key].items():
                history[player].append((day, row))
                roles[row.role].update(games=1, minutes=row.minutes, hits=row.hits)
    return scored, coverage


def difference(scored, score_index):
    clusters = [defaultdict(lambda: [0, 0.0]), defaultdict(lambda: [0, 0.0])]
    differences = []
    for event, day, _, (baseline, challenger) in scored:
        delta = challenger[score_index] - baseline[score_index]
        differences.append(delta)
        for group, key in zip(clusters, (event, day)):
            group[key][0] += 1
            group[key][1] += delta
    result = {"mean": mean(differences)}
    for name, group in zip(("game_95", "date_95"), clusters):
        result[name] = None
        if len(group) > 1:
            counts, sums = np.asarray(list(group.values())).T
            rng = np.random.default_rng(782)
            draws = []
            for _ in range(1000):
                sample = rng.integers(0, len(counts), len(counts))
                draws.append(sums[sample].sum() / counts[sample].sum())
            result[name] = np.quantile(draws, [.025, .975]).tolist()
    return result


def summarize(scored, coverage):
    if not scored:
        raise ValueError(f"No paired NHL hits observations: {dict(coverage)}")
    result = {
        "scope": "earlier_date_retrospective_played_conditional",
        "source_git_sha": SOURCE,
        "source_sha256": SOURCE_DIGEST,
        "evaluation_window": [START.isoformat(), END.isoformat()],
        "coverage": dict(coverage),
        "paired_player_games": len(scored),
        "paired_games": len({event for event, _, _, _ in scored}),
        "paired_dates": len({day for _, day, _, _ in scored}),
        "observed_zero": mean(actual == 0 for _, _, actual, _ in scored),
        "observed_three_plus": mean(actual >= TAIL for _, _, actual, _ in scored),
        "challenger_minus_baseline": {metric: difference(scored, i) for i, metric in enumerate(("crps", "log_loss"))},
    }
    for index, name in enumerate(("position_count_baseline", "prior_toi_mixture")):
        scores = [row[3][index] for row in scored]
        infinite = sum(not np.isfinite(score[1]) for score in scores)
        result[name] = {
            "crps": mean(score[0] for score in scores),
            "log_loss": "infinite" if infinite else mean(score[1] for score in scores),
            "infinite_log_loss_count": infinite,
            "predicted_zero": mean(score[2] for score in scores),
            "predicted_three_plus": mean(score[3] for score in scores),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hits", help="pinned local 2025 NHL hits warehouse gzip")
    args = parser.parse_args()
    print(json.dumps(summarize(*replay(load_games(args.hits))), indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
