from datetime import timedelta
import json
from pathlib import Path
import subprocess
import sys

import pytest

from research.daily_shadow import __main__ as daily
from scripts import v25_deadline_hosted as hosted
from test_nhl_daily_sog_sidecar import DAY, EVENT, TIP
from v2 import freeze_pipeline as core, freeze_sources as source


@pytest.fixture
def ordinary(tmp_path):
    at = TIP - timedelta(hours=4)
    plan, = core.plans(DAY, "NHL", [EVENT], {}, at)
    calls = []
    board = {"id": int(EVENT["id"]), "startTimeUTC": EVENT["start"], "gameState": "FUT",
             "homeTeam": {"abbrev": "TOR"}, "awayTeam": {"abbrev": "BOS"}}

    def fetch(url):
        calls.append(url)
        if url == source.board_url("NHL", DAY):
            doc = {"games": [board]}
        else:
            assert url == source.box_url("NHL", EVENT["id"])
            doc = {**board, "gameState": "FINAL", "playerByGameStats": {"homeTeam": {
                "forwards": [{"playerId": 1, "sog": 4, "toi": "17:00"}]}}}
        return source.source(url, json.dumps(doc).encode(), at)

    archive = hosted.Archive(tmp_path / "hosted", clock=lambda: at, fetch=fetch)
    history = []
    for idx in range(5):
        started = at - timedelta(days=idx + 1)
        history.append({"sport": "NHL", "event": {"id": str(idx), "start": core.stamp(started)},
                        "source": {"observed_at": core.stamp(started + timedelta(hours=3)), "sha256": "fixture"},
                        "rows": [{"player": pid, "team": "TOR", "stat": "shots on goal", "value": idx % 2}
                                 for pid in (("1", "2") if idx < 4 else ("1",))]})
    model = core.parameters(history, at)
    ref = core.digest(model)
    archive.put(f"models/{ref}.json", model)
    archive.put(f"days/{DAY}.json", {"day": DAY, "plans": [plan], "sports": {"NHL": {"status": "VERIFIED"}}})
    at = core.instant(plan["opens_at"])
    assert hosted.dispatch(archive, plan, ref) == {"FORECAST": 1}
    at = core.instant(plan["seal_at"])
    baseline = hosted.finalize(archive, plan)

    def set_time(value):
        nonlocal at
        at = value

    return archive, baseline, calls, plan, set_time


def snapshot(archive):
    return {p.relative_to(archive.root): p.read_bytes() for p in archive.root.rglob("*.json")}


def test_detached_daily_and_morning_cli(tmp_path, ordinary):
    archive, baseline, calls, plan, set_time = ordinary
    pool = tmp_path / "pool"
    sidecar = daily.SidecarArchive(archive.root, pool, archive.clock)
    before = snapshot(archive)
    emitted = daily.run(sidecar, DAY, "emit")["events"][EVENT["id"]]
    assert emitted == {"status": "FROZEN", "coverage": {"below_80_20_minimum": 1, "forecast_pairs": 1}}
    assert daily.run(sidecar, DAY, "emit")["events"][EVENT["id"]]["status"] == "EXISTING_SIDECAR"
    assert snapshot(archive) == before
    assert hosted.finalize(archive, plan) == baseline
    set_time(TIP + timedelta(hours=4))
    normal = tmp_path / "morning.json"
    normal.write_text(json.dumps({"day": "2026-11-26", "grades": hosted.grade(archive, [plan], DAY)}))
    before = snapshot(archive)
    count = len(calls)
    result = subprocess.run([sys.executable, "-m", "research.daily_shadow", "score", "--enable-nhl-sog", "--day", DAY,
                             "--archive", str(archive.root), "--pool", str(pool), "--normal-morning", str(normal)],
                            cwd=Path(__file__).resolve().parents[1], check=True, capture_output=True, text=True)
    report = json.loads(result.stdout)
    assert report["events"][EVENT["id"]]["status"] == "COMPARED"
    control, challenger = (report["models"][daily.adapter.SPEC[key]] for key in ("reference", "model"))
    assert control["paired_n"] == challenger["paired_n"] == 1
    assert control["common_finite_n"] == challenger["common_finite_n"] == 0
    assert control["infinite_log_loss"] == 1 and challenger["infinite_log_loss"] == 0
    assert report["pick_confidence"] is None
    assert len(calls) == count and snapshot(archive) == before


@pytest.mark.parametrize("fault", ["adapter_throw", "duplicate", "late", "future_readback",
                                  "expired_publication", "wrong_model", "target_history", "history_after_open"])
