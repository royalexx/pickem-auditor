"""Read-only eligibility check for an exact NFL QB Phase 1 comparison."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.v25_phase1_replay import _unique_keys
from v2.contracts import (ContractError, canonical_hash, parse_quote, parse_snapshot,
                          require_id, require_sha, utc)
from v2.evaluation import Settlement
from v2.source_bytes import verify_original_source_bytes
from v2.stat_registry import validate_full_game_settlement


def indexed(items, key, reason):
    result = {}
    for item in items:
        ident = key(item)
        if ident in result:
            raise ContractError(reason)
        result[ident] = item
    return result


def qb_quotes(rows):
    quotes = indexed(map(parse_quote, rows), lambda q: q.quote_id, "duplicate_quote_id")
    if not quotes or any((q.sport, q.league, q.stat_key, q.period) != ("NFL", "NFL", "pass attempts", "full")
                         for q in quotes.values()):
        raise ContractError("expected_only_full_game_nfl_pass_attempts_contracts")
    indexed(quotes.values(), lambda q: q.contract_id, "duplicate_contract_id")
    return quotes


def training_index(rows):
    training = {}
    for row in indexed(rows, lambda row: row["model_artifact_sha256"],
                       "duplicate_training_ledger").values():
        digest = row["model_artifact_sha256"]
        require_sha(digest, "training_model_artifact")
        labels = indexed(row["labels"], lambda label: label["event_id"], "duplicate_training_label_event")
        for event_id in labels:
            require_id(event_id, "training_event_id")
        training[digest] = {event_id: utc(label["available_at"], "training_label_available_at")
                            for event_id, label in labels.items()}
    return training


def assign_origins(raw_origins, quotes):
    by_quote, by_event = {}, {}
    origins = indexed(raw_origins, lambda row: row["origin_id"], "duplicate_origin_id")
    last_freeze = None
    for origin_id, row in origins.items():
        require_id(origin_id, "origin_id")
        freeze = utc(row["input_freeze_at"], "origin_input_freeze_at")
        decision = utc(row["decision_cutoff_at"], "origin_decision_cutoff_at")
        if (last_freeze is not None and freeze < last_freeze) or decision < freeze:
            raise ContractError("invalid_origin_chronology")
        last_freeze = freeze
        if not isinstance(row["quote_ids"], list) or not row["quote_ids"]:
            raise ContractError("origin_quote_ids_missing")
        events = set()
        for quote_id in row["quote_ids"]:
            if quote_id not in quotes or quote_id in by_quote:
                raise ContractError("unknown_or_reused_origin_quote")
            q = quotes[quote_id]
            event_start = utc(q.event_start_at, "event_start_at")
            event_origin = (origin_id, event_start)
            if by_event.setdefault(q.event_id, event_origin) != event_origin:
                raise ContractError("event_split_or_kickoff_conflict")
            if q.accepted and decision >= event_start:
                raise ContractError("origin_decision_not_before_kickoff")
            events.add(q.event_id)
            by_quote[quote_id] = (origin_id, freeze, decision, events)
    if by_quote.keys() != quotes.keys():
        raise ContractError("unassigned_quote_in_target_universe")
    return by_quote


def forecast_eligibility(forecast, declared_origin, quote, assigned_origin, training):
    forecast.validate_against(quote)
    origin, freeze, decision, fold_events = assigned_origin
    if declared_origin != origin:
        raise ContractError("forecast_split_mismatch")
    if (utc(forecast.input_freeze_at, "input_freeze_at") != freeze
            or utc(forecast.decision_cutoff_at, "decision_cutoff_at") != decision):
        raise ContractError("forecast_origin_clock_mismatch")
    labels = training.get(forecast.model_artifact_sha256)
    if labels is None:
        raise ContractError("training_availability_ledger_missing")
    if fold_events.intersection(labels):
        raise ContractError("same_origin_event_in_training")
    cutoff = utc(forecast.model_training_cutoff_at, "model_training_cutoff_at")
    if any(available > cutoff for available in labels.values()):
        raise ContractError("training_label_available_after_model_cutoff")


def outcome_eligibility(quote, outcomes):
    item = outcomes.get(quote.settlement_key())
    if item is None:
        return "missing_settlement"
    team_id, settlement = item
    if team_id != quote.team_id:
        return "settlement_team_mismatch"
    if settlement.status != "settled":
        return settlement.status
    if utc(settlement.settled_at, "settled_at") <= utc(quote.event_start_at, "event_start_at"):
        return "settlement_not_after_kickoff"
    actual = validate_full_game_settlement(quote.sport, quote.stat_key, quote.period, settlement.actual)
    return "push" if actual == quote.line else None


def audit(payload, archive_root):
    if payload["schema"] != "nfl-qb-phase1-pairing-1":
        raise ContractError("unsupported_pairing_schema")
    models = (payload["baseline_model"], payload["candidate_model"])
    for model in models:
        require_id(model, "model_id")
    if models[0] == models[1]:
        raise ContractError("paired_models_must_differ")
    quotes = qb_quotes(payload["quotes"])
    origins = assign_origins(payload["origins"], quotes)
    training = training_index(payload["training"])
    forecasts = [(parse_snapshot(row["snapshot"]), row["origin_id"]) for row in payload["forecasts"]]
    indexed(forecasts, lambda row: row[0].forecast_id, "duplicate_forecast_id")
    by_model = indexed(forecasts, lambda row: (row[0].quote_id, row[0].model_id), "duplicate_model_quote")
    if any(qid not in quotes or model not in models for qid, model in by_model):
        raise ContractError("forecast_outside_paired_universe")
    outcomes = indexed(((row["team_id"], Settlement(**row["settlement"])) for row in payload["settlements"]),
                       lambda row: row[1].key(), "duplicate_settlement_identity")
    if outcomes.keys() - {q.settlement_key() for q in quotes.values()}:
        raise ContractError("settlement_outside_paired_universe")

    ledger = []
    for quote_id, q in sorted(quotes.items()):
        reasons = []
        valid_forecasts = []
        if not q.accepted:
            reasons.append("quote_rejected:" + q.reject_reason)
        else:
            for model in models:
                pair = by_model.get((quote_id, model))
                if pair is None:
                    reasons.append(f"{model}:missing_forecast")
                    continue
                f, declared_origin = pair
                try:
                    forecast_eligibility(f, declared_origin, q, origins[quote_id], training)
                    valid_forecasts.append(f)
                    if f.distribution.probabilities(q.line).conditional_over() is None:
                        reasons.append(f"{model}:nonpush_probability_unavailable")
                except ContractError as exc:
                    reasons.append(f"{model}:{exc}")
            try:
                verify_original_source_bytes([q], valid_forecasts, archive_root)
            except (ContractError, OSError) as exc:
                reasons.append(str(exc))
            try:
                outcome = outcome_eligibility(q, outcomes)
                if outcome:
                    reasons.append(outcome)
            except ContractError as exc:
                reasons.append(str(exc))
        ledger.append({"quote_id": quote_id, "contract_id": q.contract_id, "event_id": q.event_id,
                       "team_id": q.team_id, "player_id": q.player_id, "line": q.line,
                       "quote_kind": q.quote_kind,
                       "origin_id": origins[quote_id][0],
                       "contract_checked_forecast_ids": [f.forecast_id for f in valid_forecasts],
                       "eligible": not reasons, "reasons": reasons})
    eligible = sum(row["eligible"] for row in ledger)
    return {"schema": "nfl-qb-phase1-pairing-result-1",
            "status": "MATCHED_RESEARCH_ROWS_PRESENT" if eligible else "NO_ELIGIBLE_COMPARISONS",
            "baseline_model": models[0], "candidate_model": models[1], "all_contracts": len(ledger),
            "eligible_contracts": eligible, "ineligible_contracts": len(ledger) - eligible,
            "reason_counts": dict(Counter(reason for row in ledger for reason in row["reasons"])),
            "ledger": ledger, "source_publication_certified": False, "pilot_approved": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("archive_root", type=Path)
    args = parser.parse_args()
    try:
        raw = args.bundle.read_bytes()
        payload = json.loads(raw, object_pairs_hook=_unique_keys)
        result = audit(payload, args.archive_root)
        result["input_sha256"] = sha256(raw).hexdigest()
        result["receipt_sha256"] = canonical_hash(result)
    except (KeyError, OSError, TypeError, ValueError) as exc:
        print(json.dumps({"status": "PAIRING_INPUT_REJECTED", "reason": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return int(result["eligible_contracts"] == 0)


if __name__ == "__main__":
    raise SystemExit(main())
