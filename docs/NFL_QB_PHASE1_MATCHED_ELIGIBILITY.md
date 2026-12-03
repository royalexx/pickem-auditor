# NFL QB matched-baseline eligibility

PA-V25-MASTER-2026-11-09 v1.1, P1-02/P1-03 and P1.5-02/08. Scope is an offline, binary, full-game NFL pass-attempt comparison on original frozen forecasts. The [Phase 1 frozen replay](V25_PHASE1_SHADOW.md) already validates and scores canonical paired contracts. Its frozen-forecast path has no explicit origin assignment or per-forecast check against the origin's training-label availability and event universe. The rolling evaluator supplies an origin for its own counterfactual forecast generation. This checker adds the missing preflight for independently frozen QB rows using the existing contracts and source-byte verification.

## Original archive access

The [previous QB checkpoint](https://github.com/royalexx/pickem-auditor/blob/6dd805cf43cf00e603b7c459d51966094beb12e3/docs/NFL_QB_PHASE15_EVIDENCE.md) pins the historical receipt SHA-256 `19492f00d2d428e31a0d8a2db321337ded8a1be96d06f5e5acc9befc73b0ebb5`, the list of all 36 weekly input hashes inside that receipt, and oracle SHA-256 `978637383e6bfc8f9795ca102a358259e20753ea1ddb2ca4d78001f5e0849efa`. The original files live in Deepnote project `9cc31536-93be-44db-bdeb-06fba3f61410` under `pickem_runs/2024_walkforward_expanding_online_v2/{FROZEN,REVEALED}` and `pickem_runs/2024_walkforward_expanding_online_v2__PRIVATE_2024_ORACLE/oracle_2024.json`. The separate archive receipt is at `pickem_runs/phase15_20261110/qb_volume_allocation_receipt.json`.

I checked the official documentation and available connector schemas without repeating the oversized file request. [Run snapshots](https://deepnote.com/docs/run-snapshots) carry notebook blocks, outputs, and execution metadata. The available November 24 replay snapshot records 547 graded and 321 ungraded QB rows but supplies no original weekly archive file attachment. The connected project-file reader has line ranges and no byte-range or raw-download tool. Deepnote documents [a byte-preserving file download API](https://deepnote.com/docs/deepnote-api-workspace) and [a project ZIP from the authorized UI](https://deepnote.com/docs/export-project). The Cloud executor had no Deepnote token binding for the download API, and prior UI access failed at the Cloud tunnel. The workspace mounts, Library search, GitHub release list and workflow artifact metadata exposed no matching export. An authorized download or a mounted copy of only the 37 original files and the pinned receipt is sufficient for a fresh replay, subject to exact hash checks. No hosted job was started.

## Input and checks

```bash
python -m scripts.nfl_qb_phase1_pairing /path/to/frozen-pair-bundle.json /path/to/original-source-root
```

Use a byte-pinned bundle with `schema = "nfl-qb-phase1-pairing-1"` and the two archived `baseline_model` and `candidate_model` IDs. Preserve these fields:

| Array | Record |
| --- | --- |
| `quotes` | Canonical Phase 1 `MarketQuote` rows for the entire registered set of NFL pass-attempt contracts, including rejected quotes and original threshold bytes. Quote and contract IDs are unique. |
| `origins` | Chronological `origin_id`, `input_freeze_at`, `decision_cutoff_at`, and exact `quote_ids`. The same game stays in one origin, with one kickoff. Every quote belongs to an origin before either model is checked. |
| `forecasts` | `origin_id` with the unchanged canonical Phase 1 `snapshot`. Each snapshot must exactly match the quote's event, team, opponent, player, stat, period, line, and source receipt. Both forecasts must match the registered freeze and decision clock. The shared validator checks training, quote, and source availability/retrieval boundaries and kickoff. |
| `training` | Original `model_artifact_sha256` with its archived `labels` of `event_id` and `available_at`. Use one entry per original training event with the last availability timestamp of any of its labels used in the fit. The artifact must have a ledger, with no same-origin event and no included label available after model cutoff. |
| `settlements` | Explicit original `team_id` plus the canonical `settlement`, bound by event/player/stat/period. Verify the team, post-kickoff settlement timestamp and nonnegative integer actual. |

The result keeps the whole contract denominator and lists missing forecasts, source mismatches, missing or nonsettled outcomes, pushes, and absent binary non-push probability as exclusions. Reason counts can overlap. Quote and feature hashes are checked against the archive bytes. Training ledger provenance and official settlement source authenticity still require separate verification against the supplied original receipts. The gate compares declared archived clocks and exact target keys. It does not fit models, reconstruct forecasts, score outcomes, certify original publication times, or approve a pilot. Status `MATCHED_RESEARCH_ROWS_PRESENT` can coexist with excluded contracts. Exit 1 means no eligible rows and exit 2 means the input bundle was rejected.

## Replay and next step

```bash
python -m pytest -q tests/test_nfl_qb_phase1_pairing.py tests/test_v25_phase1*.py tests/test_phase15*.py tests/test_directional_phase1_validation.py
```

The positive fixture contains one synthetic full-game QB contract and two frozen fixture forecasts. The negative fixtures cover wrong event, team, threshold, split, or decision time. They also cover late feature retrieval, same-origin training events, late training labels, a changed source artifact, missing forecasts or outcomes, wrong-team outcomes, and push behavior. The tests use temporary source bytes and no network. The suite passed 212 tests and 64 subtests, including 10 new QB checks. The command-line smoke test emitted one comparable fixture contract with canonical receipt SHA-256 `46edbe24793d38347dc6915d0757ea00a654ef8972dcd262fdab5f76637c0722` and returned exit 2 for an unsupported schema.

When an original matched bundle exists, retain the pairing result and hashes, then pass only its exact eligible keys to the existing Phase 1 frozen scorer. Keep excluded and eligible counts attached to the scorecard. The 2024 diagnostic has simulated week dates and the November 8, 2026 frozen 60/40 reference is a different slate. The historical static player prior remains a distinct same-line research control. Preserve all three boundaries when evaluating whether the P1.5-09 decision can proceed. Phase 2 model-family selection remains deferred.
