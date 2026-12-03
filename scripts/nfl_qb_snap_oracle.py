"""Measure archived NFL QB offensive-snap projections against postgame observations."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import fmean

from scripts.nfl_qb_phase1_pairing import (assign_origins, forecast_eligibility, indexed,
                                          qb_quotes, training_index)
from scripts.v25_phase1_replay import _unique_keys
from v2.contracts import ContractError, canonical_hash, finite, parse_snapshot, require_id, utc
from v2.official_nba_nhl_capture import SettlementCaptureError
from v2.phase15_pregame_factors import _read_verified_archive
from v2.source_bytes import verify_original_source_bytes


PREGAME_FIELDS = {"schema", "forecast_id", "snapshot_sha256", "expected_offensive_snaps"}
ORACLE_FIELDS = {"schema", "event_id", "team_id", "player_id", "event_start_at", "final_at", "offensive_snaps"}
INPUT_ERRORS = (KeyError, OSError, TypeError, ValueError, SettlementCaptureError)


def player_game(row):
    return (row["event_id"], row["team_id"], row["player_id"])


def read_document(receipt, root, schema, fields):
    meta, raw = _read_verified_archive(receipt, source_root=root)
    doc = json.loads(raw, object_pairs_hook=_unique_keys)
    if not isinstance(doc, dict) or doc.keys() != fields or doc["schema"] != schema:
        raise ContractError("unexpected_archive_schema_or_fields:" + schema)
    observed_at = utc(meta["source_retrieved_at"], "archive_observed_at")
    return doc, observed_at


def pregame_projection(receipt, forecast, quote, root):
    doc, possessed = read_document(receipt, root, "nfl-qb-snaps-producer-1", PREGAME_FIELDS)
    if doc["forecast_id"] != forecast.forecast_id or doc["snapshot_sha256"] != forecast.snapshot_sha256:
        raise ContractError("snap_projection_snapshot_mismatch")
    if not utc(forecast.forecast_at, "forecast_at") <= possessed < utc(quote.event_start_at, "kickoff"):
        raise ContractError("snap_projection_not_possessed_pregame")
    if doc["expected_offensive_snaps"] is None:
        raise ContractError("snap_projection_unmeasured")
    expected = finite(doc["expected_offensive_snaps"], "expected_offensive_snaps")
    if expected < 0:
        raise ContractError("negative_expected_offensive_snaps")
    return expected


def observed_snaps(receipt, identity, kickoff, root):
    doc, observed_at = read_document(receipt, root, "nfl-qb-snaps-final-oracle-1", ORACLE_FIELDS)
    if player_game(doc) != identity or utc(doc["event_start_at"], "oracle_event_start_at") != kickoff:
        raise ContractError("oracle_qb_event_team_player_or_kickoff_mismatch")
    if not kickoff < utc(doc["final_at"], "oracle_final_at") <= observed_at:
        raise ContractError("oracle_not_observed_after_final")
    if doc["offensive_snaps"] is None:
        raise ContractError("oracle_offensive_snaps_unmeasured")
    actual = finite(doc["offensive_snaps"], "oracle_offensive_snaps")
    if actual < 0 or not actual.is_integer():
        raise ContractError("oracle_offensive_snaps_not_a_nonnegative_integer")
    return int(actual)


def audit(payload, root):
    if payload["schema"] != "nfl-qb-snap-diagnostic-1":
        raise ContractError("unsupported_qb_snap_diagnostic_schema")
    phase1 = payload["phase1"]
    if phase1["schema"] != "nfl-qb-phase1-pairing-1":
        raise ContractError("unsupported_pairing_schema")
    model = phase1["candidate_model"]
    require_id(model, "model_id")
    quotes = qb_quotes(phase1["quotes"])
    origins = assign_origins(phase1["origins"], quotes)
    training = training_index(phase1["training"])
    forecast_rows = [(parse_snapshot(row["snapshot"]), row["origin_id"])
                     for row in phase1["forecasts"] if row["snapshot"]["model_id"] == model]
    by_id = indexed(forecast_rows, lambda row: row[0].forecast_id, "duplicate_candidate_forecast_id")
    by_quote = indexed(forecast_rows, lambda row: row[0].quote_id, "duplicate_candidate_quote")
    pregame = indexed(payload["pregame"], lambda sr: sr["forecast_id"], "duplicate_snap_projection_receipt")
    if by_quote.keys() - quotes.keys() or pregame.keys() - by_id.keys():
        raise ContractError("candidate_forecast_or_projection_outside_registered_universe")
    cohort = defaultdict(list)
    for q in quotes.values():
        if q.accepted:
            cohort[(q.event_id, q.team_id, q.player_id)].append(q)

    # Complete the pregame ledger before opening any postgame artifact.
    ledger = {}
    for identity, contracts in sorted(cohort.items()):
        available, failures = [], {}
        for q in sorted(contracts, key=lambda item: item.quote_id):
            try:
                if q.quote_id not in by_quote:
                    raise ContractError("candidate_forecast_missing")
                f, declared_origin = by_quote[q.quote_id]
                forecast_eligibility(f, declared_origin, q, origins[q.quote_id], training)
                verify_original_source_bytes([q], [f], root)
                if f.forecast_id not in pregame:
                    raise ContractError("snap_projection_receipt_missing")
                sr = pregame[f.forecast_id]
                expected = pregame_projection(sr, f, q, root)
                available.append({"forecast_id": f.forecast_id, "expected": expected, "sha256": sr["sha256"]})
            except INPUT_ERRORS as exc:
                failures[q.quote_id] = str(exc)
        unique = {row["expected"] for row in available}
        ledger[identity] = {"event_id": identity[0], "team_id": identity[1], "player_id": identity[2],
                            "quote_ids": sorted(q.quote_id for q in contracts),
                            "projections": available, "projection_exclusions": failures,
                            "expected_offensive_snaps": next(iter(unique)) if len(unique) == 1 else None,
                            "pregame_status": ("unmeasured_projection" if not available else
                                               "conflicting_projections" if len(unique) > 1 else "available")}

    oracle = indexed(payload["postgame"], player_game, "duplicate_qb_oracle_receipt")
    if oracle.keys() - cohort.keys():
        raise ContractError("oracle_outside_registered_qb_universe")
    errors = []
    for identity, row in ledger.items():
        row["oracle_offensive_snaps"] = None
        sr = oracle.get(identity)
        if sr is None:
            row["oracle_status"] = "oracle_receipt_missing"
            continue
        try:
            row["oracle_sha256"] = sr["sha256"]
            kickoff = utc(cohort[identity][0].event_start_at, "event_start_at")
            actual = observed_snaps(sr, identity, kickoff, root)
        except INPUT_ERRORS as exc:
            row["oracle_status"] = str(exc)
            continue
        row["oracle_offensive_snaps"] = actual
        row["oracle_status"] = "available"
        if row["pregame_status"] == "available":
            error = row["expected_offensive_snaps"] - actual
            errors.append(error)
            row["signed_error"] = error
    result = {"schema": "nfl-qb-snap-diagnostic-result-1",
              "status": "RESEARCH_ORACLE_ROWS_PRESENT" if errors else "NO_MEASURABLE_QB_SNAP_PAIRS",
              "model": model, "registered_quotes": len(quotes),
              "rejected_quotes": sum(not q.accepted for q in quotes.values()),
              "eligible_qb_games": len(ledger), "measured_qb_games": len(errors),
              "unmeasured_qb_games": len(ledger) - len(errors),
              "measured_events": len({row["event_id"] for row in ledger.values() if "signed_error" in row}),
              "pregame_counts": dict(Counter(row["pregame_status"] for row in ledger.values())),
              "oracle_counts": dict(Counter(row["oracle_status"] for row in ledger.values())),
              "mean_signed_error": fmean(errors) if errors else None,
              "mean_absolute_error": fmean(map(abs, errors)) if errors else None,
              "mean_squared_error": fmean(e ** 2 for e in errors) if errors else None,
              "ledger": list(ledger.values()), "actuals_are_postgame_only": True,
              "source_publication_certified": False, "pilot_approved": False}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("archive_root", type=Path)
    args = parser.parse_args()
    try:
        raw = args.bundle.read_bytes()
        result = audit(json.loads(raw, object_pairs_hook=_unique_keys), args.archive_root)
        result["input_sha256"] = sha256(raw).hexdigest()
        result["receipt_sha256"] = canonical_hash(result)
    except INPUT_ERRORS as exc:
        print(json.dumps({"status": "SNAP_DIAGNOSTIC_INPUT_REJECTED", "reason": str(exc)}))
        return 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return int(not result["measured_qb_games"])


if __name__ == "__main__":
    raise SystemExit(main())
