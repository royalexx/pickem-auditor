"""Retrospective, prior-only zero-attempt hurdle on the frozen QB volume cohort."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.nfl_qb_retrospective_2025 import LAG, run
from scripts.nfl_qb_starter_volume import scores
from scripts.phase15_diagnostics import bootstrap_interval, mean
from v2.contracts import utc


def zero_probability(group, totals, zeros):
    pooled = (zeros.total() + .5) / (totals.total() + 1)
    return (zeros[group] + 12 * pooled) / (totals[group] + 12)


def zero_forecasts(rows):
    # Keep the realization queue separate from the pregame forecast clock.
    known = sorted((utc(r["kickoff_at"], "kickoff") + LAG, i, r["continuity"], r["actual"] == 0)
                   for i, r in enumerate(rows) if "actual" in r)
    position = 0
    totals, zeros = Counter(), Counter()
    for i, row in sorted(enumerate(rows), key=lambda item: utc(item[1]["freeze_at"], "freeze")):
        freeze = utc(row["freeze_at"], "freeze")
        while position < len(known) and known[position][0] <= freeze:
            _, _, group, is_zero = known[position]
            totals[group] += 1
            zeros[group] += int(is_zero)
            position += 1
        group = row["continuity"]
        yield i, zero_probability(group, totals, zeros), totals[group], position


def summarize(rows):
    paired = [r for r in rows if "hurdle_scores" in r]
    zeros = [r for r in paired if r["actual"] == 0]
    present = [r for r in rows if "actual" in r]
    report = {"scheduled": len(rows), "scored": len(paired), "unscored": len(rows) - len(paired),
              "actual_missing": len(rows) - len(present), "scored_zeros": len(zeros),
              "observed_zero_rate": mean([r["actual"] == 0 for r in paired]),
              "scheduled_start_labels": dict(Counter(r["actual_start_status"] for r in rows)),
              "scored_start_labels": dict(Counter(r["actual_start_status"] for r in paired)),
              "scheduled_participation": dict(Counter(r["participation_outcome"] for r in rows)),
              "scored_participation": dict(Counter(r["participation_outcome"] for r in paired))}
    for model in ("volume", "hurdle"):
        def score(row):
            return row["hurdle_scores"] if model == "hurdle" else row["scores"]["challenger"]
        report[model] = {m: mean([score(r)[m] for r in paired]) for m in
                         ("crps", "log_loss", "bias", "p_zero", "central_80_covered", "central_80_width")}
        report[model].update(
            zero_brier=mean([(score(r)["p_zero"] - (r["actual"] == 0)) ** 2 for r in paired]),
            zero_actual_log_loss=mean([score(r)["log_loss"] for r in zeros]),
            expected_zeros=sum(score(r)["p_zero"] for r in paired))
    report["paired_delta_intervals"] = {m: bootstrap_interval(
        paired, lambda r: r["hurdle_scores"][m] - r["scores"]["challenger"][m],
        cluster="week", replicates=1000, seed=20261203) for m in ("crps", "log_loss", "bias")}
    return report


def participation(row):
    if "actual" not in row:
        return "missing_attempt_outcome"
    if row["snap_status"] == "explicit_zero_offense_snaps":
        return "explicit_zero_offense_snaps" if row["actual"] == 0 else "snap_attempt_conflict"
    if row["snap_status"] == "positive_offense_snaps":
        if row["actual_start_status"] == "did_not_start":
            return "nonstarter_relief_zero_attempts" if row["actual"] == 0 else "nonstarter_relief_positive_attempts"
        return "on_field_zero_attempts" if row["actual"] == 0 else "on_field_positive_attempts"
    return "unmatched_snaps_zero_attempts" if row["actual"] == 0 else "unmatched_snaps_positive_attempts"


def evaluate(rows, *, first_scored_week=None):
    for i, risk, group_n, overall_n in zero_forecasts(rows):
        row = rows[i]
        row.update(hurdle_p_zero=risk, prior_group_labels=group_n, prior_all_labels=overall_n,
                   participation_outcome=participation(row))
        if "scores" in row:
            row["hurdle_scores"] = scores(row["challenger"], row["actual"], zero_mass=risk)
    rows = [r for r in rows if first_scored_week is None or r["week"] >= first_scored_week]
    return {"all": summarize(rows),
            "by_continuity": {g: summarize([r for r in rows if r["continuity"] == g])
                              for g in ("stable", "uncertain")},
            "by_week": {w: summarize([r for r in rows if r["week"] == w])
                        for w in sorted({r["week"] for r in rows})}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path)
    parser.add_argument("--compact", action="store_true")
    args = parser.parse_args()
    replay = run(args.source_directory)
    rows = replay["ledger"]
    result = {"mode": "2025_development_presumed_starter",
              "scoring": evaluate(rows),
              "sha256": {p.name: sha256(p.read_bytes()).hexdigest()
                         for p in sorted(args.source_directory.glob("*.csv"))}}
    if not args.compact:
        result["ledger"] = rows
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
