# NBA Phase 7 minutes and rotation holdout preflight

**Research only · PA-V25-MASTER-2026-11-09 v1.1, §§6.1–6.2 and Phase 7**

The frozen WS2 archive supports an inferred-overtime diagnostic and played-conditional minutes. It has no authenticated pregame roster or complete DNP evidence for a rotation holdout. The WS1/Phase 7 pilot at [#142](https://github.com/royalexx/pickem-auditor/pull/142), head `81ba79c5367f54f102d46533501a8caac600be09`, offers a separately owned pure official FINAL parser and source-bound candidate ledger. Its settlement function preserves explicit DNP and missing players. This offline preflight checks the distinct held-out packet requirements for period evidence, full roster joins, correction ancestry and the registered scoring horizon. It reuses WS2's UTC parsing and availability states.

## Packet from an independent evidence reviewer

Obtain the registration SHA from the preregistration record and the manifest SHA from independent review of the original archives. The reader uses these two digests as trust anchors. The reviewer must authenticate original clocks, the locked model/code and training restrictions, the declared candidate universe, coverage of the full roster and correction trail, the identity crosswalk, and the derivation of normalized fields from provider bytes. A hash alone cannot establish any of those facts. Test packets use synthetic bytes. No qualifying untouched cohort was supplied.

| File | Required contents |
| --- | --- |
| `registration.json` | `model_training_cutoff_at`, `registered_at`, fixed `results_as_of`, and complete `games`. Each game supplies `game_id`, `identity_namespace`, two distinct `team_ids`, and `event_start_at`. Register this cohort before the freeze and retain its independent clock and hash. |
| `manifest.json` | `registration_sha256` and exactly one entry per registered game. Entries specify `game_id`, original `input_freeze_at` and `forecast_at`, `roster_sha256`, ordered `outcome_revision_hashes`, and `selected_outcome_sha256`. Preserve all original correction receipts, including later revisions. |
| `objects/<roster_sha256>.json` | Game identity and start fields as registered, `available_at`, `collected_at`, `source_sha256` and `players`. Each roster row contains `team_id`, `player_id` and `availability` in the WS2 vocabulary. Preserve uncertain player statuses explicitly. No target statistics or period facts belong in this receipt. |
| `objects/<outcome_revision_sha256>.json` | Same canonical game identity, `event_end_at`, `available_at`, `collected_at`, `source_sha256`, sequential integer `revision` and predecessor `supersedes_sha256` (null for the first). Use `status="FINAL"`, `period_source="official_periods"` and the source-backed sequential `periods`, with `number` and `length_seconds` per period. Each `players` row supplies `team_id`, `player_id`, `revision`, `source_sha256`, explicit `participation` and `seconds_played`. `DNP` uses null seconds. `PLAYED` uses source-verified nonnegative integer seconds, including explicit played zero if evidenced. |
| `sources/<source_sha256>.bin` | Exact archived source bytes for each normalized roster and outcome receipt. The audit independently rehashes them. Keep acquisition receipt IDs and raw-to-normalized derivation evidence with the review record. |

Outcome clocks must follow the game's official end. A result is selectable at the registered cutoff only once its source was available and collected. The claimed result hash must match the latest correction eligible at that cutoff. A missing roster or result row blocks the packet and preserves the registered denominator. A complete result for a differently identified player or team does not fill the missing row. Period counts and target minutes enter only postgame cohort checks. The tool returns game-level counts and outcome hashes and has no model input or output path.

```bash
python -m research.nba_ws2.holdout_admission /verified/packet \
  --registration-sha256 "$reviewed_registration_sha" \
  --manifest-sha256 "$reviewed_manifest_sha"
python -m unittest discover -s tests -p 'test_nba_ws2_holdout_admission.py' -v
```

A nonzero exit identifies an invalid or incomplete packet. A passing check is conditional on the independent trust anchors. It establishes neither predictive skill nor prospective rotation accuracy. The next ready evidence is one precommitted untouched cohort with independently verified roster and availability receipts, and archived official FINAL period/played/DNP records with correction lineage.
