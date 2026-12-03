# NFL Phase 1.5 QB offensive-snap diagnostic

**PA-V25-MASTER-2026-11-09 v1.1, P1.5-03, P1.5-04 and offline P1.5-08.** The [existing QB bridge](../scripts/phase15_qb_archive_bridge.py) compares expected versus realized team pass attempts and an implicit QB share of team attempts. Those factors leave QB snap workload unmeasured. The existing Phase 1.5 producer registry covers NHL and NBA, and the existing workload oracle uses minutes or time on ice. This one-factor NFL extension compares archived expected offensive scrimmage snaps with a separate postgame observed count. It checks full-game QB workload, including overtime under the same source definition. It fits no model and supplies no starting-role projection or causal attribution.

## Evidence contract

```bash
python -m scripts.nfl_qb_snap_oracle /path/to/snap-bundle.json /path/to/original-archive
```

Use a bundle with schema `nfl-qb-snap-diagnostic-1` and three sections:

- `phase1` is the [registered QB Phase 1 bundle](NFL_QB_PHASE1_MATCHED_ELIGIBILITY.md). Use its `candidate_model` and every accepted full-game pass-attempt quote in the origin ledger. The existing quote, origin, forecast, training-label availability, and source-byte checks apply. A matched binary baseline or settlement is unnecessary for an independent snap-count error.
- `pregame` contains receipt rows keyed by `forecast_id`. Each receipt has `archive_path`, raw `sha256` and original `retrieved_at`. The archived JSON has exactly `schema = "nfl-qb-snaps-producer-1"`, `forecast_id`, `snapshot_sha256` from the canonical frozen forecast, and `expected_offensive_snaps`. The number is the producer's original unconditional full-game expectation. Use `null` for a genuinely unavailable projection. The receipt's possession time must be at or after forecast generation and strictly before kickoff. Extra fields, including realized snaps, fail the narrow producer schema.
- `postgame` contains separate receipt rows keyed by `event_id`, `team_id`, `player_id`, with the same three archive reference fields. The archived JSON has exactly `schema = "nfl-qb-snaps-final-oracle-1"`, those three identity fields, `event_start_at`, `final_at`, and `offensive_snaps`. The event, team, player and kickoff must match. Enforce `kickoff < final_at ≤ retrieved_at`. Use an explicit nonnegative integer when supported by the source and `null` when the source omits the count. Keep the authorized original snap-source bytes and identity crosswalk alongside this normalized oracle. The checker proves the normalized record and its clocks agree with the supplied archive. Authenticity of the upstream snap source and independent possession times still needs its own evidence.

Freeze the pregame projection ledger before reading the postgame oracle. Contract lines are a source of registered QB identities. Multiple lines for one QB-game count once when their valid archived snap projections agree. Conflicting projections remain unmeasured, regardless of observed snaps. Each accepted event/team/player tuple remains in the denominator with separate pregame and oracle status. A missing QB or count stays null. The count of zero enters the diagnostic only if an original oracle row explicitly records zero.

The output gives signed mean error, MAE and MSE in snaps or squared snaps. Only rows with both inputs contribute to error. It separately reports registered and rejected quotes, measured and unmeasured QB-games, and distinct measured events. The CLI includes the input and output digests. Exit 1 means no matched measurements and exit 2 means an invalid input bundle. An observed snap count stays in the postgame report. The tool has no output path for forecasts or training features.

## Verification and remaining evidence

```bash
python -m pytest -q tests/test_nfl_qb_snap_oracle.py tests/test_nfl_qb_phase1_pairing.py tests/test_v25_phase1*.py tests/test_phase15*.py tests/test_directional_phase1_validation.py
```

The positive fixture observes 60 snaps versus 50 expected and reproduces signed error −10, MAE 10 and MSE 100. Two thresholds still contribute one QB-game. Another fixture preserves an unobserved QB in the denominator alongside an explicit observed zero. Negative fixtures cover postgame possession of a purported projection, embedded actuals, altered digests, forecast identity mismatch, wrong-team or early oracle, conflicting projected values and an oracle-only QB outside the registry. The suite passed 221 tests and 64 subtests, including nine new snap-diagnostic fixtures. The command-line smoke test emitted one matched fixture with receipt SHA-256 `6ec81023e91a91940142103fdb6741fff16c37450565662770dc4082b27d16a9`. Removing its postgame receipt returned exit 1.

**Authentic QB snap attribution remains unmeasured.** The archived 2024 team/attempt-share report supplies no genuine original pregame QB-snap projection. The next evidence step is to locate a pre-existing native producer artifact or use the P1.5-07 receipt contract at the next separately authorized shadow capture. Collect the untouched forecast, pregame possession receipt and independently timed postgame QB snap-source record by exact identity, then run the offline join. A snap-error report can inform the P1.5-09 priority memo after independent validation. It leaves Phase 2 model-family selection open.
