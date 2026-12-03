"""Independent read-only checks of the frozen Phase 7 WS2 minutes receipt."""

from collections import Counter, defaultdict
import csv
from datetime import date
from decimal import Decimal
import gzip
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import unittest


RESULTS = Path(__file__).resolve().parents[1] / "research/nba_ws2/results"
ARCHIVE_SHA256 = "0bec8ff5b547e1feead4428c501790bd74e81db7f241cdb9691a1be9e9264541"
REPORT_SHA256 = "0c35d53a1c7b82477b3cb47e15153ec64ecc5dd4894a27ba04e64e1c266d4a2d"
MODELS = ("M0", "M1", "M2")
PLAYED_POPULATION_SHA256 = "c129a51b37fe3ef2eb4771ab02a9897342fd90eb80ed3bb510fce06412b30f6d"
PLAYED_POPULATION = os.environ.get("NBA_WS2_PLAYED_POPULATION")
FRANCHISES = frozenset(
    "ATL BOS BKN CHA CHI CLE DAL DEN DET GS HOU IND LAC LAL MEM MIA MIL MIN NO NY "
    "OKC ORL PHI PHX POR SAC SA TOR UTAH WSH".split()
)


class FrozenMinutesAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        archive = RESULTS / "matched_predictions.csv.gz"
        report_bytes = (RESULTS / "report.json").read_bytes()
        cls.hashes = (sha256(archive.read_bytes()).hexdigest(),
                      sha256(report_bytes).hexdigest())
        cls.report = json.loads(report_bytes)
        with gzip.open(archive, "rt", newline="") as source:
            cls.rows = list(csv.DictReader(source))

    def test_frozen_heldout_game_and_appearance_denominators(self):
        self.assertEqual(self.hashes, (ARCHIVE_SHA256, REPORT_SHA256))
        games = {}
        appearances = set()
        train_end, start, end = (date.fromisoformat(self.report[field])
                                 for field in ("train_end", "test_start", "test_end"))
        self.assertLess(train_end, start)
        for row in self.rows:
            day = date.fromisoformat(row["game_date"])
            previous = date.fromisoformat(row["last_observation_date"])
            self.assertTrue(start <= day <= end, row["game_id"])
            self.assertLess(previous, day, row["game_id"])
            self.assertEqual(games.setdefault(row["game_id"], day), day)
            appearance = (row["game_id"], row["player_id"])
            self.assertNotIn(appearance, appearances)
            appearances.add(appearance)
        self.assertEqual((len(appearances), len(games), len(set(games.values()))),
                         (25_641, 1_231, 164))

    def test_rebuild_coverage_from_archived_interval_endpoints(self):
        overall = {model: Counter() for model in MODELS}
        low_minutes = {model: Counter() for model in MODELS}
        for row in self.rows:
            actual = float(row["workload"])
            self.assertTrue(isfinite(actual) and actual > 0)
            for model in MODELS:
                lower = float(row[f"{model}_q05"])
                upper = float(row[f"{model}_q95"])
                self.assertTrue(isfinite(lower) and isfinite(upper) and 0 <= lower <= upper)
                region = "below" if actual < lower else "above" if actual > upper else "inside"
                self.assertEqual(int(region == "inside"), float(row[f"{model}_cover90"]))
                overall[model][region] += 1
                if actual <= 5:
                    low_minutes[model][region] += 1

        self.assertEqual({model: counts["inside"] for model, counts in overall.items()},
                         {"M0": 23_226, "M1": 22_812, "M2": 22_868})
        self.assertEqual(low_minutes, {
            "M0": Counter(inside=1739, below=397, above=18),
            "M1": Counter(inside=1665, below=489),
            "M2": Counter(inside=1558, below=586, above=10),
        })

    @unittest.skipUnless(PLAYED_POPULATION, "NBA_WS2_PLAYED_POPULATION archive is required")
    def test_inferred_overtime_coverage_from_full_played_population(self):
        source = Path(PLAYED_POPULATION)
        self.assertEqual(sha256(source.read_bytes()).hexdigest(), PLAYED_POPULATION_SHA256)
        self.assertEqual(self.hashes[0], ARCHIVE_SHA256)
        appearances = {}
        team_minutes = defaultdict(Counter)
        excluded = 0
        with gzip.open(source, "rt") as stream:
            for line in stream:
                observed = json.loads(line, parse_float=Decimal)
                self.assertEqual((observed["sport"], observed["season"], observed["stat"],
                                  observed["workload_unit"]), ("NBA", "2025", "points", "minutes"))
                team = observed["team"]
                if not {team, observed["opponent"]} <= FRANCHISES:
                    excluded += 1
                    continue
                game = observed["game_id"]
                identity = (game, observed["player_id"])
                minutes = Decimal(observed["workload"])
                self.assertGreater(minutes, 0)
                self.assertNotIn(identity, appearances)
                appearances[identity] = (team, observed["game_date"], minutes)
                team_minutes[game][team] += minutes
        self.assertEqual((len(appearances), excluded), (26_231, 44))

        # Sensitivity uses both teams and the archived training-time balance
        # tolerance. Published evaluation used a one-team threshold instead.
        overtime = {}
        for game, teams in team_minutes.items():
            self.assertEqual(len(teams), 2, game)
            periods = {max(0, round((minutes - 240) / 25)) for minutes in teams.values()}
            self.assertEqual(len(periods), 1, game)
            periods, = periods
            self.assertTrue(all(abs(minutes - (240 + 25 * periods)) <= 6
                                for minutes in teams.values()), game)
            overtime[game] = periods
        self.assertEqual(Counter(overtime.values()), {0: 1171, 1: 56, 2: 4})

        covered = {model: Counter() for model in MODELS}
        games, dates = set(), set()
        count = 0
        for row in self.rows:
            game, team, day = (row[k] for k in ("game_id", "team", "game_date"))
            actual = Decimal(row["workload"])
            self.assertEqual(appearances[(game, row["player_id"])], (team, day, actual))
            inferred = team_minutes[game][team] >= Decimal("257.5")
            self.assertEqual(inferred, overtime[game] > 0, game)
            if not inferred:
                continue
            count += 1
            games.add(game)
            dates.add(day)
            for model in MODELS:
                lower = Decimal(row[f"{model}_q05"])
                upper = Decimal(row[f"{model}_q95"])
                region = "below" if actual < lower else "above" if actual > upper else "inside"
                covered[model][region] += 1
        self.assertEqual((count, len(games), len(dates)), (1129, 60, 52))
        self.assertEqual(covered, {
            "M0": Counter(inside=870, below=47, above=212),
            "M1": Counter(inside=767, below=43, above=319),
            "M2": Counter(inside=768, below=51, above=310),
        })
