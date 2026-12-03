"""Forecast signed WR/TE yards or independently score pinned weekly nflverse finals."""

import argparse
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path

from scripts.nfl_qb_starter_volume import index
from scripts.nfl_reception_conversion import predict as reception_forecast
from scripts.nfl_rolling_shadow import availability, write_once
from scripts.nfl_signed_receiving_yards import compound, marks, predict as yard_forecast, signed_score
from scripts.nfl_signed_yards_fair_control import control_score, matched_parameters, yard_moments

BUNDLE = "nfl-signed-yards-features/1"
FORECAST = "nfl-signed-yards-forecast/1"
WEEKLY = "nflverse-weekly-receiving-final/1"
STAT = "nflverse_weekly_signed_receiving_yards"
MODES = {"reconstructed", "prospective"}
ROLES = {"WR", "TE"}


def fields(row, expected):
    if not isinstance(row, dict) or set(row) != set(expected.split()):
        raise ValueError(f"unexpected fields; expected {expected}")


def instant(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("timestamps require an offset")
    return parsed


def unsigned(value):
    return type(value) is int and value >= 0


def validate_event(event):
    fields(event, "event_id espn_event_id teams season week kickoff_at cutoff_at")
    cutoff, kickoff = instant(event["cutoff_at"]), instant(event["kickoff_at"])
    if (not event["event_id"] or not str(event["espn_event_id"]).isdigit()
            or len(event["teams"]) != 2 or len(set(event["teams"])) != 2
            or any(not isinstance(t, str) or not t for t in event["teams"])
            or not unsigned(event["season"]) or not unsigned(event["week"])
            or not 1 <= event["week"] <= 18
            or cutoff > kickoff - timedelta(hours=1)):
        raise ValueError("invalid NFL event identity or pregame clock")
    return cutoff, kickoff


def verify_clock(mode, observed, limit, now):
    if mode not in MODES or observed > limit:
        raise ValueError("input is late or timing mode unsupported")
    if mode == "prospective" and not observed <= now <= limit:
        raise ValueError("prospective bundle must be used after observation and before cutoff")


def produce(bundle, input_sha, *, now):
    fields(bundle, "schema mode observed_at sources event players history")
    if bundle["schema"] != BUNDLE:
        raise ValueError("unsupported forecast bundle")
    cutoff, _ = validate_event(bundle["event"])
    observed = instant(bundle["observed_at"])
    verify_clock(bundle["mode"], observed, cutoff, now)
    if not bundle["sources"] or any(not isinstance(h, str) or len(h) != 64
                                    or any(c not in "0123456789abcdef" for c in h)
                                    for h in bundle["sources"].values()):
        raise ValueError("expected SHA-256 source bindings")
    event = bundle["event"]
    mapping = defaultdict(set)
    inverse = defaultdict(set)
    for el in bundle["players"]:
        fields(el, "player_id espn_player_id")
        if not el["player_id"] or not str(el["espn_player_id"]).isdigit():
            raise ValueError("invalid player crosswalk row")
        mapping[el["player_id"]].add(str(el["espn_player_id"]))
        inverse[str(el["espn_player_id"])].add(el["player_id"])
    histories, marks_by_role, yards_by_player = defaultdict(list), defaultdict(Counter), defaultdict(list)
    seen_games = index(bundle["history"], lambda g: (g["event_id"], g["team"]))
    ordered = sorted(seen_games.values(), key=lambda g: (instant(g["kickoff_at"]), g["event_id"], g["team"]))
    for game in ordered:
        fields(game, "event_id team season week kickoff_at available_at pool players")
        start, available = instant(game["kickoff_at"]), instant(game["available_at"])
        if (game["event_id"] == event["event_id"] or not start < available <= observed
                or game["season"] > event["season"] or (game["season"] == event["season"] and game["week"] > event["week"])
                or available < availability(start) or available > cutoff):
            raise ValueError("target or future row in pregame history")
        if game["pool"] is not None and not unsigned(game["pool"]):
            raise ValueError("invalid reconciled team target pool")
        if not unsigned(game["season"]) or not unsigned(game["week"]) or not 1 <= game["week"] <= 18:
            raise ValueError("invalid prior season or league week")
        target_labels, catch_labels = {}, {}
        for p, label in index(game["players"], lambda row: row["player_id"]).items():
            fields(label, "player_id role targets receptions receiving_yards")
            role, t, c, y = (label[k] for k in ("role", "targets", "receptions", "receiving_yards"))
            if (not p or not unsigned(t) or (c is not None and (role not in ROLES or not unsigned(c) or c > t))
                    or (c is None and role is not None)):
                raise ValueError("invalid played target or reception accounting")
            if y is not None and (type(y) is not int or c is None):
                raise ValueError("invalid signed yard label")
            target_labels[p] = t
            if c is None:
                continue
            catch_labels[p] = t, c, role
            if y is None or (c == 0 and y != 0):
                continue
            label = c, y, role
            marks_by_role[role].update(marks(c, y))
            if start >= cutoff - timedelta(days=365):
                yards_by_player[game["team"], p].append(({"kickoff": start}, label))
        if game["pool"] is not None and sum(target_labels.values()) > game["pool"]:
            raise ValueError("receiver targets exceed frozen reconciled pool")
        histories[game["team"]].append((
            {"season": game["season"], "week": f"{game['season']}-{game['week']:02}"},
            {"target_pool": game["pool"], "wr_labels": target_labels}, catch_labels,
        ))
    status, rows = [], []
    for team in event["teams"]:
        target = {"season": event["season"], "week": f"{event['season']}-{event['week']:02}"}
        candidates, coverage = reception_forecast(histories[team], target, (24,))
        status.append({"team": team, "coverage": coverage,
                       "status": "CANDIDATES" if candidates else "INSUFFICIENT_SAME_TEAM_HISTORY"})
        for row in candidates:
            p = row["player"]
            identity = {"team": team, "player_id": p}
            ids = mapping[p]
            if len(ids) != 1 or len(inverse[next(iter(ids))]) != 1:
                rows.append({**identity, "status": "AMBIGUOUS_OR_MISSING_ESPN_MAPPING"})
                continue
            identity["espn_player_id"] = next(iter(ids))
            law = yard_forecast(row, yards_by_player[team, p][-6:], marks_by_role, cutoff, (36,))
            if law is None:
                rows.append({**identity, "status": "INSUFFICIENT_SAME_TEAM_YARD_HISTORY"})
                continue
            mean, variance = yard_moments(law["receptions_pmf"], dict(law["variants"]["36"]))
            fair = matched_parameters(mean, variance)
            if fair is None:
                rows.append({**identity, "status": "DEGENERATE_MATCHED_VARIANCE"})
                continue
            rows.append({**identity, "status": "FORECAST", "receptions_pmf": law["receptions_pmf"],
                         "mark_weights": law["variants"]["36"], "matched_geometric": fair,
                         "mean": mean, "variance": variance})
    return {"schema": FORECAST, "mode": bundle["mode"], "stat": STAT, "event": event,
            "feature_bundle_sha256": input_sha, "source_snapshot_observed_at": bundle["observed_at"],
            "forecast_generated_at": now.isoformat() if bundle["mode"] == "prospective" else None,
            "teams": status, "rows": rows, "selection_confidence": None, "ranking": None}


def settle(forecast, weekly, *, now, forecast_sha):
    fields(weekly, "schema mode event_id espn_event_id teams completed_at observed_at source_sha256 rows")
    if forecast["schema"] != FORECAST or forecast["stat"] != STAT or weekly["schema"] != WEEKLY:
        raise ValueError("expected signed weekly nflverse contract")
    if weekly["mode"] != forecast["mode"] or weekly["mode"] not in MODES:
        raise ValueError("settlement timing mode differs")
    event = forecast["event"]
    cutoff, kickoff = validate_event(event)
    complete, observed = instant(weekly["completed_at"]), instant(weekly["observed_at"])
    if not kickoff < complete <= observed <= now:
        raise ValueError("weekly settlement not yet observed or invalid final clock")
    if forecast["mode"] == "prospective" and not (
            instant(forecast["source_snapshot_observed_at"]) <= instant(forecast["forecast_generated_at"]) <= cutoff):
        raise ValueError("prospective forecast lacks a valid pre-cutoff creation clock")
    if (weekly["event_id"] != event["event_id"] or str(weekly["espn_event_id"]) != str(event["espn_event_id"])
            or set(weekly["teams"]) != set(event["teams"])):
        return {"status": "EVENT_IDENTITY_ABSTENTION", "rows": [], "forecast_sha256": forecast_sha,
                "selection_confidence": None}
    if (not isinstance(weekly["source_sha256"], str) or len(weekly["source_sha256"]) != 64
            or any(c not in "0123456789abcdef" for c in weekly["source_sha256"])):
        raise ValueError("weekly extract SHA-256 required")
    results = []
    actuals = index(weekly["rows"], lambda r: r["player_id"])
    for row in actuals.values():
        fields(row, "team player_id espn_player_id role targets receptions receiving_yards offense_snaps")
    for f in forecast["rows"]:
        if f["status"] != "FORECAST":
            continue
        identity = {k: f[k] for k in ("player_id", "espn_player_id", "team")}
        result = dict(identity)
        results.append(result)
        actual = actuals.get(f["player_id"])
        if actual is None:
            result["status"] = "NO_EXPLICIT_PLAYED_WEEKLY_ROW"
            continue
        if any(actual[k] != identity[k] for k in identity):
            result["status"] = "PLAYER_IDENTITY_ABSTENTION"
            continue
        t, c, y, snaps = (actual[k] for k in ("targets", "receptions", "receiving_yards", "offense_snaps"))
        if actual["role"] not in ROLES or not unsigned(c) or type(y) is not int:
            result["status"] = "NO_EXPLICIT_PLAYED_WEEKLY_ROW"
            continue
        if c == 0 and y != 0:
            result["status"] = "ZERO_CATCH_NONZERO_YARDS_EXCLUDED"
            continue
        if not unsigned(t) or c > t or not (t > 0 or unsigned(snaps) and snaps > 0):
            result["status"] = "NO_EXPLICIT_PLAYED_WEEKLY_ROW"
            continue
        scores = {"compound": signed_score(compound(f["receptions_pmf"], dict(f["mark_weights"])), y),
                  "matched_geometric": control_score(f["matched_geometric"], y)}
        result.update(status="SCORED", actual=y, scores=scores)
    return {"status": "WEEKLY_FINAL_SIDECAR", "mode": forecast["mode"], "forecast_sha256": forecast_sha,
            "weekly_source_sha256": weekly["source_sha256"], "weekly_observed_at": weekly["observed_at"],
            "counts": dict(Counter(row["status"] for row in results)), "rows": results, "selection_confidence": None}


def read_pinned(path, expected=None):
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    if expected is not None and expected != digest:
        raise ValueError("pinned artifact SHA-256 mismatch")
    return json.loads(raw), digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    predict = sub.add_parser("forecast")
    predict.add_argument("features", type=Path)
    predict.add_argument("output", type=Path)
    predict.add_argument("--features-sha256")
    grade = sub.add_parser("score")
    grade.add_argument("forecast", type=Path)
    grade.add_argument("weekly", type=Path)
    grade.add_argument("output", type=Path)
    grade.add_argument("--forecast-sha256", required=True)
    grade.add_argument("--weekly-sha256")
    args = parser.parse_args()
    clock = datetime.now(timezone.utc)
    if args.mode == "forecast":
        bundle, digest = read_pinned(args.features, args.features_sha256)
        if bundle["mode"] == "prospective" and not args.features_sha256:
            parser.error("prospective features require an independently pinned SHA-256")
        if args.features.resolve() == args.output.resolve():
            parser.error("forecast output must be a separate file")
        result = produce(bundle, digest, now=clock)
        if bundle["mode"] == "prospective":
            finished = datetime.now(timezone.utc)
            cutoff = instant(bundle["event"]["cutoff_at"])
            if finished > cutoff:
                parser.error("prospective forecast finished after cutoff")
            result["forecast_generated_at"] = finished.isoformat()
    else:
        forecast, digest = read_pinned(args.forecast, args.forecast_sha256)
        if forecast["mode"] == "prospective" and not args.weekly_sha256:
            parser.error("prospective weekly finals require an independently pinned SHA-256")
        weekly, _ = read_pinned(args.weekly, args.weekly_sha256)
        if args.output.resolve() in (args.forecast.resolve(), args.weekly.resolve()):
            parser.error("score output must be a separate file")
        result = settle(forecast, weekly, now=clock, forecast_sha=digest)
    print(write_once(args.output, result))


if __name__ == "__main__":
    main()
