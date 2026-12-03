"""Combine frozen appearance probabilities and played-conditional assists."""

import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.special import i0e

from .appearance_replay import EVAL_FIRST, YEARS, read, season_data, summarize
from .early_count_tuning import game_records, paired_interval, source_hash
from .prior_assist_pool import score_model
from .sequential_count_replay import encode


def candidate_rows(appearance, count):
    app = {(row[0], row[1]): (row[2], row[4], row[5]) for row in appearance}
    laws = {(row[0], row[1]): row[2] for row in count}
    if len(app) != len(appearance) or len(laws) != len(count):
        raise ValueError("duplicate component candidate")
    for team, player in sorted(app.keys() | laws.keys()):
        role, base, challenger = app.get((team, player), (None, None, None))
        law = laws.get((team, player))
        yield [team, player, role, base, challenger, law]


def freeze_frame(appearance, count, output, expected):
    if {name: source_hash(path) for name, path in (("appearance", appearance), ("assists", count))} != expected:
        raise ValueError("frozen component hash mismatch")
    with gzip.open(appearance, "rt") as source:
        app_header = json.loads(next(source))
        if app_header["eval_first"] != EVAL_FIRST:
            raise ValueError("unexpected appearance evaluation years")
        app = {(row["day"], row["event"]): row for row in game_records(source)
               if row["season"] >= EVAL_FIRST}
    with gzip.open(count, "rt") as source:
        count_header = json.loads(next(source))
        if count_header["stat"] != "assists" or count_header["selection"]["setting"] != 1:
            raise ValueError("expected frozen selected assist pool")
        assists = {(row["day"], row["game_id"]): row for row in game_records(source)}

    ledger, digest = Counter(), sha256()
    with gzip.open(output, "xb", compresslevel=3) as dest:
        def write(row):
            payload = encode(row) + b"\n"
            digest.update(payload)
            dest.write(payload)

        write({"kind": "manifest", "components": expected, "outcome_scope": "explicit_static_box",
               "clock": "reconstructed_toronto_d_plus_two"})
        for day, event in sorted(app.keys() | assists.keys()):
            a, c = app.get((day, event), {}), assists.get((day, event), {})
            forecasts = list(candidate_rows(a.get("forecasts", ()), c.get("forecasts", ())))
            for _, _, _, p, _, law in forecasts:
                cohort = ("full_law" if law is not None else "appearance_only") if p is not None else (
                    "count_only" if law is not None else "both_components_unavailable"
                )
                ledger[cohort] += 1
            write({"kind": "game", "day": day, "event": event, "season": a.get("season"),
                   "appearance_state": a.get("state_sha256"), "count_state": c.get("state_sha256"),
                   "confidence": None, "forecasts": forecasts})
    return {"frame_sha256": digest.hexdigest(), "frames": len(app.keys() | assists.keys()),
            "appearance_only_events": len(app.keys() - assists.keys()),
            "count_only_events": len(assists.keys() - app.keys()), "frame_rows": dict(ledger)}


def outcomes_by_event(root, manifest):
    outcome = {}
    for season in YEARS:
        if season < EVAL_FIRST:
            continue
        names = [f"{stem}_{season}.csv" for stem in ("player_box", "nba_schedule")]
        box, calendar = [read(root / name, manifest[name]["sha256"]) for name in names]
        calendar_games = list(season_data(box, calendar, season, Counter()))
        counts = {}
        for row in box:
            raw = row["assists"]
            if raw.isdigit() and int(raw) <= 200:
                key = row["game_id"], row["athlete_id"]
                counts[key] = int(raw)
        for day, event, _, labels in calendar_games:
            rows = {}
            for (team, player), workload in labels.items():
                if workload is None:
                    rows[team, player] = ("unresolved", None)
                elif workload == 0:
                    rows[team, player] = ("DNP", None)
                else:
                    rows[team, player] = ("played", counts.get((event, player)))
            outcome[day, event] = rows
    return outcome


def mixture_l2(rates):
    """Exact sum of squared mixture masses over all nonnegative counts."""
    left, right = np.sqrt(rates[:, :, None]), np.sqrt(rates[:, None, :])
    return (np.exp(-((left - right) ** 2)) * i0e(2 * left * right)).mean(axis=(1, 2))


def score_joint(rates, p, outcome, counts):
    """Two arms share the conditional count law and have distinct P(plays)."""
    played = outcome == "played"
    l2 = mixture_l2(rates)
    loss = -np.log1p(-p)
    mass = 1 - p
    conditional = np.full(len(rates), np.nan)
    if played.any():
        stats = score_model(rates[played], counts[played])
        conditional[played] = stats[:, 0]
        loss[played] = -np.log(p[played]) + stats[:, 1, None]
        mass[played] = p[played] * np.exp(-stats[:, 1, None])
    brier = (1 - p) ** 2 + l2[:, None] * p ** 2 + 1 - 2 * mass
    return brier, loss, conditional


