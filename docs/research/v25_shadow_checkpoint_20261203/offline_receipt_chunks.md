# Byte-exact verification of local receipt exports

P0R-05 and P1-03 engineering fixture checkpoint on the isolated branch. The existing live-pool shard format publishes deterministic gzip of canonical live-pool documents. This offline tool accepts the exact bytes of a previously authorized local file. Receipt normalization, source retrieval and remote publication are outside its interface. [Existing sharded publisher](../../../scripts/live_pool_exchange.py) · [Offline implementation](https://github.com/royalexx/pickem-auditor/commit/440a035682a2dc9b1c33fbab066c031c5de15c23)

Use a source identifier and the expected SHA-256 of the **original whole file** from the authorized transfer inventory or trusted prior receipt. The source identifier is a label bound by the manifest, never a path resolution instruction. The manifest alone cannot establish source authenticity. A content address computed over a parsed receipt body is distinct from the file-byte hash.

```sh
python -m scripts.v25_offline_receipt_chunks pack \
  --input "$AUTHORIZED_LOCAL_COPY" --bundle "$NEW_LOCAL_BUNDLE" \
  --source-id "$ORIGINAL_SOURCE_ID" --expected-sha256 "$ORIGINAL_FILE_SHA256"
python -m scripts.v25_offline_receipt_chunks verify \
  --bundle "$NEW_LOCAL_BUNDLE" --source-id "$ORIGINAL_SOURCE_ID" \
  --expected-sha256 "$ORIGINAL_FILE_SHA256" --output "$NEW_REVIEW_COPY"
```

Omit `--output` for verification alone. The compact manifest stores format, source identifier, total length, trusted whole-file SHA-256 and an ordered list of chunk SHA-256 values. Each named chunk holds at most 45 KiB of decoded bytes and 61,441 ASCII bytes on disk, including its newline. The bundle limit is 900 chunks and every individual file is at most 64 KiB. Larger input needs a separately reviewed format. A pack failure leaves no completion manifest. Verification checks exact inventory, ordered per-chunk sizes and hashes, then the full original digest. Reconstruction publishes a create-only output from a temporary file only after all checks pass. Publication uses a local filesystem supporting hard links. A mismatch exits 1 as `BLOCKED`.

The 12 targeted tests use synthetic bytes, including a synthetic receipt over 64 KiB accepted by the existing audit reader with its original observation timestamp and whole-file digest. They exercise missing, extra, swapped, tampered and wrong-source chunks, corruption in the final chunk, an altered manifest that agrees with foreign chunk bytes, and a pre-existing destination. No private source bytes were packed or published in this checkpoint.

The next eligible use is a local verification of one genuinely exported oversized file with a separately trusted original file digest, followed by the existing source/grade audit. The five quota-limited December 1 reads and December 2 grade reads stay paused until new archive evidence or a scheduled grading result exists.
