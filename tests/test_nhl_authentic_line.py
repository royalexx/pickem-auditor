from datetime import datetime, timezone

import pytest

from research.nhl_authentic_line.replay import has_book_match, probabilities, quote_key, score


def test_frozen_laws_handle_push_at_integer_but_not_half_line():
    for law in probabilities([0, 1, 2, 2, 4],2):
        assert sum(law) == pytest.approx(1)
        assert law[1] > 0
    empirical, mixed = probabilities([0, 1, 2, 2, 4],2.5)
    assert empirical == pytest.approx([.8,0,.2])
    assert mixed[1] == 0 and sum(mixed) == pytest.approx(1)
    with pytest.raises(ValueError,match="Unsupported"):
        probabilities([1,2,3,4,5],2.25)


def quote_fixture():
    quote = dict(sport="NHL", stat="shots on goal",event_id_namespace="propline",event_id="12",
                 event_start="2026-11-12T00:00:00Z",team="A",opponent="B",player="Fixture Player",
                 book="book",line=2.5,over_odds=-110,under_odds=-110)
    row = {**quote,"reference_line":2.5,"market":{"books":[
        dict(book="book",line=2.5,over=-110,under=-110,retrieved_at="2026-11-11T21:00:00Z")]}}
    return quote,row


def test_exact_collector_quote_binding_and_cutoff():
    quote,row = quote_fixture()
    original = {quote_key(quote):{datetime(2026,11,11,21,tzinfo=timezone.utc)}}
    captured = set(original)
    cutoff = datetime(2026,11,11,23,tzinfo=timezone.utc)
    assert has_book_match(row,original,captured,cutoff)
    assert not has_book_match(dict(row,event_id_namespace="nhl"),original,captured,cutoff)
    assert not has_book_match(row,original,set(),cutoff)
    row["market"]["books"][0]["retrieved_at"] = "2026-11-11T23:00:01Z"
    assert not has_book_match(row,original,captured,cutoff)


def test_score_rejects_changed_forecast_lock_before_target_read(tmp_path):
    lock = tmp_path/"lock.json"
    lock.write_text("{}")
    with pytest.raises(ValueError,match="lock digest"):
        score(lock,"bad")


def test_pregame_lock_bytes_independent_of_deleted_reordered_and_mutated_morning(tmp_path,monkeypatch):
    import json
    from research.nhl_authentic_line import replay

    quote,row = quote_fixture()
    row.update(player_id="42",home_team="A",away_team="B",inputs={
        "availability_issue":"STATUS_NOT_VERIFIED","data_veto":"yes"
    }, phase0r_original_source_certified=True, input_freeze_at="2026-11-11T21:05:00Z",
        forecast_at="2026-11-11T21:06:00Z")
    raw = dict(quote,retrieved_at="2026-11-11T21:00:00Z")
    snapshot = {"observed_at":"2026-11-11T21:02:00Z","snapshot_sha256":"fixture",
                "quotes":[dict(quote,archive_observed_at="2026-11-11T21:02:00Z",
                               market_updated_at="2026-11-11T21:00:00Z")]}
    observations = [{"id":str(i),"date":f"2026-11-0{i}","value":i,"workload":17} for i in range(1,6)]
    usage = {"player_id":42,"team":"A","sport":"NHL","stat":"shots on goal",
             "retrieved_at":"2026-11-11T21:02:00Z","observations":observations}
    originals = [dict(row,side=side) for side in ("over","under")]
    pre = {"forecasts":originals,"captured_at_utc":"2026-11-11T21:10:00Z",
           "phase0_source_input_archive":[],"market_quote_archive":[snapshot],"source_quotes":[raw]}
    monkeypatch.setattr(replay,"receipt",lambda row,kind,*args:
                        json.dumps(raw if kind=="original_book_quotes" else usage).encode())
    monkeypatch.setattr(replay,"official_history",lambda _:(
        {(obs["id"],"42"):(obs["date"],"A",obs["value"]) for obs in observations},{}))
    reads = []

    def load(path):
        reads.append(path)
        if path == replay.AFTERNOON:
            return pre,"fixture"
        if morning is None:
            raise FileNotFoundError("removed scoring export")
        return {"settlements":morning},"irrelevant digest"

    monkeypatch.setattr(replay,"load",load)
    locked = []
    for i,morning in enumerate((originals, None, list(reversed(originals)),
                                [dict(item,reference_line=99,actual_stat=100) for item in originals])):
        path = tmp_path/f"lock-{i}.json"
        assert replay.prepare(path)["locked"] == 1
        locked.append(path.read_bytes())
    assert len(set(locked)) == 1
    assert reads == [replay.AFTERNOON]*4


def test_five_repeated_games_cannot_supply_five_prior_outcomes():
    from research.nhl_authentic_line.replay import prior_counts

    valid = {"id":"1","date":"2026-11-10","value":3,"workload":16}
    with pytest.raises(ValueError,match="Duplicate prior official game"):
        prior_counts([dict(valid) for _ in range(5)],("g","42","A","2.5"),{("1","42"):("2026-11-10","A",3)})


def test_late_collector_envelope_rejected_even_with_earlier_quote_clock():
    from research.nhl_authentic_line.replay import captured_quotes

    quote,_ = quote_fixture()
    snap = {"observed_at":"2026-11-11T23:00:00.000001Z","quotes":[
        dict(quote,archive_observed_at="2026-11-11T22:59:00Z",market_updated_at="2026-11-11T22:59:00Z")]}
    with pytest.raises(ValueError,match="Enclosing collector"):
        captured_quotes(snap,datetime(2026,11,11,23,tzinfo=timezone.utc))


def test_missing_or_repriced_morning_lines_do_not_score():
    from collections import Counter
    from research.nhl_authentic_line.replay import contract, scoreable_morning

    _,row = quote_fixture()
    row.update(player_id="42",home_team="A",away_team="B",phase0r_original_source_certified=True,
               inputs={"availability_issue":"STATUS_NOT_VERIFIED","data_veto":"yes"})
    key = contract(row)
    locked = [{"key":key,"namespace":"propline","start":row["event_start"],"home":"A","away":"B",
               "availability":"STATUS_NOT_VERIFIED"}]
    opportunities = [dict(row,side=side) for side in ("over","under")]
    assert scoreable_morning(locked,opportunities,Counter()) == {key}
    missing,changed,line_absent = Counter(),Counter(),Counter()
    assert not scoreable_morning(locked,[],missing)
    assert not scoreable_morning(locked,[dict(item,reference_line=3) for item in opportunities],changed)
    assert not scoreable_morning(locked,[dict(item,reference_line=None) for item in opportunities],line_absent)
    assert missing["morning_unavailable_contract"] == 1
    assert changed["morning_mismatched_contract"] == 1
    assert changed["morning_only_contracts"] == 1
    assert line_absent["morning_mismatched_contract"] == 1
