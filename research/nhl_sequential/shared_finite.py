"""Finite comparator callbacks for the shared v1 runner.

NHLState owns updates from the full released observation stream. Its
per-candidate empirical history is joined as a timestamped feature before
the shared lock. Matched settlement rows alone cannot bootstrap this history.
"""

from .adapter import BLOCKS, SOG
from v2.nhl_sog_exposure_shadow import MIN_PLAYER_GAMES


def predict(state, sanitized_slate):
    result = {}
    for candidate in sanitized_slate["candidates"]:
        stat = candidate["stat"]
        feature = candidate["features"].get("nhl_empirical_histogram")
        result[candidate["id"]] = {"abstain": "NO_ELIGIBLE_NHL_EMPIRICAL_HISTORY"}
        if stat not in (SOG, BLOCKS) or feature is None:
            continue
        mass = feature["value"]
        minimum = MIN_PLAYER_GAMES if stat == SOG else 5
        if (isinstance(mass, list) and all(isinstance(pair, list) and len(pair) == 2
                and type(pair[0]) is int and 0 <= pair[0] <= 100
                and type(pair[1]) is int and pair[1] > 0 for pair in mass)
                and minimum <= sum(weight for _, weight in mass) <= 8
                and [count for count, _ in mass] == sorted({count for count, _ in mass})):
            result[candidate["id"]] = {"mass": mass}
    return result


def update(state, settled):
    # Never count settlement twice or bootstrap from a selected outcome subset.
    return state
