"""Run a pinned historical slate sequence through research model adapters."""

import argparse
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from hashlib import sha256
import importlib
import json
from pathlib import Path
import re

from research.prequential.laws import analytic_law, analytic_line, predictive_interval
from research.prequential.scoring import compare, confidence, line_probabilities, masses, summarize_locks
from scripts.deepnote_diagnostic_report import _publish_bytes
from v2.freeze_pipeline import TORONTO, canonical, digest, instant
from v2.hosted_audit_evidence import require, unique_fields

SCHEMA = "v25-prequential/1"


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique_fields)


def strict_fields(row, keys):
    require(isinstance(row, dict) and row.keys() == set(keys.split()), "INVALID_FIELDS")


def check_design(design, slates):
    strict_fields(design, "sport clock_mode models reference top_k calendar")
    require(design["sport"] in {"NBA", "NHL", "NFL"}, "INVALID_SPORT")
    require(design["clock_mode"] in {"recorded", "reconstruction"}, "INVALID_CLOCK_MODE")
    require(type(design["top_k"]) is int and 1 <= design["top_k"] <= 1000, "INVALID_TOP_K")
    require({slate["season"] for slate in slates} == set(range(2013, 2026)), "REQUIRE_3_PLUS_10_SEASONS")
    require(len({slate["day"] for slate in slates}) == len(slates), "DUPLICATE_SLATE")
    calendar = {slate["day"]: {"season": slate["season"], "event_ids": sorted(
        event["id"] for event in slate["events"])} for slate in slates}
    require(design["calendar"] == calendar, "LOCKED_CALENDAR_MISMATCH")
    event_ids = [event["id"] for slate in slates for event in slate["events"]]
    require(len(set(event_ids)) == len(event_ids), "DUPLICATE_GLOBAL_EVENT")
    require(design["reference"] in design["models"], "MISSING_REFERENCE")
    require(design["models"][design["reference"]]["status"] != "blocked", "BLOCKED_REFERENCE")


def validate_slate(slate):
    strict_fields(slate, "day season season_type cutoff_at events candidates")
    day, cutoff = date.fromisoformat(slate["day"]), instant(slate["cutoff_at"])
    require(slate["season_type"] == "regular" and type(slate["season"]) is int and
            (day.year - slate["season"] in (0, 1)),
            "INVALID_REGULAR_SEASON_DATE")
    events = {}
    for event in slate["events"]:
        strict_fields(event, "id start_at status observed_at")
        start = instant(event["start_at"])
        require(event["id"] not in events and start.astimezone(TORONTO).date() == day
                and event["status"] == "scheduled" and instant(event["observed_at"]) < cutoff,
                "UNVERIFIED_OR_DUPLICATE_SCHEDULE")
        events[event["id"]] = start
    require(events and cutoff == min(events.values()), "CUTOFF_MUST_BE_EARLIEST_START")
    candidates, identities = set(), set()
    sanitized = []
    quote_reasons = {}
    for candidate in slate["candidates"]:
        strict_fields(candidate, "id event_id player_id team_id stat features offer")
        require(candidate["id"] not in candidates and candidate["event_id"] in events, "CANDIDATE_SCOPE")
        candidates.add(candidate["id"])
        identity = tuple(candidate[key] for key in ("event_id", "player_id", "team_id", "stat"))
        require(identity not in identities, "DUPLICATE_CANDIDATE_IDENTITY")
        identities.add(identity)
        for entry in candidate["features"].values():
            strict_fields(entry, "value observed_at")
            require(instant(entry["observed_at"]) < cutoff, "FEATURE_NOT_AVAILABLE_AT_LOCK")
        offer = candidate["offer"]
        if offer is not None:
            try:
                strict_fields(offer, "id line side observed_at kind")
                require(isinstance(offer["id"], str) and bool(offer["id"]) and offer["kind"] == "genuine"
                        and offer["side"] in ("over", "under")
                        and re.fullmatch(r"-?\d{1,10}(?:\.\d{1,8})?", offer["line"])
                        and instant(offer["observed_at"]) < cutoff, "INVALID_OR_LATE_GENUINE_OFFER")
            except (ValueError, TypeError, AttributeError):
                quote_reasons[candidate["id"]] = "OFFER_INELIGIBLE"
                offer = None
        sanitized.append({**candidate, "offer": offer})
    return {**slate, "candidates": sanitized}, quote_reasons