def test_blocked_shadow_keeps_primary_bytes_unchanged(tmp_path, ordinary, monkeypatch, fault):
    archive, baseline, _, plan, set_time = ordinary
    key = hosted.name(plan)
    path = f"seals/{key}.json"
    check_path = f"seals/{key}.check.json"
    seal, check = archive.get(path), archive.get(check_path)
    if fault == "duplicate":
        rows = seal["events"][EVENT["id"]]["result"]["rows"]
        rows.append(rows[0])
    if fault in {"wrong_model", "target_history", "history_after_open"}:
        result = seal["events"][EVENT["id"]]["result"]
        model = archive.get(f"models/{result['model_sha256']}.json")
        if fault == "wrong_model":
            model["model"] = "WRONG"
            result["model_sha256"] = core.digest(model)
            archive.put(f"models/{result['model_sha256']}.json", model)
        else:
            item = result["rows"][0]["history"][0]
            if fault == "target_history":
                item["event"] = EVENT["id"]
            else:
                item["observed_at"] = core.stamp(core.instant(plan["opens_at"]) + timedelta(microseconds=1))
    if fault in {"duplicate", "future_readback", "wrong_model", "target_history", "history_after_open"}:
        check["sha256"] = core.digest(seal)
        if fault == "future_readback":
            check["observed_at"] = core.stamp(core.instant(plan["deadline"]) + timedelta(microseconds=1))
        for filename, body in ((path, seal), (check_path, check)):
            archive.path(filename).unlink()
            archive.put(filename, body)
    if fault == "late":
        set_time(core.instant(plan["deadline"]))
    if fault == "adapter_throw":
        def fail(*args):
            raise RuntimeError("synthetic")
        monkeypatch.setattr(daily.adapter, "freeze_archive", fail)
    before = snapshot(archive)
    pool = tmp_path / "pool"
    sidecar = daily.SidecarArchive(archive.root, pool, archive.clock)
    if fault == "expired_publication":
        normal_put = sidecar.put

        def put_and_expire(path, body):
            result = normal_put(path, body)
            set_time(core.instant(plan["deadline"]))
            return result

        monkeypatch.setattr(sidecar, "put", put_and_expire)
    status = daily.run(sidecar, DAY, "emit")["events"][EVENT["id"]]["status"]
    assert status == {"late": "DEADLINE_PASSED", "wrong_model": "EMPIRICAL_ORIGIN_INVALID", "duplicate": "EMPIRICAL_ORIGIN_INVALID",
                      "expired_publication": "SIDECAR_MISSED_DEADLINE_OR_UNREADABLE"}.get(fault, "BLOCKED")
    assert snapshot(archive) == before
    assert not list(pool.rglob("*.ready.json"))
    if fault in {"adapter_throw", "late", "expired_publication"}:
        assert hosted.finalize(archive, plan) == baseline


def test_nonfinal_event_cannot_contribute_even_with_scored_rows(tmp_path, ordinary):
    archive, _, _, plan, set_time = ordinary
    sidecar = daily.SidecarArchive(archive.root, tmp_path / "pool", archive.clock)
    assert daily.run(sidecar, DAY, "emit")["events"][EVENT["id"]]["status"] == "FROZEN"
    set_time(TIP + timedelta(hours=4))
    normal = hosted.grade(archive, [plan], DAY)
    reference = normal[plan["key"]]
    key = hosted.name(plan)
    grade = archive.get(f"grades/{DAY}/{key}-{reference['report_sha256']}.json")
    assert grade["events"][EVENT["id"]]["rows"][0]["status"] == "SCORED"
    grade["events"][EVENT["id"]]["status"] = "NOT_FINAL"
    reference["report_sha256"] = core.digest(grade)
    archive.put(f"grades/{DAY}/{key}-{reference['report_sha256']}.json", grade)
    result = daily.run(sidecar, DAY, "score", {"day": "2026-11-26", "grades": normal})
    assert result["events"][EVENT["id"]] == {"status": "BLOCKED", "reason": "SCORED_ROW_IN_NONFINAL_EVENT"}
    assert all(arm["paired_n"] == 0 for arm in result["models"].values())
    assert not list((tmp_path / "pool").rglob("*.comparison-*.json"))


def test_cli_defaults_off_without_reading_any_input(tmp_path):
    result = subprocess.run([sys.executable, "-m", "research.daily_shadow", "emit", "--day", DAY,
                             "--archive", str(tmp_path / "missing"), "--pool", str(tmp_path / "pool")],
                            check=True, capture_output=True, text=True)
    assert json.loads(result.stdout)["status"] == "DISABLED"
    assert not list(tmp_path.iterdir())
