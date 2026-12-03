"""Verify archived bytes and replay the deterministic inference in memory."""
import hashlib
import argparse
import json
from pathlib import Path

from research.p2_nhl_sog.source_pipeline import parse_roster, scheduled_games
from v2.nhl_sog_p4_slate import _fit_plugin, PLUGIN_VERSION
from v2.p0_integrity.contracts import canonical_bytes, record, sha256, utc, validate_record

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("archive_root", type=Path)
ROOT = parser.parse_args().archive_root
P0 = ROOT / "research/p0_integrity_store"
P2 = ROOT / "research/p2_nhl_sog_original"
P4 = ROOT / "research/p4_nhl_sog_slate"
BUNDLE = "8f335b5297690dff491348c597365dd908de42995f92ddd4e678e449033fdfcd"
FEATURE = "ca2046661172f8921a4d81de13919a452de18d81a73c2cd3e95c36e2c590e1b6"
MODEL = "9a04b2ae251687f4f49101cb9ec0b83b2e68765498d7725ff6624ebec8e01721"
FORECAST = "3a93585e3a97798572fd55f06a575cb32f30c0ac3c679e66bd4a8df3c1f6b5a1"
GAME = "bb5794b78ad94b9ab1cd2fd393425e5e77a83adebdc79ca26a0cbe92f65807fa"
REJECT = "32dc09130d3d670592ca39e1e652e671c935842f8bf5eb6a08f0b8361973a104"
PIN = "56b6cb9b33d257b34130f2238d2d610fde137c6f"


def read(path, expected, complete=False):
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == expected, path
    if complete:
        assert path.with_name(path.name + ".complete").read_text() == expected, path
    return raw, json.loads(raw)


_, bundle = read(P2 / "bundles" / f"{BUNDLE}.json", BUNDLE, True)
_, feature = read(P0 / "features" / f"{FEATURE}.json", FEATURE)
model_raw, model = read(P4 / "models" / f"{MODEL}.json", MODEL, True)
forecast_raw, forecast = read(P0 / "forecasts" / f"{FORECAST}.json", FORECAST)
_, game = read(ROOT / "research/nhl_sog_full_slate/2026-11-23/games/2026020378" /
               f"{GAME}.json", GAME, True)
_, rejection = read(P2 / "attempts" / f"{REJECT}.json", REJECT)
assert rejection["status"] == "REJECTED" and rejection["metadata"]["event_id"] == "2026020361"
assert rejection["reasons"] == ["CohortError:LIVE_SOURCE_FETCH_FAILED:HTTPError"]
assert utc(rejection["attempted_at"]) < utc(rejection["metadata"]["input_freeze_at"]) < utc(rejection["metadata"]["event_start_at"])
assert bundle["source_admission"] == "SOURCE_READY_LINE_INDEPENDENT_ONLY"
assert model["p2_bundle_sha256"] == forecast["uncertainty"]["p2_bundle_sha256"] == BUNDLE
assert model["p0_feature_sha256"] == bundle["p0_feature_record_sha256"] == forecast["input_sha256"] == FEATURE
assert forecast["artifact_sha256"] == MODEL
assert model["schema"] == forecast["model_version"] == PLUGIN_VERSION
assert forecast["model_code_sha"] == PIN
assert feature["reconstruction_class"] == "original"
assert bundle["peer_history_count"] == 0
assert forecast["uncertainty"]["dnp_probability"] is None
assert bundle["quote_id"] is forecast["quote_id"] is None
identity = (forecast["event_id"], forecast["player_id"], forecast["team_id"], forecast["opponent_id"])
assert identity == (bundle["event_id"], bundle["official_nhl_player_id"], feature["team_id"], feature["opponent_id"])
assert identity == (model["target_event_id"], model["player_id"], model["current_team_id"], "NJD")
assert (feature["event_id"], feature["player_id"]) == identity[:2]
cutoff, freeze, issued, start = map(utc, [forecast[k] for k in
    ("model_training_cutoff_at", "input_freeze_at", "forecast_at", "event_start_at")])
