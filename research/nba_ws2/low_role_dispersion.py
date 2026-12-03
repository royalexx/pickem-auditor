"""Research replay of fixed mean-preserving M2 low-role dispersion."""

import argparse
import json
from pathlib import Path

import numpy as np

from v2.nba_opportunity import MinuteLaw
from .low_role_blend import beta_cdf_grid, interval, load_archive, scores


def dispersed_shapes(law):
    """Return the widened conditional share law, with no DNP atom."""
    if law.family != "beta":
        raise ValueError("requires the frozen Beta share law")
    a, b = law.shape()
    widened = (.75 * a, .75 * b)
    mean = widened[0] / sum(widened) * (48 + 5 * law.ot_probability / (1 - law.ot_continuation))
    if not np.isclose(mean, law.mean, rtol=1e-13, atol=0):
        raise ValueError("dispersion failed to preserve forecast mean")
    return widened


def evaluate(archive, model_path):
    data, model = load_archive(archive, model_path)
    if model["family"] != "beta" or not (data.workload > 0).all():
        raise ValueError("requires frozen played-conditional Beta archive")
    low = data.mean10 < 14
    for metric in ("crps", "cover90", "width90"):
        data["widened_" + metric] = data["M2_" + metric].astype(float)
    p, q = model["ot_probability"], model["ot_continuation"]
    components = MinuteLaw(24, 64, p, q).ot_components()
    omitted = 1 - sum(weight for _, weight in components)
    if abs(omitted) > 1e-10:
        raise ValueError("overtime grid omitted excessive mass")
    subset = data[low]
    for start in range(0, len(subset), 512):
        batch = subset.iloc[start:start + 512]
        shapes = np.asarray([dispersed_shapes(MinuteLaw(m, v, p, q))
                             for m, v in zip(batch.M2_mean, batch.M2_variance_parameter)])
        cdf = beta_cdf_grid(shapes, components)
        crps, covered, width = scores(cdf, batch.workload.to_numpy())
        data.loc[batch.index, ["widened_crps", "widened_cover90", "widened_width90"]] = (
            np.column_stack((crps, covered, width)))
    report = {"evidence": "PREVIOUSLY_VIEWED_DEVELOPMENT", "concentration_scale": .75,
              "numerical_ot_mass_omitted": omitted, "cohorts": {}}
    for label, group in (("overall", data), ("pregame_low_role", data[low])):
        delta = group.widened_crps.to_numpy() - group.M2_crps.to_numpy()
        result = dict(rows=len(group), games=group.game_id.nunique(), dates=group.game_date.nunique(),
                      bias_minutes_both=float((group.M2_mean - group.workload).mean()))
        for name in ("M2", "widened"):
            result[name] = {key: float(group[f"{name}_{key}"].mean())
                            for key in ("crps", "cover90", "width90")}
        result["paired_vs_M2"] = dict(delta=float(delta.mean()),
                                      date_ci95=interval(group, delta, "game_date"),
                                      game_ci95=interval(group, delta, "game_id"))
        report["cohorts"][label] = result
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    options = parser.parse_args()
    print(json.dumps(evaluate(options.archive, options.model), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
