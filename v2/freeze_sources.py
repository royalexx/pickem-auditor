"""Official schedule and completed-box inputs for the deadline shadow."""
from __future__ import annotations

import base64
from datetime import date, timedelta
import hashlib
import json
import re
from urllib.request import Request, urlopen

from v2.freeze_pipeline import TORONTO, instant, now, stamp
from v2.official_nba_nhl_capture import nba_stat_rows, nhl_stat_rows, normalized_team

NHL = "https://api-web.nhle.com/v1"
ESPN = "https://site.api.espn.com/apis/site/v2/sports"
LEAGUES = {"NBA": ESPN + "/basketball/nba", "NFL": ESPN + "/football/nfl"}
CORE_STATS = {
    "NHL": ("shots on goal",),
    "NBA": ("points", "rebounds", "assists", "threes"),
}
MAX_SOURCE_BYTES = 4_000_000


def board_url(sport, day):
    date.fromisoformat(day)
    if sport == "NHL":
        return f"{NHL}/score/{day}"
    return f"{LEAGUES[sport]}/scoreboard?dates={day.replace('-', '')}&limit=100"


def box_url(sport, event):
    if not re.fullmatch(r"[0-9]{6,12}", event):
        raise ValueError("invalid provider event ID")
    if sport == "NHL":
        return f"{NHL}/gamecenter/{event}/boxscore"
    return f"{LEAGUES[sport]}/summary?event={event}"


