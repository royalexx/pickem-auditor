"""Offline November 11 NHL authentic-line conditional replay."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import base64
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import re
import unicodedata
from zoneinfo import ZoneInfo

from scipy.stats import nbinom

from v2.official_nba_nhl_capture import nhl_stat_rows
from research.nhl_sequential.archive_exercise import write

PIN = "f39219c8e8d535b4f7a7c9247c50924fe4aae776"
DAY = "2026-11-11"
ROOT = f"data/live_pool/{DAY}"
MORNING = ROOT+"/morning/f42d2093e02e4563de31806bfaf75ce8fcf63b2f6e3804a65368522681ae98c7.json.gz"
AFTERNOON = ROOT+"/afternoon/671f4c5fabc5b1df44be4b4c72959fecb252f5ab01ddc1d434b5f02418787951.json.gz"
STAT = "shots on goal"


def git(*args):
    return subprocess.check_output(["git",*args])


def paths(prefix):
    return git("ls-tree","-r","--name-only",PIN,"--",prefix).decode().splitlines()


def load(path):
    raw = git("show",f"{PIN}:{path}")
    if path.endswith(".gz"):
        raw = gzip.decompress(raw)
    return json.loads(raw),sha256(raw).hexdigest()


def instant(value):
    out = datetime.fromisoformat(value.replace("Z","+00:00"))
    if out.utcoffset() is None:
        raise ValueError("Missing time zone")
    return out


def normalize_player(value):
    text = "".join(c for c in unicodedata.normalize("NFKD",value) if not unicodedata.combining(c))
    text = text.lower().translate(str.maketrans("","","'’`." ))
    return re.sub(r"\s+(?:jr|sr|ii|iii|iv)$","",re.sub(r"[^a-z0-9]+"," ",text).strip())


def player_game(row):
    return row["event_id"], row["player_id"], row["team"]


def contract(row):
    line = Decimal(str(row["reference_line"]))
    if not line.is_finite() or line < 0 or (2 * line) % 1:
        raise ValueError("Unsupported original count line")
    return (*player_game(row), str(line.normalize()))


def morning_contract(row):
    try:
        return contract(row)
    except (KeyError, InvalidOperation, ValueError):
        return None


def scope(row):
    return row["sport"] == "NHL" and row["stat"] == STAT


def receipt(row, kind, lookup, cutoff):
    matches = [r for r in row["source_receipts"] if r["archive_path"].startswith(kind+"/")]
    if len(matches)!=1:
        return None
    r = matches[0]
    if (r["source_id"] not in row["used_source_ids"] or instant(r["observed_at"]) > cutoff
            or instant(r["retrieved_at"]) > cutoff or r["status"] != "verified"):
        return None
    stored = lookup[r["archive_path"]]
    raw = base64.b64decode(stored["content_b64"],validate=True)
    if len(raw)!=stored["bytes"] or sha256(raw).hexdigest()!=r["content_sha256"] or stored["sha256"]!=r["content_sha256"]:
        raise ValueError("Captured bytes differ from source binding")
    return raw


def quote_key(q):
    return (q["sport"],q["stat"],q["event_id_namespace"],q["event_id"],instant(q["event_start"]),
            q["team"],q["opponent"],normalize_player(q["player"]),q["book"],q["line"],q["over_odds"],q["under_odds"])


def has_book_match(row, raw_quotes, captured, cutoff):
    for book in row["market"]["books"]:
        if book["line"] != row["reference_line"] or instant(book["retrieved_at"]) > cutoff:
            continue
        key = (row["sport"],row["stat"],row["event_id_namespace"],row["event_id"],instant(row["event_start"]),
               row["team"],row["opponent"],normalize_player(row["player"]),book["book"],book["line"],
               book["over"],book["under"])
        if key in raw_quotes and key in captured and instant(book["retrieved_at"]) in raw_quotes[key]:
            return True
    return False


def add(history, game, player, day, team, count):
    key = str(game),str(player)
    value = day,team,count
    if history.setdefault(key,value) != value:
        raise ValueError("Conflicting official prior scopes")


def official_history(cutoff):
    result, digests = {}, {}
    for path in paths("data/live_pool"):
        if not ("/morning/" in path and path.split("/")[2] < DAY):
            continue
        export,digest = load(path)
        if instant(export["captured_at_utc"]) > cutoff:
            continue
        digests[path] = {"sha256":digest,"available_at":export["captured_at_utc"]}
        for box in export["raw_completed_game_sources"]["NHL"]:
            teams = {box[k]["abbrev"] for k in ("homeTeam","awayTeam")}
            for player,row in nhl_stat_rows(box,expected_teams=teams).items():
                add(result,box["id"],player,box["gameDate"],row["team"],row[STAT])
    for path in paths("data/nhl/games"):
        created = git("log","-1","--format=%cI",PIN,"--",path).decode().strip()
        if not created or instant(created) > cutoff:
            continue
        box,digest = load(path)
        if box["state"] not in ("FINAL","OFF") or box["game_date"] >= DAY:
            continue
        digests[path] = {"sha256":digest,"available_at":created}
        for r in box["players"]:
            data = r["source_stats"]
            if r["position"] in ("forwards","defense") and type(data.get("sog")) is int:
                minutes, secs = map(int,data["toi"].split(":"))
                if minutes*60+secs > 0:
                    add(result,box["game_id"],r["player_id"],box["game_date"],r["team"],data["sog"])
    return result,digests


def probabilities(history,line):
    mark = Decimal(str(line))
    if not mark.is_finite() or mark < 0 or (2*mark)%1:
        raise ValueError("Unsupported original count line")
    floor = math.floor(mark)
    under = sum(x<mark for x in history)/len(history)
    push = sum(x==mark for x in history)/len(history)
    empirical = [under,push,sum(x>mark for x in history)/len(history)]
    shape, rate = .5+sum(history),.5+len(history)
    p = rate/(rate+1)
    tail = [float(nbinom.cdf(math.ceil(mark)-1,shape,p)),
            float(nbinom.pmf(floor,shape,p)) if mark%1==0 else 0.,
            float(nbinom.sf(floor,shape,p))]
    return [empirical,[.8*a+.2*b for a,b in zip(empirical,tail)]]


def pregame_universe(pre):
    grouped = defaultdict(dict)
    fixtures = {}
    for row in pre["forecasts"]:
        if not scope(row):
            continue
        key, side = contract(row), row["side"]
        if side not in ("over", "under") or side in grouped[key]:
            raise ValueError("Duplicate or invalid pregame side")
        grouped[key][side] = row
        event = (row["event_id_namespace"], instant(row["event_start"]), row["home_team"], row["away_team"])
        if fixtures.setdefault(key[0], event) != event:
            raise ValueError("Conflicting original pregame fixture")
    if not grouped or any(set(sides) != {"over","under"} for sides in grouped.values()):
        raise ValueError("Incomplete pregame paired universe")
    quote_fixtures = defaultdict(set)
    for quote in pre["source_quotes"]:
        if scope(quote) and quote["event_id"] in fixtures:
            quote_fixtures[quote["event_id"]].add((
                quote["event_id_namespace"], instant(quote["event_start"]),
                frozenset((quote["team"],quote["opponent"])),
            ))
    for event_id, (namespace,start,home,away) in fixtures.items():
        if (namespace,start,frozenset((home,away))) not in quote_fixtures[event_id]:
            raise ValueError("Pregame quote schedule does not bind the original fixture")
    cutoff = min(event[1] for event in fixtures.values())-timedelta(hours=1)
    if instant(pre["captured_at_utc"]) >= cutoff:
        raise ValueError("Pregame export after common cutoff")
    return grouped, fixtures, cutoff


def captured_quotes(archive, cutoff):
    if instant(archive["observed_at"]) >= cutoff:
        raise ValueError("Enclosing collector snapshot is not pre-cutoff")
    return {quote_key(q) for q in archive["quotes"]
            if scope(q) and instant(q["archive_observed_at"]) < cutoff and instant(q["market_updated_at"]) < cutoff}


def prior_counts(observations, key, official):
    ids = [str(row["id"]) for row in observations]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate prior official game")
    recent = sorted(observations,key=lambda row:(row["date"],str(row["id"])),reverse=True)[:8]
    return [
        obs["value"] for obs in recent
        if obs["date"] < DAY and 0 < obs["workload"] <= 65
        and official.get((str(obs["id"]),key[1])) == (obs["date"],key[2],obs["value"])
    ]


def prepare(lock):
    pre,pre_digest = load(AFTERNOON)
    rows, fixtures, cutoff = pregame_universe(pre)
    lookup = {item["path"]:item for item in pre["phase0_source_input_archive"]}
    archive, = pre["market_quote_archive"]
    captured = captured_quotes(archive, cutoff)
    official, history_sources = official_history(cutoff)
    coverage = Counter(pregame_contracts=len(rows), pregame_games=len(fixtures))
    universe = []
    quote_cache = {}
    forecasts = []
    for key, sides in sorted(rows.items()):
        original = [sides["over"],sides["under"]]
        row = original[0]
        entry = {"key":key,"namespace":row["event_id_namespace"],"start":row["event_start"],
                 "home":row["home_team"],"away":row["away_team"],"line":row["reference_line"],
                 "availability":"STATUS_NOT_VERIFIED"}
        universe.append(entry)
        coverage["pregame_exported_certified_sides"] += sum(
            item["phase0r_original_source_certified"] is True for item in original)
        if any(item["inputs"]["availability_issue"] != entry["availability"] or item["inputs"]["data_veto"]!="yes"
               for item in original):
            raise ValueError("Unexpected pregame availability scope")
        coverage["availability_vetoed_contracts"] += 1
        if any(instant(r["input_freeze_at"]) >= cutoff or instant(r["forecast_at"]) >= cutoff for r in original):
            coverage["late_original"] += 1
            continue
        books = original[0]["market"]
        if any(r["reference_line"] != original[0]["reference_line"] or r["market"]["books"]!=books["books"]
               for r in original):
            coverage["disagreeing_books"] += 1
            continue
        raw = receipt(original[0],"original_book_quotes",lookup,cutoff)
        if raw is None:
            coverage["no_bound_quotes"] += 1
            continue
        ref = sha256(raw).hexdigest()
        if ref not in quote_cache:
            by_key = defaultdict(set)
            for payload in raw.splitlines():
                q = json.loads(payload)
                if scope(q) and instant(q["retrieved_at"]) <= cutoff:
                    by_key[quote_key(q)].add(instant(q["retrieved_at"]))
            quote_cache[ref] = by_key
        if not has_book_match(row,quote_cache[ref],captured,cutoff):
            coverage["quote_not_matched"] += 1
            continue
        coverage["collector_receipt_line_contracts"] += 1
        usage = receipt(original[0],"historical_usage",lookup,cutoff)
        if usage is None:
            coverage["missing_usage"] += 1
            continue
        doc = json.loads(usage)
        if (str(doc["player_id"]),doc["team"],doc["sport"],doc["stat"]) != (key[1],key[2],"NHL",STAT):
            raise ValueError("Wrong original historical usage")
        if instant(doc["retrieved_at"]) > cutoff:
            raise ValueError("Post-cutoff history retrieval")
        try:
            valid = prior_counts(doc["observations"], key, official)
        except ValueError:
            coverage["duplicate_prior_game"] += 1
            continue
        if len(valid)<5:
            coverage["thin_verified_same_team_history"] += 1
            continue
        coverage["all_recent_eight_verified"] += len(valid)==8
        forecasts.append({**entry,"probabilities":probabilities(valid,entry["line"]),
                          "verified_prior_games":len(valid),"quote_source_sha256":ref})
    evidence = dict(pin=PIN,pregame_sha256=pre_digest,cutoff=cutoff.isoformat(),
                    history_inputs=history_sources,quote_archive_observed_at=archive["observed_at"],
                    quote_archive_sha256=archive["snapshot_sha256"],coverage=coverage,
                    forecasts=forecasts,universe=universe,scope="collector_clock_conditional_retrospective")
    if lock.exists():
        raise ValueError("Forecast lock already exists")
    digest = write(lock,evidence)
    return {"lock_sha256":digest,"coverage":coverage,"cutoff":cutoff.isoformat(),"locked":len(forecasts)}


def scoreable_morning(universe, settlements, coverage):
    groups = defaultdict(list)
    for row in settlements:
        if scope(row):
            groups[player_game(row)].append(row)
    morning_keys = {morning_contract(row) for rows in groups.values() for row in rows} - {None}
    coverage["morning_exported_contracts"] = len(morning_keys)
    coverage["morning_only_contracts"] = len(morning_keys - {tuple(row["key"]) for row in universe})
    coverage["morning_exported_certified_sides"] = sum(
        row["phase0r_original_source_certified"] is True for rows in groups.values() for row in rows)
    admitted = set()
    for row in universe:
        key = tuple(row["key"])
        matched = groups.get(key[:3], ())
        if not matched:
            coverage["morning_unavailable_contract"] += 1
            continue
        if (len(matched) != 2 or {other["side"] for other in matched} != {"over","under"}
                or any(morning_contract(other)!=key or other["event_id_namespace"] != row["namespace"]
                       or instant(other["event_start"]) != instant(row["start"])
                       or (other["home_team"],other["away_team"]) != (row["home"],row["away"])
                       for other in matched)):
            coverage["morning_mismatched_contract"] += 1
            continue
        if any(other["inputs"]["availability_issue"] != row["availability"]
               or other["inputs"]["data_veto"] != "yes" for other in matched):
            coverage["morning_availability_conflict"] += 1
            continue
        admitted.add(key)
    coverage["morning_exact_contracts"] = len(admitted)
    return admitted


def score(lock, expected_digest):
    raw = lock.read_bytes()
    if sha256(raw).hexdigest() != expected_digest:
        raise ValueError("Private forecast lock digest mismatch")
    evidence = json.loads(raw)
    morning, digest = load(MORNING)
    if evidence["pin"] != PIN:
        raise ValueError("Target archive differs from forecast scope")
    coverage = Counter(evidence["coverage"])
    admitted = scoreable_morning(evidence["universe"], morning["settlements"], coverage)
    finals = {}
    for box in morning["raw_completed_game_sources"]["NHL"]:
        if box["gameDate"] != DAY:
            continue
        home,away = (box[k]["abbrev"] for k in ("homeTeam","awayTeam"))
        key = instant(box["startTimeUTC"]),home,away
        if key in finals:
            raise ValueError("Ambiguous official fixture")
        finals[key] = str(box["id"]),nhl_stat_rows(box,expected_teams={home,away})
    records, games = [],set()
    seen = set()
    for row in evidence["forecasts"]:
        key = tuple(row["key"])
        if key in seen or row["availability"]!="STATUS_NOT_VERIFIED":
            raise ValueError("Duplicate contract or changed availability veto")
        seen.add(key)
        if key not in admitted:
            coverage["locked_without_matching_morning"] += 1
            continue
        coverage["locked_morning_intersection"] += 1
        final = finals.get((instant(row["start"]),row["home"],row["away"]))
        played = None if final is None else final[1].get(key[1])
        if played is None or played["team"] != key[2]:
            coverage["missing_official_played"] += 1
            continue
        value = played[STAT]
        target = 0 if value < row["line"] else 1 if value == row["line"] else 2
        games.add(final[0])
        records.append([(sum((p-(i==target))**2 for i,p in enumerate(law)),
                         -math.log(law[target]) if law[target]>0 else None) for law in row["probabilities"]])
    coverage.update(paired=len(records),strict_eligible=0)
    result = {"pin":PIN,"cutoff":evidence["cutoff"],
              "cutoff_toronto":instant(evidence["cutoff"]).astimezone(ZoneInfo("America/Toronto")).isoformat(),
              "pregame_sha256":evidence["pregame_sha256"],
              "morning_sha256":digest,"lock_sha256":sha256(lock.read_bytes()).hexdigest(),
              "quote_archive_sha256":evidence["quote_archive_sha256"],
              "quote_archive_observed_at":evidence["quote_archive_observed_at"],
              "history_artifacts":len(evidence["history_inputs"]),
              "history_manifest_sha256":sha256(json.dumps(evidence["history_inputs"],sort_keys=True).encode()).hexdigest(),
              "coverage":dict(coverage),"games":len(games),"scope":evidence["scope"],"models":{}}
    if records:
        common = [pair for pair in records if all(scores[1] is not None for scores in pair)]
        for i,model in enumerate(("empirical","80_20")):
            count = sum(pair[i][1] is None for pair in records)
            result["models"][model] = {
                "brier":sum(pair[i][0] for pair in records)/len(records),
                "log_loss":"infinite" if count else sum(pair[i][1] for pair in records)/len(records),
                "infinite_log_loss_count":count,
                "common_finite_log_loss":sum(pair[i][1] for pair in common)/len(common) if common else None}
        result["common_finite_pairs"] = len(common)
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=("prepare","score"))
    parser.add_argument("private_lock",type=Path)
    parser.add_argument("--lock-sha256")
    args = parser.parse_args()
    if args.phase == "score" and not args.lock_sha256:
        parser.error("score requires the digest printed by prepare")
    result = prepare(args.private_lock) if args.phase=="prepare" else score(args.private_lock,args.lock_sha256)
    print(json.dumps(result,indent=2,sort_keys=True,allow_nan=False))


if __name__ == "__main__":
    main()
