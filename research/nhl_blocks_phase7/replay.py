"""Pinned retrospective comparison of NHL skater blocked-shot count laws."""

import argparse
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import date
import gzip
from hashlib import sha256
from itertools import groupby
import json
import math
from pathlib import Path
from statistics import mean, median

import numpy as np
from scipy.stats import nbinom

SOURCE = "97a8bb566826afe5a3e5a7b8c632043d8a1dca24"
FILES = {
    "blocked shots": "75f9d92b987631c15269dd79c5f275e7a152513b1f5874101b84e4dd46884210",
    "shots on goal": "53c5078266316f70d2be6436ceaee362ddbb155e76b5ad3f0fd5dc9a73426984",
}
END = "2026-01-05"
EVALUATION_START = "2025-11-07"


@dataclass(frozen=True)
class Appearance:
    team: str
    opponent: str
    role: str
    player: str
    toi: float
    count: int
    source: str


def read_table(path, stat, *, end=END):
    raw = Path(path).read_bytes()
    if sha256(raw).hexdigest() != FILES[stat]:
        raise ValueError(f"Unexpected archived {stat} file")
    games = defaultdict(dict)
    for line in gzip.decompress(raw).splitlines():
        row = json.loads(line)
        if row["game_date"] > end:
            continue
        if (row["stat"] != stat or row["sport"] != "NHL" or row["position"] not in ("F", "D")
                or not 0 < row["workload"] <= 65 or row["workload_unit"] != "minutes"
                or type(row["value"]) is not int or not 0 <= row["value"] <= 100):
            raise ValueError("Unsupported archived skater row")
        game = games[row["game_date"], row["game_id"]]
        if row["player_id"] in game:
            raise ValueError("Duplicate player-game")
        game[row["player_id"]] = Appearance(row["team"], row["opponent"], row["position"], row["player_id"],
                                          row["workload"], row["value"], row["source_sha256"])
    return games


def join(blocks, shots):
    for key in sorted(blocks.keys() | shots.keys()):
        a, b = blocks.get(key), shots.get(key)
        if a is None or b is None or a.keys() != b.keys():
            yield key, None, None
            continue
        totals = defaultdict(lambda: [0, 0])
        for player, row in a.items():
            shot = b[player]
            if (row.team, row.opponent, row.role, row.toi, row.source) != (
                    shot.team, shot.opponent, shot.role, shot.toi, shot.source):
                raise ValueError("Archived SOG/blocks row identity mismatch")
            totals[row.team][0] += row.count
            totals[row.team][1] += shot.count
        if len(totals) != 2 or any({r.team, r.opponent} != set(totals) for r in a.values()):
            raise ValueError("Invalid archived matchup")
        home, away = totals
        # Count the on-target or blocked shots attempted by each team.
        for team, opponent in ((home, away), (away, home)):
            totals[team][1] += totals[opponent][0]
        yield key, a, totals


@dataclass(frozen=True)
class Prediction:
    counts: tuple[int, ...]
    shape: float
    probability: float

    def score(self, actual):
        points = np.arange(256)
        sample = np.asarray(self.counts)
        empirical = (points[:, None] < sample).mean(axis=1)
        posterior = nbinom.sf(points, self.shape, self.probability)
        # Bound omitted squared survival by S(256) times the upper first moment.
        tail = nbinom.sf(256, self.shape, self.probability)
        first = nbinom.mean(self.shape, self.probability) * nbinom.sf(255, self.shape + 1, self.probability)
        if actual >= 256 or tail * first > 1e-9:
            raise ValueError("CRPS support or tail exceeds replay limit")
        observed = points < actual
        mass = self.counts.count(actual) / len(self.counts)
        return (
            (float(np.sum((empirical - observed) ** 2)), -math.log(mass) if mass else math.inf,
             self.counts.count(0) / len(self.counts), empirical[2]),
            (float(np.sum((posterior - observed) ** 2)), -float(nbinom.logpmf(actual, self.shape, self.probability)),
             1 - posterior[0], posterior[2]),
        )


def predict(own, peer_rate, team_blocks, opponent_pressure, league_blocks, league_pressure):
    """The count law uses prior workload and opportunity projections only."""
    team_factor = (sum(team_blocks) + 10 * league_blocks) / ((len(team_blocks) + 10) * league_blocks)
    opp_factor = (sum(opponent_pressure) + 10 * league_pressure) / ((len(opponent_pressure) + 10) * league_pressure)
    exposure = median(row.toi for row in own) * math.sqrt(team_factor * opp_factor)
    counts = tuple(row.count for row in own)
    shape = sum(counts) + 60 * peer_rate
    rate = sum(row.toi for row in own) + 60
    return Prediction(counts, shape, rate / (rate + exposure))


