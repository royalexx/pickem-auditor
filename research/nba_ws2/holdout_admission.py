"""Read-only Phase 7 preflight for independently reviewed NBA holdout receipts."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from v2.nba_opportunity import STATUSES, utc


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def pinned_bytes(root, location, expected):
    require(isinstance(expected, str) and re.fullmatch(r"[0-9a-f]{64}", expected),
            "INVALID_RECEIPT_HASH")
    path = (root / location).resolve()
    require(path.is_relative_to(root), "RECEIPT_OUTSIDE_PACKET")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected, "RECEIPT_HASH_MISMATCH")
    return raw


def object_receipt(root, digest):
    return json.loads(pinned_bytes(root, f"objects/{digest}.json", digest))


def indexed(records, keys):
    indexed_records = {}
    for record in records:
        identity = tuple(record[key] for key in keys)
        require(all(isinstance(value, str) and value and value == value.strip()
                    for value in identity), "INVALID_IDENTITY")
        require(identity not in indexed_records, "DUPLICATE_IDENTITY")
        indexed_records[identity] = record
    return indexed_records


def source_receipt(root, record, game):
    require(record["game_id"] == game["game_id"]
            and record["identity_namespace"] == game["identity_namespace"]
            and set(record["team_ids"]) == set(game["team_ids"])
            and len(record["team_ids"]) == 2
            and utc(record["event_start_at"]) == utc(game["event_start_at"]),
            "SOURCE_EVENT_IDENTITY_MISMATCH")
    digest = record["source_sha256"]
    pinned_bytes(root, f"sources/{digest}.bin", digest)
    available, collected = (utc(record[field])
                            for field in ("available_at", "collected_at"))
    require(available <= collected, "SOURCE_CLOCK_ORDER")
    return available, collected


def roster_players(root, game, entry, registered):
    roster = object_receipt(root, entry["roster_sha256"])
    require(set(roster) == {"game_id", "identity_namespace", "team_ids", "event_start_at",
                           "source_sha256", "available_at", "collected_at", "players"},
            "INVALID_PREGAME_ROSTER_FIELDS")
    _, collected = source_receipt(root, roster, game)
    freeze, forecast, start = map(utc, (entry["input_freeze_at"], entry["forecast_at"],
                                        game["event_start_at"]))
    require(registered <= freeze <= forecast < start and collected <= freeze,
            "PREGAME_CLOCK_VIOLATION")
    players = indexed(roster["players"], ("team_id", "player_id"))
    require({team for team, _ in players} == set(game["team_ids"])
            and len({player for _, player in players}) == len(players),
            "ROSTER_IDENTITY_MISMATCH")
    for row in players.values():
        require(set(row) == {"team_id", "player_id", "availability"}
                and row["availability"] in STATUSES, "INVALID_ROSTER_PLAYER")
    return players


def validate_final(record, player_keys):
    require(record["status"] == "FINAL" and record.get("period_source") == "official_periods",
            "OFFICIAL_FINAL_PERIODS_REQUIRED")
    periods = record["periods"]
    require(len(periods) >= 4 and all(
        type(period["number"]) is int and period["number"] == index
        and type(period["length_seconds"]) is int
        and period["length_seconds"] == (720 if index <= 4 else 300)
        for index, period in enumerate(periods, 1)
    ), "INVALID_OFFICIAL_PERIODS")
    game_length = sum(period["length_seconds"] for period in periods)
    outcomes = indexed(record["players"], ("team_id", "player_id"))
    require(outcomes.keys() == player_keys, "OUTCOME_ROSTER_IDENTITY_MISMATCH")
    counts = {"PLAYED": 0, "DNP": 0}
    for row in outcomes.values():
        require(type(row["revision"]) is int and row["revision"] == record["revision"]
                and row["source_sha256"] == record["source_sha256"],
                "MIXED_OUTCOME_REVISION")
        status, seconds = row["participation"], row["seconds_played"]
        require((status == "DNP" and seconds is None)
                or (status == "PLAYED" and type(seconds) is int and 0 <= seconds <= game_length),
                "EXPLICIT_PLAYED_OR_DNP_REQUIRED")
        counts[status] += 1
    return {"played": counts["PLAYED"], "dnp": counts["DNP"],
            "overtime_periods": len(periods) - 4}


def outcome_at_cutoff(root, game, entry, players, cutoff):
    previous = selected = None
    selected_counts = None
    previous_available = previous_collected = None
    for revision, digest in enumerate(entry["outcome_revision_hashes"], 1):
        outcome = object_receipt(root, digest)
        require(type(outcome["revision"]) is int and outcome["revision"] == revision
                and outcome["supersedes_sha256"] == previous, "OUTCOME_CHAIN_MISMATCH")
        available, collected = source_receipt(root, outcome, game)
        require(utc(game["event_start_at"]) < utc(outcome["event_end_at"]) <= available,
                "OUTCOME_BEFORE_FINAL")
        require(previous is None or (previous_available <= available
                                    and previous_collected < collected),
                "OUTCOME_CORRECTION_CLOCK_ORDER")
        counts = validate_final(outcome, players.keys())
        if collected <= cutoff:
            selected, selected_counts = digest, counts
        previous, previous_available, previous_collected = digest, available, collected
    require(selected is not None and selected == entry["selected_outcome_sha256"],
            "OUTCOME_REVISION_NOT_CURRENT_AT_CUTOFF")
    return {"official_outcome_sha256": selected, **selected_counts}


def audit_packet(root, *, registration_sha256, manifest_sha256):
    root = Path(root).resolve()
    registration = json.loads(pinned_bytes(root, "registration.json", registration_sha256))
    manifest = json.loads(pinned_bytes(root, "manifest.json", manifest_sha256))
    require(manifest["registration_sha256"] == registration_sha256, "REGISTRATION_MISMATCH")
    training_cutoff, registered, cutoff = map(utc, (
        registration["model_training_cutoff_at"], registration["registered_at"],
        registration["results_as_of"]))
    require(training_cutoff <= registered < cutoff, "HOLDOUT_REGISTRATION_CLOCK_ORDER")
    games = indexed(registration["games"], ("game_id",))
    entries = indexed(manifest["games"], ("game_id",))
    require(bool(games) and games.keys() == entries.keys(), "HOLDOUT_DENOMINATOR_MISMATCH")
    results = {}
    for key, game in games.items():
        require(isinstance(game["identity_namespace"], str) and game["identity_namespace"]
                and len(game["team_ids"]) == len(set(game["team_ids"])) == 2
                and all(isinstance(team, str) and team for team in game["team_ids"])
                and registered < utc(game["event_start_at"]) < cutoff,
                "HOLDOUT_CLOCK_OR_IDENTITY")
        entry = entries[key]
        players = roster_players(root, game, entry, registered)
        results[game["game_id"]] = outcome_at_cutoff(root, game, entry, players, cutoff)
    return {"status": "PINNED_COHORT_CHECKS_PASSED", "games": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--registration-sha256", required=True)
    parser.add_argument("--manifest-sha256", required=True)
    options = parser.parse_args()
    try:
        result = audit_packet(options.root, registration_sha256=options.registration_sha256,
                              manifest_sha256=options.manifest_sha256)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(1, f"NBA_WS2_HOLDOUT_BLOCKED: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
