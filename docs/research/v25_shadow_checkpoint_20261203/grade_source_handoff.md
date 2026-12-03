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
