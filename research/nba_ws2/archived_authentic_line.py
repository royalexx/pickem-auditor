"""Redacted NBA archive admissibility check. Target results are never opened."""

import argparse
import base64
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
from zoneinfo import ZoneInfo

from scripts.odds_providers import normalize_player, normalize_team
from v2.contracts import PoissonDistribution
from v2.nba_opportunity import utc
from v2.evaluation import categorical_brier

STATS = ("assists", "points", "rebounds")
TORONTO = ZoneInfo("America/Toronto")
MORNING = "f42d2093e02e4563de31806bfaf75ce8fcf63b2f6e3804a65368522681ae98c7"
PREGAME = "671f4c5fabc5b1df44be4b4c72959fecb252f5ab01ddc1d434b5f02418787951"


def read(path, expected=None):
    with path.open("rb") as stream:
        digest = sha256(stream.read()).hexdigest()
    if expected and digest != expected:
        raise ValueError("archive input hash differs from published pin")
    with gzip.open(path, "rt") as stream:
        return json.load(stream), digest


def line(value):
    try:
        parsed = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid count line") from exc
    if not parsed.is_finite() or parsed < 0 or parsed * 2 != (parsed * 2).to_integral_value():
        raise ValueError("unsupported count line")
    return parsed


def identity(row):
    return (row["game_date"], row["event_id_namespace"], str(row["event_id"]),
            utc(row["event_start"]), normalize_team(row["team"]), normalize_team(row["opponent"]),
            str(row["player_id"]), row["stat"], line(row["reference_line"]))


def book_key(row, book):
    return (row["game_date"], row["event_id_namespace"], str(row["event_id"]),
            utc(row["event_start"]), normalize_team(row["team"]), normalize_team(row["opponent"]),
            normalize_player(row["player"]), row["stat"], book["book"], line(book["line"]),
            book["over"], book["under"], utc(book["retrieved_at"]))


def collector_key(raw):
    return book_key(raw, {"book": raw["book"], "line": raw["line"], "over": raw["over_odds"],
                          "under": raw["under_odds"], "retrieved_at": raw["retrieved_at"]})


class Receipts:
    def __init__(self, packet):
        archive = packet["phase0_source_input_archive"]
        self.blobs = {item["path"]: item for item in archive}
        if len(self.blobs) != len(archive):
            raise ValueError("duplicate receipt path")
        self.cache = {}

    def get(self, row, family, cutoff):
        output = []
        for receipt in row["source_receipts"]:
            path = receipt["archive_path"]
            if not path.startswith(family + "/") or receipt["status"] != "verified":
                continue
            if not utc(receipt["retrieved_at"]) <= utc(receipt["observed_at"]) <= cutoff:
                continue
            if path not in self.cache:
                item = self.blobs.get(path)
                if item is None:
                    continue
                payload = base64.b64decode(item["content_b64"], validate=True)
                digest = sha256(payload).hexdigest()
                if len(payload) != item["bytes"] or digest != item["sha256"]:
                    raise ValueError("original source hash or length mismatch")
                if family == "original_book_quotes":
                    records = map(json.loads, payload.splitlines())
                    document = {collector_key(q) for q in records if q["sport"] == "NBA"}
                else:
                    document = json.loads(payload)
                self.cache[path] = digest, document
            digest, document = self.cache[path]
            if digest == receipt["content_sha256"]:
                output.append(document)
        return output


def quote_match(row, receipts, cutoff):
    books = row["market"]["books"]
    original = receipts.get(row, "original_book_quotes", cutoff)
    evaluated = receipts.get(row, "evaluated_market", cutoff)
    if len(original) != 1 or len(evaluated) != 1 or not books:
        return False
    definition = evaluated[0]
    side = row["side"].casefold()
    other = "under" if side == "over" else "over"
    projected = sorted((b["book"], line(b["line"]), b[side], b[other]) for b in books)
    evaluated_books = sorted((b["book"], line(b["line"]), b["target"], b["other"])
                             for b in definition["books"])
    if (projected != evaluated_books or line(definition["line"]) != line(row["reference_line"])
            or definition["side"] != row["side"]
            or any(b["book_side"].casefold() != side for b in definition["books"])
            or utc(definition["market_retrieved_at"]) != utc(row["market"]["retrieved_at"])):
        return False
    return all(line(book["line"]) == line(row["reference_line"])
               and utc(book["retrieved_at"]) <= cutoff
               and book_key(row, book) in original[0] for book in books)


