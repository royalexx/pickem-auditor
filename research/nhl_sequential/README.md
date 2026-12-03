# NHL sequential archive adapter

Research under PA-V25-MASTER-2026-11-09 v1.1, Phase 7. The NHL adapter
accepts only fixture identity and team pairs at prediction, and separately
accepts released final rows at update. It records the analyst-imposed
availability bound of midnight Toronto two calendar dates after the game.
The whole slate is predicted at Toronto midnight. There are no native
settlement clocks or start times in these source files. Completed-game
team/fixture metadata reconstructs the calendar and can omit
unplayed or postponed fixtures. These are retrospective forecasts on that
calendar. No target roster or workload enters prediction. Missing outcomes
stay unknown and explicit zeros score as counts.

The archive revision is `97a8bb566826afe5a3e5a7b8c632043d8a1dca24`.
Use `data/bayesian_warehouse/populations/nhl/{shots_on_goal,blocked_shots,hits,saves}/SEASON.jsonl.gz`.
2018–19 through 2025–26 are usable. 2016–17, 2017–18 and all three
requested initialization seasons are absent from this pinned population.
Fixed existing coefficients are carried in as-is. Season state starts
empty and uses only that season's released finals to learn. No pooled
initialization or calibration was fitted on the test seasons.

## Model inventory

- SOG empirical and frozen 90/10, with same-team recent counts and Phase 5
  own/peer admission. #202 frozen-input Poisson and C10 remain separate
  experiments, with distinct source and comparator contracts.
- Blocks empirical, Gamma–Poisson, same-mean Poisson and opponent-neutral
  Gamma–Poisson. Opportunity totals come only from identity-matched
  earlier blocks and SOG tables. The opponent proxy excludes misses.
- Hits position baseline and the rejected prior-TOI mixture are evaluated
  together for historical comparison. Arena is unsupported by source IDs.
- The saves archive contains played rows with TOI and saves, without
  verified starter, shots faced, or unknown-vs-DNP eligibility. It cannot
  score the goalie joint law, starter-history versus matchup, or a
  marginal start/appearance model. The separate October 2026 goalie
  scope is outside the window and retains its original interpretation.
- No market threshold or selected-side confidence is generated. The
  pinned season population has no authentic historical as-of line/side.
  Per-forecast outputs record this abstention explicitly. Full-law
  scoring still measures zero and upper-tail calibration at 5+ SOG
  and 3+ blocks/hits, without synthetic market contracts.

The adapter exposes `read_season`, `NHLState.predict`, `update`,
`snapshot` and `restore`. `scoring.score` consumes a serialized law
and a separately joined final count. Log masses use analytical count
laws. CRPS sums through 127 and rejects any omitted tail bound >1e-9.
`report.py` aggregates paired score differences by game and Toronto date.
No held-out rule was changed after pilot results.

The shared v1 runner at `37f38279` accepts the finite SOG and blocks
comparators through `research.nhl_sequential.shared_finite`; supply the
eligible history histogram as `nhl_empirical_histogram` with its true
availability bound. Update the NHL state upstream from the full prior
observation population. Shared v1 updates see only outcomes matched to
previous candidates, which cannot create cold-start or currently omitted
player histories. Shared v1 also cannot represent these complete
infinite-support challengers. The archive exercise therefore preserves
their native law parameters outside the shared v1 lock format.

The laws were frozen before this replay, but model-development history
overlaps these archived seasons. Interpret this as a diagnostic comparison,
with no claim of independent unseen test evidence.

## Reproduction

Extract the four files per available year at the pinned revision. Run the
NHL-specific archive exercise and then summarize its evidence.

```sh
for year in 2018 2019 2020 2021 2022 2023 2024 2025; do
  python -m research.nhl_sequential.archive_exercise "$WAREHOUSE_NHL" "$OUTPUT" "$year"
done
python -m research.nhl_sequential.report "$OUTPUT"
```

Each season output stores forecast-only daily gzip files, a manifest
of their canonical content hashes, and state snapshots every 30 slates
and at the final forecast origin. Restore a snapshot with `NHLState.restore`
and ingest only archive days whose release follows the snapshot's watermark
and precedes or equals the next cutoff. The native scorer reads saved
forecast bytes before joining outcomes. Game and date block uncertainty
uses 1,000 row-weighted percentile bootstrap samples with seed 782.

## Result

1,353 reconstructed Toronto-date slates across eight available seasons.
All published daily and checkpoint hashes verified against the local
files. A separate 30-date CLI reconstruction reproduced the pilot's
manifest byte-for-byte. The shared v1 CLI scored 40 synthetic finite
pairs with this callback and generated zero ranks without offers.
The full-law results below came from the NHL archive exercise.

| Compared to matching reference | Pairs | Games / dates | Mean CRPS | CRPS difference | Common-finite log-loss difference |
| --- | ---: | ---: | ---: | ---: | ---: |
| 90/10 vs SOG empirical | 194,691 | 7,920 / 1,092 | 0.785314 | −0.008287 | −0.003801 |
| Gamma–Poisson vs blocks empirical | 308,533 | 9,070 / 1,259 | 0.458510 | −0.036955 | +0.010491 |
| Same-mean Poisson vs blocks empirical | 308,533 | 9,070 / 1,259 | 0.459058 | −0.036407 | +0.006527 |
| Opponent-neutral vs blocks empirical | 308,533 | 9,070 / 1,259 | 0.458961 | −0.036504 | +0.011099 |
| Prior-TOI mixture vs hits position | 310,136 | 9,177 / 1,273 | 0.627752 | +0.008578 | +0.010516 |

Empirical SOG and blocks assigned zero mass to 35,703 and 32,351
matched outcomes respectively, so their full-cohort mean log loss is
infinite. All other rows had finite loss. For the three primary
comparisons, observed and predicted zero / upper-event percentages were:

| Stat | Observed | Reference | Challenger |
| --- | ---: | ---: | ---: |
| SOG zero / 5+ | 24.36 / 5.23 | 24.19 / 5.24 | 24.50 / 5.29 |
| Blocks zero / 3+ | 51.23 / 7.58 | 51.13 / 7.63 | 51.90 / 7.93 |
| Hits zero / 3+ | 39.73 / 15.80 | 34.76 / 14.56 | 35.47 / 14.23 |

Keep SOG and blocks candidates for prospective research. Keep hits
position as reference. No actual line, rank, Tier, release, or new
goalie experiment was generated. Exact counts, source and state digests,
and game/date intervals are in [result.json](result.json). Daily forecast
and periodic state hashes are in [manifests](manifests).