def report_pair(values, days):
    common = np.isfinite(values).all(axis=1)
    digest = {
        "matched_common_finite": int(common.sum()),
        "infinite_baseline": int(np.isinf(values[:, 0]).sum()),
        "infinite_challenger": int(np.isinf(values[:, 1]).sum()),
    }
    if not common.any():
        return {**digest, "baseline": None, "challenger": None, "change": None,
                "date_block_ci95": None}
    paired = values[common]
    block = defaultdict(lambda: np.zeros(2))
    for day, difference in zip(days[common], paired[:, 1] - paired[:, 0]):
        block[day] += [difference, 1]
    return {
        "baseline": float(paired[:, 0].mean()),
        "challenger": float(paired[:, 1].mean()),
        "change": float((paired[:, 1] - paired[:, 0]).mean()),
        "date_block_ci95": paired_interval(block),
        **digest,
    }


def evaluate(frame, outcome, expected):
    if source_hash(frame) != expected:
        raise ValueError("joint frame hash mismatch")
    ledger, roles, joint_roles = Counter(), defaultdict(list), Counter()
    scored = []
    with gzip.open(frame, "rt") as stream:
        if json.loads(next(stream))["outcome_scope"] != "explicit_static_box":
            raise ValueError("unexpected outcome contract")
        for game in game_records(stream):
            day, event = game["day"], game["event"]
            box = outcome.pop((day, event), {})
            ledger["games"] += 1
            ledger["games_without_joinable_box"] += not box
            named = set()
            for team, player, role, p0, p1, law in game["forecasts"]:
                key = team, player
                named.add(key)
                state, count = box.get(key, ("unresolved", None))
                ledger["union_candidates"] += 1
                ledger[f"union_{state}"] += 1
                if state == "played" and count is None:
                    ledger["union_played_count_unknown"] += 1
                if state == "unresolved":
                    ledger["candidate_with_unknown_box_row" if key in box else "no_same_team_player_box_row"] += 1
                if role is not None and state != "unresolved":
                    roles[role].append((day, int(state == "played"), p0, p1))
                if law is None or p0 is None:
                    continue
                joint_roles[role] += 1
                ledger["full_law"] += 1
                if state == "unresolved":
                    ledger["full_law_unresolved"] += 1
                    continue
                if state == "played" and count is None:
                    ledger["full_law_played_count_unknown"] += 1
                    continue
                if law["family"] != "equal_weight_poisson_mixture":
                    raise ValueError("unexpected conditional assist law")
                label = "DNP" if state == "DNP" else "played_zero" if count == 0 else "played_positive"
                ledger[f"scored_{label}"] += 1
                scored.append((day, role, (p0, p1), state, count, law["rates"]))
            for key in box.keys() - named:
                ledger[f"outside_union_{box[key][0]}"] += 1
    if outcome:
        ledger["outcome_games_without_any_frame"] = len(outcome)
        ledger["outcome_rows_without_any_frame"] = sum(map(len, outcome.values()))

    arrays = []
    for start in range(0, len(scored), 512):
        batch = scored[start:start + 512]
        rates = np.asarray([row[5] for row in batch])
        p = np.asarray([row[2] for row in batch])
        state = np.asarray([row[3] for row in batch])
        counts = np.asarray([row[4] if row[4] is not None else 0 for row in batch])
        arrays.append(score_joint(rates, p, state, counts))
    if not arrays:
        raise ValueError("no explicit joint outcomes matched")
    brier, loss, crps = (np.concatenate(metric) for metric in zip(*arrays))
    days = np.asarray([row[0] for row in scored])
    role = np.asarray([row[1] for row in scored])
    strata = {}
    for name, mask in (("all", np.ones(len(days), dtype=bool)), ("unknown_role", role == "unknown")):
        if not mask.any():
            continue
        available_counts = np.isfinite(crps[mask])
        strata[name] = {
            "rows": int(mask.sum()), "dates": len(set(days[mask])),
            "joint_brier": report_pair(brier[mask], days[mask]),
            "joint_log_loss": report_pair(loss[mask], days[mask]),
            "conditional_played_rows": int(available_counts.sum()),
            "conditional_crps_both": float(crps[mask][available_counts].mean()) if available_counts.any() else None,
        }
    return {"frame_sha256": expected, "ledger": dict(ledger), "joint_forecasts_by_role": dict(joint_roles),
            "joint_scores": strata,
            "appearance_scores_all_labeled_proxy_by_role": {role: summarize(rows) for role, rows in roles.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="phase", required=True)
    build = sub.add_parser("freeze")
    for name in ("appearance", "count", "frame", "appearance_report", "count_report"):
        build.add_argument(name, type=Path)
    score = sub.add_parser("score")
    for name in ("frame", "static_root", "static_manifest", "frame_report"):
        score.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.phase == "freeze":
        expected = {
            "appearance": json.loads(args.appearance_report.read_bytes())["forecast"]["forecast_sha256"],
            "assists": json.loads(args.count_report.read_bytes())["markets"]["assists"]["selected_forecast_sha256"],
        }
        result = freeze_frame(args.appearance, args.count, args.frame, expected)
    else:
        expected = json.loads(args.frame_report.read_bytes())["frame_sha256"]
        manifest = json.loads(args.static_manifest.read_bytes())
        result = evaluate(args.frame, outcomes_by_event(args.static_root, manifest), expected)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
