"""Two-sided, prior-only rebound pool controls."""

from copy import deepcopy
import unittest

from research.nba_ws2.prior_assist_pool import replay, score_model
import numpy as np
from scipy.stats import poisson


def game(day, game_id, teams):
    return [dict(sport="NBA", stat="rebounds", game_id=game_id, game_date=f"2024-11-{day:02}",
                 team=team, opponent=teams[1 - side][0], player_id=f"{team}-{player}",
                 season="2025", value=count, workload=24)
            for side, (team, count) in enumerate(teams) for player in range(5)]


class ReboundPoolTests(unittest.TestCase):
    def test_both_sides_share_prior_two_team_game_pool(self):
        rows = []
        for day in range(1, 6):
            rows += game(day, f"a{day}", [("BOS", 2), ("NY", 3)])
            rows += game(day, f"b{day}", [("ORL", 4), ("MIA", 3)])
        rows += game(6, "target", [("BOS", 8), ("ORL", 8)])
        before, excluded = replay(rows, stat="rebounds")
        self.assertEqual(excluded["insufficient_prior_history"], 100)
        self.assertEqual(len(before), 10)
        for row in before:
            self.assertEqual(sorted(row[-1]), [25] * 5 + [35] * 5)
        self.assertAlmostEqual(before[0][-2], (10.5 / 126))
        self.assertAlmostEqual(before[-1][-2], (20.5 / 176))

        changed = deepcopy(rows)
        for row in changed:
            if row["game_id"] == "target":
                row.update(value=15, workload=5)
        after, _ = replay(changed, stat="rebounds")
        self.assertEqual([r[3:] for r in before], [r[3:] for r in after])

    def test_rebound_tail_uses_preregistered_threshold(self):
        actual = np.array([12])
        rates = np.array([[5., 8.]])
        scored = score_model(rates, actual, tail_threshold=12)
        self.assertAlmostEqual(scored[0, 6], poisson.sf(11, rates).mean())
        self.assertAlmostEqual(scored[0, 7], (1 - scored[0, 6]) ** 2)
