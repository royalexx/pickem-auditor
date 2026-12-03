"""Offline 47-game NHL starter-conditional Phase 7 pilot."""

from collections import defaultdict
from dataclasses import dataclass
import json
from statistics import mean
import subprocess

import numpy as np
from scipy.special import logsumexp
from scipy.stats import nbinom

from .distribution import GoalieDistribution, _read_scenario

SOURCE = "237331c113049326e2d8945f8ea2c17bc5f36486"
RULE = "nhl-goalie-starter-matchup-shrinkage-v1"
TEAM_PRIOR_GAMES = 5
DISPERSION = 60


@dataclass(frozen=True)
class Starter:
    team: str
    player: str
    seconds: int
    shots: int
    saves: int


def archived_games():
    directory = "data/nhl/games/"
    paths = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", SOURCE, "--", directory], text=True).splitlines()
    games = []
    for path in sorted(paths):
        game = json.loads(subprocess.check_output(["git", "show", f"{SOURCE}:{path}"]))
        if game["state"] not in ("FINAL", "OFF") or not "2026-10-25" <= game["game_date"] <= "2026-10-31":
            raise ValueError("Unexpected archive scope")
        shots = {game[side]: 0 for side in ("home_team", "away_team")}
        starters = []
        for row in game["players"]:
            stats, team = row["source_stats"], row["team"]
            if row["position"] in ("forwards", "defense"):
                count = stats["sog"]
                if type(count) is not int or count < 0:
                    raise ValueError("Invalid attributed SOG")
                shots[team] += count
            elif row["position"] == "goalies" and stats.get("starter") is True:
                m, s = map(int, stats["toi"].split(":"))
                faced, saves, goals = (stats[k] for k in ("shotsAgainst", "saves", "goalsAgainst"))
                if (any(type(v) is not int or v < 0 for v in (faced, saves, goals))
                        or saves + goals != faced or not 0 <= s < 60 or not 0 < m * 60 + s <= 3900):
                    raise ValueError("Invalid goalie counts or exposure")
                starters.append(Starter(team, str(row["player_id"]), m * 60 + s, faced, saves))
        if len(starters) != 2 or {x.team for x in starters} != set(shots):
            raise ValueError("Missing or ambiguous starters")
        games.append((game["game_date"], str(game["game_id"]), shots, starters))
    if len(games) != 47 or len({g[1] for g in games}) != 47:
        raise ValueError("Unexpected game denominator")
    return sorted(games, key=lambda g: g[:2])


def predict(own, team_allowed, opponent_for, league_shots, league_rate):
    """Build paired NB/binomial laws from prior-date summaries only."""
    seconds = sum(row.seconds for row in own)
    faced = sum(row.shots for row in own)
    rate = (faced + 60 * league_rate) / (seconds / 60 + 60)
    save_probability = (sum(row.saves for row in own) + 9) / (faced + 10)
    allowed = (sum(team_allowed) + TEAM_PRIOR_GAMES * league_shots) / (len(team_allowed) + TEAM_PRIOR_GAMES)
    offense = (sum(opponent_for) + TEAM_PRIOR_GAMES * league_shots) / (len(opponent_for) + TEAM_PRIOR_GAMES)
    multiplier = (allowed + offense) / (2 * league_shots)
    component = {"game_seconds": 3900, "goalie_seconds": seconds / len(own),
                 "volume_dispersion": DISPERSION, "conditional_save_probability": save_probability}
    return tuple(GoalieDistribution((_read_scenario({**component, "shots_per_minute": rate * factor}),))
                 for factor in (1.0, multiplier))


def count_scores(law, stat, actual, threshold):
    shape, p = law._marginal_parameters(stat)
    end = max(256, actual)
    survival = nbinom.sf(np.arange(end)[:, None], shape, p).mean(axis=1)
    # Bound the omitted sum of squared survival probabilities by its
    # largest survival probability times the upper truncated first moment.
    upper_moment = nbinom.mean(shape, p) * nbinom.sf(end - 1, np.array(shape) + 1, p)
    if float(nbinom.sf(end, shape, p).mean() * upper_moment.mean()) > 1e-9:
        raise ArithmeticError("CRPS remainder too large")
    return {"crps": float(np.sum((survival - (np.arange(end) < actual)) ** 2)),
            "log_loss": float(np.log(len(shape)) - logsumexp(nbinom.logpmf(actual, shape, p))),
            "mean": float(nbinom.mean(shape, p).mean()),
            "tail_probability": law.probabilities(stat, threshold - .5).over}


def replay(games):
    pairs = []
    denied = defaultdict(int)
    for day, game, target_teams, actuals in games:
        prior_teams, prior_goalies, previous = defaultdict(list), defaultdict(list), []
        for prior_day, _, totals, starters in games:
            if prior_day >= day:
                break
            home, away = totals
            prior_teams[home].append((totals[home], totals[away]))
            prior_teams[away].append((totals[away], totals[home]))
            for start in starters:
                prior_goalies[start.player].append(start)
                previous.append(start)
        predicted = {}
        if previous:
            league_shots = mean(sf for history in prior_teams.values() for sf, _ in history)
            league_rate = 60 * sum(x.shots for x in previous) / sum(x.seconds for x in previous)
            # Construct eligible goalies from prior starts, independently of who started today.
            for player, own in prior_goalies.items():
                team = own[-1].team
                if team not in target_teams:
                    continue
                opponent, = set(target_teams) - {team}
                home_hist, away_hist = prior_teams[team][-10:], prior_teams[opponent][-10:]
                if len(home_hist) >= 2 and len(away_hist) >= 2:
                    predicted[(player, team)] = predict(own[-10:], [sa for _, sa in home_hist],
                        [sf for sf, _ in away_hist], league_shots, league_rate)
        for goalie in actuals:
            laws = predicted.get((goalie.player, goalie.team))
            if laws is None:
                reason = ("no_prior_starts" if not prior_goalies.get(goalie.player) else
                          "prior_team_mismatch" if prior_goalies[goalie.player][-1].team != goalie.team else
                          "thin_team_or_opponent_history")
                denied[reason] += 1
                continue
            pairs.append((game, day, goalie, laws))
    return summarize(pairs, denied, len(games))


def summarize(pairs, denied, available_games):
    result = {"rule": RULE, "source_git_sha": SOURCE, "scope": "retrospective_known_starters_earlier_dates",
              "available_games": available_games, "paired_starts": len(pairs),
              "paired_games": len({row[0] for row in pairs}), "paired_dates": len({row[1] for row in pairs}),
              "excluded_starts": dict(denied)}
    if not pairs:
        return result
    for stat, attribute, threshold in (("shots_faced", "shots", 30), ("saves", "saves", 25)):
        bucket = {"tail_threshold_inclusive": threshold, "models": {}}
        actuals = [getattr(goalie, attribute) for _, _, goalie, _ in pairs]
        bucket.update(observed_mean=mean(actuals), observed_tail_rate=mean(y >= threshold for y in actuals))
        for i, model in enumerate(("starter_history", "matchup")):
            scores = [count_scores(row[3][i], stat, y, threshold) for row, y in zip(pairs, actuals)]
            bucket["models"][model] = {k: mean(s[k] for s in scores) for k in scores[0]}
        control, challenger = (bucket["models"][key] for key in ("starter_history", "matchup"))
        bucket["matchup_minus_control"] = {key: challenger[key] - control[key] for key in ("crps", "log_loss")}
        result[stat] = bucket
    return result


if __name__ == "__main__":
    print(json.dumps(replay(archived_games()), sort_keys=True, indent=2, allow_nan=False))
