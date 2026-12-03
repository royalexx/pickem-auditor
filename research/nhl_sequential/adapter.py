"""NHL-only reconstructed sequential inputs and frozen skater laws."""
from collections import Counter, defaultdict, deque
from datetime import date, datetime, time, timedelta
import gzip
import hashlib
import json
from zoneinfo import ZoneInfo

from research.nhl_blocks_phase7.controls import controlled_predict
from research.nhl_blocks_phase7.replay import Appearance
from research.nhl_hits_phase7.replay import Appearance as HitAppearance, forecast as hits_forecast
from research.nhl_frozen_count.forecast import empirical, nb, SOG, BLOCKS
from research.nhl_sog_tail.model import forecast as sog_forecast, TAIL_WEIGHT
from v2.nhl_sog_exposure_shadow import MIN_PEERS, MIN_PEER_GAMES, MAX_RATE_GAMES, MIN_PLAYER_GAMES

TORONTO = ZoneInfo("America/Toronto")
SOURCE = "97a8bb566826afe5a3e5a7b8c632043d8a1dca24"
STATS = {SOG: "shots_on_goal", BLOCKS: "blocked_shots", "hits": "hits", "saves": "saves"}


def midnight(day):
    return datetime.combine(day, time.min, TORONTO)


def released_at(day):
    # No native settlement clock. Allow one complete next Toronto calendar day.
    return midnight(day + timedelta(days=2))


def read_season(root, season):
    fixtures, outcomes, inventory = defaultdict(set), defaultdict(lambda: defaultdict(dict)), {}
    for stat, folder in STATS.items():
        path = root / folder / f"{season}.jsonl.gz"
        if not path.is_file():
            continue
        raw = path.read_bytes()
        events, days = set(), set()
        count = 0
        for line in gzip.decompress(raw).splitlines():
            row = json.loads(line)
            day, gid = date.fromisoformat(row["game_date"]), row["game_id"]
            player, team, opponent, role = (row[k] for k in ("player_id", "team", "opponent", "position"))
            y, toi = row["value"], row["workload"]
            if (row["stat"] != stat or row["sport"] != "NHL" or row["season"] != str(season)
                    or gid[:6] != f"{season}02" or row["workload_unit"] != "minutes"
                    or not 0 < toi <= 65 or type(y) is not int or not 0 <= y <= 100):
                raise ValueError("Invalid NHL warehouse row")
            days.add(day)
            events.add(gid)
            count += 1
            fixtures[day, gid].add((team, opponent))
            if stat == "saves":
                continue
            host = outcomes[day, gid][stat]
            if role not in ("F", "D") or player in host:
                raise ValueError("Invalid skater role or duplicate appearance")
            host[player] = Appearance(team, opponent, role, player, toi, y, row["source_sha256"])
        inventory[stat] = {"rows": count, "games": len(events), "dates": len(days),
                           "first": str(min(days)), "last": str(max(days)),
                           "sha256": hashlib.sha256(raw).hexdigest()}
    if any(len(pairs) != 2 or any((b, a) not in pairs or a == b for a, b in pairs) for pairs in fixtures.values()):
        raise ValueError("Inconsistent fixture metadata")
    if len(fixtures) != len({gid for _, gid in fixtures}):
        raise ValueError("Duplicate fixture date")
    schedule = {key: dict(sorted(teams)) for key, teams in fixtures.items()}
    return schedule, outcomes, inventory


