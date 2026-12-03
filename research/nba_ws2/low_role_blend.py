"""Offline WS2 low-role blend comparison from archived conditional-minute parameters."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.integrate import trapezoid
from scipy.special import betainc

from v2.nba_opportunity import MinuteLaw


MODEL_SHA = "ea7eae3afc760eafda0fbf0dbdccd2cb77b31b0aca54fc3606b4b31ba90693de"
ARCHIVE_SHA = "0bec8ff5b547e1feead4428c501790bd74e81db7f241cdb9691a1be9e9264541"
GRID = np.arange(481) / 4


def blend_cdfs(m0, m2, prior_mean10):
    """Mix full laws on the pregame role stratum, independent of outcomes."""
    return np.where(np.asarray(prior_mean10)[..., None] < 14, (m0 + m2) / 2, m2)


def cdf_grid(means, variances, p, q):
    shapes = np.asarray([MinuteLaw(m, v, p, q).shape() for m, v in zip(means, variances)])
    return beta_cdf_grid(shapes, MinuteLaw(24, 64, p, q).ot_components())


def beta_cdf_grid(shapes, components):
    cdf = np.zeros((len(shapes), len(GRID)))
    for length, mass in components:
        cdf += mass * betainc(shapes[:, 0, None], shapes[:, 1, None], np.minimum(GRID / length, 1))
    return cdf


def scores(cdf, actual):
    # WS2's archived quarter-minute integration and midpoint convention.
    crps = trapezoid((cdf - (GRID >= actual[:, None])) ** 2, GRID, axis=1)
    indices = np.minimum((actual * 4).astype(int), len(GRID) - 1)
    crps += .25 * (cdf[np.arange(len(actual)), indices] - .5)
    lo, hi = np.array([np.interp([.05, .95], curve, GRID) for curve in cdf]).T
    return crps, (lo <= actual) & (actual <= hi), hi - lo


def interval(frame, delta, key):
    blocks = frame.assign(delta=delta).groupby(key).delta.agg(["sum", "size"]).to_numpy()
    if len(blocks) < 2:
        return None
    rng = np.random.default_rng(20261203)
    estimates = []
    for _ in range(2000):
        totals = blocks[rng.integers(len(blocks), size=len(blocks))].sum(axis=0)
        estimates.append(totals[0] / totals[1])
    return np.quantile(estimates, [.025, .975]).tolist()


def load_archive(archive, model_path):
    for path, expected in ((archive, ARCHIVE_SHA), (model_path, MODEL_SHA)):
        if sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"unexpected archived bytes: {path}")
    model = json.loads(model_path.read_bytes())
    data = pd.read_csv(archive, dtype={"game_id": str, "player_id": str})
    data = data.sort_values(["game_date", "game_id", "player_id"], ignore_index=True)
    if (data.duplicated(["game_id", "player_id"]).any()
            or not (data.last_observation_date < data.game_date).all()
            or not (model["training_cutoff_at"][:10] < data.game_date).all()):
        raise ValueError("invalid frozen cohort chronology")
    return data, model


def evaluate(archive, model_path):
    data, model = load_archive(archive, model_path)
    for start in range(0, len(data), 512):
        batch = data.iloc[start:start + 512]
        actual = batch.workload.to_numpy()
        prior = batch.mean10.to_numpy()
        p, q = model["ot_probability"], model["ot_continuation"]
        m0, m2 = (cdf_grid(batch[name + "_mean"], batch[name + "_variance_parameter"], p, q)
                  for name in ("M0", "M2"))
        for name, cdf in (("M0", m0), ("M2", m2), ("blend", blend_cdfs(m0, m2, prior))):
            crps, covered, width = scores(cdf, actual)
            if name == "blend":
                data.loc[batch.index, ["blend_crps", "blend_cover90", "blend_width90"]] = np.column_stack(
                    (crps, covered, width))
            elif not np.allclose(crps, batch[name + "_crps"], atol=1e-8, rtol=0):
                raise ValueError(f"frozen {name} score did not reproduce")
    data["blend_mean"] = np.where(data.mean10 < 14, (data.M0_mean + data.M2_mean) / 2, data.M2_mean)
    report = {"evidence": "PREVIOUSLY_VIEWED_DEVELOPMENT", "cohorts": {}}
    for cohort, frame in (("overall", data), ("pregame_low_role", data[data.mean10 < 14])):
        result = dict(rows=len(frame), games=frame.game_id.nunique(), dates=frame.game_date.nunique())
        for name in ("M0", "M2", "blend"):
            result[name] = {key: float(frame[f"{name}_{key}"].mean())
                            for key in ("crps", "cover90", "width90")}
            result[name]["bias_minutes"] = float((frame[f"{name}_mean"] - frame.workload).mean())
        for name in ("M0", "M2"):
            delta = frame.blend_crps.to_numpy() - frame[f"{name}_crps"].to_numpy()
            result[f"paired_vs_{name}"] = dict(delta=float(delta.mean()),
                                               date_ci95=interval(frame, delta, "game_date"),
                                               game_ci95=interval(frame, delta, "game_id"))
        report["cohorts"][cohort] = result
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    options = parser.parse_args()
    print(json.dumps(evaluate(options.archive, options.model), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
