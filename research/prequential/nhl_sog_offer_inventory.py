"""Bounded aggregate inventory of archived first-afternoon NHL SOG offers."""

from collections import Counter
from datetime import date, datetime
from hashlib import sha256
import gzip
from io import BytesIO
import json
import math
import subprocess
from zoneinfo import ZoneInfo

from odds_providers import normalize_player, normalize_team

PIN = "6610adf56ad62c1e786aeaa7f3190a77eedb421f"
TORONTO = ZoneInfo("America/Toronto")
SOG = "shots on goal"


def git(*args):
    return subprocess.check_output(["git", *args])


def clock(value):
    try:
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.utcoffset() is not None else None
    except (TypeError, ValueError):
        return None


def is_sog(row):
    return row.get("sport") == "NHL" and row.get("stat") == SOG


def read_bundle(path):
    raw = git("show", f"{PIN}:{path}")
    if path.endswith(".manifest.json"):
        doc = json.loads(raw)
        chunks = [git("show", f"{PIN}:{item['path']}") for item in doc["parts"]]
        raw = b"".join(chunks)
        if sha256(raw).hexdigest() != doc["payload_sha256"]:
            raise ValueError("BUNDLE_TRANSPORT_DIGEST")
    with gzip.GzipFile(fileobj=BytesIO(raw)) as stream:
        decoded = stream.read(256_000_001)
    if len(decoded) > 256_000_000:
        raise ValueError("BUNDLE_READ_LIMIT")
    return json.loads(decoded)


def identity(row, *, forecast=False):
    player = normalize_player(row.get("player")) if forecast else row.get("player_norm")
    return (row.get("event_id_namespace"), row.get("event_id"), normalize_team(row.get("team")),
            normalize_team(row.get("opponent")), player, clock(row.get("event_start")),
            row.get("reference_line" if forecast else "line"))


def price(value):
    return type(value) in (int, float) and math.isfinite(value)


def inspect_bundle(doc):
    day = date.fromisoformat(doc["game_date"])
    raw_quotes = doc.get("source_quotes") or []
    forecasts = doc.get("forecasts") or []
    official = [row for row in (*raw_quotes, *forecasts) if row.get("sport") == "NHL"]
    covered = [when for row in official if (when := clock(row.get("event_start")))
               and when.astimezone(TORONTO).date() == day]
    cutoff = min(covered) if covered else None
    result = {"earliest_covered_nhl_start": cutoff.isoformat() if cutoff else None,
              "nhl_rows_without_start": len(official)-len(covered),
              "source_sog_quotes": sum(is_sog(q) for q in raw_quotes),
              "frozen_sog_sides": sum(is_sog(row) for row in forecasts),
              "sog_quote_archive_rows": 0, "precutoff_sog_quote_rows": 0,
              "precutoff_unique_quote_keys": 0, "precutoff_unique_over_A_B_pairs": 0}
    keys, accepted = set(), set()
    for batch in doc.get("market_quote_archive") or []:
        seen = clock(batch.get("observed_at"))
        for quote in batch.get("quotes") or []:
            if not is_sog(quote):
                continue
            result["sog_quote_archive_rows"] += 1
            key = identity(quote)
            original_clock = clock(quote.get("archive_observed_at"))
            update = clock(quote.get("market_updated_at"))
            if (not cutoff or seen is None or original_clock != seen or update is None or not update <= seen < cutoff
                    or quote.get("game_date") != doc["game_date"] or not all(x is not None and x != "" for x in key)
                    or not price(key[-1]) or not all(price(quote.get(f"{side}_odds")) for side in ("over", "under"))):
                continue
            result["precutoff_sog_quote_rows"] += 1
            keys.add(key)
            accepted.add((key, seen))
    result["precutoff_unique_quote_keys"] = len(keys)
    paired = Counter()
    for row in forecasts:
        if not is_sog(row) or row.get("side") != "over" or not cutoff:
            continue
        key = identity(row, forecast=True)
        generated = clock(row.get("forecast_at"))
        values = [(row.get(arm) or {}).get("q_win") for arm in ("engine_a", "engine_b")]
        if (row.get("player_id") and generated is not None and generated < cutoff
                and all(price(value) and 0 <= value <= 1 for value in values)
                and any(candidate == key and seen <= generated for candidate, seen in accepted)):
            paired[key] += 1
    result["precutoff_unique_over_A_B_pairs"] = sum(n == 1 for n in paired.values())
    result["ambiguous_over_pair_keys"] = sum(n > 1 for n in paired.values())
    return result


def main():
    summaries, inaccessible = {}, Counter()
    candidates = 0
    paths = git("ls-tree", "-r", "--name-only", PIN, "data/live_pool").decode().splitlines()
    for path in paths:
        if "/afternoon/" not in path or not path.endswith((".json.gz", ".manifest.json")):
            continue
        day = path.split("/")[2]
        if not "2026-11-05" <= day <= "2026-11-30":
            continue
        candidates += 1
        try:
            doc = read_bundle(path)
            captured = clock(doc.get("captured_at_utc"))
            if captured is None or doc.get("game_date") != day or doc.get("phase") != "afternoon":
                raise ValueError("AFTERNOON_METADATA")
            current = summaries.get(day)
            if current is None or captured < current[0]:
                summaries[day] = (captured, inspect_bundle(doc))
        except (ValueError, OSError, subprocess.CalledProcessError):
            inaccessible[day] += 1
    per_date = {day: result for day, (_, result) in sorted(summaries.items())}
    report = {"git_pin": PIN, "eligible_bundle_objects": candidates, "error_counts_by_date": inaccessible,
              "first_readable_afternoon_by_date": per_date,
              "dates_with_pre_cutoff_quotes": sum(r["precutoff_sog_quote_rows"] > 0 for r in per_date.values()),
              "dates_with_pre_cutoff_over_A_B_pair": sum(r["precutoff_unique_over_A_B_pairs"] > 0 for r in per_date.values())}
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
