import importlib
from pathlib import Path

import pytest


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("research.nba_ws2.archived_authentic_line")


def test_integer_push_and_fractional_counts_are_separate(adapter):
    assert adapter.categorical_count_score([2.], 2., 2)["outcome"] == "push"
    assert adapter.categorical_count_score([2.], 2.5, 2)["outcome"] == "under"
    assert adapter.categorical_count_score([2.], 2.5, 3)["outcome"] == "over"
    assert adapter.categorical_count_score([0.], .5, 2)["infinite_log_loss"]
    with pytest.raises(ValueError, match="unsupported"):
        adapter.categorical_count_score([2.], 2.25, 2)
    with pytest.raises(ValueError, match="played count"):
        adapter.categorical_count_score([2.], 2., None)


def test_receipt_binding_rejects_other_market_line_or_late_clock(adapter):
    timestamp = "2026-11-11T21:00:00Z"
    book = {"book": "Pinnacle", "line": 3.5, "over": -110, "under": -110, "retrieved_at": timestamp}
    row = {"game_date": "2026-11-11", "event_id_namespace": "propline", "event_id": "x",
           "event_start": "2026-11-12T00:00:00Z", "team": "BOS", "opponent": "NYK",
           "player": "Example", "reference_line": 3.5, "stat": "assists", "side": "over",
           "market": {"books": [book], "retrieved_at": timestamp}}
    evaluated = {"line": 3.5, "side": "over", "market_retrieved_at": timestamp, "books": [
        {"book": "Pinnacle", "book_side": "over", "line": 3.5, "target": -110, "other": -110}]}

    class Archive:
        def get(self, row, collection, cutoff):
            if collection == "original_book_quotes":
                return [{adapter.book_key(original, book)}]
            return [evaluated]

    original = dict(row)
    cutoff = adapter.utc("2026-11-11T21:01:00Z")
    assert adapter.quote_match(row, Archive(), cutoff)
    assert not adapter.quote_match({**row, "event_id": "other"}, Archive(), cutoff)
    assert not adapter.quote_match({**row, "reference_line": 4.5}, Archive(), cutoff)
    assert not adapter.quote_match(row, Archive(), adapter.utc("2026-11-11T20:59:00Z"))
