"""Finite WR/TE allocation callback for shared prequential v1."""

from math import comb, gcd


def predict(state, slate):
    output = {}
    for candidate in slate["candidates"]:
        features = candidate["features"]
        entry = features.get("nfl_wr_pool_parameters")
        if candidate["stat"] != "targets" or entry is None:
            output[candidate["id"]] = {"abstain": "missing_clocked_wr_pool_parameters"}
            continue
        values = entry["value"]
        if not isinstance(values, dict) or set(values) != {"share_numerator", "share_denominator", "pools"}:
            raise ValueError("invalid WR pool parameters")
        n, d, pools = values["share_numerator"], values["share_denominator"], values["pools"]
        if (type(n) is not int or type(d) is not int or not 0 <= n <= d or d == 0
                or not isinstance(pools, list) or not 3 <= len(pools) <= 6
                or any(type(x) is not int or not 0 <= x <= 100 for x in pools)):
            raise ValueError("invalid WR pool support")
        # Common exact denominator: len(pools) * d**max(pools).
        highest = max(pools)
        weights = [0] * (highest + 1)
        for size in pools:
            scale = d ** (highest - size)
            for k in range(size + 1):
                weights[k] += comb(size, k) * n**k * (d - n)**(size - k) * scale
        common = gcd(*weights)
        output[candidate["id"]] = {"mass": [[k, w // common] for k, w in enumerate(weights) if w]}
    return output


def update(state, settled):
    # NFL raw team/player observations are supplied as jointly clocked features.
    return state