def replay(games, *, evaluation_start=EVALUATION_START, predictor=predict, summarizer=None):
    players = defaultdict(lambda: deque(maxlen=8))
    teams = defaultdict(lambda: deque(maxlen=10))
    role_totals = defaultdict(Counter)
    individual = defaultdict(Counter)
    league = Counter()
    coverage = Counter()
    scored = []
    for day, grouped in groupby(games, key=lambda g: g[0][0]):
        daily = list(grouped)
        date_at = date.fromisoformat(day)
        if day >= evaluation_start:
            for (_, event), rows, totals in daily:
                if rows is None:
                    coverage["unjoined_eval_games"] += 1
                    continue
                predictions = {}
                for player, history in players.items():
                    last_date, last = history[-1]
                    if last.team not in totals or (date_at - last_date).days > 21:
                        continue
                    coverage["candidates"] += 1
                    own = [r for _, r in history if (r.team, r.role) == (last.team, last.role)]
                    opponent, = set(totals) - {last.team}
                    if len(own) < 5 or min(len(teams[last.team]), len(teams[opponent])) < 5:
                        coverage["insufficient_history"] += 1
                        continue
                    role, own_pool = role_totals[last.role], individual[player, last.role]
                    peer_count = role["count"] - own_pool["count"]
                    peer_toi = role["toi"] - own_pool["toi"]
                    if peer_count <= 0 or peer_toi <= 0:
                        coverage["unavailable_role_prior"] += 1
                        continue
                    law = predictor(own, peer_count / peer_toi, [n for n, _ in teams[last.team]],
                                  [n for _, n in teams[opponent]], league["blocks"]/league["teams"],
                                  league["pressure"]/league["teams"])
                    predictions[player] = last.team, law
                for player, (team, law) in predictions.items():
                    target = rows.get(player)
                    if target is None or target.team != team:
                        coverage["no_matched_played_result"] += 1
                    else:
                        scored.append((event, day, target.count, law.score(target.count)))
                coverage["played_rows_without_pair"] += sum(
                    player not in predictions or predictions[player][0] != row.team for player, row in rows.items()
                )
        for _, rows, totals in daily:
            if rows is None:
                coverage["unjoined_source_games"] += 1
                continue
            for player, row in rows.items():
                players[player].append((date_at, row))
                for pool in (role_totals[row.role], individual[player, row.role]):
                    pool.update(count=row.count, toi=row.toi)
            for team, (blocks, pressure) in totals.items():
                teams[team].append((blocks, pressure))
                league.update(blocks=blocks, pressure=pressure, teams=1)
    return (summarize if summarizer is None else summarizer)(scored, coverage)


def summarize(scored, coverage):
    result = {"source_git_sha": SOURCE, "scope": "earlier_date_retrospective_played_conditional",
              "coverage": dict(coverage), "paired_player_games": len(scored),
              "paired_games": len({x[0] for x in scored}), "paired_dates": len({x[1] for x in scored})}
    if not scored:
        return result
    result["observed_zero"] = mean(x[2] == 0 for x in scored)
    result["observed_three_plus"] = mean(x[2] >= 3 for x in scored)
    finite = [x for x in scored if math.isfinite(x[3][0][1])]
    result["common_finite_log_loss_pairs"] = len(finite)
    for i, name in enumerate(("empirical", "gamma_poisson")):
        scores = [x[3][i] for x in scored]
        infinities = sum(math.isinf(x[1]) for x in scores)
        result[name] = {"crps": mean(x[0] for x in scores),
                        "log_loss": "infinite" if infinities else mean(x[1] for x in scores),
                        "infinite_log_loss_count": infinities,
                        "common_finite_log_loss": mean(x[3][i][1] for x in finite) if finite else None,
                        "predicted_zero": mean(x[2] for x in scores), "predicted_three_plus": mean(x[3] for x in scores)}
    result["gamma_poisson_minus_empirical_crps"] = result["gamma_poisson"]["crps"] - result["empirical"]["crps"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("blocks")
    parser.add_argument("shots")
    args = parser.parse_args()
    print(json.dumps(replay(join(read_table(args.blocks, "blocked shots"),
                                read_table(args.shots, "shots on goal"))), indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
