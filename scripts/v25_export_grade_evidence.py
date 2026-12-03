"""Export a grade and its exact official sources from a closed audit-copy journal.

The destination is a separate review bundle. The command never runs a grader,
fetches results, or opens a writer connection to the supplied journal.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from scripts.v25_deadline_hosted import Archive, name
from scripts.v25_shadow_reconcile import official_actuals, verified_seal
from v2 import freeze_pipeline as core
from v2.hosted_audit_evidence import ERRORS, Evidence, require, unique_fields


def journal_body(db, sql, key):
    row = db.execute(sql, (key,)).fetchone()
    require(row is not None, f"MISSING_JOURNAL_ENTRY {key}")
    return json.loads(row[0], object_pairs_hook=unique_fields)


def retain_final_sources(db, archive, evidence, plan, report):
    """Persist exact FINAL receipts and validate each archived readback."""
    require(set(report["events"]) == {e["id"] for e in plan["events"]}, "GRADE_EVENT_SET_MISMATCH")
    retained = {}
    for event in plan["events"]:
        eid = event["id"]
        item = report["events"][eid]
        if item["status"] != "FINAL":
            require("final_source" not in item and not item["rows"], "INVALID_NON_FINAL_EVENT")
            continue
        ref = item["final_source"]["ref"]
        require(isinstance(ref, str) and re.fullmatch(r"[0-9a-f]{64}", ref), "INVALID_FINAL_REFERENCE")
        raw = journal_body(db, "SELECT body FROM sources WHERE id=?", ref)
        require(core.digest(raw) == ref, "FINAL_RECEIPT_HASH_MISMATCH")
        archive.put(f"sources/{ref}.json", raw)
        official_actuals(evidence, plan["sport"], event, item)
        retained[eid] = ref
    return retained


def export(journal, key, report_ref, output):
    require(re.fullmatch(r"[a-f0-9]{64}", report_ref), "INVALID_REPORT_REFERENCE")
    match = re.fullmatch(r"(\d{4}-\d{2}-\d{2}):(NBA|NHL|NFL):(slate|[0-9]+)", key)
    require(match, "INVALID_PLAN_KEY")
    day, sport, scope = match.groups()
    require((sport == "NBA") == (scope == "slate"), "WRONG_SPORT_SCOPE")
    journal = journal.resolve(strict=True)
    require(journal.is_file(), "CLOSED_JOURNAL_FILE_REQUIRED")
    for suffix in ("-wal", "-journal"):
        sidecar = Path(str(journal) + suffix)
        require(not sidecar.exists() or sidecar.stat().st_size == 0, "USE_A_CLOSED_CHECKPOINTED_COPY")

    # Immutable mode avoids creating SQLite WAL/shared-memory files during reads.
    with closing(sqlite3.connect(journal.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        seal = journal_body(db, "SELECT body FROM seals WHERE id=?", key)
        check = journal_body(db, "SELECT body FROM seal_checks WHERE id=?", key)
        original = journal_body(db, "SELECT body FROM sources WHERE id=?", report_ref)
        require(original.get("kind") == "shadow_grade" and core.digest(original) == report_ref, "GRADE_HASH_MISMATCH")
        plan = seal["plan"]
        require(plan["key"] == key and plan["day"] == day and plan["sport"] == sport, "GRADE_PLAN_MISMATCH")
        require(core.plans(day, sport, plan["events"], plan["schedule"], core.instant(plan["planned_at"])) == [plan],
                "PLAN_BOUNDARY_MISMATCH")
        require(original["status"] == "GRADED" and original["seal_sha256"] == core.digest(seal),
                "GRADE_SEAL_MISMATCH")

        marker = "v25-grade-evidence-export.json"
        if output.exists() and not (output / marker).is_file():
            require(not any(output.iterdir()), "DESTINATION_MUST_BE_A_REVIEW_BUNDLE")
        archive = Archive(output)
        archive.put(marker, {"format": "v25-offline-grade-evidence/1"})
        evidence = Evidence(output)
        prefix = f"seals/{name(plan)}"
        archive.put(prefix + ".json", seal)
        archive.put(prefix + ".check.json", check)
        verified_seal(evidence, plan)

        retained = retain_final_sources(db, archive, evidence, plan, original)

    # Only publish the original grade after every referenced FINAL reads back.
    result = {k: value for k, value in original.items() if k != "kind"}
    result["report_sha256"] = report_ref
    grade_hash = core.digest(result)
    grade_path = f"grades/{day}/{name(plan)}-{grade_hash}.json"
    archive.put(grade_path, result)
    evidence.read(grade_path, grade_hash)
    return {"scope": key, "grade_path": grade_path, "producer_report_sha256": report_ref,
            "official_sources": retained, "file_sha256": evidence.files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal-copy", type=Path, required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--report-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        receipt = export(args.journal_copy, args.key, args.report_sha256, args.output)
    except (*ERRORS, sqlite3.Error, RuntimeError) as exc:
        print(json.dumps({"status": "BLOCKED", "reason": str(exc)}))
        return 1
    print(json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
