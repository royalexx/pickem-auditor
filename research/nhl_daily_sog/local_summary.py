"""Emit one bounded NHL shadow comparison from archive-local reads only."""
from argparse import ArgumentParser
from datetime import date
import math
import re
from pathlib import Path

from research.nhl_daily_sog.adapter import compare, forecast_schema, freeze
from scripts.v25_deadline_hosted import Archive, get_valid, name
from scripts.v25_freeze_pipeline import UPCOMING
from v2 import freeze_pipeline as core, freeze_sources as source_contract

MAX_RESULT_BYTES = 4096
KEY = re.compile(r"(\d{4}-\d{2}-\d{2}):NHL:(\d{10})")
SHA256 = re.compile(r"[a-f0-9]{64}")


def addressed_source(archive, link):
    receipt = get_valid(archive, "sources", link["ref"])
    if any(receipt[k] != link[k] for k in ("sha256", "observed_at")):
        raise ValueError("Addressed source disagrees with archived source binding")
    return receipt


def canonical_cutoff(archive, seal, day, event_id):
    plan = seal["plan"]
    stage = seal["events"][event_id]
    link = stage["result"]["recheck"]
    receipt = addressed_source(archive, link)
    rows = source_contract.all_events("NHL", day, receipt)
    matched = [row for row in rows if row["id"] == event_id]
    if (len(matched) != 1 or not core.same_event(matched[0], plan["events"][0])
            or matched[0]["status"] not in UPCOMING):
        raise ValueError("Original NHL matchup does not match the frozen fixture")
    expected, = core.plans(day, "NHL", matched, {}, core.instant(plan["planned_at"]))
    fields = ("opens_at", "stop_at", "seal_at", "deadline")
    if (any(core.instant(expected[k]) != core.instant(plan[k]) for k in fields)
            or not core.instant(expected["opens_at"]) <= core.instant(receipt["observed_at"])
            <= core.instant(stage["at"]) < core.instant(expected["stop_at"])):
        raise ValueError("Plan disagrees with canonical NHL worker clocks")
    return core.instant(expected["deadline"])


def verify_frozen_pairs(archive, seal, sidecar):
    if sidecar["model"] != forecast_schema():
        raise ValueError("Unexpected pinned daily 80/20 model")
    refs = {event["result"]["model_sha256"] for event in seal["events"].values() if event["result"]["rows"]}
    models = {ref: get_valid(archive, "models", ref) for ref in refs}
    # Derive the expected fields solely for equality with the existing frozen artifact.
    # The scorer still consumes the original sidecar. Nothing is frozen or written here.
    expected = freeze(seal, core.instant(sidecar["frozen_at"]), models)
    if core.digest(expected) != core.digest(sidecar):
        raise ValueError("Frozen paired laws or coverage disagree with the sealed empirical forecast")


def verify_final(archive, final, event, stage):
    link = final["final_source"]
    receipt = addressed_source(archive, link)
    if receipt["url"] != link["url"]:
        raise ValueError("Addressed source disagrees with the final source URL")
    observed = source_contract.final_rows("NHL", event, receipt)
    actuals = {(row["player"], row["team"], row["stat"]): row["value"] for row in observed["rows"]}
    expected = {(row["player"], row["team"], row["stat"]) for row in stage["result"]["rows"]
                if row["status"] == "FORECAST"}
    seen = set()
    for row in final["rows"]:
        key = (row["player"], row["team"], row["stat"])
        actual = actuals.get(key)
        if (key in seen or key not in expected
                or (actual is None and (row["status"] != "NO_EXPLICIT_PLAYED_STAT" or "actual" in row))
                or (actual is not None and (row["status"] != "SCORED" or type(row.get("actual")) is not int
                                           or row["actual"] != actual))):
            raise ValueError("Ordinary grade disagrees with addressed source rows")
        seen.add(key)
    if seen != expected:
        raise ValueError("Ordinary grade omitted sealed forecast rows")


def bounded_results(result, total):
    raw = result["coverage"]
    allowed = ("forecast_pairs", "below_80_20_minimum", "unavailable_empirical_or_stat",
               "no_explicit_played_grade", "paired", "ranked")
    if set(raw)-set(allowed):
        raise ValueError("Unexpected aggregate coverage field")
    coverage = {key: raw[key] for key in allowed if key in raw}
    if any(type(value) is not int or not 0 <= value <= total for value in coverage.values()):
        raise ValueError("Invalid aggregate coverage count")
    paired = coverage["paired"]
    if (coverage["ranked"] != 0
            or coverage.get("forecast_pairs", 0) != paired+coverage.get("no_explicit_played_grade", 0)
            or total != sum(coverage.get(key, 0) for key in allowed[:3])):
        raise ValueError("Inconsistent aggregate coverage counts")
    summary = result["summary"]
    if not paired:
        if summary:
            raise ValueError("Unexpected scores without matched pairs")
        return coverage, {}
    n = summary["common_finite_pairs"]
    if type(n) is not int or not 0 <= n <= paired:
        raise ValueError("Invalid common-finite denominator")

    def number(value, maximum=math.inf):
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= maximum:
            raise ValueError("Invalid aggregate metric")
        return value

    projected = {"common_finite_pairs": n,
                 **{key: number(summary[key], 1) for key in ("observed_zero", "observed_five_plus")}}
    for model, count in (("reference", paired-n), ("challenger", 0)):
        row = summary[model]
        infinite = row["infinite_log_loss_count"]
        if type(infinite) is not int or infinite != count:
            raise ValueError("Invalid infinite-loss denominator")
        if count and row["log_loss"] != "infinite":
            raise ValueError("Invalid infinite log loss")
        if not n and row["common_finite_log_loss"] is not None:
            raise ValueError("Invalid common-finite log loss")
        projected[model] = {
            "infinite_log_loss_count": infinite,
            "log_loss": "infinite" if count else number(row["log_loss"]),
            "common_finite_log_loss": number(row["common_finite_log_loss"]) if n else None,
            "crps": number(row["crps"], 256),
            **{key: number(row[key], 1) for key in ("zero", "five_plus")},
        }
    return coverage, projected


