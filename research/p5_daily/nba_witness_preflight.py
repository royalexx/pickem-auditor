"""Exercise the NBA P5 pre-pairing contract on pinned synthetic witnesses only."""

import re

from .complete_pipelines import PIPELINES, matched_pipeline_rows
from .scoring import _utc, ScoreError
from v2.p0_integrity.contracts import sha256


IDENTITY = ("sport", "event_id", "team_id", "player_id", "stat_key", "period")
FORECAST_FIELDS = (*IDENTITY, "pipeline_id", "event_start_at", "training_cutoff_at",
                   "input_freeze_at", "forecast_at", "distribution")
HANDOFF_FIELDS = ("g0_manifest_sha256", "p0_forecast_sha256")


def require(condition, reason):
    if not condition:
        raise ScoreError(reason)


def pinned_digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def select_outcome(chain, identity, start, cutoff):
    previous = selected = None
    last_available = last_collected = None
    outcome_ids = set()
    for version, witness in enumerate(chain, 1):
        record = witness["record"]
        outcome_id = record["outcome_id"]
        digest = sha256(record)
        require(all(record[key] == identity[key] for key in IDENTITY),
                "OFFICIAL_IDENTITY_MISMATCH")
        require(type(record["result_version"]) is int and record["result_version"] == version
                and witness["supersedes_sha256"] == previous
                and isinstance(outcome_id, str) and outcome_id and outcome_id not in outcome_ids,
                "OFFICIAL_REVISION_CHAIN_MISMATCH")
        outcome_ids.add(outcome_id)
        require(record["status"] == ("FINAL" if version == 1 else "CORRECTED")
                and record["participation"] == "PLAYED"
                and type(record["actual_value"]) is int and record["actual_value"] >= 0
                and record["official_source_receipt_id"]
                and pinned_digest(record["official_source_sha256"]),
                "OFFICIAL_OUTCOME_INELIGIBLE")
        available = _utc(record["official_result_available_at"])
        collected = _utc(witness["collected_at"])
        require(start < available <= collected and
                (previous is None or last_available <= available and last_collected < collected),
                "OFFICIAL_REVISION_CLOCK_ORDER")
        if collected <= cutoff:
            selected = (digest, record)
        previous, last_available, last_collected = digest, available, collected
    require(selected is not None, "OFFICIAL_OUTCOME_UNAVAILABLE_AT_CUTOFF")
    return selected


def audit_pair(rows, *, packet=None, reviewed_packet_sha256=None, cutoff_at):
    """Return an audit decision without exporting rows to a real scorer."""
    if not isinstance(packet, dict) or packet.get("scope") != "SYNTHETIC_UNIT_TEST":
        return {"status": "ABSTAIN", "reason": "NATIVE_G0_P0_BRIDGE_UNAVAILABLE"}
    try:
        require(pinned_digest(reviewed_packet_sha256)
                and sha256(packet) == reviewed_packet_sha256, "WITNESS_PACKET_HASH_MISMATCH")
        cutoff = _utc(cutoff_at)
        require(cutoff == _utc(packet["cutoff_at"]), "WITNESS_CUTOFF_MISMATCH")
        identity = packet["identity"]
        expected = packet["pipelines"]
        require(len(expected) >= 2 and set(expected) <= PIPELINES, "INCOMPLETE_PIPELINE_SET")
        start = _utc(packet["event_start_at"])
        outcome_hash, outcome = select_outcome(packet["outcome_chain"], identity, start, cutoff)
        seen = set()
        rows = tuple(rows)
        for row in rows:
            name = row["pipeline_id"]
            require(name not in seen, "DUPLICATE_PIPELINE")
            seen.add(name)
            require(name in expected and all(row[key] == identity[key] for key in IDENTITY)
                    and _utc(row["event_start_at"]) == start, "PIPELINE_IDENTITY_MISMATCH")
            handoff = expected[name]
            require(all(pinned_digest(handoff[field]) and row[field] == handoff[field]
                        for field in HANDOFF_FIELDS)
                    and sha256({key: row[key] for key in FORECAST_FIELDS})
                    == handoff["forecast_fields_sha256"], "FROZEN_HANDOFF_MISMATCH")
            require(row["outcome_sha256"] == outcome_hash
                    and row["outcome_id"] == outcome["outcome_id"]
                    and type(row["result_version"]) is int
                    and row["result_version"] == outcome["result_version"]
                    and row["official_source_receipt_id"] == outcome["official_source_receipt_id"]
                    and row["official_source_sha256"] == outcome["official_source_sha256"]
                    and _utc(row["official_available_at"]) == _utc(outcome["official_result_available_at"])
                    and row["actual"] == outcome["actual_value"], "OFFICIAL_WITNESS_MISMATCH")
        require(seen == set(expected), "INCOMPLETE_PIPELINE_SET")
        require(len(matched_pipeline_rows(rows, tuple(expected))) == 1,
                "PIPELINE_PAIRING_FAILED")
    except ScoreError as exc:
        return {"status": "ABSTAIN", "reason": str(exc)}
    except (KeyError, TypeError, ValueError, AttributeError):
        return {"status": "ABSTAIN", "reason": "MALFORMED_WITNESS_PACKET"}
    return {"status": "SYNTHETIC_WITNESS_PASS", "outcome_sha256": outcome_hash}
