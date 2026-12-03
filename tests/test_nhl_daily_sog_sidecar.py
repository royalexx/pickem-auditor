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
    with pytest.raises(ValueError,match="does not bind"):
        grade_archive(archive,plan,dict(normal,seal_sha256="wrong"))


def test_missing_or_expired_seal_abstains_without_fetch(tmp_path):
    plan, = core.plans(DAY,"NHL",[EVENT],{},TIP-timedelta(hours=4))
    archive = hosted.Archive(tmp_path,clock=lambda:TIP,fetch=lambda _:pytest.fail("sidecar must be fetch free"))
    assert freeze_archive(archive,plan) == "NO_ON_TIME_EMPIRICAL_SEAL"
    assert grade_archive(archive,plan,{}) == {"status":"SIDECAR_UNAVAILABLE"}
