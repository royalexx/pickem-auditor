"""Synthetic historical acceptance checks for the December 1 replacement baseline."""

from collections import Counter, defaultdict
from datetime import timedelta
import json
import unittest

from v2 import freeze_pipeline as baseline
from v2 import freeze_sources as official
from v2.evaluation import _cluster_interval, crps_ensemble


class HistoricalFixtures:
    tip = baseline.instant("2026-11-16T01:00:00Z")
    day = "2026-11-15"
    players = ("101", "102", "103")

    def event(self, index, start):
        return {"id": str(self.event_prefix + index), "start": baseline.stamp(start),
                "home": self.home, "away": self.away, "status": self.scheduled}

    def final(self, event, stats, available_at):
        raw = json.dumps(self.final_body(event, stats), sort_keys=True).encode()
        receipt = official.source(official.box_url(self.sport, event["id"]), raw, available_at)
        return official.final_rows(self.sport, event, receipt)

    def inputs(self, *, archive_at_boundary=True):
        target = self.event(50, self.tip)
        plan, = baseline.plans(self.day, self.sport, [target], {}, self.tip - timedelta(days=1))
        cutoff = baseline.instant(plan["opens_at"])
        history = []
        for index, value in enumerate((0, 2, 4, 2)):
            start = self.tip - timedelta(days=4 - index)
            event = self.event(index, start)
            available_at = cutoff if index == 3 and archive_at_boundary else start + timedelta(hours=3)
            history.append(self.final(event, dict.fromkeys(self.players, value), available_at))
        return target, plan, cutoff, history

    def forecasts(self, target, plan, cutoff, finals):
        parameters = baseline.parameters(finals, cutoff)
        return {row["player"]: row for row in baseline.forecast(target, plan, parameters)
                if row["stat"] == self.stat}

    def test_holdout_and_late_archive_perturbations_do_not_change_frozen_histograms(self):
        target, plan, cutoff, history = self.inputs()
        older_start = cutoff - timedelta(hours=8)
        late_prior = self.event(51, older_start)
        later = self.event(52, self.tip + timedelta(days=1))
        expected = self.forecasts(target, plan, cutoff, history)

        for value in (0, 19):
            canary = {"101": value}
            unavailable = [
                self.final(late_prior, canary, cutoff + timedelta(microseconds=1)),
                self.final(target, canary, self.tip + timedelta(hours=3)),
                self.final(later, canary, self.tip + timedelta(days=1, hours=3)),
            ]
            self.assertEqual(self.forecasts(target, plan, cutoff, unavailable + history), expected)

        for row in expected.values():
            self.assertEqual(row["status"], "FORECAST")
            self.assertEqual(row["histogram"], [[0, 1], [2, 2], [4, 1]])
            self.assertEqual(row["sample_size"], 4)
            self.assertEqual({item["event"] for item in row["history"]},
                             {item["event"]["id"] for item in history})
            self.assertIsNone(row["participation_probability"])
        too_late = baseline.parameters(history, cutoff + timedelta(microseconds=1))
        with self.assertRaisesRegex(ValueError, "prepared after window opening"):
            baseline.forecast(target, plan, too_late)

    def test_paired_crps_and_game_date_units_with_missing_and_out_of_support_actuals(self):
        _, _, cutoff, history = self.inputs(archive_at_boundary=False)
        slates = defaultdict(list)
        for index in range(9):
            # The first two targets share a Toronto slate across UTC midnight.
            offset = timedelta(hours=-2) if index == 0 else timedelta(days=index - 1)
            game = self.event(50 + index, self.tip + offset)
            date = baseline.instant(game["start"]).astimezone(baseline.TORONTO).date().isoformat()
            slates[date].append(game)
        plans = {game["id"]: plan
                 for date, games in slates.items()
                 for plan in baseline.plans(date, self.sport, games, {}, cutoff - timedelta(days=1))
                 for game in plan["events"]}
        self.assertEqual(len({plan["key"] for plan in plans.values()}), 8 if self.sport == "NBA" else 9)

        scored = []
        attempted = Counter()
        for index, game in enumerate(game for games in slates.values() for game in games):
            plan = plans[game["id"]]
            # Keep the reference archive fixed across evaluation origins.
            origin = baseline.instant(plan["opens_at"])
            forecasts = self.forecasts(game, plan, origin, history)
            self.assertEqual(set(forecasts), set(self.players))
            self.assertTrue(all(row["status"] == "FORECAST" for row in forecasts.values()))

            # Read the final after forecasting and use the same played actual for both laws.
            values = {"101": 0, "102": 7 if index % 2 else 2, "103": None}
            if index == 0:
                values["102"] = None  # Unbalanced game/date blocks and an unmatched pair.
            final = self.final(game, values, baseline.instant(game["start"]) + timedelta(hours=3))
            actuals = {(row["player"], row["team"], row["stat"]): row["value"]
                       for row in final["rows"]}
            for player, forecast in forecasts.items():
                attempted["candidate"] += 1
                actual = actuals.get((player, forecast["team"], self.stat))
                if actual is None:
                    attempted["no_explicit_played_stat"] += 1
                    continue
                paths = [value for value, count in forecast["histogram"] for _ in range(count)]
                if actual not in paths:
                    attempted["out_of_support"] += 1
                empirical = crps_ensemble(paths, actual)
                # Test-only comparator uses the last eligible appearance of this same player.
                comparator = crps_ensemble([forecast["history"][-1]["value"]], actual)
                # Independent discrete-CDF reference for the fixture law and a point mass at 2.
                self.assertEqual(empirical, {0: 1.25, 2: 0.25, 7: 4.25}[actual])
                self.assertEqual(comparator, {0: 2.0, 2: 0.0, 7: 5.0}[actual])
                self.assertEqual(crps_ensemble(paths * 25, actual), empirical)
                scored.append((game["id"], plan["day"], empirical - comparator))

        self.assertEqual(attempted, {"candidate": 27, "no_explicit_played_stat": 10,
                                     "out_of_support": 4})
        self.assertEqual(len(scored), 17)
        # Reference quantiles from resampling whole blocks of signed pairs and
        # counting the -3/4 and +1/4 differences in each draw.
        for grouping, units, interval in ((0, 9, [-41 / 60, -13 / 36]),
                                          (1, 8, [-47 / 68, -3 / 8])):
            differences = [(row[grouping], row[2]) for row in scored]
            expected = {"interval": interval, "clusters": units, "status": "descriptive_only"}
            self.assertEqual(_cluster_interval(differences, 77, 100), expected)
            self.assertEqual(_cluster_interval(differences[::-1], 77, 100), expected)


