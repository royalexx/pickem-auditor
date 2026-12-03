"""Emit complete Phase 7 NBA research distributions from a local pregame snapshot."""

import argparse
import hashlib
import json
import math
from datetime import date, datetime, timezone
from pathlib import Path
from statistics import mean, pvariance

from .normalized_rebound_pool import allocate_shares
from .paired_points import rate_parameters
from .prior_assist_pool import count_parameters


STATS = ("assists", "rebounds", "points")


def fields(row, expected):
    if not isinstance(row, dict) or row.keys() != set(expected.split()):
        raise ValueError(f"expected fields: {expected}")


def clock(value):
    when = datetime.fromisoformat(value)
    if when.utcoffset() is None:
        raise ValueError("timestamps require UTC offsets")
    return when.astimezone(timezone.utc)


def identity(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected nonempty identifier")
    return value


def integer(value):
    if type(value) is not int or value < 0:
        raise ValueError("expected nonnegative count")
    return value


def poisson(rate):
    return {"family": "poisson", "rate": rate}


def mixture(rates):
    return {"family": "equal_weight_poisson_mixture", "rates": rates}


def forecast(snapshot):
    fields(snapshot, "game_id game_date tipoff as_of roster_available_at teams team_pools players")
    game = identity(snapshot["game_id"])
    tip, cutoff = clock(snapshot["tipoff"]), clock(snapshot["as_of"])
    game_date = date.fromisoformat(snapshot["game_date"])
    if clock(snapshot["roster_available_at"]) > cutoff:
        raise ValueError("roster is unavailable at cutoff")
    if not isinstance(snapshot["teams"], list) or not isinstance(snapshot["players"], list):
        raise ValueError("teams and players must be lists")
    teams = tuple(map(identity, snapshot["teams"]))
    if cutoff >= tip or len(teams) != 2 or len(set(teams)) != 2:
        raise ValueError("expected a pre-tip cutoff and two distinct teams")

    def prior(rows, values):
        seen = set()
        if not isinstance(rows, list) or len(rows) > 5:
            raise ValueError("expected up to five recent prior rows")
        ordered = []
        for row in rows:
            fields(row, f"game_id game_date tipoff available_at {values}")
            key = identity(row["game_id"])
            start, available = clock(row["tipoff"]), clock(row["available_at"])
            if (key == game or key in seen or date.fromisoformat(row["game_date"]) >= game_date
                    or start >= tip
                    or not start < available <= cutoff):
                raise ValueError("invalid prior game or availability clock")
            seen.add(key)
            ordered.append((start, key, row))
        return [row for _, _, row in sorted(ordered)]

    if not isinstance(snapshot["team_pools"], dict) or snapshot["team_pools"].keys() != set(teams):
        raise ValueError("team pools must match target teams")
    pools = {}
    for team in teams:
        source = snapshot["team_pools"][team]
        fields(source, "assists rebounds")
        pools[team] = {stat: tuple(integer(row["pool"]) for row in prior(source[stat], "pool"))
                       for stat in ("assists", "rebounds")}

    combined = tuple(rate for team in teams for rate in pools[team]["rebounds"])
    records, shares, seen = [], {}, set()
    for player in snapshot["players"]:
        fields(player, "player_id team history")
        key, team = identity(player["player_id"]), player["team"]
        if key in seen or team not in teams:
            raise ValueError("duplicate player or unknown team")
        seen.add(key)
        fields(player["history"], " ".join(STATS))
        for stat in STATS:
            history = []
            for row in prior(player["history"][stat],
                             "count minutes" if stat == "points" else "count minutes pool"):
                count, minutes = integer(row["count"]), row["minutes"]
                if type(minutes) not in (int, float) or not math.isfinite(minutes) or minutes <= 0:
                    raise ValueError("history requires played minutes")
                pool = () if stat == "points" else (integer(row["pool"]),)
                if pool and count > pool[0]:
                    raise ValueError("player count exceeds prior pool")
                history.append((count, minutes, *pool))

            laws = {}
            record = {"player_id": key, "team": team, "stat": stat, "laws": laws}
            records.append(record)
            rates = pools[team]["assists"] if stat == "assists" else combined
            if len(history) != 5 or (stat != "points" and len(rates) !=
                                      (5 if stat == "assists" else 10)):
                record["abstention"] = "insufficient_prior_history"
                continue
            if stat == "points":
                baseline, component_rates = rate_parameters(history)
                extra = pvariance(component_rates)
                laws["recent_mean_poisson"] = poisson(baseline)
                laws["prior_paired_poisson_mixture"] = mixture(component_rates)
                laws["matched_moment_nb"] = (
                    {"family": "negative_binomial", "shape": baseline ** 2 / extra,
                     "probability": baseline / (baseline + extra)} if extra else poisson(baseline)
                )
            else:
                baseline, share, team_rates = count_parameters(history, rates)
                component_rates = tuple(share * rate for rate in team_rates)
                laws.update(recent_workload_poisson=poisson(baseline),
                            prior_pool=mixture(component_rates),
                            same_mean_poisson=poisson(mean(component_rates)))
                if stat == "rebounds":
                    shares[key] = share

    allocation = None
    if len(combined) == 10 and shares:
        named, residual = allocate_shares(shares)
        allocation = {"pool": mixture(combined), "named_shares": named,
                      "unassigned_share": residual, "allocation": "multinomial"}
        for record in records:
            if record["stat"] == "rebounds" and record["player_id"] in named:
                share = named[record["player_id"]]
                record["laws"]["normalized_pool"] = mixture(tuple(share * rate for rate in combined))
    return {"schema": "nba_phase7_offline_forecast_v1", "status": "UNCERTIFIED/SHADOW",
            "game_id": game, "game_date": game_date.isoformat(), "tipoff": tip.isoformat(), "as_of": cutoff.isoformat(),
            "conditioning": "played", "forecasts": records, "rebound_allocation": allocation}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    payload = args.snapshot.read_bytes()
    result = forecast(json.loads(payload))
    result["input_sha256"] = hashlib.sha256(payload).hexdigest()
    encoded = json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    with args.output.open("x", encoding="utf-8") as output:
        output.write(encoded)


if __name__ == "__main__":
    main()