assert cutoff <= freeze <= issued < start
assert start == utc(bundle["event_start_at"]) == utc(game["game"]["start_at"])
assert freeze == utc(feature["input_freeze_at"]) == utc(model["input_freeze_at"]) == utc(bundle["input_freeze_at"])
assert cutoff == utc(model["fit_data_cutoff_at"])
assert len(game["players"]) == 7 and game["forecast_count"] == 6
abstentions = [x for x in game["players"] if x["status"] == "ABSTAIN"]
assert [(x["player_id"], x["reason"]) for x in abstentions] == [
    ("8478500", "P4Blocked:PREGAME_FORECAST_WINDOW_CLOSED")]
assert not abstentions[0]["forecasts"]
abstention_sha = abstentions[0]["attempt_sha256"]
_, attempt = read(P2 / "attempts" / f"{abstention_sha}.json", abstention_sha)
assert attempt["status"] == "ABSTAIN" and attempt["reasons"] == [abstentions[0]["reason"]]
assert utc(attempt["attempted_at"]) >= start
assert not attempt["metadata"]["committed_forecasts"]

provenance = {}
hashes = {"schedule": bundle["official_schedule_source_sha256"], **bundle["official_roster_source_sha256"]}
proofs = {"schedule": bundle["official_schedule_c03_receipt"], **bundle["official_roster_c03_receipts"]}
for role, digest in hashes.items():
    _, receipt = read(P0 / "sources" / f"{digest}.json", digest)
    validate_record("SourceReceipt", receipt)
    proof = proofs[role]
    assert receipt["receipt_id"] in feature["source_receipt_ids"]
    assert digest == sha256(receipt)
    assert utc(proof["received_at"]) == utc(receipt["collected_at"]) <= freeze
    assert proof["body_sha256"] == receipt["source_sha256"]
    path = ROOT / receipt["archive_path"]
    provenance[role] = {"received_at": proof["received_at"], "p0_sha256": digest,
                        "raw_sha256": receipt["source_sha256"], "raw_body_verified": path.is_file()}
    if path.is_file():
        _, doc = read(path, receipt["source_sha256"])
        if role == "schedule":
            source_game, = (x for x in scheduled_games(doc, day=game["game"]["scheduled_day"])
                            if x["event_id"] == identity[0])
            assert source_game == feature["features"]["official_game"]
        else:
            assert (identity[1] in parse_roster(doc, role)) == (role == identity[2])

pool = ROOT / model["history_pool_relative_path"]
own = feature["features"]["history"]["own"]
witness = {row["observation_receipt_sha256"]: row for row in own}
assert set(witness) == set(bundle["signed_historical_observation_hashes"])
observations = []
for item in model["source_manifest"]:
    _, observation = read(pool / item["archive_path"], item["content_sha256"])
    reference = witness[item["content_sha256"]]
    assert item["player_id"] == identity[1] and item["event_id"] != identity[0]
    assert (observation["event_id"], observation["shots_on_goal"], observation["toi_minutes"]) == (
        reference["game_id"], reference["shots_on_goal"], reference["toi_minutes"])
    assert utc(observation["event_ended_at"]) <= utc(item["received_at"]) <= cutoff
    observations.append({key: item[key] for key in ("content_sha256", "archive_path", "received_at")} |
                        {"source_url": item["source_uri"], "source_kind": "collector_observed_bytes"})
assert len(observations) == bundle["own_history_count"] == model["own_played_games"] == 19

# Replay the pinned pure reducer, with no live admission, clock injection, or persisted forecasts.
rebuilt, distributions, summaries = _fit_plugin(observations, archive_root=pool,
    player_id=identity[1], position_group=feature["features"]["player"]["position_group"],
    freeze=bundle["input_freeze_at"], start=bundle["event_start_at"])
