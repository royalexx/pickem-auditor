# NBA Phase 7 sequential count replay

Offline research under PA-V25-MASTER-2026-11-09 v1.1. The sport adapter exposes `CountHistory.update`, `CountHistory.predict`, `game_batches` and `available_day` for the shared runner. The adjacent NBA harness runs this local archive and scores its persisted forecasts separately.

## Inputs and timing

The source is the existing ESPN box-score population in immutable repository snapshot `97a8bb566826afe5a3e5a7b8c632043d8a1dca24`. It supplies points, rebounds, assists, team and opponent, and positive played minutes for the 2018–19 through 2025–26 season partitions. The requested 2016–17 and 2017–18 test partitions and the 2013–14 through 2015–16 initialization partitions are absent from this snapshot. The fixed count laws require no fitted initialization. They start empty and learn from eligible outcomes in the rolling count histories. Keep early abstentions in the denominator.

Use the archived ESPN scoreboard calendar date as the reconstructed Toronto slate label. The input lacks native tip, FINAL availability and correction clocks. A slate freezes at midnight Toronto time. A result from date D becomes eligible at midnight Toronto time on D+2. At this boundary the adapter applies each newly eligible update once, then freezes every game on the slate against the same state hash. Result rows furnish only matchup identifiers and dates to the forecast stage until settlement eligibility. Actual counts join by game, team and player in the separate scorer. Dates, positive played status and regular-season inclusion are reconstructed from historical source products.

The archive includes non-franchise exhibitions and three Cup finals. Exclude both from learning and scoring. Cup finals in the warehouse are ESPN IDs 401607495, 401734908 and 401809839. [NBA Cup rules](https://www.nba.com/news/nba-cup-frequently-asked-questions) and [championship history](https://cdn-uat.nba.com/news/history-emirates-nba-cup-winners-index) establish the tournament distinction.

The pregame candidate proxy is the latest team from an eligible played box within 60 calendar days. A named player without a later matched played row has unknown participation. Rebound conservation additionally uses the most recent qualifying prior-game roster on each side and the frozen unassigned bucket. The two latest prior rosters may overlap after a trade, so the existing allocation law excludes ambiguous player IDs from the named share. All date-order arms and controls are fixed development references. The count model families were developed using earlier 2023–25 archive work, so replaying these seasons does not establish untouched effectiveness.

## Variant inventory

| Family | Arms or blocker |
| --- | --- |
| Assists | Prior pool mixture, same-mean Poisson, workload Poisson |
| Rebounds | Standalone pool, same-mean Poisson, workload Poisson, conserved normalized pool, fixed 1.15 role-adjusted no-go reference |
| Points | Recent mean Poisson, paired mixture, matched-moment NB, crossed moment control where nonnegative exact moment matching is feasible |
| WS2 minutes M0/M1/M2, fixed dispersion, rejected blend | The full minute laws use residual and OT parameters fitted on 2023–24. The permitted 2013–16 initialization inputs are missing. The pinned old scores remain available as their original development evidence. |
| Appearance, rotation and expected exposure | Minutes and appearance are separate random quantities. A new availability-aware rotation candidate needs independently known pregame eligible player identities and explicit played/DNP labels, plus availability time. A prior appearance missing in the next box can signify trade, ineligibility, missing source, or DNP. It cannot supply the binary target. Existing WS2 already tests causal workload continuity on played rows. |
| Assist/rebound joint dependence | Parked after the shared-pool feasibility failure. The univariate scores cannot test a same-draw joint claim. |

The fixed count forecast freezes store null selection confidence. These products have no authentic as-of line, nominated side, or line-time record. Contract O/U/push, calibrated win probability, selection reliability and top-k are unavailable. There is no synthetic line comparison in this replay.

## Reproduce

Extract each `data/bayesian_warehouse/populations/nba/{assists,rebounds,points}/{2019..2026}.jsonl.gz` blob at the pinned source into a local root organized by stat and season. Use a new destination for every forecast invocation.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m research.nba_ws2.sequential_count_replay forecast ROOT assists /tmp/assists.frozen.gz
python -m research.nba_ws2.sequential_count_replay score ROOT assists /tmp/assists.frozen.gz
```

Use `--season 2019 --max-days 12` on the forecast for the cold-start pilot and `--season 2019` when scoring it. The forecast hash covers exact uncompressed JSONL. Each state hash covers the ordered eligible-update chain. The input hashes and date checkpoints permit deterministic recovery by replaying the source prefix to the checkpoint and comparing its state hash. No rolling state is exported into next-date production artifacts.

To materialize terminal rolling state separately from forecasts, run:

```bash
python -m research.nba_ws2.sequential_count_replay checkpoint ROOT assists /tmp/assists.frozen.gz --state-output /tmp/assists.state.gz
```

The snapshot stores bounded prior histories, team pools and roster proxies, latest-team assignments, the input manifest, and source keys for outcomes still under embargo. State and input files stay private. The shared prequential interface at `37f38279c2f66e1b1f068917c6825891e8b2dc4e` is pending full-law support for these arms. Their complete discrete laws have infinite support, including the matched-moment NB and the Poisson limits. A finite PMF interface would omit positive tail probability.

## Model cards
Machine-readable model cards and blocked reasons are in `SEQUENTIAL_MODEL_CARDS.json`.

## Covered schedule

After excluding the archived exhibitions and Cup championships, each stat snapshot contains the following franchise-game counts.

| Regular season | Games |
| --- | ---: |
| 2018–19 | 1,230 |
| 2019–20 | 1,059 |
| 2020–21 | 1,080 |
| 2021–22 | 1,230 |
| 2022–23 | 1,230 |
| 2023–24 | 1,230 |
| 2024–25 | 1,230 |
| 2025–26 | 1,230 |

These are reconstructed archive counts. The shared runner also requires an independently furnished Toronto schedule with event starts and complete desired season coverage. The played-population archive alone cannot provide that input. The NBA harness therefore preserves full distribution semantics and keeps this run explicitly separate from a native shared lock run.

## Completed run

Each stat froze 9,519 games across 1,287 source dates and scored against 202,123 played rows before model-specific eligibility. The three score files completed without source or numerical execution failures. Forecast streams and terminal snapshots were independently read back against their logged hashes. All three terminal states ended on 2026-04-12 with 15 embargoed games still pending. [Aggregate results and full hashes](SEQUENTIAL_RUN_RESULTS.json)

| Matched comparison | Played rows | CRPS, reference → challenger | Log loss, reference → challenger |
| --- | ---: | ---: | ---: |
| Assists, same-mean Poisson → prior pool | 185,439 | 0.96553 → 0.96243 | 1.84930 → 1.83820 |
| Rebounds, standalone pool → normalized pool | 163,750 | 1.45099 → 1.44485 | 2.34350 → 2.34858 |
| Rebounds, normalized pool → fixed role adjustment | 163,750 | 1.44485 → 1.45793 | 2.34858 → 2.36607 |
| Points, matched-moment NB → paired mixture | 185,439 | 3.50782 → 3.50510 | Structural infinities in both arms |

The assist mixture improves both measured proper scores versus its equal-mean control. Rebound normalization improves CRPS and worsens log loss on its matched cohort. The fixed rebound role multiplier worsens both. The points pairing CRPS difference is about 0.08% of NB CRPS, with structural infinite log loss in all points arms. These development results do not change model selection. No contract qualified for prospective-style confidence scoring.

The focused NBA regressions passed 25 tests, including same-slate outcome mutation, state reconstruction, the frozen forecast-only CLI, and conserved rebound share budgets.