class NHLState:
    def __init__(self):
        self.history = defaultdict(dict)
        self.roles = defaultdict(Counter)
        self.block_person = defaultdict(Counter)
        self.teams = defaultdict(lambda: deque(maxlen=10))
        self.league = Counter()
        self.latest_release = None

    def update(self, day, outcomes, as_of):
        release = released_at(day)
        if release > as_of or (self.latest_release is not None and release <= self.latest_release):
            raise ValueError("Out-of-order or unavailable NHL update")
        self.latest_release = release
        for stats in outcomes:
            for stat, rows in stats.items():
                for player, row in rows.items():
                    history = self.history[stat].setdefault(player, deque(maxlen=max(8, MAX_RATE_GAMES)))
                    history.append((day, row))
                    self.roles[stat, row.role].update(games=1, hits=row.count, minutes=row.toi)
                    if stat == BLOCKS:
                        self.block_person[player, row.role].update(hits=row.count, minutes=row.toi)
            blocks, shots = stats.get(BLOCKS, {}), stats.get(SOG, {})
            if not blocks or blocks.keys() != shots.keys():
                continue
            if any((row.team, row.opponent, row.role, row.toi, row.source) !=
                   (shots[p].team, shots[p].opponent, shots[p].role, shots[p].toi, shots[p].source)
                   for p, row in blocks.items()):
                raise ValueError("NHL block opportunity source mismatch")
            totals, sog = Counter(), Counter()
            for player, row in blocks.items():
                totals[row.team] += row.count
                sog[row.team] += shots[player].count
            for team, opponent in {(r.team, r.opponent) for r in blocks.values()}:
                pressure = sog[team] + totals[opponent]
                self.teams[team].append((totals[team], pressure))
                self.league.update(teams=1, blocks=totals[team], pressure=pressure)

    def sog_peers(self):
        by_role = defaultdict(Counter)
        own = {}
        for player, history in self.history[SOG].items():
            role = history[-1][1].role
            rows = list(history)[-MAX_RATE_GAMES:]
            values = Counter(players=1, games=len(rows), count=sum(r.count for _, r in rows),
                             short=sum(r.toi < .25 for _, r in rows))
            own[player] = values
            by_role[role].update(values)
        return by_role, own

    def predict(self, day, fixtures):
        """Only fixture IDs and teams enter this boundary, never target rows."""
        if self.latest_release is not None and self.latest_release > midnight(day):
            raise ValueError("Future state at NHL forecast")
        pools, personal = self.sog_peers()
        for gid, opponents in fixtures:
            for stat in (SOG, BLOCKS, "hits"):
                for player, history in self.history[stat].items():
                    last, row = history[-1]
                    if row.team not in opponents or (day - last).days > 21:
                        continue
                    recent = list(history)[-8:]
                    matched = [r for _, r in recent if (r.team, r.role) == (row.team, row.role)]
                    law = None
                    if stat == SOG:
                        peers = pools[row.role]
                        own = personal[player]
                        counts = Counter(r.count for when, r in recent if r.team == row.team and (day - when).days <= 60)
                        if (counts.total() >= MIN_PLAYER_GAMES
                                and peers["players"] - 1 >= MIN_PEERS
                                and peers["games"] - own["games"] >= MIN_PEER_GAMES
                                and peers["short"] == 0 and peers["count"] > own["count"]):
                            mixture = sog_forecast(dict(histogram=sorted(counts.items()), sample_size=counts.total(),
                                                        stat=SOG, status="FORECAST", conditioning="played_with_explicit_stat",
                                                        participation_probability=None))
                            shape, rate = mixture.parameters
                            baseline = empirical(mixture.histogram, mixture.sample_size)
                            law = {"empirical": baseline, "90_10": {"family": "mixture", "weights": [1-TAIL_WEIGHT, TAIL_WEIGHT],
                                    "components": [baseline, nb(shape, rate/(rate+1))]}}
                    elif stat == BLOCKS and len(matched) >= 5:
                        team, opponent = self.teams.get(row.team, ()), self.teams.get(opponents[row.team], ())
                        roles, own = self.roles[stat, row.role], self.block_person[player, row.role]
                        if min(len(team), len(opponent)) >= 5 and roles["hits"] > own["hits"] and roles["minutes"] > own["minutes"]:
                            peer = (roles["hits"] - own["hits"]) / (roles["minutes"] - own["minutes"])
                            control = controlled_predict(matched, peer, [n for n, _ in team], [n for _, n in opponent],
                                                         self.league["blocks"]/self.league["teams"],
                                                         self.league["pressure"]/self.league["teams"])
                            law = {"empirical": empirical(sorted(Counter(control.full.counts).items()), len(matched)),
                                   "gamma_poisson": nb(control.full.shape, control.full.probability),
                                   "same_mean_poisson": {"family": "poisson", "mean": control.common_mean},
                                   "opponent_neutral": nb(control.neutral.shape, control.neutral.probability)}
                    elif stat == "hits" and len(matched) >= 5:
                        baseline, challenger = hits_forecast(
                            [HitAppearance(r.team, r.opponent, r.role, r.count, r.toi) for r in matched],
                            self.roles[stat, row.role])
                        law = {"position": nb(baseline.shape, baseline.probabilities[0]),
                               "prior_toi_no_go": {"family": "mixture", "weights": [1/len(matched)]*len(matched),
                                    "components": [nb(challenger.shape, p) for p in challenger.probabilities]}}
                    yield {"event_id": gid, "player_id": player, "team": row.team, "stat": stat, "laws": law,
                           "status": "FORECAST" if law else "ABSTAIN", "reason": None if law else "THIN_ELIGIBLE_HISTORY",
                           "conditioning": "played_with_explicit_stat", "confidence": None,
                           "confidence_reason": "NO_AUTHENTIC_AS_OF_LINE_OR_SIDE"}

    def snapshot(self):
        """Plain JSON-compatible state for the common runner."""
        return {
            "history": {stat: {pid: [(str(day), vars(row)) for day, row in rows]
                               for pid, rows in players.items()} for stat, players in self.history.items()},
            "roles": [[stat, role, values] for (stat, role), values in sorted(self.roles.items())],
            "block_person": [[pid, role, values] for (pid, role), values in sorted(self.block_person.items())],
            "teams": {team: list(values) for team, values in self.teams.items()},
            "league": self.league,
            "latest_release": self.latest_release.isoformat() if self.latest_release else None,
        }

    @classmethod
    def restore(cls, snapshot):
        state = cls()
        for stat, players in snapshot["history"].items():
            state.history[stat] = {
                pid: deque(((date.fromisoformat(day), Appearance(**row)) for day, row in rows),
                           maxlen=max(8, MAX_RATE_GAMES))
                for pid, rows in players.items()
            }
        for stat, role, values in snapshot["roles"]:
            state.roles[stat, role].update(values)
        for pid, role, values in snapshot["block_person"]:
            state.block_person[pid, role].update(values)
        for team, values in snapshot["teams"].items():
            state.teams[team].extend(tuple(value) for value in values)
        state.league.update(snapshot["league"])
        if snapshot["latest_release"]:
            state.latest_release = datetime.fromisoformat(snapshot["latest_release"])
        return state
