from datetime import timedelta
import json

import pytest

from research.nhl_daily_sog.adapter import freeze_archive, grade_archive
from scripts import v25_deadline_hosted as hosted
from v2 import freeze_pipeline as core, freeze_sources as source

DAY = "2026-11-25"
TIP = core.instant(f"{DAY}T22:00:00Z")
EVENT = {"id":"2026020210","start":core.stamp(TIP),"home":"TOR","away":"BOS","status":"FUT"}


def test_actual_hosted_runner_with_injected_clock_and_normal_nhl_grade(tmp_path):
    at = TIP-timedelta(hours=4)
    plan, = core.plans(DAY,"NHL",[EVENT],{},at)
    observations = []
    for i in range(5):
        started = at-timedelta(days=i+1)
        rows = [{"team":"TOR","player":pid,"stat":"shots on goal","value":i%2}
                for pid in (("1","2","3") if i<4 else ("1","3"))]
        observations.append({"sport":"NHL","event":{"id":str(2026020001+i),"start":core.stamp(started)},
                             "rows":rows,"source":{"observed_at":core.stamp(started+timedelta(hours=3)),"sha256":"fixture"}})
    model = core.parameters(observations,at)
    board = {"id":int(EVENT["id"]),"startTimeUTC":EVENT["start"],"gameState":"FUT",
             "homeTeam":{"abbrev":"TOR"},"awayTeam":{"abbrev":"BOS"}}
    calls = []

    def fetch(url):
        calls.append(url)
        if url == source.board_url("NHL",DAY):
            payload = {"games":[board]}
        else:
            assert url == source.box_url("NHL",EVENT["id"])
            payload = {**board,"gameState":"FINAL","playerByGameStats":{"homeTeam":{
                "forwards":[{"playerId":1,"sog":4,"toi":"17:10"},{"playerId":2,"sog":1,"toi":"12:10"}]}}}
        return source.source(url,json.dumps(payload).encode(),at)

    archive = hosted.Archive(tmp_path,clock=lambda:at,fetch=fetch)
    ref = core.digest(model)
    archive.put(f"models/{ref}.json",model)
    at = core.instant(plan["opens_at"])
    assert hosted.dispatch(archive,plan,ref) == {"FORECAST":1}
    at = core.instant(plan["seal_at"])
    assert hosted.finalize(archive,plan)["status"] == "SEALED"
    assert freeze_archive(archive,plan) == "FROZEN"
    assert freeze_archive(archive,plan) == "EXISTING_SIDECAR"
    at = TIP+timedelta(hours=3)
    result = hosted.grade(archive,[plan],DAY)[plan["key"]]
    key = hosted.name(plan)
    normal = archive.get(f"grades/{DAY}/{key}-{result['report_sha256']}.json")
    before = len(calls)
    comparison = grade_archive(archive,plan,normal)
    assert len(calls) == before
    assert sum(url == source.box_url("NHL",EVENT["id"]) for url in calls) == 1
    assert comparison["coverage"] == {"below_80_20_minimum":1,"forecast_pairs":2,
                                      "no_explicit_played_grade":1,"paired":1,"ranked":0}
    assert comparison["summary"]["reference"]["log_loss"] == "infinite"
    assert 0 < comparison["summary"]["challenger"]["log_loss"] < 10
    assert comparison["rows"][0]["actual"] == 4
    contradictory = {**normal, "events": {EVENT["id"]: {**normal["events"][EVENT["id"]], "status": "NOT_FINAL"}}}
    rejected = grade_archive(archive,plan,contradictory)
    assert rejected["coverage"]["paired"] == 0
    assert rejected["coverage"]["no_explicit_played_grade"] == 2
    assert rejected["rows"] == []
    with pytest.raises(ValueError,match="does not bind"):
        grade_archive(archive,plan,dict(normal,seal_sha256="wrong"))


def test_missing_or_expired_seal_abstains_without_fetch(tmp_path):
    plan, = core.plans(DAY,"NHL",[EVENT],{},TIP-timedelta(hours=4))
    archive = hosted.Archive(tmp_path,clock=lambda:TIP,fetch=lambda _:pytest.fail("sidecar must be fetch free"))
    assert freeze_archive(archive,plan) == "NO_ON_TIME_EMPIRICAL_SEAL"
    assert grade_archive(archive,plan,{}) == {"status":"SIDECAR_UNAVAILABLE"}


@pytest.mark.parametrize(("defect", "expected"), [
    ("wrong_model_id", "EMPIRICAL_ORIGIN_INVALID"),
    ("late_readback", "NO_ON_TIME_EMPIRICAL_SEAL"),
    ("target_in_history", "EMPIRICAL_ORIGIN_INVALID"),
    ("late_history", "EMPIRICAL_ORIGIN_INVALID"),
    ("late_model", "EMPIRICAL_ORIGIN_INVALID"),
    ("missing_artifact", "EMPIRICAL_ORIGIN_INVALID"),
    ("none", "FROZEN"),
])
def test_pregame_origin_rejects_invalid_facts_even_with_valid_content_hashes(tmp_path, defect, expected):
    plan, = core.plans(DAY, "NHL", [EVENT], {}, TIP-timedelta(hours=4))
    opening, sealing, deadline = (core.instant(plan[key]) for key in ("opens_at","seal_at","deadline"))
    history = []
    for index in range(5):
        start = opening-timedelta(days=5-index)
        history.append({"event":str(2026020001+index), "team":"TOR","value":index,
                        "start":core.stamp(start),"observed_at":core.stamp(start+timedelta(hours=3)),
                        "source":"fixture","source_ref":None})
    model = {"model":core.MODEL,"prepared_at":core.stamp(opening),
             "candidates":[{"sport":"NHL","player":"1","team":"TOR","stat":"shots on goal","observations":history}]}
    rows = core.forecast(EVENT,plan,model)
    if defect == "wrong_model_id":
        model["model"] = "WRONG"
    elif defect == "target_in_history":
        history[-1]["event"] = EVENT["id"]
    elif defect == "late_history":
        history[-1]["observed_at"] = core.stamp(opening+timedelta(microseconds=1))
    elif defect == "late_model":
        model["prepared_at"] = core.stamp(opening+timedelta(microseconds=1))
    ref = core.digest(model)
    plan_hash = core.digest(plan)
    seal = {"plan":plan,"plan_sha256":plan_hash,"sealed_at":core.stamp(sealing),
            "deadline_missed":False,"shadow_only":True,"events":{EVENT["id"]:{
                "plan_sha256":plan_hash,"at":core.stamp(opening),"result":{
                    "status":"FORECAST","rows":rows,"model_sha256":ref,"recheck":None}}}}
    checked = {"sha256":core.digest(seal),"on_time":True,
               "observed_at":core.stamp(deadline+timedelta(microseconds=1) if defect=="late_readback" else sealing)}
    archive = hosted.Archive(tmp_path,clock=lambda:sealing+timedelta(seconds=1),
                             fetch=lambda _:pytest.fail("No source fetch in daily sidecar"))
    if defect != "missing_artifact":
        archive.put(f"models/{ref}.json",model)
    key = hosted.name(plan)
    archive.put(f"seals/{key}.json",seal)
    archive.put(f"seals/{key}.check.json",checked)
    assert freeze_archive(archive,plan) == expected
    assert (archive.get(f"research/nhl-sog-80-20/{key}.json") is not None) == (defect=="none")
