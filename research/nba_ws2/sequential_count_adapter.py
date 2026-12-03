"""NBA played-conditional count laws for chronological shadow evaluation."""

from collections import defaultdict, deque
from datetime import date, timedelta
from itertools import groupby
from statistics import mean, pvariance

from .normalized_rebound_pool import plan_game
from .offline_forecast import mixture, poisson
from .paired_points import rate_parameters
from .points_pairing_attribution import controls
from .prior_assist_pool import count_parameters
from .role_rebound_allocation import role_shares

STATS = ("assists", "rebounds", "points")


def available_day(game_day):
    """Fixed reconstructed eligibility at Toronto midnight, two dates later."""
    return date.fromisoformat(game_day) + timedelta(days=2)


class CountHistory:
    """Bounded rolling sufficient state for one NBA count estimand."""

    def __init__(self, stat):
        if stat not in STATS:
            raise ValueError("unsupported NBA count stat")
        self.stat = stat
        self.players = defaultdict(lambda: deque(maxlen=5))
        self.pools = defaultdict(lambda: deque(maxlen=5))
        self.latest = {}
        self.rosters = {}

    def update(self, rows):
        """Update from one previously settled game in chronological order."""
        sides = defaultdict(list)
        for row in rows:
            team, player = row["team"], row["player_id"]
            sides[team].append(row)
            self.latest[player] = (team, row["game_date"])
        if self.stat != "points" and (len(sides) != 2 or min(map(len, sides.values())) < 5):
            return
        combined = sum(row["value"] for row in rows)
        for team, members in sides.items():
            total = combined if self.stat == "rebounds" else sum(row["value"] for row in members)
            self.rosters[team] = tuple(sorted(row["player_id"] for row in members))
            self.pools[team].append(total)
            for row in members:
                history = (row["value"], row["workload"])
                self.players[team, row["player_id"]].append(
                    history if self.stat == "points" else (*history, total)
                )

    def predict(self, teams, cutoff):
        """Use matchup and prior state only. Keep all named abstentions."""
        teams = tuple(sorted(teams))
        allocation = None
        if self.stat == "rebounds":
            rosters = {team: self.rosters.get(team, ()) for team in teams}
            allocation = plan_game(teams, rosters, self.players, self.pools)
        adjusted, named = {}, {}
        if allocation:
            rates, _, named, residual = allocation
            adjusted, _ = role_shares(named, self.players)
            allocation = {"pool": mixture(rates), "named": sorted(
                (team, player, share, adjusted[team, player])
                for (team, player), share in named.items()
            ), "unassigned_share": residual}
        records = []
        for team in teams:
            opponent, = (other for other in teams if other != team)
            for player, latest in sorted(self.latest.items()):
                if latest[0] != team or date.fromisoformat(latest[1]) < cutoff - timedelta(days=60):
                    continue
                history = self.players.get((team, player), ())
                pools = tuple(self.pools.get(team, ()))
                if self.stat == "rebounds":
                    pools += tuple(self.pools.get(opponent, ()))
                laws = {}
                if len(history) == 5:
                    if self.stat == "points":
                        laws = points_laws(history)
                    elif len(pools) == (5 if self.stat == "assists" else 10):
                        baseline, share, rates = count_parameters(history, pools)
                        components = tuple(share * rate for rate in rates)
                        laws = {"workload_poisson": poisson(baseline), "prior_pool": mixture(components),
                                "same_mean_poisson": poisson(mean(components))}
                        if (team, player) in adjusted:
                            normalized = named[team, player]
                            laws["normalized_pool"] = mixture(tuple(normalized * rate for rate in rates))
                            laws["role_adjusted_pool"] = mixture(
                                tuple(adjusted[team, player] * rate for rate in rates)
                            )
                if laws:
                    records.append({"player_id": player, "team": team, "laws": laws})
                else:
                    records.append({"player_id": player, "team": team, "laws": {},
                                    "abstention": "insufficient_eligible_history"})
        return records, allocation


def points_laws(history):
    baseline, paired = rate_parameters(history)
    extra = pvariance(paired)
    nb = ({"family": "negative_binomial", "shape": baseline ** 2 / extra,
           "probability": baseline / (baseline + extra)} if extra else poisson(baseline))
    _, _, crossed, _, _, _ = controls(history)
    laws = {"recent_mean_poisson": poisson(baseline), "prior_paired": mixture(paired),
            "matched_moment_nb": nb}
    if crossed is not None:
        laws["crossed_moment_control"] = mixture(crossed.tolist())
    return laws


def game_batches(rows):
    """Return stable schedule keys and isolated completed-game payloads."""
    key = lambda row: (row["game_date"], row["game_id"])
    for (day, game), batch in groupby(sorted(rows, key=key), key=key):
        members = sorted(batch, key=lambda row: (row["team"], row["player_id"]))
        sides = {(row["team"], row["opponent"]) for row in members}
        teams = tuple(sorted({team for pair in sides for team in pair}))
        if len(teams) != 2 or any(team == other for team, other in sides):
            raise ValueError("inconsistent NBA matchup")
        yield day, game, teams, members
