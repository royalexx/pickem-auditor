"""Original NBA P5 pairing checks using frozen synthetic receipts."""

from copy import deepcopy
import unittest

from research.p5_daily.complete_pipelines import (
    fit_chronological_weights,
    matched_pipeline_rows,
    mix_complete_pipelines,
)
from research.p5_daily.scoring import ScoreError


NAMES = ("S_ONLY", "S_PLUS_O")
EARLY = "2025-01-03T04:00:00Z"
LATE = "2025-01-04T04:00:00Z"


def receipt(pipeline_id, available_at):
    return {
        "sport": "NBA",
        "event_id": "fixture",
        "player_id": "123",
        "stat_key": "points",
        "period": "full",
        "pipeline_id": pipeline_id,
        "training_cutoff_at": "2025-01-01T22:00:00Z",
        "input_freeze_at": "2025-01-02T22:00:00Z",
        "forecast_at": "2025-01-02T22:00:00Z",
        "event_start_at": "2025-01-03T01:00:00Z",
        "official_available_at": available_at,
        "original_verified": True,
        "outcome_verified": True,
        "actual": 1,
        "distribution": {"kind": "discrete", "masses": [[1, 1.0]]},
    }


class CompletePipelinePairingTests(unittest.TestCase):
    def test_conflicting_tip_rejects_pair(self):
        first = receipt(NAMES[0], EARLY)
        second = receipt(NAMES[1], LATE)
        second["event_start_at"] = "2025-01-03T02:00:00Z"

        with self.assertRaisesRegex(ScoreError, "^PIPELINE_EVENT_START_DISAGREEMENT$"):
            matched_pipeline_rows([first, second], NAMES)

    def test_direct_mixture_rejects_conflicting_tip(self):
        first = receipt(NAMES[0], EARLY)
        second = receipt(NAMES[1], LATE)
        second["event_start_at"] = "2025-01-03T02:00:00Z"

        with self.assertRaisesRegex(ScoreError, "^PIPELINE_EVENT_START_DISAGREEMENT$"):
            mix_complete_pipelines(dict(zip(NAMES, [first, second])), dict.fromkeys(NAMES, 0.5))

    def test_pair_enters_cohort_at_last_selected_receipt_without_rewriting_inputs(self):
        rows = [receipt(NAMES[0], EARLY), receipt(NAMES[1], LATE),
                receipt("S_O_J", "2025-01-05T04:00:00Z")]
        rows[1]["event_start_at"] = "2025-01-03T01:00:00+00:00"
        original = deepcopy(rows)
        self.assertEqual(len(matched_pipeline_rows(rows, NAMES)), 1)

        for policy in ("W2", "W3"):
            for cutoff, eligible in (("2025-01-04T03:59:59.999999Z", 0), (LATE, 1)):
                with self.subTest(policy=policy, cutoff=cutoff):
                    result = fit_chronological_weights(
                        list(reversed(rows)), policy=policy, cutoff_at=cutoff,
                        names=NAMES, min_dates=2, min_games=2,
                    )
                    self.assertEqual(result["status"], "INSUFFICIENT_CHRONOLOGICAL_EVIDENCE")
                    self.assertEqual((result["n_dates"], result["n_games"]), (eligible, eligible))
        self.assertEqual(rows, original)