def index_outcomes(slates, outcomes):
    candidates = {(slate["day"], row["id"]): row for slate in slates for row in slate["candidates"]}
    events = {(slate["day"], row["id"]): row for slate in slates for row in slate["events"]}
    by_key = {}
    event_clocks = {}
    for outcome in outcomes:
        fields = "day id event_id player_id team_id stat status actual event_start_at completed_at observed_at"
        if "dnp_evidence" in outcome:
            fields += " dnp_evidence"
            evidence = outcome["dnp_evidence"]
            strict_fields(evidence, "kind ref")
            require(outcome["status"] == "dnp" and evidence["kind"] == "explicit_final_dnp"
                    and isinstance(evidence["ref"], str) and bool(evidence["ref"].strip()), "INVALID_DNP_EVIDENCE")
        strict_fields(outcome, fields)
        key = (outcome["day"], outcome["id"])
        require(key in candidates and key not in by_key, "UNKNOWN_OR_DUPLICATE_OUTCOME")
        row = candidates[key]
        require(all(outcome[k] == row[k] for k in ("event_id", "player_id", "team_id", "stat")),
                "OUTCOME_IDENTITY_MISMATCH")
        event_key = (outcome["day"], row["event_id"])
        quoted_start = events[event_key]["start_at"]
        start, completed, observed = (instant(outcome[k]) for k in ("event_start_at", "completed_at", "observed_at"))
        require(start == instant(quoted_start) and start < completed <= observed,
                "RESCHEDULED_OR_UNAVAILABLE_OUTCOME")
        require(event_clocks.setdefault(event_key, completed) == completed, "EVENT_CLOCK_CONFLICT")
        status, actual = outcome["status"], outcome["actual"]
        require((status == "played" and type(actual) is int) or
                (status in {"missing", "dnp", "void"} and actual is None), "INVALID_OUTCOME_DISPOSITION")
        by_key[key] = outcome
    return by_key


