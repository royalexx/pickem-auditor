# P0R-05/08 detached storage smoke proposal

The production seam under review is pinned to prototype `127ec8895196cc45ca34dc6c073bafd079187e8b` and hosted grader owner head `4df20e5097b6671221f9030d4629478e5bbbc99d`. The prior handoff covers the closed-journal export and the synthetic local integration test. This packet adds a two-process protocol for testing persistence across independent detached machines. It uses the same synthetic fixture and real grading seam as the existing tests. [Prior handoff](grade_source_handoff.md)

## Authorization needed before running remotely

The owner must explicitly authorize an isolated test project or equivalent isolated execution scope, a private synthetic-only persistent scratch mount shared by those executions, and exactly two manual detached Basic CPU invocations with read-write writer access and read-only reader access where the platform allows it. If a disposable project or notebook must be created to support these invocations, the owner must authorize that creation separately. Use an approved free resource allowance, with the repository at the immutable packet revision and the scratch mount provisioned outside every existing evidence root. Supply the exact scratch path and confirm the cleanup owner. This proposal uses no existing job, schedule, notebook, production credentials, sports data or provider requests. Python and the pinned repository's normal test dependencies must be available in both environments.

## Two invocations

Use the same fresh UUID and approved scratch directory in both invocations. The writer requires that its derived namespace does not exist. Mount scratch at the same path in both machines. The writer's SQLite journal lives in its own local temporary directory.

```sh
packet=docs/research/v25_shadow_checkpoint_20261203/retention_storage_smoke.py
PYTHONPATH=.:tests python "$packet" writer "$APPROVED_SCRATCH" "$FRESH_UUID"
```

Wait for the writer to finish successfully. Record its actual execution ID, immutable code revision and stdout digest field `writer_manifest_sha256`. Pass this digest from the original output to the reader as a trusted input.

```sh
packet=docs/research/v25_shadow_checkpoint_20261203/retention_storage_smoke.py
PYTHONPATH=.:tests python "$packet" reader "$APPROVED_SCRATCH" "$FRESH_UUID" \
  --writer-sha256 "$WRITER_MANIFEST_SHA256"
```

Record the reader's distinct execution ID, exact revision, terminal status and emitted file digests. The writer checks source-before-grade ordering and verifies the FINAL at grade publication. It also verifies journal cleanup and repeats the identical write. Three separate synthetic controls simulate a write fault, an acknowledged write with no readable source and an existing conflicting object. The reader validates the pinned writer manifest, exact source and grade hashes, the full fixture reconciliation, absence of new grade files in the fault namespaces and preservation of the conflict. Writer-observed ordering is attested by the pinned manifest. The independent reader verifies what survives rather than inferring historical order from file clocks.

The local control is the same two commands with an empty directory from `mktemp -d`, or the existing mock control below.

```sh
python -m pytest -q tests/test_v25_shadow_reconcile.py -k live_journal
```

A remote pass would establish cross-invocation visibility and integrity for these synthetic files on the exact tested mount and code. Injected failures exercise application behavior. This does not exercise actual storage outages, concurrent writers, production publication, retention beyond the tested interval or any historical grade recovery. One successful trial informs the owner review and leaves an operational storage decision open.

Keep the small output receipts of both invocations for review. After both invocations terminate and the owner confirms retention is unnecessary, delete only the named `v25-retention-smoke-<UUID>` directory and any approved disposable project used solely for this test. On failure preserve that namespace until reviewed and use a new UUID for any separately approved retry. The in-service grader needs no rollback because the packet does not connect to it.
