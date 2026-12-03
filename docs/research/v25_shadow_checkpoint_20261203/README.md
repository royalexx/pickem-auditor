# December 3 checkpoint · shared seal-to-grade audit

**Phase 0R / P0R-02, P0R-03, P0R-05, P0R-06 and offline P0R-08, supporting Phase 1 P1-03/P1-04.** This branch tests one operational hypothesis. Matching original seals, identities, observation clocks and official source bytes can distinguish a genuinely graded forecast from a successful grading job. Release and model skill remain open.

| December 2 Toronto | Planned games | Finalizer reported FORECAST | Counted in complete original seal bodies | Officially graded, independently verified |
|---|---:|---:|---:|---|
| NBA | 11 | 752 | 0 (slate body inaccessible) | Unknown |
| NHL | 3 | 98 | 62 (two bodies) | Unknown |
| NFL | 0 | 0 | 0 | No planned event |
| Total | 14 | 850 | 62 | 0 verified here; actual count unknown |

All 850 reported rows still require official grade evidence in this audit. The 62 recounted NHL rows are included in 850. The remaining 788 have matching original run-output and seal-check evidence. The four checks were observed before their respective deadlines. This evidence provides neither predictive accuracy nor release authorization. [Exact hashes, run IDs, block IDs and scope counts](dec02_evidence.json) · [Phase and model-family gate matrix](phase_gates.md)

## Source, ownership and branch

The saved checkout was `/workspace/pickem-auditor`, at `237331c113049326e2d8945f8ea2c17bc5f36486`, with an untracked environment on its original branch. The independent worktree is `/workspace/v25-shadow-reconciliation`. Remote branch is `codex/v25-shadow-reconciliation-20261203`. Plan authority is PA-V25-MASTER-2026-11-09 / v1.1 with the approved December 1 shadow input amendment. GitHub reports Phase 0 #79 merged at `375d3e7c08679cbef6241fdbd7c784cbe24c1ea7`. The main history includes the Phase 1 shadow harness at `35559f7`, Phase 1.5 diagnostic tooling at `db85f79` and scoped NBA/NHL Phase 1 at `939024a`.