@dataclass
class Adapter:
    definition: dict
    callbacks: object
    state: object = field(default_factory=dict)
    calibration: dict = field(default_factory=dict)
    interval_history: dict = field(default_factory=dict)

    def update(self, settled):
        if not settled:
            return
        if self.callbacks is not None:
            self.state = self.callbacks.update(parse(canonical(self.state)), parse(canonical(settled)))
        for item in settled:
            locked = item["locked"]
            outcome = item["outcome"]
            interval = locked.get("distribution_uncertainty", {})
            if outcome["status"] == "played" and interval.get("status") == "AVAILABLE":
                stat = item["candidate"]["stat"]
                hits, n, days = self.interval_history.get(stat, (0, 0, set()))
                hit = interval["lower"] <= outcome["actual"] <= interval["upper"]
                self.interval_history[stat] = (hits + hit, n + 1, days | {outcome["day"]})
            if outcome["status"] != "played" or "raw_line" not in locked:
                continue
            outcome, offer = item["outcome"], locked["offer"]
            cell = tuple(locked["confidence"]["cell"])
            wins, n, dates = self.calibration.get(cell, (0, 0, set()))
            won = compare(outcome["actual"], Fraction(offer["line"])) == offer["side"]
            self.calibration[cell] = (wins + won, n + 1, dates | {outcome["day"]})

    def lock(self, slate, quote_reasons):
        before = canonical(self.state)
        predictions = self.callbacks.predict(parse(before), parse(canonical(slate))) if self.callbacks else {}
        ids = {x["id"] for x in slate["candidates"]}
        require(isinstance(predictions, dict) and predictions.keys() <= ids, "FORECAST_OUTSIDE_SLATE")
        rows = []
        for row in slate["candidates"]:
            result = predictions.get(row["id"], {"abstain": self.definition.get("reason", "NO_FORECAST")})
            if result.keys() == {"abstain"}:
                require(isinstance(result["abstain"], str) and result["abstain"], "INVALID_ABSTENTION")
                rows.append({"id": row["id"], "abstain": result["abstain"]})
                continue
            locked = {"id": row["id"], "offer": row["offer"]}
            if result.keys() == {"mass"}:
                mass = masses(result["mass"])
                locked["mass"] = sorted(mass.items())
                analytical = None
            else:
                strict_fields(result, "law")
                analytical = analytic_law(result["law"], masses)
                locked["law"] = result["law"]
            interval = predictive_interval(mass if analytical is None else None, analytical)
            hits, n, days = self.interval_history.get(row["stat"], (0, 0, set()))
            locked["distribution_uncertainty"] = {**interval, "prior_coverage": hits / n if n else None,
                                                   "prior_scored": n, "prior_dates": len(days)}
            if row["offer"] is not None:
                offer = row["offer"]
                line = Fraction(offer["line"])
                try:
                    raw = (analytic_line(analytical, line, line_probabilities) if analytical is not None
                           else line_probabilities(mass, line))
                except ValueError as exc:
                    locked["confidence"] = {"status": str(exc)}
                    rows.append(locked)
                    continue
                locked["raw_line"] = {key: str(probability) for key, probability in raw.items()}
                locked["confidence"] = confidence((row["stat"], offer["side"]), raw[offer["side"]], self.calibration)
            else:
                locked["confidence"] = {"status": quote_reasons.get(row["id"], "GENUINE_LINE_UNAVAILABLE")}
            rows.append(locked)
        rankable = [row for row in rows if row.get("confidence", {}).get("status") == "RANKABLE"]
        for rank, row in enumerate(sorted(rankable, key=lambda r: (
                -r["confidence"]["ranking_confidence"], -r["confidence"]["win_probability"], r["id"])), 1):
            row["rank"] = rank
        calibration = [{"cell": list(cell), "wins": wins, "n": n, "dates": sorted(dates)}
                       for cell, (wins, n, dates) in sorted(self.calibration.items())]
        return {"status": self.definition["status"], "state": self.state,
                "state_sha256": sha256(before.encode()).hexdigest(),
                "calibration_sha256": digest(calibration),
                "interval_history_sha256": digest({k: [hits, n, sorted(days)]
                                                   for k, (hits, n, days) in self.interval_history.items()}),
                "rows": rows}


def load_adapters(definitions):
    loaded = {}
    for name, value in definitions.items():
        strict_fields(value["card"], "opportunity history opponent updates outcomes tradeoffs")
        require(all(isinstance(text, str) and text.strip() for text in value["card"].values()),
                "MODEL_CARD_REQUIRED")
        kind = value["status"]
        if kind == "blocked":
            strict_fields(value, "status reason card")
            loaded[name] = Adapter(value, None)
        else:
            require(kind in {"research", "negative_shadow"}, "UNKNOWN_MODEL_STATUS")
            fields = "status module sha256 card"
            if "learn_explicit_dnp" in value:
                fields += " learn_explicit_dnp"
                require(type(value["learn_explicit_dnp"]) is bool, "INVALID_DNP_OPT_IN")
            strict_fields(value, fields)
            spec = importlib.util.find_spec(value["module"])
            require(spec is not None and spec.origin is not None and
                    sha256(Path(spec.origin).read_bytes()).hexdigest() == value["sha256"], "ADAPTER_SHA_MISMATCH")
            loaded[name] = Adapter(value, importlib.import_module(value["module"]))
    return loaded


def eligible_roster(candidate):
    value = candidate["features"].get("eligible_pregame_roster", {}).get("value")
    return (isinstance(value, dict) and value.get("eligible") is True
            and isinstance(value.get("ref"), str) and bool(value["ref"].strip()))