class NBAHistoricalGates(HistoricalFixtures, unittest.TestCase):
    sport, stat = "NBA", "points"
    event_prefix, home, away, scheduled = 401900000, "PHI", "ORL", "STATUS_SCHEDULED"

    def final_body(self, event, stats):
        teams = [{"homeAway": side, "team": {"id": str(index), "abbreviation": event[side]}}
                 for index, side in enumerate(("home", "away"), 1)]
        athletes = []
        for player, value in stats.items():
            athletes.append({"athlete": {"id": player}, "didNotPlay": value is None,
                             "stats": [] if value is None else ["10:00", str(value), "0", "0", "0-0"]})
        return {
            "header": {"competitions": [{"id": event["id"], "date": event["start"],
                                        "status": {"type": {"name": "STATUS_FINAL", "completed": True}},
                                        "competitors": teams}]},
            "boxscore": {"players": [{"team": teams[0]["team"], "statistics": [{
                "labels": ["MIN", "PTS", "REB", "AST", "3PT"], "athletes": athletes,
            }]}]},
        }


class NHLSOGHistoricalGates(HistoricalFixtures, unittest.TestCase):
    sport, stat = "NHL", "shots on goal"
    event_prefix, home, away, scheduled = 2026020000, "TOR", "MTL", "FUT"

    def final_body(self, event, stats):
        skaters = [{"playerId": player, "position": "C", "toi": "00:00" if value is None else "00:03",
                    "sog": 0 if value is None else value}
                   for player, value in stats.items()]
        return {
            "id": int(event["id"]), "startTimeUTC": event["start"], "gameState": "FINAL",
            "homeTeam": {"abbrev": event["home"]}, "awayTeam": {"abbrev": event["away"]},
            "playerByGameStats": {"homeTeam": {"forwards": skaters}},
        }
