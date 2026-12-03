"""Opt-in offline smoke using pinned hoopR files and the #217 core functions."""

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

from research.nba_ws2.appearance_replay import evidence
from research.nba_ws2.daily_assist_adapter import digest
from research.nba_ws2.early_static import TORONTO, read
from research.nba_ws2.sequential_count_replay import CUP_FINAL_IDS

CORE_SHA = "dbf9eeb4ff5b3f420a055079ed33693b39a35b29e334fe498ac65d39542b62e6"
DAY = "2025-11-18"
ALIASES = {"NY": "NYK", "GS": "GSW", "SA": "SAS", "UTAH": "UTA",
           "NO": "NOP", "PHO": "PHX"}
FIELDS = {"points": "points", "rebounds": "rebounds", "assists": "assists",
          "threes": "three_point_field_goals_made"}


def historical_data(root):
    path = Path(__file__).resolve().parents[1] / "research/nba_ws2/APPEARANCE_STATIC_MANIFEST.json"
    manifest = json.loads(path.read_bytes())
    calendar_name, box_name = "nba_schedule_2026.csv", "player_box_2026.csv"
    schedule = read(root / calendar_name, manifest[calendar_name]["sha256"])
    player_box = read(root / box_name, manifest[box_name]["sha256"])
    games = {}
    for row in schedule:
        event_id = row["game_id"]
        if row["season_type"] != "2" or row["status_type_name"] != "STATUS_FINAL" or event_id in CUP_FINAL_IDS:
            continue
        start = datetime.fromisoformat(row["date"]).astimezone(timezone.utc)
        day = start.astimezone(TORONTO).date()
        if day > date.fromisoformat(DAY):
            continue
        sides = {side: ALIASES.get(row[f"{side}_abbreviation"], row[f"{side}_abbreviation"])
                 for side in ("home", "away")}
        event = {"id": event_id, "start": start.isoformat(), **sides, "status": "STATUS_FINAL"}
        games[event_id] = day, event, {row["home_id"]: sides["home"], row["away_id"]: sides["away"]}
    rows = defaultdict(list)
    for row in player_box:
        game = games.get(row["game_id"])
        minutes = evidence(row)
        if not game or not minutes or not row["athlete_id"].isdigit() or row["season_type"] != "2":
            continue
        if not all(row[column].isdigit() for column in FIELDS.values()):
            continue
        team = game[2].get(row["team_id"])
        if team is None:
            raise ValueError("static box and calendar team mismatch")
        for stat, column in FIELDS.items():
            rows[row["game_id"]].append({"player": row["athlete_id"], "team": team,
                                        "stat": stat, "value": int(row[column])})
    finals = {}
    for key, (day, event, _) in games.items():
        if rows[key]:
            observed = datetime.combine(day + timedelta(days=2), time.min, TORONTO)
            finals[key] = {"sport": "NBA", "event": event, "rows": rows[key], "source": {
                "observed_at": observed.isoformat(), "sha256": digest(rows[key]),
            }}
    targets = [{**event, "status": "STATUS_SCHEDULED"} for day, event, _ in games.values()
               if day.isoformat() == DAY]
    return targets, finals


def summarize(rows):
    count = len(rows)
    finite = sum(math.isfinite(log_loss) for _, log_loss in rows)
    return {"rows": count, "crps": sum(crps for crps, _ in rows) / count,
            "log_loss": sum(log_loss for _, log_loss in rows) / count if finite == count else None,
            "infinite_log_loss": count - finite}


def test_historical_native_schema_and_deadline(tmp_path):
    files = os.getenv("NBA_DAILY_STATIC_ROOT")
    core_file = os.getenv("NBA_DAILY_217_CORE")
    if not files or not core_file:
        pytest.skip("private static history and pinned #217 core file required")
    assert sha256(Path(core_file).read_bytes()).hexdigest() == CORE_SHA
    core = runpy.run_path(core_file)
    targets, finals = historical_data(Path(files))
    earliest = min(core["instant"](event["start"]) for event in targets)
    plan, = core["plans"](DAY, "NBA", targets, {"reconstructed": True}, earliest - timedelta(hours=6))
    cutoff = core["instant"](plan["opens_at"])
    generated = (cutoff + timedelta(minutes=10)).isoformat()
    history = [item for item in finals.values()
               if cutoff - core["LOOKBACK"] <= core["instant"](item["event"]["start"])
               and core["instant"](item["source"]["observed_at"]) <= cutoff]
    model = core["parameters"](history, cutoff)
    scores, ledger, model_hashes, packets = defaultdict(list), Counter(), {}, {}
    command = [sys.executable, "-m", "research.nba_ws2.daily_assist_adapter"]
    for event in targets:
        key = event["id"]
        bundle = {"plan": plan, "game_id": key, "as_of": plan["opens_at"], "finals": history,
                  "regular_season_event_ids": [key] + sorted(item["event"]["id"] for item in history)}
        source, packet, actual, grade = (tmp_path / f"{stem}-{key}.json"
                                          for stem in ("bundle", "packet", "actual", "grade"))
        source.write_text(json.dumps(bundle))
        subprocess.run([*command, "forecast", str(source), generated, str(packet)], check=True)
        sidecar = json.loads(packet.read_bytes())
        packets[key] = digest(sidecar)
        ledger["planned_candidates"] += sidecar["planned_candidates"]
        actual.write_text(json.dumps(finals[key]))
        subprocess.run([*command, "grade", str(packet), str(actual), str(grade)], check=True)
        compared = json.loads(grade.read_bytes())["models"]
        native = {(r["player"], r["team"]): r for r in core["forecast"](event, plan, model)
                  if r["stat"] == "assists" and r["status"] == "FORECAST"}
        common = set(native)
        for model_id, rows in compared.items():
            ledger[f"{model_id}_forecast_rows"] += rows["forecast_rows"]
            ledger[f"{model_id}_scored_rows"] += rows["scored_rows"]
            model_hashes[model_id] = rows["model_sha256"]
            common &= {(r["player"], r["team"]) for r in rows["rows"] if r["status"] == "SCORED"}
        ledger["all_models_common_rows"] += len(common)
        for model_id, rows in compared.items():
            scores[model_id].extend((r["crps"], r["log_loss"]) for r in rows["rows"]
                                    if r["status"] == "SCORED" and (r["player"], r["team"]) in common)
        outcome = {(r["player"], r["team"]): r["value"]
                   for r in finals[key]["rows"] if r["stat"] == "assists"}
        for ident in common:
            sample = [v for v, n in native[ident]["histogram"] for _ in range(n)]
            y = outcome[ident]
            crps = sum(abs(x - y) for x in sample) / len(sample) - sum(
                abs(x - z) for x in sample for z in sample) / (2 * len(sample) ** 2)
            p = sample.count(y) / len(sample)
            scores["PA-V25-FINAL-BOX-EMPIRICAL-1"].append((crps, -math.log(p) if p else math.inf))
    assert ledger["all_models_common_rows"] > 0
    evidence_file = os.getenv("NBA_DAILY_HISTORICAL_EVIDENCE")
    if evidence_file:
        report = {"day": DAY, "evidence": "historical_schema_and_reconstructed_deadline_simulation",
                  "core_sha256": CORE_SHA, "events": len(targets), "earlier_finals": len(history),
                  "plan_sha256": digest(plan), "packet_hashes": packets, "model_hashes": model_hashes,
                  "coverage": dict(ledger), "all_models_common_scores": {
                      model_id: summarize(rows) for model_id, rows in scores.items()}}
        Path(evidence_file).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