def download(url, timeout=8):
    request = Request(url, headers={"User-Agent": "Pickem-Auditor deadline shadow/1",
                                   "Accept": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        # A redirect must preserve the exact official product/identity.
        if response.geturl() != url or response.status != 200:
            raise OSError("unexpected source response")
        data = response.read(MAX_SOURCE_BYTES + 1)
    if len(data) > MAX_SOURCE_BYTES or not data:
        raise ValueError("source response size")
    return data


def source(url, raw, collected_at):
    return {"url": url, "sha256": hashlib.sha256(raw).hexdigest(),
            "observed_at": stamp(collected_at), "body": base64.b64encode(raw).decode("ascii")}


def decode(receipt):
    raw = base64.b64decode(receipt["body"], validate=True)
    if hashlib.sha256(raw).hexdigest() != receipt["sha256"]:
        raise ValueError("source body digest mismatch")
    return json.loads(raw)


def teams(competition, sport):
    result = {}
    team_id = {}
    for item in competition["competitors"]:
        side = item["homeAway"]
        identity = str(item["team"]["id"])
        if side not in {"home", "away"} or side in result or identity in team_id:
            raise ValueError("ambiguous official team identity")
        result[side] = normalized_team(item["team"]["abbreviation"], sport)
        team_id[identity] = result[side]
    if set(result) != {"home", "away"} or len(set(result.values())) != 2 or not all(result.values()):
        raise ValueError("incomplete official teams")
    return result, team_id


def all_events(sport, day, receipt):
    if receipt["url"] != board_url(sport, day):
        raise ValueError("wrong scoreboard source")
    board = decode(receipt)
    events = []
    if sport == "NHL":
        for item in board["games"]:
            events.append({
                "id": str(item["id"]), "start": stamp(instant(item["startTimeUTC"])),
                "home": item["homeTeam"]["abbrev"], "away": item["awayTeam"]["abbrev"],
                "status": item["gameState"],
            })
    else:
        for item in board["events"]:
            comp, = item["competitions"]
            sides, _ = teams(comp, sport)
            if str(item["id"]) != str(comp["id"]) or instant(item["date"]) != instant(comp["date"]):
                raise ValueError("conflicting scoreboard identity")
            status = comp["status"]["type"]
            name = status["name"]
            if (name == "STATUS_FINAL") != (status.get("completed") is True):
                raise ValueError("conflicting scoreboard final status")
            events.append({"id": str(item["id"]), "start": stamp(instant(comp["date"])),
                           **sides, "status": name})
    # Preserve the Toronto-day denominator across UTC midnight.
    subset = [event for event in events if instant(event["start"]).astimezone(TORONTO).date().isoformat() == day]
    if len({item["id"] for item in subset}) != len(subset):
        raise ValueError("duplicate official event")
    return subset


def nfl_rows(document, team_ids):
    """Use explicit categories only, as in the audited NFL WS6 reader."""
    rows = []
    for block in document["boxscore"]["players"]:
        team = team_ids[str(block["team"]["id"])]
        for section in block["statistics"]:
            category = section["name"]
            if category not in {"passing", "rushing", "receiving", "defensive"}:
                continue
            labels = section["labels"]
            if len(set(labels)) != len(labels):
                raise ValueError("ambiguous NFL category labels")
            for item in section["athletes"]:
                player = str(item["athlete"]["id"])
                values = item["stats"]
                if item.get("didNotPlay") is True or len(values) != len(labels):
                    continue
                observed = dict(zip(labels, values))
                if category == "passing":
                    pair = re.fullmatch(r"([0-9]+)/([0-9]+)", str(observed.get("C/ATT")))
                    stats = {"passing yards": observed.get("YDS")}
                    if pair and int(pair[1]) <= int(pair[2]):
                        stats.update({"completions": pair[1], "pass attempts": pair[2]})
                elif category == "rushing":
                    stats = {"rush attempts": observed.get("CAR"), "rushing yards": observed.get("YDS")}
                elif category == "receiving":
                    stats = {"receptions": observed.get("REC"), "receiving yards": observed.get("YDS"),
                             "targets": observed.get("TGTS", observed.get("TGT"))}
                else:
                    stats = {"ESPN total tackles": observed.get("TOT")}
                for stat, raw in stats.items():
                    if type(raw) not in (str, int) or not re.fullmatch(r"-?[0-9]+", str(raw)):
                        continue
                    value = int(raw)
                    valid = -150 <= value <= 1000 if stat.endswith("yards") else 0 <= value <= 200
                    if valid:
                        rows.append({"player": player, "team": team, "stat": stat, "value": value})
    return rows


def final_rows(sport, event, receipt, *, allow_start_shift=False):
    if receipt["url"] != box_url(sport, event["id"]):
        raise ValueError("wrong box score source")
    doc = decode(receipt)
    expected = {event["home"], event["away"]}
    if sport == "NHL":
        identity, start = str(doc["id"]), instant(doc["startTimeUTC"])
        sides = {side: doc[f"{side}Team"]["abbrev"] for side in ("home", "away")}
        stats = nhl_stat_rows(doc, expected_teams=expected)
    else:
        comp, = doc["header"]["competitions"]
        status = comp["status"]["type"]
        if status["name"] != "STATUS_FINAL" or status["completed"] is not True:
            raise ValueError("official game is not final")
        identity, start = str(comp["id"]), instant(comp["date"])
        sides, team_ids = teams(comp, sport)
        if sport == "NBA":
            for block in doc["boxscore"]["players"]:
                team = block["team"]
                if team_ids[str(team["id"])] != normalized_team(team["abbreviation"], sport):
                    raise ValueError("NBA box score team mismatch")
            stats = nba_stat_rows(doc, expected_teams=expected)
    difference = abs(start - instant(event["start"]))
    if (identity != event["id"] or any(sides[key] != event[key] for key in sides)
            or difference > (timedelta(minutes=90) if allow_start_shift else timedelta(0))
            or not start < instant(receipt["observed_at"])):
        raise ValueError("official final event, teams or start mismatch")
    if sport == "NFL":
        rows = nfl_rows(doc, team_ids)
    else:
        rows = [{"player": player, "team": item["team"], "stat": stat, "value": item[stat]}
                for player, item in stats.items() for stat in CORE_STATS[sport]]
    keys = {(row["player"], row["stat"]) for row in rows}
    if len(keys) != len(rows) or not all(row["player"].isdigit() for row in rows):
        raise ValueError("duplicate or invalid official player stats")
    if not rows:
        raise ValueError("empty supported box score")
    return {"sport": sport, "event": {**event, "start": stamp(start)},
            "source": {field: receipt[field] for field in ("url", "sha256", "observed_at")},
            "rows": sorted(rows, key=lambda row: (row["player"], row["stat"]))}


def fetch(url):
    raw = download(url)
    return source(url, raw, now())