def replay(design, slates, outcome_rows, root, *, score_revision="initial"):
    check_design(design, slates)
    ordered = sorted(slates, key=lambda slate: slate["day"])
    season_order = [slate["season"] for slate in ordered]
    require(season_order == sorted(season_order), "SEASONS_OUT_OF_ORDER")
    inputs = [validate_slate(slate) for slate in ordered]
    outcomes = index_outcomes(ordered, outcome_rows)
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,48}", score_revision), "INVALID_SCORE_REVISION")
    outcome_digest = digest([outcomes[key] for key in sorted(outcomes)])
    score_path = root / f"score-{score_revision}.json"
    if score_path.exists():
        require(parse(score_path.read_bytes())["outcomes_sha256"] == outcome_digest, "SCORE_OUTCOME_CONFLICT")
    contract = {"schema": SCHEMA, "design": design, "slates_sha256": digest(ordered)}
    if score_revision != "initial":
        require(parse((root / "design.json").read_bytes()) == contract, "SCORE_DESIGN_MISMATCH")
        original = parse((root / "score-initial.json").read_bytes())
        locks = [parse((root / f"{slate['day']}.json").read_bytes()) for slate in ordered]
        require({lock["day"]: digest(lock) for lock in locks} == original["locks_sha256"],
                "SCORE_LOCKS_MISMATCH")
        return score_report(design, locks, outcomes, score_path, score_revision, outcome_digest)
    pending = sorted((instant(row["observed_at"]), row["event_id"], key) for key, row in outcomes.items() if row["status"] == "played" or "dnp_evidence" in row)
    adapters = load_adapters(design["models"])
    previous, locks, cursor = {}, [], 0
    candidates = {(slate["day"], row["id"]): row for slate, _ in inputs for row in slate["candidates"]}
    root.mkdir(parents=True, exist_ok=True)
    _publish_bytes(root / "design.json", (canonical(contract) + "\n").encode())
    for slate, quote_reasons in inputs:
        day, cutoff = slate["day"], instant(slate["cutoff_at"])
        released = []
        while cursor < len(pending) and pending[cursor][0] < cutoff:
            _, _, key = pending[cursor]
            require(key[0] < day and key in previous, "OUTCOME_NOT_FROM_PRIOR_LOCK")
            released.append(key)
            cursor += 1
        models = {}
        for name, adapter in adapters.items():
            batch = [{"candidate": candidates[key], "locked": previous[key][name], "outcome": outcomes[key]}
                     for key in released]
            adapter.update([item for item in batch if item["outcome"]["status"] == "played" or (
                adapter.definition.get("learn_explicit_dnp", False)
                and eligible_roster(item["candidate"]))])
            models[name] = adapter.lock(slate, quote_reasons)
        lock = {"schema": SCHEMA, "day": day, "season": slate["season"], "cutoff_at": slate["cutoff_at"],
                "phase": "initial" if slate["season"] < 2016 else "evaluation",
                "clock_mode": design["clock_mode"], "input_sha256": digest(slate),
                "schedule": slate["events"],
                "availability": {row["id"]: {key: item["observed_at"] for key, item in row["features"].items()}
                                 for row in slate["candidates"]},
                "released_outcomes_sha256": digest([outcomes[key] for key in released]), "models": models}
        _publish_bytes(root / f"{day}.json", (canonical(lock) + "\n").encode())
        locks.append(lock)
        for name, model in models.items():
            for row in model["rows"]:
                previous.setdefault((day, row["id"]), {})[name] = row
    return score_report(design, locks, outcomes, score_path, score_revision, outcome_digest)


def score_report(design, locks, outcomes, path, revision, outcome_digest):
    manifest = {"schema": SCHEMA, "revision": revision, "outcomes_sha256": outcome_digest,
                "locks_sha256": {lock["day"]: digest(lock) for lock in locks}}
    _publish_bytes(path, (canonical(manifest) + "\n").encode())
    result = summarize_locks(locks, outcomes, design["models"], design["reference"], design["top_k"])
    return {"scope": "research_only", "clock_mode": design["clock_mode"],
            "models_config": design["models"], "evaluation_dates": sum(l["phase"] == "evaluation" for l in locks),
            "score_revision": revision, "outcomes_sha256": outcome_digest, **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("design", "slates", "outcomes", "lock_dir"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--score-revision", default="initial")
    args = parser.parse_args()
    report = replay(parse(args.design.read_bytes()), parse(args.slates.read_bytes()),
                    parse(args.outcomes.read_bytes()), args.lock_dir, score_revision=args.score_revision)
    print(canonical(report))


if __name__ == "__main__":
    main()
