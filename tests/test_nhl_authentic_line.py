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
