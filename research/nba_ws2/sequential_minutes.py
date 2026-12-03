"""Early-only initialization and embargoed played-conditional minutes replay."""
import argparse
from collections import Counter, defaultdict, deque
from dataclasses import asdict
from datetime import date, timedelta
import gzip
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import betainc

from v2.nba_opportunity import MinuteLaw, MinutesModel, causal_features, position_group, role
from .low_role_blend import GRID, beta_cdf_grid, scores
from .prior_assist_pool import FRANCHISES
from .run_experiment import fit, overtime_training
from .sequential_count_adapter import available_day, game_batches
from .sequential_count_replay import CUP_FINAL_IDS, encode, input_rows


def slates(rows):
    """Return forecast inputs plus a separate ground-truth result batch."""
    candidates = defaultdict(lambda: deque(maxlen=10))
    team_days = defaultdict(lambda: deque(maxlen=20))
    pending = deque()
    chain = sha256(b"nba-sequential-minutes-v1").hexdigest()
    for day, games in groupby(game_batches(rows), key=lambda game: game[0]):
        cutoff = date.fromisoformat(day)
        while pending and available_day(pending[0][0]) <= cutoff:
            prior_day, _, teams, members = pending.popleft()
            for team in teams:
                team_days[team].append(prior_day)
            for row in members:
                candidates[row["player_id"]].append(row)
            chain = sha256(bytes.fromhex(chain) + encode(members)).hexdigest()
        eligible = defaultdict(list)
        for player, history in sorted(candidates.items()):
            latest = history[-1]
            if date.fromisoformat(latest["game_date"]) >= cutoff - timedelta(days=60):
                eligible[latest["team"]].append((player, history))
        for game in games:
            _, game_id, teams, members = game
            if game_id in CUP_FINAL_IDS or not set(teams) <= FRANCHISES:
                continue
            home, = {row["team"] if row["home"] else row["opponent"] for row in members}
            inputs = []
            for team in teams:
                for player, history in eligible[team]:
                    latest = history[-1]
                    features = None
                    if len(history) >= 5:
                        missed = sum(prior > latest["game_date"] for prior in team_days[team])
                        features = causal_features(history, game_date=day, team=team,
                                                   home=home == team, prior_team_games_missed=missed)
                    inputs.append((team, player, latest["position"], features))
            yield day, game_id, chain, inputs, members
            pending.append(game)


def training_table(rows):
    targets = []
    for _, _, _, inputs, actual in slates(rows):
        keyed = {(row["team"], row["player_id"]): row for row in actual}
        for team, player, position, features in sorted(inputs, key=lambda item: item[1]):
            outcome = keyed.get((team, player))
            if outcome is not None and features is not None:
                cohort = position_group(position) + "/" + role(features["mean10"])
                targets.append({**features, "cohort": cohort, "position": position,
                                "workload": outcome["workload"], "season": outcome["season"]})
    return pd.DataFrame(targets)


def train(root, output, code):
    rows, manifest = input_rows(root, "points", range(2014, 2017))
    if set(manifest) != {"2014", "2015", "2016"}:
        raise ValueError("missing early minutes initialization season")
    table = training_table(rows)
    base = table[table.season != "2016"]
    valid = table[table.season == "2016"].head(3000)
    digest = sha256(encode(manifest)).hexdigest()
    ot = overtime_training([row for row in rows if row["season"] != "2016"])
    results = {}
    for alpha in (100, 300):
        model = fit(base, digest, code, ot, alpha=alpha, training_cutoff="2015-07-01T00:00:00Z")
        p, q = model.ot_probability, model.ot_continuation
        shapes = [model.law("M2", row, row["position"]).shape() for row in valid.to_dict("records")]
        cdf = beta_cdf_grid(np.asarray(shapes), MinuteLaw(24, 64, p, q).ot_components())
        results[alpha] = float(scores(cdf, valid.workload.to_numpy())[0].mean())
    chosen = min(results, key=lambda alpha: (results[alpha], alpha))
    model = fit(table, digest, code, overtime_training(rows), alpha=chosen,
                training_cutoff="2016-07-01T00:00:00Z")
    payload = {"model": asdict(model), "inputs": manifest, "grid_crps": results,
               "validation_rows": len(valid), "final_fit_rows": len(table), "chosen_alpha": chosen}
    with output.open("xb") as dest:
        dest.write(encode(payload))
    return {key: value for key, value in payload.items() if key != "model"} | {
        "model_sha256": sha256(output.read_bytes()).hexdigest()
    }


def freeze(root, model_path, output):
    rows, manifest = input_rows(root, "points", range(2017, 2027))
    model = MinutesModel(**json.loads(model_path.read_bytes())["model"])
    model_hash = sha256(model_path.read_bytes()).hexdigest()
    digest = sha256()
    ledger = Counter()
    with gzip.open(output, "xb", compresslevel=3) as stream:
        def write(row):
            payload = encode(row) + b"\n"
            digest.update(payload)
            stream.write(payload)

        write({"inputs": manifest, "model_sha256": model_hash,
               "p": model.ot_probability, "q": model.ot_continuation,
               "clock": "reconstructed_toronto_date_plus_two_midnights",
               "confidence": None, "conditioning": "played"})
        for day, game, chain, inputs, _ in slates(rows):
            if day <= model.training_cutoff_at[:10]:
                raise ValueError("minutes model newer than evaluation slate")
            records = []
            for team, player, position, features in sorted(inputs, key=lambda item: item[1]):
                if features is None:
                    records.append([team, player, None])
                    continue
                shape = [model.law(name, features, position).shape() for name in ("M0", "M1", "M2")]
                records.append([team, player, shape, features["mean10"] < 14])
            write({"day": day, "game": game, "state_sha256": chain, "records": records})
            ledger["games"] += 1
            ledger["named"] += len(records)
    return dict(ledger, forecast_sha256=digest.hexdigest(), state_sha256=chain, model_sha256=model_hash)


