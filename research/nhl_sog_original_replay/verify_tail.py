"""Compare the repaired P4 threshold kernel with SciPy on archived rates."""
import argparse
import json
import math
from pathlib import Path

from scipy import __version__ as scipy_version
from scipy.stats import poisson
from v2.nhl_sog_exposure_shadow import _pmf_poisson
from v2.nhl_sog_p4_forecasts import TAIL_TOL, three_way

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("replay_receipt", type=Path)
parser.add_argument("readback_factors", type=Path)
args = parser.parse_args()
archived = json.loads(args.replay_receipt.read_bytes())
factors = {x["player_id"]: x for x in json.loads(args.readback_factors.read_bytes())}
checks = []
for row in archived["forecast_records"]:
    factor = factors[row["player_id"]]
    assert row["forecast_sha256"] == factor["forecast_sha256"]
    rate, exposure = factor["historical_sog_per_minute"], factor["pregame_point_toi_minutes"]
    mean = row["rate"]
    assert rate * exposure == mean
    prefix = []
    for count in range(81):
        prefix.append(_pmf_poisson(count, mean))
        if 1 - math.fsum(prefix) <= TAIL_TOL:
            break
    first_omitted = len(prefix)
    # The two verified Poisson factors supply the only parameters used by
    # this kernel. Other model families are absent from the archived run.
    law = {"model_kind": "plugin_poisson", "pmf_from_zero": prefix,
           "parameters": {"plugin_rate": rate, "plugin_exposure": exposure,
                          "rate_a": None, "rate_b": None, "exposure_pmf": None}}
    for line in (first_omitted, first_omitted + 0.5, 40, 40.5, 79, 80):
        actual = three_way(law, line)
        reference = {"over": float(poisson.sf(math.floor(line), mean)),
                     "under": float(poisson.cdf(math.ceil(line)-1, mean)),
                     "push": float(poisson.pmf(int(line), mean)) if int(line)==line else 0.0}
        assert abs(math.fsum(actual.values()) - 1) <= 1e-13
        assert math.isclose(actual["under"], reference["under"], abs_tol=1e-13, rel_tol=0)
        assert reference["over"] > 0 and math.isclose(actual["over"], reference["over"], rel_tol=2e-11)
        assert math.isclose(actual["push"], reference["push"], rel_tol=2e-11)
        checks.append({"player_id": row["player_id"], "line": line,
                       "over_relative_error": abs(actual["over"] / reference["over"] - 1),
                       "push_relative_error": None if not reference["push"] else
                           abs(actual["push"] / reference["push"] - 1),
                       "actual_over": actual["over"], "reference_over": reference["over"]})
assert len(checks) == 36
print(json.dumps({"library": f"SciPy {scipy_version}", "frozen_forecasts": len(factors),
    "checked_thresholds": len(checks), "max_relative_over_error": max(x["over_relative_error"] for x in checks),
    "max_relative_push_error": max(x["push_relative_error"] for x in checks
                                   if x["push_relative_error"] is not None),
    "example": checks[0], "checks": checks, "generated_new_forecasts": 0}, indent=2, sort_keys=True))
