"""Offline owner-review hook for preserving exact FINALs before grade publication."""

import re

from scripts.v25_export_grade_evidence import journal_body, retain_final_sources
from v2 import freeze_pipeline as core
from v2.hosted_audit_evidence import Evidence, require


def preserve_before_publication(archive, journal, plan, result):
    """Use the still-open local grader journal and the existing immutable writer."""
    if result["status"] != "GRADED":
        require("events" not in result, "INVALID_UNGRADED_REPORT")
        return {}
    reference = result["report_sha256"]
    require(isinstance(reference, str) and re.fullmatch(r"[a-f0-9]{64}", reference),
            "INVALID_REPORT_REFERENCE")
    with journal.transaction(write=False) as db:
        seal = journal_body(db, "SELECT body FROM seals WHERE id=?", plan["key"])
        require(seal["plan"] == plan and result["seal_sha256"] == core.digest(seal), "GRADE_SEAL_MISMATCH")
        original = journal_body(db, "SELECT body FROM sources WHERE id=?", reference)
        grade_body = {key: value for key, value in result.items() if key != "report_sha256"}
        require(original == {"kind": "shadow_grade", **grade_body} and core.digest(original) == reference,
                "GRADE_HASH_MISMATCH")
        return retain_final_sources(db, archive, Evidence(archive.root), plan, original)
