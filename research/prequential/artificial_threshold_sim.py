"""Ex-ante artificial count-threshold calibration. No offer or pick semantics."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction

from pathlib import Path

from research.prequential.laws import analytic_law, analytic_line, count_quantiles
from research.prequential.run import check_design, index_outcomes, parse, validate_slate
from research.prequential.scoring import average, brier, confidence, line_probabilities, masses
from scripts.deepnote_diagnostic_report import _publish_bytes
from v2.freeze_pipeline import canonical, digest, instant
from v2.hosted_audit_evidence import require

SCHEMA = "v25-artificial-threshold-calibration/1"
RULE = "incumbent_lower_median_plus_half"
SIDES = ("over", "under")


def law(row):
    if "mass" in row:
        return masses(row["mass"]), None
    if "law" in row:
        return None, analytic_law(row["law"], masses)
    return None, None


def freeze(lock_dir, slates):
    contract = parse((lock_dir / "design.json").read_bytes())
    design = contract["design"]
    check_design(design, slates)
    ordered = sorted(slates, key=lambda slate: slate["day"])
    require(contract["slates_sha256"] == digest(ordered), "SLATE_INPUT_CHANGED")
    days, lock_hashes = [], {}
    for slate in ordered:
        day = slate["day"]
        locked = parse((lock_dir / f"{day}.json").read_bytes())
        sanitized, _ = validate_slate(slate)
        phase = "initial" if slate["season"] < 2016 else "evaluation"
        require(locked["day"] == day and locked["cutoff_at"] == slate["cutoff_at"]
                and locked["input_sha256"] == digest(sanitized) and locked["phase"] == phase,
                "LOCK_INPUT_MISMATCH")
        require(locked["models"].keys() == design["models"].keys(), "MODEL_UNIVERSE_MISMATCH")
        lock_hashes[day] = digest(locked)
        expected = {row["id"] for row in slate["candidates"]}
        forecasts = {}
        for model, payload in locked["models"].items():
            rows = payload["rows"]
            require(len(rows) == len(expected) and {row["id"] for row in rows} == expected,
                    "LOCK_CANDIDATE_MISMATCH")
            forecasts[model] = {row["id"]: row for row in rows}
        events = []
        for candidate in slate["candidates"]:
            cid = candidate["id"]
            incumbent = law(forecasts[design["reference"]][cid])
            median = count_quantiles(*incumbent, [Fraction(1, 2)])[0] if any(incumbent) else None
            threshold = Fraction(2 * median + 1, 2) if median is not None else None
            predictions = {}
            for model, rows in forecasts.items():
                count_law, analytical = law(rows[cid])
                if threshold is None or (count_law is None and analytical is None):
                    predictions[model] = {"status": "NO_REFERENCE_THRESHOLD" if threshold is None else "NO_LAW"}
                    continue
                try:
                    raw = (line_probabilities(count_law, threshold) if analytical is None
                           else analytic_line(analytical, threshold, line_probabilities))
                except ValueError as exc:
                    predictions[model] = {"status": str(exc)}
                    continue
                predictions[model] = {"status": "AVAILABLE", "probabilities": {side: str(raw[side]) for side in SIDES}}
            events.append({"id": cid, "event_id": candidate["event_id"], "stat": candidate["stat"],
                           "threshold": str(threshold) if threshold is not None else None, "models": predictions})
        days.append({"day": day, "phase": phase, "cutoff_at": slate["cutoff_at"], "rows": events})
    return {"schema": SCHEMA, "rule": RULE, "slates_sha256": digest(ordered), "locks_sha256": lock_hashes,
            "top_k_per_side": design["top_k"], "models": {k: v["status"] for k, v in design["models"].items()},
            "clock_mode": design["clock_mode"], "days": days}


def summarize(groups, probability):
    rows = [(probability(row), row["event"]) for row in groups]
    bins = defaultdict(list)
    for p, hit in rows:
        bins[min(int(p * 5), 4)].append((p, hit))
    reliability = [{"bin": key, "n": len(items), "predicted": average(p for p, _ in items),
                    "observed": average(y for _, y in items)} for key, items in sorted(bins.items())]
    return {"scored": len(rows), "brier": average(brier(p, y) for p, y in rows),
            "ece": sum(item["n"] * abs(item["predicted"] - item["observed"]) for item in reliability)
            / len(rows) if rows else None, "reliability": reliability}


def score(simulation, outcomes):
    histories = defaultdict(dict)
    pending, evaluation, coverage = [], defaultdict(list), defaultdict(Counter)
    for lock in simulation["days"]:
        day, cutoff = lock["day"], instant(lock["cutoff_at"])
        waiting = []
        for timestamp, donor_day, model, cell, y in pending:
            if donor_day < day and timestamp < cutoff:
                wins, n, dates = histories[model].get(cell, (0, 0, set()))
                histories[model][cell] = (wins + y, n + 1, dates | {donor_day})
            else:
                waiting.append((timestamp, donor_day, model, cell, y))
        pending = waiting
        for row in lock["rows"]:
            outcome = outcomes.get((day, row["id"]))
            for model, model_row in row["models"].items():
                status = model_row["status"]
                for side in SIDES:
                    key = (model, side)
                    counts = coverage[key]
                    test = lock["phase"] == "evaluation"
                    if test:
                        counts["attempted"] += 1
                    if status != "AVAILABLE":
                        if test:
                            counts["unavailable_" + status] += 1
                        continue
                    raw = Fraction(model_row["probabilities"][side])
                    info = confidence((row["stat"], side), raw, histories[model])
                    available = info["status"] == "RANKABLE"
                    if test:
                        counts["probabilities"] += 1
                        counts["calibration_supported" if available else "thin_prior_support"] += 1
                    record = {"day": day, "id": row["id"], "raw": float(raw),
                              "calibrated": info.get("win_probability"), "ranking": info.get("ranking_confidence"),
                              "prior_legs": info["prior_legs"], "prior_dates": info["prior_dates"], "event": None}
                    if outcome and outcome["status"] == "played":
                        over = outcome["actual"] > Fraction(row["threshold"])
                        y = int(over if side == "over" else not over)
                        pending.append((instant(outcome["observed_at"]), day, model, tuple(info["cell"]), y))
                        record["event"] = y
                    elif test:
                        counts["outcome_" + (outcome["status"] if outcome else "unavailable")] += 1
                    if test:
                        evaluation[key].append(record)
    result = {}
    for model in simulation["models"]:
        result[model] = {}
        for side in SIDES:
            key = (model, side)
            rows = evaluation[key]
            scored = [r for r in rows if r["event"] is not None]
            rankable = [r for r in rows if r["ranking"] is not None]
            by_day = defaultdict(list)
            for row in rankable:
                by_day[row["day"]].append(row)
            selected = [r for group in by_day.values() for r in sorted(
                group, key=lambda r: (-r["ranking"], -r["calibrated"], r["id"]))[:simulation["top_k_per_side"]]]
            result[model][side] = {
                "counts": dict(coverage[key]),
                "raw": summarize(scored, lambda r: r["raw"]),
                "calibrated": summarize([r for r in scored if r["calibrated"] is not None], lambda r: r["calibrated"]),
                "mathematical_top_k": {"selected": len(selected), **summarize(
                    [r for r in selected if r["event"] is not None], lambda r: r["calibrated"])},
            }
    return {"schema": SCHEMA, "rule": RULE, "scope": "mathematical_simulation_only",
            "official_pick_confidence": None, "official_pick_rank": None, "models": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for mode in ("freeze", "score"):
        cmd = sub.add_parser(mode)
        cmd.add_argument("locks", type=Path)
        cmd.add_argument("slates", type=Path)
        cmd.add_argument("simulation", type=Path)
        if mode == "score":
            cmd.add_argument("outcomes", type=Path)
            cmd.add_argument("report", type=Path)
    args = parser.parse_args()
    for path in [args.simulation, *([args.report] if args.command == "score" else [])]:
        require(not path.resolve().is_relative_to(args.locks.resolve()), "SIMULATION_OUTPUT_INSIDE_ORIGINAL_LOCKS")
    if args.command == "score":
        require(args.report.resolve() != args.simulation.resolve(), "SIMULATION_OUTPUT_COLLISION")
    slates = parse(args.slates.read_bytes())
    simulation = freeze(args.locks, slates)
    if args.command == "freeze":
        _publish_bytes(args.simulation, (canonical(simulation) + "\n").encode())
        return
    require(parse(args.simulation.read_bytes()) == simulation, "SIMULATION_FREEZE_CHANGED")
    existing = parse((args.locks / "score-initial.json").read_bytes())
    outcomes = index_outcomes(slates, parse(args.outcomes.read_bytes()))
    outcome_digest = digest([outcomes[key] for key in sorted(outcomes)])
    require(existing["locks_sha256"] == simulation["locks_sha256"]
            and existing["outcomes_sha256"] == outcome_digest, "EXISTING_SCORE_INPUTS_CHANGED")
    report = {**score(simulation, outcomes), "simulation_sha256": digest(simulation),
              "outcomes_sha256": outcome_digest}
    _publish_bytes(args.report, (canonical(report) + "\n").encode())


if __name__ == "__main__":
    main()
