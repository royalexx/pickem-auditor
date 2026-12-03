# NBA Phase 7 normalized rebound allocation

Research design locked before the one development comparison. Keep the frozen univariate branch at `77bbc4a` and its feasibility audit at `822b0e5`. Forecast each franchise pairing as reconstructed from game/date/team/opponent identities. The candidate universe is the players listed as played in each team's latest eligible game on a strictly earlier date. Include a name only with five earlier played appearances on that team. Exclude a player listed by both sides to the residual. This is a reconstructed roster proxy, with target availability unknown.

Keep the frozen ten-component two-team Poisson pool and player shares. If the sum of named shares is greater than 0.95, scale all named shares proportionally to sum to 0.95. Otherwise preserve them. Assign every remaining probability to one explicit others/unassigned bucket. A draw samples exactly one pool count and allocates it by one multinomial. The selected named-player marginal Poisson mixture follows by thinning; named and unassigned credits total the sampled pool exactly. The residual accommodates unknown entrants and unresolved roles. This is a new law, without changes to published controls, native J, or other stats.

Use 2023–24 as history and date-ordered 2024–25 as development only. Produce the candidate universe and probabilities before joining target played outcomes. Score matched named played rows against the unchanged standalone marginal on exactly the same games and players. Preserve named players without a played row, target played rows missing from the prior roster, unmatched forecasts, and unavailable game pools as separate counts. The named prior-roster law makes no DNP inference and keeps assigned mass for unresolved names. Report paired count CRPS, log loss, zero calibration, 90% coverage and width, date-block uncertainty and per-player mean drift aggregated across all forecasts and matched rows. No comparable native original J outcomes have been established. No assists+rebounds score, model tuning, or promotion.

## One-shot development result

Protocol commit `ad8f670` preceded scoring. This replay uses the same two pinned played-rebounds archive blobs as the [frozen pool](PRIOR_REBOUND_POOL.md). The multinomial partitions a nonnegative integer pool into counts whose sum is that exact integer. For each component rate λ, player share p yields a Poisson(λp) marginal and mean p times the average component rate. This identifies the drift for each named forecast from its frozen share and permits deterministic marginal scoring. The executable checked one actual allocation draw per forecast game, with 200 additional deterministic fixture draws. All four focused rebound tests passed, including a target entrant and missing prior-roster name control.

```bash
python -m research.nba_ws2.normalized_rebound_pool /path/to/rebound/population
python -m unittest discover -s tests -p 'test_nba_ws2_*rebound_pool.py' -v
```

The replay covered 1,231 franchise games across 164 archive dates. It scaled 847 games and assigned an average 7.35% of the pool to others. It emitted 25,043 named forecasts, 3,686 without a corresponding played row. The 26,275 target played rows reconcile to 21,357 matched named rows, 4,874 outside that reconstructed universe and 44 non-franchise exclusions. Across all names, normalization changed 17,930 forecast means, with an average drift of −0.276 and a largest downward change of −3.691 rebounds. On the matched cohort, mean drift was −0.287 across all pairs, including the unchanged forecasts.

| Metric on the same 21,357 matched rows | Frozen pool | Conserved allocation |
| --- | ---: | ---: |
| Count CRPS | 1.45614 | 1.45039 |
| Log loss | 2.34895 | 2.35399 |
| Predicted zero (observed 8.16%) | 7.02% | 7.86% |
| Zero Brier | 0.06829 | 0.06837 |
| Predicted 12+ (observed 4.65%) | 4.53% | 3.55% |
| 12+ Brier | 0.03449 | 0.03446 |
| Central 90% coverage | 87.79% | 87.45% |
| Mean interval width | 6.70 | 6.46 |

Paired CRPS difference was −0.00575 with a descriptive date-block 95% interval [−0.01021, −0.00161]. The lower CRPS coexists with worse log loss, lower coverage and greater aggregate upper-tail underprediction. No native original J archive supplies a matched, scoreable comparison on this cohort, so no native performance inference is reported. See the [exact output](NORMALIZED_REBOUND_POOL_RESULTS.json).

Keep the published standalone marginal as the research comparator. Retain this allocation as a feasibility challenger only. The next model comparison should predeclare a role-aware allocation on genuinely frozen roster information and jointly test conservation, unmatched coverage and upper-tail loss. No joint assists-plus-rebounds run follows from these development results.
