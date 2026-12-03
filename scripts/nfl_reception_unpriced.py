"""Adapt saved NFL reception forecasts to the pinned shared unpriced scorer."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from scripts.nfl_reception_conversion import read_receptions
from scripts.nfl_rolling_shadow import digest, write_once

PROTOCOL = "76aeffe26f63b4543ebda6abb7239bb1811ddb2e"
ROOT = Path(__file__).resolve().parents[1]
SHARED_HASHES = {
    "artificial_threshold_sim.py": "bdd283496d58e2dd5dec24444d0257c4f5bd7f465095441b1f18299dbf51401a",
    "scoring.py": "85e5c7136c1b4655a096d3b5fe05a9faea0bfd95043679518c8d14ec5228f6e6",
    "laws.py": "b8a1fbda4c0d28d877802c09c8bc482bf2feeea01afdc502ed5efdc419511420",
    "run.py": "f7f34920867f7e581386c28847328d8f2dc4bb9cdd73598f8cec9adcd70b6bce",
}
SHARED_WORKER = """
import json
import sys
from pathlib import Path
from statistics import fmean

from research.prequential import artificial_threshold_sim as protocol

summarize = protocol.summarize


def descriptive_slope(rows, probability):
    report = summarize(rows, probability)
    pairs = [(probability(row), row["event"]) for row in rows]
    slope = intercept = None
    if len(pairs) >= 2:
        p_mean = fmean(p for p, _ in pairs)
        y_mean = fmean(y for _, y in pairs)
        variance = sum((p - p_mean)**2 for p, _ in pairs)
        if variance > 0:
            slope = sum((p - p_mean)*(y - y_mean) for p, y in pairs) / variance
            intercept = y_mean - slope*p_mean
    return {**report, "linear_calibration_slope": slope, "linear_calibration_intercept": intercept}


