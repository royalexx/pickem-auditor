"""Synthetic NBA P5 admission controls with no real scorer access."""

from copy import deepcopy
import unittest

from research.p5_daily.complete_pipelines import matched_pipeline_rows
from research.p5_daily.nba_witness_preflight import FORECAST_FIELDS, audit_pair
from test_p5_nba_complete_pipeline_pairing import EARLY, LATE, receipt
from v2.p0_integrity.contracts import sha256


NAMES = ("S_ONLY", "S_PLUS_O", "S_O_J")


class WitnessPreflightTests(unittest.TestCase):
    def setUp(self):
        self.identity = dict(sport="NBA", event_id="fixture", team_id="BOS",
                             player_id="123", stat_key="points", period="full")
        self.first = dict(self.identity, outcome_id="fixture-final", result_version=1,
                          official_result_available_at=EARLY, official_source_receipt_id="source-1",
                          official_source_sha256="a" * 64, actual_value=1,
                          status="FINAL", participation="PLAYED")
        self.second = dict(self.first, outcome_id="fixture-correction", result_version=2,
                           official_result_available_at=LATE, official_source_receipt_id="source-2",
                           official_source_sha256="b" * 64, status="CORRECTED")
        self.rows = [self.bind(dict(receipt(name, EARLY), team_id="BOS",
                                    g0_manifest_sha256=str(i) * 64,
                                    p0_forecast_sha256=str(i + 3) * 64), self.first)
                     for i, name in enumerate(NAMES, 1)]
        self.packet = dict(scope="SYNTHETIC_UNIT_TEST", identity=self.identity,
                           event_start_at=self.rows[0]["event_start_at"], cutoff_at=EARLY,
                           outcome_chain=[
                               dict(record=self.first, collected_at=EARLY, supersedes_sha256=None),
                               dict(record=self.second, collected_at=LATE,
                                    supersedes_sha256=sha256(self.first)),
                           ], pipelines={row["pipeline_id"]: {
                               "g0_manifest_sha256": row["g0_manifest_sha256"],
                               "p0_forecast_sha256": row["p0_forecast_sha256"],
                               "forecast_fields_sha256": sha256({k: row[k] for k in FORECAST_FIELDS}),
                           } for row in self.rows})

    @staticmethod
    def bind(row, outcome):
        return dict(row, outcome_sha256=sha256(outcome), outcome_id=outcome["outcome_id"],
                    result_version=outcome["result_version"],
                    official_source_receipt_id=outcome["official_source_receipt_id"],
                    official_source_sha256=outcome["official_source_sha256"],
                    official_available_at=outcome["official_result_available_at"])

    def run_audit(self, rows=None, cutoff=EARLY):
        self.packet["cutoff_at"] = cutoff
        return audit_pair(self.rows if rows is None else rows, packet=self.packet,
                          reviewed_packet_sha256=sha256(self.packet), cutoff_at=cutoff)

    def test_missing_or_real_bridge_abstains(self):
        for packet in (None, dict(self.packet, scope="NATIVE_ORIGINAL")):
            self.assertEqual(audit_pair(self.rows, packet=packet, cutoff_at=EARLY),
                             {"status": "ABSTAIN", "reason": "NATIVE_G0_P0_BRIDGE_UNAVAILABLE"})

    def test_same_revision_witnesses_pass_in_synthetic_mode(self):
        before = deepcopy(self.rows)
        self.assertEqual(self.run_audit(), {"status": "SYNTHETIC_WITNESS_PASS",
                                            "outcome_sha256": sha256(self.first)})
        self.assertEqual(self.rows, before)

    def test_mixed_same_count_revisions_abstain_even_when_both_clocks_are_eligible(self):
        self.rows[0] = self.bind(self.rows[0], self.second)
        self.assertEqual(len(matched_pipeline_rows(self.rows, NAMES)), 1)
        self.assertEqual(self.run_audit(cutoff=LATE)["reason"], "OFFICIAL_WITNESS_MISMATCH")

    def test_duplicates_and_missing_pipeline_abstain(self):
        self.assertEqual(self.run_audit(self.rows + self.rows[:1])["reason"], "DUPLICATE_PIPELINE")
        self.assertEqual(self.run_audit(self.rows[:2])["reason"], "INCOMPLETE_PIPELINE_SET")

    def test_later_correction_requires_possession_and_supersedes_earlier_version(self):
        corrected = [self.bind(row, self.second) for row in self.rows]
        self.assertEqual(self.run_audit(corrected)["reason"], "OFFICIAL_WITNESS_MISMATCH")
        self.packet["outcome_chain"][1]["collected_at"] = "2025-01-04T04:00:00.000001Z"
        self.assertEqual(self.run_audit(corrected, cutoff=LATE)["reason"], "OFFICIAL_WITNESS_MISMATCH")
        self.assertEqual(self.run_audit(cutoff=LATE)["outcome_sha256"], sha256(self.first))
        self.packet["outcome_chain"][1]["collected_at"] = LATE
        self.assertEqual(self.run_audit(cutoff=LATE)["reason"], "OFFICIAL_WITNESS_MISMATCH")
        self.assertEqual(self.run_audit(corrected, cutoff=LATE)["outcome_sha256"], sha256(self.second))

    def test_identity_handoff_and_frozen_clock_mutations_abstain(self):
        for patch, reason in (
            ({"team_id": "ORL"}, "PIPELINE_IDENTITY_MISMATCH"),
            ({"p0_forecast_sha256": "f" * 64}, "FROZEN_HANDOFF_MISMATCH"),
            ({"forecast_at": "2025-01-02T23:00:00Z"}, "FROZEN_HANDOFF_MISMATCH"),
        ):
            with self.subTest(patch=patch):
                self.assertEqual(self.run_audit([dict(self.rows[0], **patch), *self.rows[1:]])["reason"],
                                 reason)
