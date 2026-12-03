# Offline handoff of original grade sources

**Implemented and tested on fixtures.** The shared P0R-05/P0R-08 tool reads a closed SQLite backup of an existing grading journal. It exports the original graded payload and the exact archived FINAL receipts to a separate review directory. This closes the offline handoff test. The deployed hosted grader's temporary database can still disappear before anyone retains a backup. The original NBA P5 scorer belongs to a separate owner.

## Input contract

The copy must have a stable, checkpointed database image. Use a consistent SQLite backup from the owner while the original still exists. Supply the exact plan key and the producer's inner `report_sha256` from an existing grade. The grade filename in the hosted archive contains a second digest of the complete returned document. A local copy of the single hosted grade JSON does not contain its original official response bytes.

```sh
python -m scripts.v25_export_grade_evidence \
  --journal-copy /path/to/closed-grade-backup.sqlite \
  --key '2026-12-02:NBA:slate' \
  --report-sha256 "$PRODUCER_REPORT_SHA256" \
  --output /path/to/separate-review-bundle
```

The date and key illustrate the format. No December 2 grading backup has been verified here. Exit 0 returns the exact grade path, original source references, and readback file hashes. Exit 1 reports a missing, corrupt or incompatible input. The output is a source/grade handoff. To run the complete audit, supply its matching original daily plan, stage-ready receipts, claims and recheck sources in a review copy as well.

## Publication and recovery

1. Open the supplied backup using a read-only immutable SQLite connection. Reject an outstanding nonempty WAL or rollback journal. The exporter has no provider client calls and performs no model inference.
2. Verify the existing grade record against its expected inner digest, the seal and readback, the original sport/date scope and the complete planned event set. Initialize a separately marked export directory. Existing unrelated directories are rejected.
3. For every event marked FINAL, require its exact content address, source URL, raw byte digest and original observation clock. Read the actual source from the copied journal, publish it with the existing immutable archive writer, read it back and decode the official event and stat rows. Preserve empty blocked-event grade lists.
4. Publish the original grade last, at its content-addressed filename. The reader must accept only a complete, hash-valid envelope. Failure before grade publication can leave reusable verified source files. Repeated publication with identical bytes is idempotent. A conflicting or incomplete existing file is preserved and blocks publication. Restore clean inputs into a fresh review directory for analysis of such a conflict.
5. A successful export establishes retention and source retrievability. Run the separate row reconciliation before crediting a grade. It joins actuals to sealed player/team/stat identities and preserves missing, duplicate and unsupported rows.

The targeted tests capture the actual hosted grading execution's temporary SQLite database via SQLite backup, run the new command, and compare the resulting grade envelope byte-for-byte to the hosted fixture artifact. They exercise interruption after source write, retry, missing original bytes, a corrupt destination, active WAL and isolation from unrelated archives. The original database bytes stay unchanged. No original live grade or backup was created or recovered in these tests.

For eventual owner review, the equivalent production publication boundary is the period before `hosted.grade` releases its journal. The owner would need an explicit durable source write/readback on that path and a test of its actual storage semantics. This branch supplies an offline implementation and an observable failure condition. No live grader or storage configuration was changed.

## Grader-lifetime integration prototype

The remote [#217 head](https://github.com/royalexx/pickem-auditor/pull/217) remains `4df20e5097b6671221f9030d4629478e5bbbc99d`. At that revision `scripts/v25_deadline_hosted.py::grade` allocates a temporary journal, calls `app.grade`, writes the resulting grade and exits the temporary-directory context. `scripts/v25_freeze_pipeline.py::grade` links the exact FINAL receipt stored in the journal. The hosted function never copies that receipt. The current deadline owner heads and the active research branch inventory showed no successor implementation in that hosted path. The shared branch's earlier dispatch clock correction does not touch the grading function. The closed-backup exporter works after the owner supplies a backup, which requires retaining it before cleanup.

For owner review, the minimal insertion would be a **local import inside the hosted grade function** and one call after `app.grade` returns. The local import avoids a module-initialization cycle with the offline exporter. The existing grade write and return remain the publication boundary.

```diff
+    from scripts.v25_grade_retention_prototype import preserve_before_publication
     report = {}
@@
             result = app.grade(journal, plan["key"], archive.fetch)
+            preserve_before_publication(archive, journal, plan, result)
             archive.put(f"grades/{day}/{key}-{core.digest(result)}.json", result)
```

The tested hook loads the recorded grade and exact FINAL receipts through a read transaction on the still-open local journal. It reuses the closed-backup exporter's retention logic, the existing archive writer, and the official FINAL validator. Receipt content addressing covers the encoded provider bytes and their original collection clock. The re-read verifies the underlying raw digest, observation clock, provider URL and official event identity. No collection FINAL is substituted for a grader receipt. If any referenced FINAL fails persistence or verification, the exception propagates before the existing grade writer is reached. Blocked and unplayed dispositions stay in the original grade.

Tests insert the hook into the real hosted grade call through a scoped, synthetic adapter. A fresh reader recovers the exact source after journal cleanup. The same input clocks and bytes produce one identical source and grade on replay. A new observed clock produces a distinct source identity under the existing format. Pre-existing conflicting data is preserved and causes failure. A source that was retained before a later failure can safely remain at its immutable content address. The simulated write failure, acknowledged-but-invisible source and immutable collision each leave the new grade unpublished. This establishes the local seam. Detached Deepnote storage durability, filesystem semantics and any failure that occurs after the original grade writer begins remain outside the prototype evidence.

Rollback of a future owner adoption would remove the call at that seam and preserve already written receipts. The current implementation requires no rollback on the live job. Before considering adoption, the owner would need to test exact readback and failure behavior on the actual detached storage and confirm the pinned notebook sources and rollback revision.

```sh
python -m pytest -q tests/test_v25_shadow_reconcile.py tests/test_v25_deadline_hosted.py tests/test_v25_freeze_pipeline.py
python -m pytest -q tests/test_v25*.py
```

The focused tests passed 47 tests and 11 subtests. This advances offline P0R-05 only. The December 2 grading envelopes and outstanding NBA/NHL archive readback gates stay as recorded.

The wider V2.5 command passed 267 tests and 99 subtests.
