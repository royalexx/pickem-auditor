"""Owner-review storage smoke. Run writer and reader in separate processes."""

import argparse
import json
from pathlib import Path
from uuid import UUID

from scripts.v25_deadline_hosted import Archive
from scripts.v25_shadow_reconcile import reconcile
from v2.freeze_pipeline import digest
from v2.hosted_audit_evidence import Evidence, require

FAILURES = {
    "write": (OSError, "synthetic detached write failure"),
    "readback": (ValueError, "MISSING_RECEIPT"),
    "conflict": (RuntimeError, "immutable collision"),
}


def write(namespace):
    from test_v25_shadow_reconcile import DAY, ReconciliationTests

    namespace.mkdir()
    fixture = ReconciliationTests()
    try:
        fixture.setUp()
        dest, run, attempts, journals = fixture.detached_retention_fixture("ok", destination=namespace / "ok")
        first = run()
        require(run() == first and attempts == ["source", "grade"] * 2, "PUBLICATION_ORDER_OR_RETRY")
        require(all(not path.exists() for path in journals), "JOURNAL_STILL_PRESENT")
        grade, = (dest / "grades" / DAY).glob("*.json")
        for fault, (error, reason) in FAILURES.items():
            dest, run, attempts, journals = fixture.detached_retention_fixture(fault, fault, destination=namespace / fault)
            if fault == "conflict":
                Archive(dest).put(fixture.final_path, {"conflict": True})
            try:
                run()
            except error as exc:
                require(reason in str(exc), "UNEXPECTED_FAILURE")
            else:
                raise ValueError("EXPECTED_FAILURE_DID_NOT_OCCUR")
            require(attempts == ["source"] and not journals[0].exists(), "FAULT_PUBLICATION_OR_CLEANUP")
        body = {"schema": "v25-retention-storage-smoke/1", "namespace": namespace.name, "day": DAY,
                "source": fixture.final_path, "grade": grade.relative_to(namespace / "ok").as_posix(),
                "source_digest": digest(fixture.final), "grade_digest": digest(fixture.grade),
                "order": ["source", "grade"] * 2, "refused": sorted(FAILURES), "journals_closed": True}
        return {"writer_manifest_sha256": Archive(namespace).put("writer.json", body)}
    finally:
        fixture.doCleanups()


def read(namespace, expected):
    marker = Evidence(namespace).read("writer.json", expected)
    require(marker["schema"] == "v25-retention-storage-smoke/1" and marker["namespace"] == namespace.name,
            "WRITER_NAMESPACE_MISMATCH")
    require(marker["order"] == ["source", "grade"] * 2 and marker["refused"] == sorted(FAILURES)
            and marker["journals_closed"] is True, "WRITER_RECEIPT_INCOMPLETE")
    evidence = Evidence(namespace / "ok")
    source = evidence.read(marker["source"], marker["source_digest"])
    grade = evidence.read(marker["grade"], marker["grade_digest"])
    require(all(item["final_source"]["ref"] == digest(source)
                for item in grade["events"].values() if item["status"] == "FINAL"), "GRADE_SOURCE_MISMATCH")
    require(reconcile(namespace / "ok", marker["day"])["gate"] == "MATCHED", "RECONCILIATION_FAILED")
    for fault in FAILURES:
        require((namespace / fault).is_dir() and not (namespace / fault / "grades").exists(), "UNEXPECTED_FAULT_GRADE")
    require(Evidence(namespace / "conflict").read(marker["source"]) == {"conflict": True}, "CONFLICT_CHANGED")
    return {"status": "MATCHED", "writer_manifest_sha256": expected, "file_sha256": evidence.files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("writer", "reader"))
    parser.add_argument("scratch", type=Path, help="Dedicated approved synthetic-only scratch mount")
    parser.add_argument("nonce", type=UUID)
    parser.add_argument("--writer-sha256")
    args = parser.parse_args()
    if args.mode == "reader" and not args.writer_sha256:
        parser.error("reader requires the digest from the independent writer output")
    require(args.scratch.is_dir(), "MISSING_SCRATCH")
    namespace = args.scratch / f"v25-retention-smoke-{args.nonce}"
    require(not namespace.is_symlink(), "NAMESPACE_SYMLINK")
    report = write(namespace) if args.mode == "writer" else read(namespace, args.writer_sha256)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
