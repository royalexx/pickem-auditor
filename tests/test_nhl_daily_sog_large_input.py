"""Run the detached fixture path without using the real denied archive."""
from datetime import timedelta
from hashlib import sha256
import json
import subprocess
import sys

import pytest

from research.nhl_daily_sog.adapter import freeze_archive
from research.nhl_daily_sog.local_summary import MAX_RESULT_BYTES, encoded_summary
from scripts import v25_deadline_hosted as hosted
from v2 import freeze_pipeline as core, freeze_sources as source


@pytest.fixture
def oversized(tmp_path):
    day = "2026-01-11"
    start = core.instant(day+"T22:00:00Z")
    at = start-timedelta(hours=5)
    game = {"id":"2025020687","start":core.stamp(start),"home":"TOR","away":"BOS","status":"FUT"}
    plan, = core.plans(day,"NHL",[game],{},at)
    fixture = {"id":int(game["id"]),"startTimeUTC":game["start"],"gameState":"FUT",
               "homeTeam":{"abbrev":"TOR"},"awayTeam":{"abbrev":"BOS"}}
    calls = []

    def fetch(url):
        calls.append(url)
        if url == source.board_url("NHL",day):
            document = {"games":[fixture]}
        else:
            assert url == source.box_url("NHL",game["id"])
            document = {**fixture,"gameState":"FINAL","playerByGameStats":{"homeTeam":{
                "forwards":[{"playerId":pid,"toi":"16:12","sog":pid%6} for pid in range(1,61)]}}}
        return source.source(url,json.dumps(document).encode(),at)

    archive = hosted.Archive(tmp_path,clock=lambda:at,fetch=fetch)
    finals = []
    for index in range(8):
        tip = at-timedelta(days=index+1)
        finals.append({"sport":"NHL","event":{"id":str(2025020001+index),"start":core.stamp(tip)},
                       "source":{"observed_at":core.stamp(tip+timedelta(hours=3)),
                                 "sha256":str(index)*64,"ref":str(index+1)*64},
                       "rows":[{"player":str(pid),"team":"TOR","value":(pid+index)%4,
                                "stat":"shots on goal"} for pid in range(1,65)]})
    model = core.parameters(finals,at)
    ref = core.digest(model)
    archive.put(f"models/{ref}.json",model)
    at = core.instant(plan["opens_at"])
    assert hosted.dispatch(archive,plan,ref) == {"FORECAST":1}
    at = core.instant(plan["seal_at"])
    assert hosted.finalize(archive,plan)["rows"] == {"FORECAST":64}
    assert freeze_archive(archive,plan) == "FROZEN"
    key = hosted.name(plan)
    assert archive.path(f"seals/{key}.json").stat().st_size > 65536
    at = start+timedelta(hours=4)
    summary = hosted.grade(archive,[plan],day)[plan["key"]]
    grade_ref = summary["report_sha256"]
    assert summary["rows"] == {"SCORED":60,"NO_EXPLICIT_PLAYED_STAT":4}
    return archive,plan,grade_ref,calls


def test_oversized_ordinary_seal_and_existing_sidecar_are_read_locally(oversized, monkeypatch):
    archive,plan,grade_ref,calls = oversized
    before = calls.copy()
    files = {path:sha256(path.read_bytes()).hexdigest() for path in archive.root.rglob("*.json")}
    monkeypatch.setattr(archive,"put",lambda *_:pytest.fail("aggregate must be read-only"))
    local = encoded_summary(archive,plan["key"],grade_ref)
    command = [sys.executable,"-m","research.nhl_daily_sog.local_summary",
               str(archive.root),plan["key"],grade_ref]
    assert subprocess.check_output(command) == local
    assert len(local) <= MAX_RESULT_BYTES
    assert calls == before
    assert files == {path:sha256(path.read_bytes()).hexdigest() for path in archive.root.rglob("*.json")}
    result = json.loads(local)
    key = hosted.name(plan)
    grade = archive.get(f"grades/{plan['day']}/{key}-{grade_ref}.json")
    assert result["event_id"] == "2025020687"
    assert result["official_grade_sha256"] == grade_ref
    assert result["final_source_sha256"] == grade["events"]["2025020687"]["final_source"]["sha256"]
    assert result["forecast_cutoff_at"] == plan["deadline"]
    assert result["coverage"] == {"forecast_pairs":64,"no_explicit_played_grade":4,"paired":60,"ranked":0}
    assert "rows" not in result and "pairs" not in result


@pytest.mark.parametrize("artifact",["sidecar","seal"])
def test_one_microsecond_after_cutoff_is_rejected(oversized,artifact):
    archive,plan,grade_ref,_ = oversized
    key = hosted.name(plan)
    path = (f"research/nhl-sog-80-20/{key}.ready.json" if artifact == "sidecar"
            else f"seals/{key}.check.json")
    body = archive.get(path)
    body["read_at" if artifact=="sidecar" else "observed_at"] = core.stamp(
        core.instant(plan["deadline"])+timedelta(microseconds=1))
    envelope = {"sha256":core.digest(body),"body":body}
    archive.path(path).write_text(core.canonical(envelope)+"\n")
    with pytest.raises(ValueError,match="missed the immutable forecast cutoff"):
        encoded_summary(archive,plan["key"],grade_ref)


def test_content_addressed_wrong_final_source_rejected(oversized):
    archive,plan,grade_ref,_ = oversized
    key = hosted.name(plan)
    grade = archive.get(f"grades/{plan['day']}/{key}-{grade_ref}.json")
    grade["events"]["2025020687"]["final_source"]["url"] = source.box_url("NHL","2025020688")
    wrong = core.digest(grade)
    archive.put(f"grades/{plan['day']}/{key}-{wrong}.json",grade)
    with pytest.raises(ValueError,match="No source-bound official final"):
        encoded_summary(archive,plan["key"],wrong)