rebuilt.update(p2_bundle_sha256=BUNDLE, p2_original_history_verified=True,
               target_event_id=identity[0], current_team_id=identity[2], p0_feature_sha256=FEATURE,
               signed_history_manifest_sha256=model["signed_history_manifest_sha256"],
               history_pool_relative_path=model["history_pool_relative_path"])
assert canonical_bytes(rebuilt) == model_raw
kind = "plugin_poisson"
distribution, summary = distributions[kind], summaries[kind]
assert distribution == forecast["distribution"] and sha256(distribution) == forecast["output_sha256"]
identifier = sha256([PIN, game["run_id"], BUNDLE, kind, PLUGIN_VERSION])
rebuilt_snapshot = record(
    "ForecastSnapshot", forecast_id="p4s:forecast:" + identifier, run_id=game["run_id"],
    sport="NHL", league="NHL", season=game["game"]["official_season"] // 10000,
    event_id=identity[0], player_id=identity[1], team_id=identity[2], opponent_id=identity[3],
    stat_key=feature["stat_key"], period=feature["period"], event_start_at=bundle["event_start_at"],
    forecast_at=forecast["forecast_at"], input_freeze_at=bundle["input_freeze_at"],
    model_training_cutoff_at=rebuilt["fit_data_cutoff_at"],
    feature_snapshot_id=feature["feature_snapshot_id"], model_artifact_id="p4s:model:" + identifier,
    model_id=kind, model_version=PLUGIN_VERSION, source_receipt_ids=feature["source_receipt_ids"],
    input_sha256=FEATURE, output_sha256=sha256(distribution), model_code_sha=PIN, artifact_sha256=MODEL,
    seed=0, distribution=distribution, uncertainty={"participation_condition": "conditional_on_played",
        "dnp_probability": None, "p2_bundle_sha256": BUNDLE, **summary}, abstention_reasons=[],
    admission_class="A", eligible=True, quote_id=None, line=None, side=None, market_probability=None)
assert canonical_bytes(rebuilt_snapshot) == forecast_raw
records = []
for path in sorted((P0 / "forecasts").glob("*.json")):
    _, other = read(path, path.stem)
    validate_record("ForecastSnapshot", other)
    clocks = [utc(other[k]) for k in ("model_training_cutoff_at", "input_freeze_at",
                                    "forecast_at", "event_start_at")]
    assert clocks[0] <= clocks[1] <= clocks[2] < clocks[3]
    assert other["model_code_sha"] == PIN and other["model_version"] == PLUGIN_VERSION
    assert other["event_id"] == identity[0] and other["quote_id"] is None
    assert other["uncertainty"]["dnp_probability"] is None
    assert sha256(other["distribution"]) == other["output_sha256"]
    records.append({"player_id": other["player_id"], "forecast_sha256": path.stem,
                    "rate": other["distribution"]["parameters"]["rate"]})
assert len(records) == game["forecast_count"]
print(json.dumps({"event_id": identity[0], "player_id": identity[1], "bundle_sha256": BUNDLE,
    "feature_sha256": FEATURE, "model_sha256": MODEL, "forecast_sha256": FORECAST,
    "game_receipt_sha256": GAME, "model_bytes": len(model_raw), "forecast_bytes": len(forecast_raw),
    "byte_identical": ["model", "forecast"], "model_version": PLUGIN_VERSION, "frozen_model_pin": PIN,
    "clocks": {"cutoff": cutoff.isoformat(), "freeze": freeze.isoformat(),
               "forecast": issued.isoformat(), "start": start.isoformat()},
    "opening_source_receipts": provenance, "derived_observations_matched": len(observations),
    "actual_abstention": abstentions[0], "nov21_reject_receipt_sha256": REJECT,
    "forecast_records": records, "certified_now": 0, "new_forecasts_written": 0}, indent=2, sort_keys=True))
