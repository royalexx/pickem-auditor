"""Compare the pinned count mixture on the Phase 5 historical NHL SOG population."""

import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
import json
from statistics import mean

import numpy as np

from scripts import v25_phase5_nhl_sog_historical_replay as phase5
from .model import MODEL, forecast

OBS_SHA = "d321e8f3af9d127589c6cbcb9e9477717ebd61eb062f30e587a7a9268468671a"
EVENT_SHA = "d9139bffcdeea57a37068b364a58621e20fdd02833b47bb71a3fbdec64a9aa1e"


def plan(schedule, by_player):
    """Select legacy matched-study candidates before passing outcomes to the scorer."""
    events = sorted((e for e in schedule.values() if "2023-11-01" <= e["game_date"] <= "2026-04-25"),
                    key=lambda e: (e["_start"], e["game_id"]))
    plans, legacy_admitted = [], []
    exclusions = Counter()
    candidate_count = 0
    current_day = None
    for event in events:
        day_string = event["game_date"]
        day = date.fromisoformat(day_string)
        if current_day != day:
            current_day = day
            cutoff = event["_start"] - timedelta(minutes=60)
            histories = phase5.histories_as_of(by_player, cutoff, day_string)
            cohort_by_team = defaultdict(list)
            for player, history in histories.items():
                if (day - date.fromisoformat(history[-1]["game_date"])).days <= phase5.MAX_PERSIST_DAYS:
                    cohort_by_team[history[-1]["team"]].append((player, history))
        for team in event["teams"]:
            for player, history in cohort_by_team[team]:
                candidate_count += 1
                try:
                    # Keep the original population gate, including the peer evidence and
                    # legal exposures. The fitted legacy likelihood is not a new input.
                    phase5.build_params(player, histories)
                except phase5.ReplayBlocked as exc:
                    exclusions["legacy_" + str(exc)] += 1
                    continue
                ident = (event["game_id"], player, team, day_string)
                legacy_admitted.append(ident)
                recent = [r for r in history if (day - date.fromisoformat(r["game_date"])).days <= 60][-8:]
                counts = Counter(r["sog"] for r in recent if r["team"] == team)
                if counts.total() < phase5.MIN_OWN:
                    exclusions["thin_same_team_played_history"] += 1
                    continue
                law = forecast({"status": "FORECAST", "stat": "shots on goal", "histogram": sorted(counts.items()),
                                "conditioning": "played_with_explicit_stat", "participation_probability": None,
                                "sample_size": counts.total()})
                plans.append((ident, law))
    return candidate_count, legacy_admitted, plans, exclusions


def bootstrap(clustered):
    if len(clustered) < 2:
        return None
    counts, sums = np.array(list(clustered.values())).T
    rng = np.random.default_rng(20261114)
    estimates = []
    for _ in range(1000):
        draw = rng.integers(0, len(counts), len(counts))
        estimates.append(float(sums[draw].sum() / counts[draw].sum()))
    return np.quantile(estimates, [.025, .975]).tolist()


def paired_intervals(rows, metric):
    grouped = [defaultdict(lambda: (0, 0.0)), defaultdict(lambda: (0, 0.0))]
    deltas = []
    for game, day, _, scores, _ in rows:
        delta = scores["challenger"][metric] - scores["empirical"][metric]
        deltas.append(delta)
        for groups, key in zip(grouped, (game, day)):
            n, total = groups[key]
            groups[key] = (n + 1, total + delta)
    return mean(deltas), dict(zip(("game", "date"), map(bootstrap, grouped)))


def run(observations, events):
    schedule, histories, rejected = phase5.parse_sources(observations, events)
    attempted, legacy_admitted, plans, excluded = plan(schedule, histories)
    actuals = {(row["game_id"], player): row for player, rows in histories.items() for row in rows}
    legacy_matched = [ident for ident in legacy_admitted if ident[:2] in actuals]
    legacy_denominator = (len(legacy_matched), len({x[0] for x in legacy_matched}), len({x[3] for x in legacy_matched}))
    if (attempted, len(legacy_admitted), legacy_denominator) != (21569, 20333, (17723, 2705, 482)):
        raise ValueError(f"Original Phase 5 denominators differ: {attempted}, {len(legacy_admitted)}, {legacy_denominator}")

    pairs = []
    for (game, player, team, day), law in plans:
        actual = actuals.get((game, player))
        if actual is None:
            excluded["forecast_without_explicit_played_actual"] += 1
        elif actual["team"] != team:
            excluded["played_team_mismatch"] += 1
        else:
            value = actual["sog"]
            pairs.append((game, day, value, law.score(value), law.probabilities()))

    result = {"model": MODEL, "observations_sha256": OBS_SHA, "schedule_sha256": EVENT_SHA,
              "status": "development_exposed_retrospective_event_time_proxy",
              "original_phase5_matched_player_games_games_dates": legacy_denominator,
              "candidate_player_games": attempted, "candidate_with_both_predictions": len(plans),
              "source_rejects": rejected, "exclusions": excluded, "paired_player_games": len(pairs),
              "paired_games": len({p[0] for p in pairs}), "paired_dates": len({p[1] for p in pairs})}
    if not pairs:
        return result
    finite = [pair for pair in pairs if not pair[3]["empirical"]["infinite_log_loss"]]
    result["common_finite_log_loss_pairs"] = len(finite)
    result["observed_rates"] = {"zero": mean(value == 0 for _, _, value, _, _ in pairs),
                                "five_plus": mean(value >= 5 for _, _, value, _, _ in pairs)}
    result["challenger_minus_empirical_crps"], result["crps_cluster_95_percent"] = paired_intervals(pairs, "crps")
    for model in ("empirical", "challenger"):
        infinite = sum(s[model]["infinite_log_loss"] for _, _, _, s, _ in pairs)
        probs = {key: mean(p[model][key] for _, _, _, _, p in pairs) for key in ("zero", "five_plus")}
        result[model] = {
            "mean_crps": mean(s[model]["crps"] for _, _, _, s, _ in pairs),
            "infinite_log_loss_count": infinite,
            "mean_log_loss": "infinite" if infinite else mean(s[model]["log_loss"] for _, _, _, s, _ in pairs),
            "mean_log_loss_common_finite_pairs": mean(p[3][model]["log_loss"] for p in finite) if finite else None,
            "mean_probabilities": probs,
            "calibration_predicted_minus_observed": {k: v - result["observed_rates"][k] for k, v in probs.items()},
        }
    if finite:
        delta, intervals = paired_intervals(finite, "log_loss")
        result["challenger_minus_empirical_log_loss_common_finite"] = delta
        result["log_loss_common_finite_cluster_95_percent"] = intervals
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations")
    parser.add_argument("schedule")
    args = parser.parse_args()
    observations, obs_sha = phase5.read_jsonl(args.observations)
    events, evt_sha = phase5.read_jsonl(args.schedule)
    if (obs_sha, evt_sha) != (OBS_SHA, EVENT_SHA):
        raise ValueError("Unexpected Phase 5 source input")
    print(json.dumps(run(observations, events), indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
