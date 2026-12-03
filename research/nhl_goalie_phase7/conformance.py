"""Phase 7 conformance for synthetic, frozen NHL goalie scenario packets."""

import hashlib
import json

from scripts.c03_context_cohorts import CohortError, canonical, claim_set, verify_claim
from v2.contracts import ContractError, require_id, utc

SCHEMA = "v25_nhl_goalie_frozen_fixture_v1"
PACKET_FIELDS = {
    "schema", "source_class", "event_id", "team_id", "player_id", "count_scope",
    "conditioning", "model_cutoff_at", "input_freeze_at", "generated_at", "event_start_at",
    "source_receipts", "source_claims", "scenarios",
}
DRAW_FIELDS = {"game_seconds", "goalie_seconds", "goalie_shots_against", "saves", "goals_against"}


def _require(condition, reason):
    if not condition:
        raise ContractError(reason)


def _validate_starter(packet, source_root):
    receipts, claims = packet["source_receipts"], packet["source_claims"]
    _require(isinstance(receipts, list) and all(isinstance(source, dict) for source in receipts)
             and isinstance(claims, list), "GOALIE_SOURCE_RECORDS_INVALID")
    source_map = {source.get("source_id"): source for source in receipts}
    _require(None not in source_map and len(source_map) == len(receipts),
             "DUPLICATE_OR_MISSING_SOURCE_ID")
    verified = [verify_claim(claim, source_map, archive_root=source_root,
                             freeze=packet["input_freeze_at"], event_start=packet["event_start_at"],
                             expected_event=packet["event_id"], expected_team=packet["team_id"])
                for claim in claims]
    player = packet["player_id"]
    _require(all(claim["player_id"] == player for claim in verified),
             "NHL_GOALIE_IDENTITY_MISMATCH")
    _require(claim_set(verified, player, "roster_membership", "member"),
             "NHL_GOALIE_ROSTER_UNVERIFIED")
    _require(claim_set(verified, player, "named_nhl_starting_goalie", "starter"),
             "NHL_STARTING_GOALIE_UNVERIFIED")
    _require(len(verified) == 2, "GOALIE_FIXTURE_CLAIM_SET_INVALID")


def _validate_draw(draw):
    _require(isinstance(draw, dict) and set(draw) == DRAW_FIELDS, "SCENARIO_DRAW_FIELDS_INVALID")
    _require(all(type(count) is int and count >= 0 for count in draw.values()), "GOALIE_COUNT_INVALID")
    _validate_exposure(draw["game_seconds"], draw["goalie_seconds"])
    _require(draw["saves"] + draw["goals_against"] == draw["goalie_shots_against"],
             "GOALIE_SHOT_ACCOUNTING_MISMATCH")


def _validate_exposure(game_seconds, goalie_seconds):
    _require(0 < goalie_seconds <= game_seconds, "GOALIE_EXPOSURE_INVALID")


def _load_fixture(body, expected_sha256, schema, fields, source_root):
    _require(isinstance(body, bytes) and hashlib.sha256(body).hexdigest() == expected_sha256,
             "SCENARIO_DIGEST_MISMATCH")
    packet = json.loads(body)
    _require(isinstance(packet, dict) and set(packet) == fields
             and packet["schema"] == schema and canonical(packet) == body,
             "SCENARIO_PACKET_SCHEMA_INVALID")
    _require(packet["source_class"] == "synthetic_fixture", "ORIGINAL_SCENARIOS_NOT_ADMITTED")
    _require(packet["conditioning"] == "conditional_on_starting"
             and packet["count_scope"] == "on_ice_goalie_only_excludes_empty_net",
             "GOALIE_CONDITION_OR_COUNT_SCOPE_INVALID")
    for field in ("event_id", "team_id", "player_id"):
        require_id(packet[field], field)
    cutoff, freeze, generated, start = (utc(packet[k], k) for k in
        ("model_cutoff_at", "input_freeze_at", "generated_at", "event_start_at"))
    _require(generated < start, "SCENARIO_AFTER_PUCK_DROP")
    _require(cutoff <= freeze <= generated, "SCENARIO_TIME_ORDER")
    _validate_starter(packet, source_root)
    return packet


def check_frozen_scenarios(body: bytes, *, expected_sha256: str, source_root) -> dict:
    """Check an immutable fixture against the starter and joint-count contract.

    The C03 reader checks supplied source bytes, identities, and clocks. A passing
    fixture has no live source authority and emits no participation estimate or
    forecast. Real scenarios require a separately verified original producer.
    """
    result = {"schema": SCHEMA, "status": "ABSTAIN", "research_only": True,
              "start_probability": None}
    try:
        packet = _load_fixture(body, expected_sha256, SCHEMA, PACKET_FIELDS, source_root)
        scenarios = packet["scenarios"]
        _require(isinstance(scenarios, list) and bool(scenarios), "GOALIE_SCENARIOS_MISSING")
        for draw in scenarios:
            _validate_draw(draw)
    except (ContractError, CohortError) as exc:
        return {**result, "reason": str(exc)}
    except (TypeError, ValueError, OSError, OverflowError):
        return {**result, "reason": "GOALIE_FIXTURE_INPUT_UNREADABLE"}
    return {**result, "status": "FIXTURE_CONFORMS", "input_sha256": expected_sha256,
            "conditioning": packet["conditioning"], "scenario_count": len(scenarios)}
