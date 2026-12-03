"""Run the pinned October archive proxy replay locally without provider calls."""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import json
from statistics import mean
import subprocess
from zoneinfo import ZoneInfo

from .model import MODEL, forecast

SOURCE = "56b6cb9b33d257b34130f2238d2d610fde137c6f"
PROTOCOL = "2e8e4528a8187eb189f2f6ce3796a62074846a3d"
DIRECTORY = "data/nhl/games/"


def git(*args):
    return subprocess.check_output(["git", *args], text=True)


def archive():
    current_paths = set(git("ls-tree", "-r", "--name-only", SOURCE, "--", DIRECTORY).splitlines())
    added = {}
    commit = available = None
    for line in git("log", "--reverse", "--diff-filter=A", "--name-only",
                    "--format=@%H %cI", SOURCE, "--", DIRECTORY).splitlines():
        if line.startswith("@"):
            commit, timestamp = line[1:].split()
            available = datetime.fromisoformat(timestamp)
        elif line in current_paths:
            added.setdefault(line, (commit, available))
    if current_paths != set(added):
        raise ValueError("Incomplete pinned archive")
    games = []
    for path, (commit, available) in sorted(added.items()):
        game = json.loads(git("show", f"{commit}:{path}"))
        day = date.fromisoformat(game["game_date"])
        if game["state"] not in ("FINAL", "OFF") or not date(2026, 10, 25) <= day <= date(2026, 10, 31):
            raise ValueError("Out-of-scope box score")
        teams = {game["home_team"], game["away_team"]}
        players = {}
        for row in game["players"]:
            if row["position"] not in ("forwards", "defense"):
                continue
            value, toi = (row["source_stats"].get(k) for k in ("sog", "toi"))
            if type(value) is not int or value < 0 or not isinstance(toi, str):
                continue
            parts = toi.split(":")
            if len(parts) != 2 or not all(part.isdigit() for part in parts):
                raise ValueError("Invalid official skater TOI")
            minutes, seconds = map(int, parts)
            if seconds >= 60:
                raise ValueError("Invalid official skater TOI")
            if minutes * 60 + seconds == 0:
                continue
            player, team = str(row["player_id"]), row["team"]
            if player in players or team not in teams:
                raise ValueError("Duplicate player or mismatched team")
            players[player] = (team, value)
        games.append((day, str(game["game_id"]), available, teams, players))
    if len({game[1] for game in games}) != len(games):
        raise ValueError("Duplicate archived game")
    return sorted(games, key=lambda game: game[:2])


def report(games):
    scored, missing, thin, played_without_pair = [], 0, 0, 0
    game_dates, scored_games = set(), set()
    for day, event, _, teams, actuals in games:
        cutoff = datetime.combine(day, datetime.min.time(), ZoneInfo("America/Toronto"))
        histories = defaultdict(list)
        for prior_day, _, available, _, rows in games:
            if day - timedelta(days=60) <= prior_day < day and available < cutoff:
                for player, record in rows.items():
                    histories[player].append(record)
        predictions = {}
        for player, history in histories.items():
            team = history[-1][0]
            if team not in teams:
                continue
            counts = Counter(value for row_team, value in history[-8:] if team == row_team)
            n = counts.total()
            if n < 4:
                thin += 1
                continue
            law = forecast({"status": "FORECAST", "stat": "shots on goal", "sample_size": n,
                            "conditioning": "played_with_explicit_stat", "participation_probability": None,
                            "histogram": sorted(counts.items())})
            predictions[player] = (team, law)
        for player, (team, law) in predictions.items():
            observed = actuals.get(player)
            if observed is None or observed[0] != team:
                missing += 1
                continue
            _, value = observed
            scored.append((value, law.score(value), law.probabilities()))
            scored_games.add(event)
            game_dates.add(day)
        played_without_pair += sum(player not in predictions or predictions[player][0] != team
                                   for player, (team, _) in actuals.items())

    result = {"model": MODEL, "source_git_sha": SOURCE, "prespecified_git_sha": PROTOCOL,
              "cohort": "retrospective_archive_clock_proxy_not_original_forecasts",
              "available_games": len(games), "available_dates": len({row[0] for row in games}),
              "paired_player_games": len(scored), "paired_games": len(scored_games),
              "paired_dates": len(game_dates), "eligible_unresolved": missing,
              "thin_history_attempts": thin, "played_rows_without_eligible_pair": played_without_pair}
    if not scored:
        return result
    result["observed_rates"] = {"zero": mean(value == 0 for value, _, _ in scored),
                                "five_plus": mean(value >= 5 for value, _, _ in scored)}
    paired_finite = [score for _, score, _ in scored if not score["empirical"]["infinite_log_loss"]]
    result["common_finite_log_loss_pairs"] = len(paired_finite)
    for model in ("empirical", "challenger"):
        infinite = sum(score[model]["infinite_log_loss"] for _, score, _ in scored)
        result[model] = {
            "mean_crps": mean(score[model]["crps"] for _, score, _ in scored),
            "infinite_log_loss_count": infinite,
            "mean_log_loss": "infinite" if infinite else mean(score[model]["log_loss"] for _, score, _ in scored),
            "mean_log_loss_common_finite_pairs": (mean(score[model]["log_loss"] for score in paired_finite)
                                                  if paired_finite else None),
            "mean_predicted_zero": mean(prob[model]["zero"] for _, _, prob in scored),
            "mean_predicted_five_plus": mean(prob[model]["five_plus"] for _, _, prob in scored),
        }
    return result


if __name__ == "__main__":
    print(json.dumps(report(archive()), sort_keys=True, indent=2, allow_nan=False))
