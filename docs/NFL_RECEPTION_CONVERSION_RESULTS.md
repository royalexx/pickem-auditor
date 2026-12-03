# NFL WR/TE reception conversion results

**Keep in shadow.** The [protocol](NFL_RECEPTION_CONVERSION_PROTOCOL.md) was locked at `3d09024`. In the 2013–2015 calibration, all three strengths scored the same 5,935 rows across 149 Toronto-date slates, with 214 warmup team-games. Strength 24 won CRPS at 1.04988, versus 1.05434 for 8 and 1.05085 for 64. Selection commit `64567c504b7bb36117beea08a7d630a03e66fb4b` preceded the decade replay.

| 2016–2025 matched observed-played outcomes | Recent-player Poisson | Conditional conversion |
| --- | ---: | ---: |
| CRPS | 1.05567 | 1.04202 |
| Exact-count log loss | 1.97127 | 1.96560 |
| Signed bias (receptions) | +0.11079 | −0.28374 |
| Predicted zero rate | 15.37% | 18.43% |
| Zero Brier | 0.10776 | 0.10871 |
| Actual above p90 | 9.33% | 12.31% |
| Central 80% coverage | 84.31% | 84.19% |
| Central 80% width (receptions) | 4.10 | 3.91 |
| Infinite log loss | 0 | 0 |

The retrospective test covered 532 slates and 5,278 regular-season team-games. Both models issued for the same 29,496 player-games. Of these, 22,878 settled, including 3,427 explicit zero-catch games (14.98%). The other 6,618 lacked a qualifying outcome. A further 11,215 observed-played player-games were outside the pregame cohort. The artifact retains daily denominators and source reconciliation failures.

The week-cluster 95% paired intervals (145 league weeks, 1,000 replicates) for conversion minus control were [−0.01914, −0.00862] for CRPS and [−0.01186, −0.00006] for log loss. The p90 exceedance increase was 2.98 percentage points [2.67, 3.26]. The unchanged target law forecast about 3.95 targets against 4.48 observed on the scored cohort, a deficit of 0.53 targets per player-game. Reception conversion can only allocate catches within those forecast opportunities. Current game targets contributed only to postgame diagnosis. This comparison does not identify how much of the reception error comes from target opportunity versus conversion. Modestly better proper scores alongside worsened zero calibration, signed bias and upper-tail behavior are insufficient for promotion.

Tuning chain tip `31e6b85d596272917a62913acba1c3046d8aa87c10c4e7ddb4a5f45e03dbff2c`. Test chain tip `cc206e563bcc53aa4f41a328e1af0ff4fae5f43b976d5c09f60ea31515750c0d`.

## Model cards and reproducibility

| Model | Opportunity and history | Opponent | Updates and outcomes |
| --- | --- | --- | --- |
| Recent-player Poisson | Mean prior receptions plus half a catch of total smoothing, using the same qualifying played history as conversion | No opponent input | Rebuild on eligible earlier-week team history after the availability embargo. Score actual observed-played catches. |
| Conditional conversion | Draw from the frozen reconciled player target law, then use a beta-binomial with player catch/target history and a fixed role-centered prior | No opponent input | Update on eligible completed games only. Catches are bounded by the sampled target count for every scenario. No route, depth-chart or game-day participation input. |

The older joint opportunity models at `81275bd` already simulate catches conditional on targets. This experiment uses a different direct target-pool law and explicit WR/TE-centered prior, analytic count marginal, and three-season pretest calibration. It does not claim to validate the full route/target/catch pipeline.

```bash
python -m scripts.nfl_reception_conversion tune STATIC_NFLVERSE PRIVATE_CALIBRATION_LOCKS
python -m scripts.nfl_reception_conversion test STATIC_NFLVERSE PRIVATE_TEST_LOCKS \
  --selection PRIVATE_CALIBRATION_LOCKS/selection.json
```

The [selection](../validation/nfl_reception_conversion_initial_selection.json) and [replay](../validation/nfl_reception_conversion_tuned_replay.json) artifacts include source and code hashes, daily coverage and forecast and state hashes. Both lock chains were read back. Thirty-one focused tests passed, including conditional support and a forecast whose current/future record was unavailable to the forecast code. The decade was previously viewed and the Toronto availability embargo is a reconstruction. The estimand is observed-played receptions, and historical contract selection confidence remains unrated without authentic as-of lines and sides.
