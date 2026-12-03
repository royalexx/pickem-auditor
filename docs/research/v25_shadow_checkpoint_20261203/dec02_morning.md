# December 2 shadow grading readback

The scheduled December 3 morning run `bd9c63c3-e015-4faa-b393-ec0780fa92ca` started at 11:02:29.854 UTC and completed at 11:04:11.492 UTC. The original block output reported 14 FINALs and resolved the previous uncertainty about the producer's counts. It reported **745 scored and 105 without an explicit played statistic** across 850 sealed research forecasts. Grade dispositions without an explicit played statistic are kept separate from zeros and receive no score. [Aggregate receipt and hashes](dec02_morning_aggregate.json)

| December 2 cohort | Producer scored | Producer without explicit played stat | Grade actuals verified against exact raw FINAL bytes | CRPS and log loss replayed |
| --- | ---: | ---: | ---: | ---: |
| NBA, 11 games | 656 | 96 | 0 | 0 |
| NHL 2026020445 | 26 | 4 | 26 | 26 |
| NHL 2026020446 | 30 | 2 | 30 | 30 |
| NHL 2026020447 | 33 | 3 | 33 | 0 |
| NFL, no planned game | 0 | 0 | 0 | 0 |

The original NHL grade envelopes matched all three reported archive body SHA-256 values, their inner report hashes and all three stored on-time seal check digests. The independent reads also verified all three collector FINAL envelopes and their exact official response bytes. Their raw SHA-256 values and official URLs exactly match the grade source links. The collector observation clocks precede the grade-linked observation clocks, and both are within the original morning run. The separate grader source envelopes could not be read at their three embedded references. The earlier collector envelopes have their own content addresses. The strict audit therefore stays blocked on complete grade-source clock and envelope binding.

For the two accessible complete NHL seals, the replay verified stage and ready digests, dispatch claim and schedule lineage, the exact player/team/stat denominator and all stored scores. All 56 scores matched the independent replay with the existing numeric comparison tolerance. Twelve actuals were outside support and retain infinite log loss. The other 44 have finite log loss. Six more sealed rows had no explicit played statistic. Game 2026020447 supplies 33 raw-byte-verified actuals and three missing-stat dispositions from the grade artifact. Its oversized seal leaves its frozen forecasts and all 33 scores unreplayed. Mean CRPS is 0.601153846154 for 2026020445 and 0.678212962963 for 2026020446. These are descriptive on two games.

All 11 NBA normalized FINAL receipts were readable and hashed. The reader rejected all 11 referenced collector raw envelopes and the original NBA grade envelope at the 64 KiB limit. The original NBA seal had already hit that same limit. No alternate authorized byte export was available in this session. No NBA row was independently graded here. The next ready read-only action is to apply the existing audit to a permitted byte-preserving export of these oversized inputs and to the original NHL grading source envelopes if the owner can locate them.

## Reproduction

Use the already authorized local archive layout. Add the selected Deepnote run object from `get_run` with block snapshot delivery as `morning-run.json`. Copy exact original bytes at the paths in `audit_file_sha256` in the aggregate receipt. Keep the original grade envelopes and the collector source envelopes at their separate paths. The larger and absent originals are never synthesized.

```sh
PYTHONPATH=. python docs/research/v25_shadow_checkpoint_20261203/replay_dec02_morning.py "$ARCHIVE_COPY"
python -m scripts.v25_final_inventory --root "$ARCHIVE_COPY" --morning-day 2026-12-03
python -m scripts.v25_shadow_reconcile --root "$ARCHIVE_COPY" --day 2026-12-02
python -m pytest -q tests/test_v25_shadow_reconcile.py tests/test_v25_deadline_hosted.py tests/test_v25_freeze_pipeline.py tests/test_phase15_tier_power_plan.py
```

The aggregate replay completed. The inventory and strict audit exited 1 on the bounded copy. The inventory independently verified three collector raw FINALs and 14 normalized receipts. The strict reconciliation credited zero full-lineage scores. The readback is under P0R-05/08 and P1-03. The exact-boundary P1.5-06 planner remains pinned separately. [P1.5-06 correction](https://github.com/royalexx/pickem-auditor/commit/8f7bdf86383754f0f2679e8abd072e454c5b92b8)

The focused command passed 63 tests and eight subtests. The replay code used pre-checkpoint revision `8f7bdf86383754f0f2679e8abd072e454c5b92b8`.

## P1.5-04 empirical support diagnostic

The same replay now classifies the 12 infinite log losses within the 56 scored rows. The other 44 scored rows had finite log loss. Six further sealed rows had no explicit played statistic.

| Game | Scored | Unresolved | Below support | Above support | Internal zero mass | Signed gap frequencies |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 2026020445 | 26 | 4 | 2 | 0 | 3 | −2 × 1, −1 × 1, +1 × 3 |
| 2026020446 | 30 | 2 | 4 | 0 | 3 | −1 × 4, +1 × 3 |
| Total | 56 | 6 | 6 | 0 | 6 | −2 × 1, −1 × 5, +1 × 6 |

The signed gap is the observed shot count minus its nearest count with positive forecast mass. Ties use the lower support point. The two-game result describes this frozen sample and supplies no basis for tuning or selecting a model. The earlier grade-envelope limitation still applies.

Reproduce with the same archived replay command above. The independent two-point reference, adverse grade tests and existing reconciliation tests ran with `python -m pytest -q tests/test_v25_hosted_support_gap.py tests/test_v25_shadow_reconcile.py`.

### Checkpoint authenticity

For the checkpoint recipe, use a dedicated local directory containing exactly the 32 files named in `audit_file_sha256` and `morning-run.json`. Keep additional archive material outside that directory. The script pins the committed aggregate metadata, checks the original stdout digest and every required file digest, confirms the four producer summaries, then compares the whole replay result with the checkpoint before printing. The archive supplies no trusted digests. The previously unavailable originals are outside this bounded manifest.

The regression command is `python -m pytest -q tests/test_v25_dec02_checkpoint.py tests/test_v25_hosted_support_gap.py tests/test_v25_shadow_reconcile.py`. Set `V25_DEC02_REPLAY_INPUT` to the authorized originals directory if it differs from the staged local path. The positive case uses original files and reproduces the committed result byte for byte.