protocol.summarize = descriptive_slope
simulation = json.loads(Path(sys.argv[1]).read_bytes())
outcomes = json.loads(Path(sys.argv[2]).read_bytes())
print(json.dumps(protocol.score(simulation, {(r["day"], r["id"]): r for r in outcomes}), allow_nan=False))
"""


def poisson_cdf(rate, count):
    term = math.exp(-rate)
    terms = [term]
    for k in range(1, count + 1):
        term *= rate / k
        terms.append(term)
    return math.fsum(terms)


def lower_median(rate):
    count = 0
    while poisson_cdf(rate, count) < .5:
        count += 1
    return count


def candidate_id(event, team, player):
    return json.dumps([event, team, player], separators=(",", ":"))


def artificial_row(event, team, row):
    [[rate, weight]] = row["control"]["components"]
    if (row["control"]["kind"] != "poisson_mixture" or weight != 1
            or not math.isfinite(rate) or not 0 < rate <= 100):
        raise ValueError("unsupported incumbent reception row")
    median = lower_median(rate)
    finite_law = row["variants"]["24"]
    pmf = finite_law["pmf"]
    if (finite_law["kind"] != "finite" or any(not math.isfinite(p) or p < 0 for p in pmf)
            or not math.isclose(math.fsum(pmf), 1, abs_tol=1e-12, rel_tol=0)):
        raise ValueError("invalid stored conversion law")
    under = {"recent": poisson_cdf(rate, median),
             "conversion": math.fsum(pmf[:median+1]) / math.fsum(pmf)}
    return {"id": candidate_id(event, team, row["player"]), "event_id": event, "stat": "wr_te_receptions",
            "threshold": f"{median}.5", "models": {m: {
                "status": "AVAILABLE", "probabilities": {"over": str(1-p), "under": str(p)}
            } for m, p in under.items()}}


def archived_reports():
    prefix = ROOT / "validation" / "nfl_reception_conversion"
    return {
        phase: json.loads(Path(str(prefix) + file).read_bytes())
        for phase, file in (("initial", "_initial_selection.json"), ("evaluation", "_tuned_replay.json"))
    }


def freeze(initial, evaluation):
    reports = archived_reports()
    all_days, hashes = [], {}
    for phase, folder in (("initial", initial), ("evaluation", evaluation)):
        report = reports[phase]
        if json.loads((folder / "manifest.json").read_bytes()) != report["manifest"]:
            raise ValueError("original model/source manifest changed")
        paths = sorted(folder.glob("????-??-??.json"))
        if {p.stem for p in paths} != set(report["daily"]):
            raise ValueError("archived slate population changed")
        previous = None
        for path in paths:
            raw = path.read_bytes()
            lock = json.loads(raw)
            if lock["previous"] != previous:
                raise ValueError(f"archived lock chain changed: {path.stem}")
            previous = hashes[path.stem] = sha256(raw).hexdigest()
            rows = [artificial_row(*team["identity"], row)
                    for team in lock["rows"] for row in team["forecasts"]]
            if len(rows) != report["daily"][path.stem].get("issued", 0) or len({r["id"] for r in rows}) != len(rows):
                raise ValueError(f"archived candidate universe changed: {path.stem}")
            all_days.append({"day": path.stem, "phase": phase, "cutoff_at": lock["as_of"], "rows": rows})
        if previous != report["forecast_tip_sha256"]:
            raise ValueError("archived lock tip changed")
    day_keys = [d["day"] for d in all_days]
    if day_keys != sorted(set(day_keys)):
        raise ValueError("slate phases overlap or are out of order")
    return {"schema": "v25-artificial-threshold-calibration/1", "rule": "incumbent_lower_median_plus_half",
            "days": all_days, "models": {"recent": "research", "conversion": "research"},
            "top_k_per_side": 5, "clock_mode": "reconstruction", "native_locks_sha256": hashes,
            "shared_protocol_revision": PROTOCOL}


def bind_outcomes(simulation, root):
    schedule, _, catches, sources, _ = read_receptions(root, 2025)
    reports = archived_reports()
    if sources != reports["evaluation"]["manifest"]["sources"]:
        raise ValueError("original outcome sources changed")
    by_game = {(g["event_id"], g["team_id"]): g for g in schedule}
    outcomes = []
    for day in simulation["days"]:
        matches = 0
        for row in day["rows"]:
            event, team, player = json.loads(row["id"])
            g = by_game[(event, team)]
            if g["day"] != day["day"]:
                raise ValueError("historical outcome slate mismatch")
            label = catches.get((event, team), {}).get(player)
            if g["final_recorded"] and label is not None:
                matches += 1
                outcomes.append({"id": row["id"], "day": day["day"], "status": "played",
                                 "actual": label[1], "observed_at": g["available"].isoformat()})
        if matches != reports[day["phase"]]["daily"][day["day"]].get("scored", 0):
            raise ValueError("matched outcome denominator differs from original replay")
    return outcomes


def score(shared, simulation_path, outcomes):
    for file, expected in SHARED_HASHES.items():
        if sha256((shared / "research" / "prequential" / file).read_bytes()).hexdigest() != expected:
            raise ValueError(f"shared source revision mismatch: {file}")
    with TemporaryDirectory(prefix="nfl-reception-unpriced-") as tmp:
        label_path = Path(tmp) / "outcomes.json"
        write_once(label_path, outcomes)
        raw = subprocess.check_output([sys.executable, "-c", SHARED_WORKER, str(simulation_path.resolve()),
                                       str(label_path)], cwd=shared)
    return json.loads(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "score"))
    parser.add_argument("initial", type=Path)
    parser.add_argument("evaluation", type=Path)
    parser.add_argument("simulation", type=Path)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--shared", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    targets = [args.simulation] + ([args.report] if args.report else [])
    if any(path.resolve().is_relative_to(folder.resolve()) for path in targets
           for folder in (args.initial, args.evaluation)):
        parser.error("outputs must be outside archived lock directories")
    if args.mode == "freeze" and any((args.sources, args.shared, args.report)):
        parser.error("freeze accepts no outcome, shared source or report path")
    if args.mode == "score" and (not all((args.sources, args.shared, args.report))
                                 or args.simulation.resolve() == args.report.resolve()):
        parser.error("score requires --sources, --shared and distinct --report")
    simulation = freeze(args.initial, args.evaluation)
    if args.mode == "freeze":
        print(write_once(args.simulation, simulation))
    else:
        if json.loads(args.simulation.read_bytes()) != simulation:
            raise ValueError("pre-outcome manifest differs from original forecasts")
        outcomes = bind_outcomes(simulation, args.sources)
        report = score(args.shared, args.simulation, outcomes)
        report.update({"shared_protocol_revision": PROTOCOL, "simulation_sha256": digest(simulation),
                       "adapted_outcomes_sha256": digest(outcomes), "top_k_per_side": 5,
                       "clock_mode": "reconstruction", "scored_outcomes": len(outcomes)})
        print(write_once(args.report, report))


if __name__ == "__main__":
    main()
