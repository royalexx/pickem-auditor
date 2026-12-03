"""Byte-backed synthetic bridge contract checks."""

from pathlib import Path
import tempfile
import unittest

from research.p5_daily.nba_witness_bridge import audit_bridge
from research.p5_daily.nba_witness_preflight import FORECAST_FIELDS, IDENTITY
from test_p5_daily import Fixture
from v2.p0_integrity.contracts import canonical_bytes, sha256


SCOPE = "SYNTHETIC_UNIT_TEST"
CUT = "2026-11-21T00:00:00Z"
LATE = "2026-11-21T03:00:00Z"


class WitnessBridgeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        f = Fixture(self.root)
        self.objects = {}
        outcome = f.official["outcome"]
        self.outcome_pin = self.put(outcome)
        self.source_pin = self.put(f.official["sources"][0])
        identity = {key: outcome[key] for key in IDENTITY}
        self.manifest = dict(scope=SCOPE, identity=identity, cutoff_at=CUT,
                             event_start_at=f.frozen["forecast"]["event_start_at"],
                             forecasts=[], outcomes=[])
        self.manifest["outcomes"].append(dict(outcome_sha256=self.outcome_pin,
                                              receipt_sha256=self.source_pin,
                                              supersedes_sha256=None))
        for index, pipeline in enumerate(("S_ONLY", "S_PLUS_O", "S_O_J")):
            forecast = dict(f.frozen["forecast"], forecast_id=f"F{index}",
                            uncertainty={"complete_pipeline_id": pipeline})
            pin = self.put(forecast)
            fields = {k: forecast[k] for k in FORECAST_FIELDS
                      if k not in ("pipeline_id", "training_cutoff_at")}
            fields.update(pipeline_id=pipeline, training_cutoff_at=forecast["model_training_cutoff_at"])
            projection = self.put(dict(scope=SCOPE, p0_forecast_sha256=pin, forecast=fields))
            self.manifest["forecasts"].append(dict(
                forecast_sha256=pin, g0_projection_sha256=projection,
                feature_sha256=self.put(f.frozen["feature"]), model_sha256=self.put(f.frozen["model"]),
                source_receipt_shas=[self.put(f.sources[0])], outcome_sha256=self.outcome_pin))
        self.official = outcome
        self.receipt = f.official["sources"][0]

    def put(self, value):
        pin = sha256(value)
        self.objects[pin] = canonical_bytes(value)
        return pin

    def run_bridge(self, scope=SCOPE, cutoff=CUT):
        self.manifest["cutoff_at"] = cutoff
        return audit_bridge(self.put(self.manifest), self.objects, source_root=self.root,
                            cutoff_at=cutoff, scope=scope)

    def test_verified_bytes_reach_synthetic_preflight(self):
        result = self.run_bridge()
        self.assertEqual(result["status"], "SYNTHETIC_WITNESS_PASS")
        self.assertEqual(result["p0_outcome_sha256"], self.outcome_pin)

    def test_real_admission_remains_closed(self):
        self.assertEqual(self.run_bridge(scope="NATIVE_ORIGINAL"),
                         {"status": "ABSTAIN", "reason": "NATIVE_G0_P0_POLICY_UNAVAILABLE"})

    def test_tampered_content_address_and_raw_receipt_fail_closed(self):
        raw = self.objects[self.source_pin]
        self.objects[self.source_pin] += b" "
        self.assertEqual(self.run_bridge()["reason"], "BRIDGE_OBJECT_HASH_MISMATCH")
        self.objects[self.source_pin] = raw
        (self.root / self.receipt["archive_path"]).write_bytes(b"tampered official source")
        self.assertEqual(self.run_bridge()["reason"], "SOURCE_CONTENT_CHANGED")

    def test_g0_projection_cannot_rebind_to_another_forecast(self):
        one, two, _ = self.manifest["forecasts"]
        one["g0_projection_sha256"] = two["g0_projection_sha256"]
        self.assertEqual(self.run_bridge()["reason"], "BRIDGE_G0_FIXTURE_PROJECTION_MISMATCH")

    def test_same_count_correction_requires_common_current_outcome(self):
        correction = self.put(dict(self.official, status="CORRECTED", result_version="es-v2",
                                   outcome_id="O2", official_result_available_at=LATE))
        corrected_receipt = self.put(dict(self.receipt, collected_at=LATE))
        self.manifest["outcomes"].append(dict(outcome_sha256=correction,
                                              receipt_sha256=corrected_receipt,
                                              supersedes_sha256=self.outcome_pin))
        self.manifest["forecasts"][0]["outcome_sha256"] = correction
        self.assertEqual(self.run_bridge()["reason"], "OFFICIAL_WITNESS_MISMATCH")
        self.assertEqual(self.run_bridge(cutoff=LATE)["reason"], "OFFICIAL_WITNESS_MISMATCH")
        for entry in self.manifest["forecasts"]:
            entry["outcome_sha256"] = correction
        self.assertEqual(self.run_bridge(cutoff=LATE)["p0_outcome_sha256"], correction)
        self.manifest["outcomes"][1]["supersedes_sha256"] = None
        self.assertEqual(self.run_bridge(cutoff=LATE)["reason"], "BRIDGE_REVISION_LINEAGE")