def archive_hash(document, field):
    raw = json.dumps({k: v for k, v in document.items() if k != field},
                     sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return sha256(raw.encode()).hexdigest()


def independent_capture_index(before, cutoff):
    keys = set()
    for capture in before["market_quote_archive"]:
        observed = utc(capture["observed_at"])
        if capture["snapshot_sha256"] != archive_hash(capture, "snapshot_sha256"):
            raise ValueError("prefreeze quote snapshot hash mismatch")
        if observed > cutoff:
            continue
        for quote in capture["quotes"]:
            if quote["sport"] != "NBA":
                continue
            if quote["quote_sha256"] != archive_hash(quote, "quote_sha256"):
                raise ValueError("prefreeze quote digest mismatch")
            if utc(quote["archive_observed_at"]) != observed:
                raise ValueError("prefreeze quote capture clocks disagree")
            updated = utc(quote["market_updated_at"])
            if updated <= observed < utc(quote["event_start"]):
                keys.add(collector_key({**quote, "retrieved_at": quote["market_updated_at"]}))
    return keys


def audit(morning, before, earlier):
    cutoff = utc(before["captured_at_utc"])
    date_key = morning["game_date"]
    if before["game_date"] != date_key or cutoff.astimezone(TORONTO).date().isoformat() != date_key:
        raise ValueError("pregame cutoff and Toronto date disagree")
    entries = defaultdict(list)
    for row in morning["settlements"]:
        if row.get("sport") == "NBA" and row.get("stat") in STATS:
            entries[identity(row)].append(row)
    original_rows = defaultdict(list)
    for row in before["forecasts"]:
        if row.get("sport") == "NBA" and row.get("stat") in STATS:
            original_rows[identity(row), row["side"]].append(row)
    receipts = Receipts(before)
    independent = independent_capture_index(before, cutoff)
    metrics, games, starts = defaultdict(Counter), defaultdict(set), set()
    target_teams, original_times = set(), set()
    for key, rows in entries.items():
        day, namespace, event_id, start, team, _, _, stat, _ = key
        if day != date_key or start.astimezone(TORONTO).date().isoformat() != day or start <= cutoff:
            raise ValueError("candidate violates common pregame cutoff or Toronto date")
        starts.add(start)
        if stat == "assists":
            target_teams.add(team)
        games[stat].add((namespace, event_id))
        stat_counts = metrics[stat]
        stat_counts["contracts"] += 1
        stat_counts["exported_side_rows"] += len(rows)
        sides = {row["side"].casefold() for row in rows}
        recorded = len(rows) == 2 and sides == {"over", "under"}
        stat_counts["one_over_one_under"] += recorded
        stat_counts["all_sides_export_flag"] += all(row.get("phase0r_original_source_certified") is True for row in rows)
        if not recorded:
            continue
        original = [original_rows[key, row["side"]] for row in rows]
        if not all(len(x) == 1 for x in original):
            continue
        originals = [x[0] for x in original]
        if not all(a["run_id"] == m["run_id"] and a["source_receipts"] == m["source_receipts"]
                   and a["market"]["books"] == m["market"]["books"]
                   and utc(a["input_freeze_at"]) <= cutoff
                   for a, m in zip(originals, rows)):
            continue
        stat_counts["bound_to_pregame_export"] += 1
        original_times.update(utc(row["input_freeze_at"]) for row in originals)
        flags = [receipts.get(row, "evaluated_candidate", cutoff) for row in originals]
        if any(bool(doc.get("availability_issue")) for docs in flags for doc in docs):
            stat_counts["original_availability_veto"] += 1
        if any(bool(doc.get("hard_veto") or doc.get("data_veto")) for docs in flags for doc in docs):
            stat_counts["original_hard_or_data_veto"] += 1
        stat_counts["all_sides_prior_unsupported"] += all(r.get("prior_supported") is False for r in originals)
        stat_counts["any_archived_event_context"] += any(
            bool(doc.get("event_context")) for docs in flags for doc in docs)
        if all(quote_match(row, receipts, cutoff) for row in originals):
            stat_counts["both_sides_quote_receipt_verified"] += 1
        if all(book_key(row, book) in independent for row in originals for book in row["market"]["books"]):
            stat_counts["all_books_timestamped_capture_matched"] += 1

    raw_ids, histories = set(), defaultdict(set)
    for packet in earlier:
        observed = utc(packet["captured_at_utc"])
        if observed > cutoff:
            continue
        for item in (packet.get("raw_completed_game_sources") or {}).get("NBA", []):
            header = item["header"]
            event, = header["competitions"]
            if (event["status"]["type"]["completed"] is not True
                    or utc(event["date"]) >= observed):
                continue
            key = str(event["id"])
            raw_ids.add(key)
            for team in event["competitors"]:
                histories[normalize_team(team["team"]["abbreviation"])].add(key)
    hist = Counter(len(histories[team]) for team in target_teams)
    if (not entries or not all(m["original_hard_or_data_veto"] == m["contracts"] for m in metrics.values())
            or max(hist, default=0) >= 5):
        raise ValueError("archive no longer satisfies the pinned abstention case")
    return {
        "original_row_freeze_range": [min(original_times).isoformat(), max(original_times).isoformat()],
        "evidence": "offline_forecast_side_admissibility_only",
        "toronto_date": date_key, "common_freeze_at": cutoff.isoformat(),
        "earliest_candidate_start": min(starts).isoformat(),
        "per_stat": {stat: dict(counts, games=len(games[stat])) for stat, counts in metrics.items()},
        "morning_quote_arrays": {k: len(morning[k]) for k in ("source_quotes", "market_quote_archive")},
        "pregame_quote_capture_observed_at": [capture["observed_at"] for capture in before["market_quote_archive"]],
        "precutoff_archived_nba_final_id_upper_bound": len(raw_ids),
        "assist_team_raw_final_count_histogram_upper_bound": {str(k): v for k,v in sorted(hist.items())},
        "complete_prior_assist_pool_teams": 0 if max(hist, default=0) < 5 else None,
        "eligible_forecasts": 0, "scored_contracts": 0, "target_actuals_opened": False,
        "disposition": "ABSTAIN_ORIGINAL_VETO_AND_UNAVAILABLE_MODEL_INPUTS",
    }


def categorical_count_score(rates, threshold, actual):
    """Fixture-ready multiclass diagnostic, one row per exact contract."""
    if type(actual) is not int or actual < 0 or not rates:
        raise ValueError("explicit played count and frozen original law required")
    threshold = line(threshold)
    masses = [PoissonDistribution(rate).probabilities(float(threshold)) for rate in rates]
    probabilities = tuple(sum(getattr(record, name) for record in masses) / len(masses)
                          for name in ("over", "under", "push"))
    observed = "over" if actual > threshold else "under" if actual < threshold else "push"
    p = probabilities[("over", "under", "push").index(observed)]
    return {"outcome": observed, "brier": categorical_brier(probabilities, observed),
            "log_loss": -math.log(p) if p else None, "infinite_log_loss": p == 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("morning", type=Path)
    parser.add_argument("pregame", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("earlier", nargs="*", type=Path)
    args = parser.parse_args()
    morning, morning_hash = read(args.morning, MORNING)
    before, before_hash = read(args.pregame, PREGAME)
    prior = [read(path) for path in args.earlier]
    result = audit(morning, before, [packet for packet, _ in prior])
    result["input_sha256"] = {"morning": morning_hash, "pregame": before_hash,
                              "earlier": sorted(digest for _, digest in prior)}
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, indent=2, sort_keys=True, allow_nan=False)
        output.write("\n")


if __name__ == "__main__":
    main()
