"""Conservation and pregame-candidate controls for the research allocation."""

import unittest

import numpy as np

from research.nba_ws2.normalized_rebound_pool import allocate_shares, replay, sample_game
from test_nba_ws2_prior_rebound_pool import game


class NormalizedReboundsTests(unittest.TestCase):
    def test_rescale_only_above_cap_and_conserve_each_draw(self):
        low, others = allocate_shares({"a": .25, "b": .5})
        self.assertEqual(low, {"a": .25, "b": .5})
        self.assertEqual(others, .25)
        self.assertEqual(allocate_shares({}), ({}, 1.))

        raw = {"a": .8, "b": .4}
        named, others = allocate_shares(raw)
        self.assertAlmostEqual(named["a"] / named["b"], 2)
        self.assertAlmostEqual(others, .05)
        rng = np.random.default_rng(12)
        for _ in range(200):
            pool, allocated, unassigned = sample_game(((0, 70, 115), raw, named, others), rng)
            self.assertEqual(sum(allocated.values()) + unassigned, pool)
            self.assertTrue(all(0 <= count <= pool for count in [*allocated.values(), unassigned]))

    def test_new_target_player_stays_outside_and_missing_prior_name_retained(self):
        rows = [row for day in range(1, 6)
                for row in game(day, str(day), [("BOS", 3), ("ORL", 2)])]
        target = game(6, "target", [("BOS", 3), ("ORL", 2)])
        original, _, _, _ = replay(rows + target)
        replacement = [dict(row, player_id="new-entrant", workload=1, value=17)
                       if row["player_id"] == "BOS-0" else row for row in target]
        matched, ledger, _, _ = replay(rows + replacement)
        self.assertEqual(ledger["named_forecasts"], 10)
        self.assertEqual(ledger["named_without_matched_played_row"], 1)
        self.assertEqual(ledger["target_outside_named_forecasts"], 1)
        self.assertEqual(matched, [row for row in original if row[3] != "BOS-0"])