def summarize_archive(archive, plan_key, grade_sha256):
    match = KEY.fullmatch(plan_key)
    if match is None or SHA256.fullmatch(grade_sha256) is None:
        raise ValueError("Expected an exact NHL plan key and ordinary grade digest")
    day, event_id = match.groups()
    date.fromisoformat(day)
    key = name({"key": plan_key})
    seal = archive.get(f"seals/{key}.json")
    checked = archive.get(f"seals/{key}.check.json")
    if seal is None or checked is None:
        raise ValueError("Empirical seal or readback is missing")
    plan = seal["plan"]
    seal_sha256 = core.digest(seal)
    if (plan["key"] != plan_key or plan["day"] != day or plan["sport"] != "NHL"
            or [event["id"] for event in plan["events"]] != [event_id]
            or set(seal["events"]) != {event_id} or core.digest(plan) != seal["plan_sha256"]
            or seal["shadow_only"] is not True or seal["deadline_missed"] is not False
            or checked["on_time"] is not True or seal_sha256 != checked["sha256"]):
        raise ValueError("Empirical seal is outside the exact NHL fixture")
    cutoff = canonical_cutoff(archive, seal, day, event_id)
    prefix = f"research/nhl-sog-80-20/{key}"
    sidecar = archive.get(prefix+".json")
    ready = archive.get(prefix+".ready.json")
    if sidecar is None or ready is None:
        raise ValueError("No originally frozen sidecar")
    if (sidecar["empirical_seal_sha256"] != seal_sha256 or ready["sha256"] != core.digest(sidecar)
            or sidecar["model_sha256"] != core.digest(sidecar["model"])
            or not core.instant(plan["seal_at"]) <= core.instant(seal["sealed_at"])
            <= core.instant(checked["observed_at"]) <= core.instant(sidecar["frozen_at"])
            <= core.instant(ready["read_at"]) < cutoff):
        raise ValueError("Sidecar or empirical readback missed the immutable forecast cutoff")
    verify_frozen_pairs(archive, seal, sidecar)
    grade = archive.get(f"grades/{day}/{key}-{grade_sha256}.json")
    if grade is None or core.digest(grade) != grade_sha256 or set(grade["events"]) != {event_id}:
        raise ValueError("Ordinary grade is missing or mismatched")
    final = grade["events"][event_id]
    source = final.get("final_source")
    if (final["status"] != "FINAL" or not source or SHA256.fullmatch(source["sha256"]) is None
            or source["url"] != source_contract.box_url("NHL",event_id)
            or core.instant(source["observed_at"]) <= core.instant(plan["events"][0]["start"])):
        raise ValueError("No source-bound official final for this fixture")
    stage = seal["events"][event_id]
    verify_final(archive, final, plan["events"][0], stage)
    result = compare(sidecar,grade)
    coverage, summary = bounded_results(result, len(stage["result"]["rows"]))
    return {"schema":"nhl-sog-archive-local-aggregate-v1", "status":"COMPARED", "event_id":event_id,
            "plan_sha256":seal["plan_sha256"], "empirical_seal_sha256":seal_sha256,
            "forecast_cutoff_at":plan["deadline"], "frozen_at":sidecar["frozen_at"],
            "sidecar_sha256":result["sidecar_sha256"], "model_sha256":result["model_sha256"],
            "official_grade_sha256":result["official_grade_sha256"], "final_source_sha256":source["sha256"],
            "coverage":coverage, "summary":summary}


def encoded_summary(archive, plan_key, grade_sha256):
    raw = core.canonical(summarize_archive(archive,plan_key,grade_sha256)).encode()+b"\n"
    if len(raw) > MAX_RESULT_BYTES:
        raise ValueError("Comparison exceeds bounded aggregate contract")
    return raw


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive_root",type=Path)
    parser.add_argument("plan_key")
    parser.add_argument("official_grade_sha256")
    args = parser.parse_args()
    result = encoded_summary(Archive(args.archive_root),args.plan_key,args.official_grade_sha256)
    print(result.decode(),end="")


if __name__ == "__main__":
    main()