| Open draft | Verified head | Ancestry and owner |
|---|---|---|
| [#216](https://github.com/royalexx/pickem-auditor/pull/216) | `bae2acef3f168f662456af70a71495cca49f90f3` | Based on main `237331c`. Owner of the deadline baseline and shared windows. |
| [#217](https://github.com/royalexx/pickem-auditor/pull/217) | `4df20e5097b6671221f9030d4629478e5bbbc99d` | Based on #216. Exact worktree base. Supplies the detached archive format, planner/worker/finalizer and daily grading entry points. |
| [#215](https://github.com/royalexx/pickem-auditor/pull/215) | `e3d4050f1b7a95a4361ff2b00ab9017bb1ce5236` | Separate forward-collector chain based on `b15ecf025b045f54195de3a5f1941034aac488ee`. Common ancestor with #217 is `912bc7010058092ea735dcda0aa941429194474b`. |

The hosted coordinator notebook is `1d5e062bd3a64a8db441069f971a046d`, project `9cc31536-93be-44db-bdeb-06fba3f61410`. The four selected completed runs report that notebook ID in their actual run records. The notebook's own schedule flag was false. The hosted handoff names two external owner roles (daily planner/grading and pregame coordination); their task settings were outside this thread's visible inventory. Existing owner branches cover NFL source-readiness, original NBA/NHL P5 and NHL SOG frozen-line evaluation. This track ran only local code and read completed project artifacts. The three peer heads and the model ticket crosswalk appear in the matrix.

## Commits and verification

| Commit | Reviewable change | Verification |
|---|---|---|
| [656fddc](https://github.com/royalexx/pickem-auditor/commit/656fddc827e78d6ddd84b5026466a1738cf137f1) | Standalone read-only archive audit and adverse fixtures | 14 targeted tests, 3 subtests. 225 V2.5 tests, 91 subtests. |
| [d85bbb5](https://github.com/royalexx/pickem-auditor/commit/d85bbb555c5a614b17da8ad3317cf94fd6bb5797) | Match exported finalizer run stdout to on-time checks; surface missing, extra, ambiguous and damaged evidence | 20 targeted tests, 3 subtests. 231 V2.5 tests, 91 subtests. |
| [1b2bcee](https://github.com/royalexx/pickem-auditor/commit/1b2bcee9a3261ffd26734a671bc9e7657c7df919) | Require claim → original scoreboard → stage ordering for grade eligibility | Actual unmodified hosted writer staged and sealed one forecast in each of two NFL clock-negative fixtures. Offline audit rejected both. 21 tests and 5 subtests passed. |
| [b7fea2e](https://github.com/royalexx/pickem-auditor/commit/b7fea2e990307e523fae4976592a4678b6a5b8bb) | Isolated candidate change to hosted dispatch. Explicit abstention on either bad clock. Preserves historical sealed rows and reasons when reading | Focused 37 tests + 5 subtests. Wider 233 tests + 93 subtests. Offline only; active notebook stays at its own deployed revision. |

The first evidence/matrix checkpoint is [79f4e4e](https://github.com/royalexx/pickem-auditor/commit/79f4e4ecb07a63cd6362a2790a0167f257f29832). Follow-up [1f51983](https://github.com/royalexx/pickem-auditor/commit/1f5198378427de522d0c5afceb9e6dc99c806bc2) adds the [offline grade/source handoff](grade_source_handoff.md). The audit/retention file passed 26 tests and 5 subtests; the wider final verification passed 237 tests and 93 subtests.

The checkpoint commit is identifiable without a self-referential hash using `git log -1 --format=%H -- docs/research/v25_shadow_checkpoint_20261203`. Rollback of the proposed code is to omit these commits from any integration. All evidence files are append-only in the hosted path; the audit reads a separate copy and emits JSON on stdout. No schedule, deployment, grading job, training, model parameter or production configuration was changed.

## Reproduce

From the isolated checkout, use its compatible Python environment. Here `PYTHON=/workspace/pickem-auditor/.venv/bin/python`. The targeted tests exercise actual hosted dispatch, finalization and grading with synthetic schedules and raw boxes. They cover exact zero, missing/corrupt/multiple receipts, duplicated/replaced grade identities, partial and blocked grades, incorrect actuals and official event IDs, and the differing sport windows. One fixture shows that #217's temporary grading journal can discard the exact original official box even though its grade report survives. This is a reproduced loss path; the fixture supplies no live NFL evidence.

```sh
"$PYTHON" -m pytest -q tests/test_v25_shadow_reconcile.py tests/test_v25_deadline_hosted.py tests/test_v25_freeze_pipeline.py
"$PYTHON" -m pytest -q tests/test_v25*.py
"$PYTHON" -m scripts.v25_shadow_reconcile --root "$ARCHIVE_COPY" --day 2026-12-02
```

To add the four close-output comparisons, export the successful Deepnote `get_run` result for each ID in `dec02_evidence.json`, with `snapshotDelivery=blocks` and full original outputs. Supply its run object or an object containing `run`. The audit uses run ID, notebook ID, status, start/end, block identity and untruncated stdout. Omit temporary snapshot access URLs from saved copies. A close-output comparison can complete while the seal-to-grade gate remains blocked.

```sh
"$PYTHON" -m scripts.v25_shadow_reconcile --root "$ARCHIVE_COPY" --day 2026-12-02 \
  --coordinator-notebook 1d5e062bd3a64a8db441069f971a046d \
  --close-run "$RUN_EXPORTS/4d4dae83-5c54-435d-a5f1-d748aa375e7c.json" \
  --close-run "$RUN_EXPORTS/e6daef89-e593-4533-b116-a1199866d081.json" \
  --close-run "$RUN_EXPORTS/b5cdee3f-0be3-48b7-b216-1612d463a0d8.json" \
  --close-run "$RUN_EXPORTS/8dbcc24e-9ee6-4596-a1ed-9989d339e2df.json"
```

Exit 0 means all counted forecasts in a nonempty dated cohort have matched official grades under this audit; event abstentions and excluded rows remain visible. Exit 1 returns an incomplete audit as JSON. Exit 2 is an argument error. The tool checks official identity and the reported actual for each forecast. Numerical grading metrics, historical training/model reconstruction, economic value and model promotion have separate gates.

The original runs and checks were independently retrieved, and the two complete original NHL bodies and their ready links, claims and raw schedule-recheck receipts were checked. Local working copies used `/tmp/v25-reconciliation-originals-20261202` and `/tmp/v25-close-runs`. The exact CLI returned exit 1 on that copy. The private project reader rejected the NBA and final NHL single-line bodies (`INVALID_ARGUMENT`, maximum 64 KiB even for line 1). The broad project inventory returned an internal error. No complete grade inventory or original December 2 grade inputs were available in this bounded read. A missing local file records missing evidence in the supplied copy; it does not prove a deletion or failure in the source archive.

## Next ready items

1. **Shared Phase 0R, P0R-05/P0R-08.** Inventory the prior Toronto date's completed morning run and archived grade references read-only. Compare which exact FINAL source references are accessible independently, preserving unavailable and oversized reads. Apply the new retention exporter only if a genuine closed original backup exists. No fresh provider fetch can recover an original grade receipt.
2. **Shared Phase 1, P1-03/P1-04.** Replay the existing CRPS and finite/infinite log-loss fields for exact official-grade matches using an independent discrete-distribution implementation and counterexamples. Keep scored zero and unsupported observations distinct. This work can proceed on fixtures while waiting for an authorized full-size original readback.

When the originals become readable, run the CLI on both oversized seals and complete original grades and final sources, preserve the original files, and publish a new dated evidence packet. No scheduler rerun or reconstruction of an old seal is needed. A separate Sol Light follow-up can verify checkpoint links, commands and the owner matrix. NFL Phase 1.5, original NBA P5 and NHL registered SOG remain with their existing owners.

## Follow-up checkpoint · prior-day FINAL inventory and scores

Implementation [93ea4f1](https://github.com/royalexx/pickem-auditor/commit/93ea4f102511b91ccd76df3f2f7d7551c22d37b6) is wrapped by the original archive workflow described above. The dated inventory recomputes envelope and content-address hashes and uses the original observation clock and provider parser to cross-check event identity and normalized stat rows. The inventory keeps source counts separate from grades and accepts earlier worker-margin versions for event inventory. It preserves original plan bytes and clocks.

```sh
python -m scripts.v25_final_inventory --root "$ARCHIVE_COPY" --morning-day 2026-12-02
python -m scripts.v25_final_inventory --root "$ARCHIVE_COPY" --morning-day 2026-12-03
python -m pytest -q tests/test_v25_shadow_reconcile.py
python -m pytest -q tests/test_v25*.py
```

December 1 raw-byte verification reached four NHL FINALs, alongside 17 readable normalized receipts across NBA and NHL. December 2 has 14 planned events and no normalized FINAL returned by the bounded named-file checks. Both inventory commands returned exit 1 on the supplied copies. Grade counts remain unknown. No authorized file download route for the oversized receipts was exposed by the connector. [Readback inventory and byte hashes](final_inventory.json)

The score replay integrates squared CDF difference across the exact gaps in the frozen empirical histogram. Its log loss uses the mass at the verified integer actual. The checks distinguish a scored zero, signed support, mass zero at an official outcome, missing participation, malformed histograms and incorrect stored metrics. The score check applies only after the archived event and player/team/stat identities match. The targeted suite passed 30 tests and eight subtests. The wider V2.5 suite passed 241 tests and 96 subtests.

The five rate-limited December 1 NHL reads and December 2 grading reads are paused pending genuinely new archive evidence or a scheduled grading result. A [local byte-exact export verifier](offline_receipt_chunks.md) is available for an already authorized copy of an oversized receipt. Any verified source count still requires a matched grade before it contributes to the score report.

The subsequent original December 3 morning run supplied December 2 grading counts. Its aggregate readback, source limits and independent NHL score replay supersede the earlier checkpoint's unknown producer grading counts. [December 2 morning grading readback](dec02_morning.md)
