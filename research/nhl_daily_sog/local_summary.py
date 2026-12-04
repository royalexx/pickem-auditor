"""Emit one bounded NHL shadow comparison from archive-local reads only."""
from argparse import ArgumentParser
from datetime import date
import re
from pathlib import Path

from research.nhl_daily_sog.adapter import compare
from scripts.v25_deadline_hosted import Archive, name
from v2 import freeze_pipeline as core, freeze_sources as source_contract

MAX_RESULT_BYTES = 4096
KEY = re.compile(r"(\d{4}-\d{2}-\d{2}):NHL:(\d{10})")
SHA256 = re.compile(r"[a-f0-9]{64}")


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
    cutoff = core.instant(plan["deadline"])
    seal_sha256 = core.digest(seal)
    if (plan["key"] != plan_key or plan["day"] != day or plan["sport"] != "NHL"
            or [event["id"] for event in plan["events"]] != [event_id]
            or set(seal["events"]) != {event_id} or core.digest(plan) != seal["plan_sha256"]
            or seal["shadow_only"] is not True or seal["deadline_missed"] is not False
            or cutoff >= core.instant(plan["events"][0]["start"])
            or checked["on_time"] is not True or seal_sha256 != checked["sha256"]):
        raise ValueError("Empirical seal is outside the exact NHL fixture")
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
    grade = archive.get(f"grades/{day}/{key}-{grade_sha256}.json")
    if grade is None or core.digest(grade) != grade_sha256 or set(grade["events"]) != {event_id}:
        raise ValueError("Ordinary grade is missing or mismatched")
    final = grade["events"][event_id]
    source = final.get("final_source")
    if (final["status"] != "FINAL" or not source or SHA256.fullmatch(source["sha256"]) is None
            or source["url"] != source_contract.box_url("NHL",event_id)
            or core.instant(source["observed_at"]) <= core.instant(plan["events"][0]["start"])):
        raise ValueError("No source-bound official final for this fixture")
    result = compare(sidecar,grade)
    return {"schema":"nhl-sog-archive-local-aggregate-v1", "status":"COMPARED", "event_id":event_id,
            "plan_sha256":seal["plan_sha256"], "empirical_seal_sha256":seal_sha256,
            "forecast_cutoff_at":plan["deadline"], "frozen_at":sidecar["frozen_at"],
            "sidecar_sha256":result["sidecar_sha256"], "model_sha256":result["model_sha256"],
            "official_grade_sha256":result["official_grade_sha256"], "final_source_sha256":source["sha256"],
            "coverage":result["coverage"], "summary":result["summary"]}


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
