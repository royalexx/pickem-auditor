"""One-shot locked presumed-QB comparison through December 2, 2026 Eastern."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from scripts.nfl_qb_retrospective_2025 import run
from scripts.nfl_qb_zero_hurdle_2025 import evaluate


FIRST_WEEK = "2026-11"
THROUGH = "2026-12-02"


def gates(scoring):
    total = scoring["all"]
    uncertain = scoring["by_continuity"]["uncertain"]
    h, v = total["hurdle"], total["volume"]
    uh, uv = uncertain["hurdle"], uncertain["volume"]
    checks = {"overall_sample_at_least_50": total["scored"] >= 50,
              "uncertain_sample_at_least_10": uncertain["scored"] >= 10}
    if total["scored"] and uncertain["scored"]:
        checks.update(
            lower_zero_brier=h["zero_brier"] < v["zero_brier"],
            lower_log_loss=h["log_loss"] < v["log_loss"],
            overall_crps_not_higher=h["crps"] <= v["crps"],
            uncertain_crps_not_higher=uh["crps"] <= uv["crps"],
            overall_zero_gap_at_most_5pp=abs(h["p_zero"] - total["observed_zero_rate"]) <= .05,
            uncertain_zero_gap_at_most_10pp=abs(uh["p_zero"] - uncertain["observed_zero_rate"]) <= .10,
            width_increase_at_most_6=h["central_80_width"] - v["central_80_width"] <= 6,
            coverage_drop_at_most_2pp=v["central_80_covered"] - h["central_80_covered"] <= .02)
    return {"checks": checks, "advance_for_shadow_evaluation": all(checks.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path)
    args = parser.parse_args()
    root = args.source_directory
    inputs = sorted(root.glob("*.csv"))
    hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in inputs}
    replay = run(root, season=2026, through=THROUGH, first_scored_week=FIRST_WEEK)
    report = evaluate(replay["ledger"], first_scored_week=FIRST_WEEK)
    print(json.dumps({"mode": "2026_later_temporal_presumed_starter",
                      "scoring": report, "gates": gates(report), "inputs_sha256": hashes},
                     indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
