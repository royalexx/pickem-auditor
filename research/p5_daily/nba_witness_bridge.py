"""Read-only B-P5-01 byte bridge prototype. Native admission is closed."""

from hashlib import sha256 as raw_sha256
import json

from .nba_witness_preflight import (
    FORECAST_FIELDS, IDENTITY, audit_pair, pinned_digest, require,
)
from .scoring import ScoreError, _utc
from v2.p0_integrity.contracts import (
    AdmissionError, admit_forecast, canonical_bytes, sha256, validate_record,
    verify_source_bytes,
)


def audit_bridge(manifest_sha256, objects, *, source_root, cutoff_at, scope=None):
    """Run the bridge on a digest-pinned synthetic byte bundle, without scoring."""
    if scope != "SYNTHETIC_UNIT_TEST":
        return {"status": "ABSTAIN", "reason": "NATIVE_G0_P0_POLICY_UNAVAILABLE"}

    def read(pin, kind=None):
        require(pinned_digest(pin), "BRIDGE_INVALID_PIN")
        raw = objects[pin]
        require(isinstance(raw, bytes) and raw_sha256(raw).hexdigest() == pin,
                "BRIDGE_OBJECT_HASH_MISMATCH")
        value = json.loads(raw)
        require(raw == canonical_bytes(value), "BRIDGE_NONCANONICAL_OBJECT")
        if kind:
            validate_record(kind, value)
        return value

    try:
        manifest = read(manifest_sha256)
        require(manifest["scope"] == scope, "BRIDGE_SCOPE_MISMATCH")
        identity, start = manifest["identity"], manifest["event_start_at"]
        chain, official = [], {}
        previous_pin = previous_projection = None
        versions = set()
        for revision, ref in enumerate(manifest["outcomes"], 1):
            pin = ref["outcome_sha256"]
            outcome = read(pin, "OutcomeRecord")
            source = read(ref["receipt_sha256"], "SourceReceipt")
            verify_source_bytes(source, source_root)
            version = outcome["result_version"]
            require(isinstance(version, str) and version and version not in versions
                    and ref["supersedes_sha256"] == previous_pin, "BRIDGE_REVISION_LINEAGE")
            versions.add(version)
            require(source["receipt_id"] == outcome["official_source_receipt_id"]
                    and source["source_sha256"] == outcome["official_source_sha256"]
                    and _utc(start) <= _utc(source["source_available_at"])
                    <= _utc(outcome["official_result_available_at"]), "BRIDGE_OFFICIAL_RECEIPT")
            # P0 uses an opaque version ID. Ordinals exist only in the synthetic
            # adapter, with exact P0 outcome hashes retained on both sides.
            witness = {**outcome, "result_version": revision, "p0_outcome_sha256": pin}
            chain.append(dict(record=witness, collected_at=source["collected_at"],
                              supersedes_sha256=previous_projection))
            official[pin] = witness
            previous_pin, previous_projection = pin, sha256(witness)

        rows, pipelines, forecast_ids = [], {}, set()
        for ref in manifest["forecasts"]:
            pin = ref["forecast_sha256"]
            f = read(pin, "ForecastSnapshot")
            feature = read(ref["feature_sha256"], "PregameFeatureSnapshot")
            model = read(ref["model_sha256"], "ModelArtifact")
            sources = [read(s, "SourceReceipt") for s in ref["source_receipt_shas"]]
            require(f["admission_class"] == "A" and f["eligible"]
                    and f["forecast_id"] not in forecast_ids, "BRIDGE_FORECAST_INELIGIBLE")
            forecast_ids.add(f["forecast_id"])
            proof = admit_forecast(f, feature, model, sources, source_root=source_root)
            require(proof["snapshot_sha256"] == pin, "BRIDGE_FORECAST_PIN_MISMATCH")
            name = f["uncertainty"]["complete_pipeline_id"]
            require(name not in pipelines, "DUPLICATE_PIPELINE")
            fields = {k: f[k] for k in FORECAST_FIELDS
                      if k not in ("pipeline_id", "training_cutoff_at")}
            fields.update(pipeline_id=name, training_cutoff_at=f["model_training_cutoff_at"])
            g0_pin = ref["g0_projection_sha256"]
            g0 = read(g0_pin)
            require(g0 == dict(scope=scope, p0_forecast_sha256=pin, forecast=fields),
                    "BRIDGE_G0_FIXTURE_PROJECTION_MISMATCH")
            result = official[ref["outcome_sha256"]]
            handoff = dict(g0_manifest_sha256=g0_pin, p0_forecast_sha256=pin)
            pipelines[name] = dict(handoff, forecast_fields_sha256=sha256(fields))
            rows.append(dict(fields, **handoff, original_verified=True, outcome_verified=True,
                             outcome_sha256=sha256(result), outcome_id=result["outcome_id"],
                             result_version=result["result_version"],
                             official_source_receipt_id=result["official_source_receipt_id"],
                             official_source_sha256=result["official_source_sha256"],
                             official_available_at=result["official_result_available_at"],
                             actual=result["actual_value"]))
        packet = dict(scope=scope, identity=identity, event_start_at=start,
                      cutoff_at=manifest["cutoff_at"], outcome_chain=chain, pipelines=pipelines)
        decision = audit_pair(rows, packet=packet, reviewed_packet_sha256=sha256(packet),
                              cutoff_at=cutoff_at)
        if decision["status"] == "SYNTHETIC_WITNESS_PASS":
            decision["p0_outcome_sha256"] = next(pin for pin, record in official.items()
                                                if sha256(record) == decision["outcome_sha256"])
        return decision
    except (AdmissionError, ScoreError) as exc:
        return {"status": "ABSTAIN", "reason": str(exc)}
    except (KeyError, TypeError, ValueError, AttributeError, OSError):
        return {"status": "ABSTAIN", "reason": "BRIDGE_MISSING_OR_MALFORMED_EVIDENCE"}
