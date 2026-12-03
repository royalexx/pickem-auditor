"""Local forecast-only serialization of frozen NHL played-count pairs."""

from argparse import ArgumentParser
from collections import Counter
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import math
from pathlib import Path

from research.nhl_blocks_phase7.replay import Appearance, predict
from research.nhl_sog_tail.model import TAIL_WEIGHT, forecast as sog_forecast

VERSION = "nhl-frozen-count-pair-v1"
SOG, BLOCKS = "shots on goal", "blocked shots"


def instant(text):
    value = datetime.fromisoformat(text)
    if value.utcoffset() is None:
        raise ValueError("TIMEZONE_REQUIRED")
    return value


def exact_fields(obj, fields):
    if not isinstance(obj, dict) or set(obj) != set(fields.split()):
        raise ValueError("UNEXPECTED_INPUT_FIELDS")


def valid_number(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def blocks_forecast(features, team, opponent, player):
    exact_fields(features, "prior role team_blocks opponent_pressure peer_rate league_blocks league_pressure")
    prior = features["prior"]
    groups = (features["team_blocks"], features["opponent_pressure"])
    if not 5 <= len(prior) <= 8 or any(not 5 <= len(group) <= 10 for group in groups):
        raise ValueError("INSUFFICIENT_BLOCK_HISTORY")
    if features["role"] not in ("F", "D"):
        raise ValueError("UNSUPPORTED_PRIOR_ROLE")
    if any(type(x) is not int or x < 0 for group in groups for x in group):
        raise ValueError("INVALID_OPPORTUNITY_COUNTS")
    own = []
    for row in prior:
        exact_fields(row, "count toi")
        count, toi = row["count"], row["toi"]
        if type(count) is not int or not 0 <= count <= 100 or not valid_number(toi) or toi > 65:
            raise ValueError("INVALID_PRIOR_BLOCK_APPEARANCE")
        own.append(Appearance(team, opponent, features["role"], player, toi, count, "upstream-as-of"))
    peer, league_blocks, league_pressure = (features[k] for k in ("peer_rate", "league_blocks", "league_pressure"))
    if not all(map(valid_number, (peer, league_blocks, league_pressure))):
        raise ValueError("INVALID_BLOCK_PRIOR")
    law = predict(own, peer, *groups, league_blocks, league_pressure)
    return empirical(sorted(Counter(law.counts).items()), len(law.counts)), nb(law.shape, law.probability)


def empirical(histogram, sample_size):
    return {"family": "empirical", "histogram": histogram, "sample_size": sample_size}


def nb(shape, p):
    if not valid_number(shape) or not 0 < p < 1:
        raise ValueError("INVALID_NB_PARAMETERS")
    return {"family": "negative_binomial", "shape": shape, "p": p}


def forecast_packet(packet):
    """Accept upstream as-of feature summaries, never settlement rows."""
    exact_fields(packet, "game_id player_id team opponent stat game_date latest_play_date start_at as_of latest_play_at features")
    keys = ("game_id", "player_id", "team", "opponent", "stat", "game_date", "start_at", "as_of")
    result = {key: packet[key] for key in keys}
    result.update(version=VERSION, conditioning="played_with_explicit_stat", participation_probability=None)
    try:
        if not all(isinstance(packet[k], str) and packet[k].strip() for k in keys) or packet["team"] == packet["opponent"]:
            raise ValueError("INVALID_CANDIDATE")
        last, as_of, start = map(instant, (packet["latest_play_at"], packet["as_of"], packet["start_at"]))
        age = date.fromisoformat(packet["game_date"]) - date.fromisoformat(packet["latest_play_date"])
        if not last < as_of < start or age < timedelta(days=1):
            raise ValueError("INVALID_AS_OF")
        if age > timedelta(days=21):
            raise ValueError("STALE_PLAYER_HISTORY")
        features, stat = packet["features"], packet["stat"]
        if stat == SOG:
            exact_fields(features, "histogram sample_size")
            if any(type(pair[0]) is not int or not 0 <= pair[0] <= 100 for pair in features["histogram"]):
                raise ValueError("INVALID_PRIOR_SOG_COUNT")
            law = sog_forecast(dict(features, stat=SOG, status="FORECAST", conditioning=result["conditioning"],
                                    participation_probability=None))
            shape, rate = law.parameters
            baseline = empirical(law.histogram, law.sample_size)
            challenger = {"family": "mixture", "weights": [1 - TAIL_WEIGHT, TAIL_WEIGHT],
                          "components": [baseline, nb(shape, rate / (rate + 1))]}
            tail = {"upper_threshold": 5, "crps": "adaptive_nb_isf_1e-12_max_10000", "max_crps_tail_error": 1e-9}
        elif stat == BLOCKS:
            baseline, challenger = blocks_forecast(features, packet["team"], packet["opponent"], packet["player_id"])
            tail = {"upper_threshold": 3, "crps": "sum_k_0_to_255_with_checked_nb_remainder", "max_crps_tail_error": 1e-9}
        else:
            raise ValueError("UNSUPPORTED_STAT")
    except (ValueError, TypeError, IndexError, KeyError, OverflowError, ZeroDivisionError) as error:
        reason = str(error) if str(error).replace("_", "").isupper() else "INVALID_FEATURES"
        return dict(result, status="ABSTAIN", reason=reason)
    raw = json.dumps(packet, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return dict(result, status="FORECAST", input_sha256=sha256(raw).hexdigest(), comparator=baseline,
                challenger=challenger, tail_policy=tail)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    args = parser.parse_args()
    print(json.dumps(forecast_packet(json.loads(args.packet.read_text())), sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