def rounded_bin_mass(shapes, actual, components):
    bounds = np.column_stack((np.maximum(0, actual - .5), actual + .5))
    values = np.zeros_like(bounds)
    for length, mass in components:
        values += mass * betainc(shapes[:, 0, None], shapes[:, 1, None],
                                np.minimum(bounds / length, 1.))
    return values[:, 1] - values[:, 0]


def fast_beta_cdf_grid(shapes, components):
    """Evaluate regulation exactly and interpolate only the OT contributions."""
    step = 1 / 16
    points = int(48 / step)
    base = betainc(shapes[:, 0, None], shapes[:, 1, None], np.arange(points + 1) / points)
    result = components[0][1] * base[:, np.minimum((GRID / step).astype(int), points)]
    for length, mass in components[1:]:
        index = np.minimum(GRID * (points / length), points)
        lower = index.astype(int)
        upper = np.minimum(lower + 1, points)
        result += mass * (base[:, lower] + (index - lower) * (base[:, upper] - base[:, lower]))
    return result


def score(root, artifact):
    rows, manifest = input_rows(root, "points", range(2017, 2027))
    actual = defaultdict(dict)
    for row in rows:
        actual[row["game_id"]][row["team"], row["player_id"]] = row["workload"]
    ledger, records = Counter(), []
    with gzip.open(artifact, "rt") as stream:
        metadata = json.loads(next(stream))
        if metadata["inputs"] != manifest:
            raise ValueError("scoring input differs from frozen manifest")
        for game in map(json.loads, stream):
            outcomes = actual[game["game"]]
            ledger["played_outcomes"] += len(outcomes)
            for team, player, shapes, *role_low in game["records"]:
                value = outcomes.get((team, player))
                if shapes is None:
                    ledger["abstentions"] += 1
                if value is None:
                    ledger["named_without_played_minutes"] += 1
                if shapes is not None and value is not None:
                    records.append((value, shapes, role_low[0]))
    components = MinuteLaw(24, 64, metadata["p"], metadata["q"]).ot_components()
    totals = defaultdict(lambda: np.zeros(5))
    expected_length = 48 + 5 * metadata["p"] / (1 - metadata["q"])
    for start in range(0, len(records), 512):
        part = records[start:start + 512]
        y = np.asarray([item[0] for item in part])
        shapes = np.asarray([item[1] for item in part])
        low = np.asarray([item[2] for item in part])
        m0, m1, m2 = [fast_beta_cdf_grid(shapes[:, i], components) for i in range(3)]
        blend = m2.copy()
        blend[low] = (m0[low] + m2[low]) / 2
        widened = m2.copy()
        widened[low] = fast_beta_cdf_grid(.75 * shapes[low, 2], components)
        p0, p1, p2 = [rounded_bin_mass(shapes[:, i], y, components) for i in range(3)]
        blend_mass, widened_mass = p2.copy(), p2.copy()
        blend_mass[low] = (p0[low] + p2[low]) / 2
        widened_mass[low] = rounded_bin_mass(.75 * shapes[low, 2], y[low], components)
        means = shapes[:, :, 0] / shapes.sum(axis=2) * expected_length
        blend_mean = means[:, 2].copy()
        blend_mean[low] = means[low][:, [0, 2]].mean(axis=1)
        for name, cdf, mass, mean in zip(
                ("M0", "M1", "M2", "rejected_blend", "fixed_dispersion"),
                (m0, m1, m2, blend, widened), (p0, p1, p2, blend_mass, widened_mass),
                (*means.T, blend_mean, means[:, 2])):
            stats = np.column_stack((*scores(cdf, y), -np.log(np.maximum(mass, 1e-300)), mean - y))
            totals[name] += stats.sum(axis=0)
            totals[name + "_low"] += stats[low].sum(axis=0)
        ledger["low_role_matched"] += int(low.sum())
    ledger["matched"] = len(records)
    ledger["played_without_distribution"] = ledger["played_outcomes"] - len(records)
    return {"ledger": dict(ledger), "arms": {
        name: dict(zip(("crps", "coverage90", "width90", "rounded_bin_log_loss", "signed_bias"),
                       (values / (ledger["low_role_matched"] if name.endswith("_low") else len(records))).tolist()))
        for name, values in totals.items()
    }}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("train", "forecast", "score"))
    parser.add_argument("root", type=Path)
    parser.add_argument("path", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--code", default="early-static-grid-v1")
    args = parser.parse_args()
    if args.phase == "train":
        result = train(args.root, args.path, args.code)
    elif args.phase == "forecast":
        result = freeze(args.root, args.model, args.path)
    else:
        result = score(args.root, args.path)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
