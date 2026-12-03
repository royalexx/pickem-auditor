# WR/TE signed receiving-yardage replay

**Retain as shadow evidence.** The [protocol](NFL_SIGNED_RECEIVING_YARDS_PROTOCOL.md) was locked at `8717d54`. The 2013–2015 calibration covered 149 Toronto-date slates, with 214 warmup team-games and 5,883 matched player-games. Strength 36 won mean CRPS at 16.0003 versus 16.0435 for 12 and 16.0140 for 72. The selection commit `4e921e1f36321dc63e2fc3536eb2989d07b62f41` preceded the 2016–2025 replay.

| On 22,631 matched played outcomes | Recent signed totals | Compounded marks |
| --- | ---: | ---: |
| Signed yard CRPS | 16.0577 | 15.1742 |
| Full exact-yard log loss | Infinite (3,393 zero-mass outcomes) | 4.3405 |
| Common-finite log loss (19,238 pairs) | 4.3138 | 4.0002 |
| Signed mean error (yards) | +0.114 | −2.991 |
| Predicted zero yards | 1.55% | 17.78% |
| Zero-yard Brier | .13930 | .10906 |
| Actual above p90 | 13.95% | 16.38% |
| Central 80% coverage | 75.64% | 76.35% |
| Central 80% width (yards) | 63.38 | 53.14 |

The observed zero-yard rate was 14.75%, with 113 negative-yard observations. Paired descriptive 95% intervals across 145 league-week clusters were [−0.9566, −0.8133] for challenger-minus-control CRPS and [−0.3358, −0.2920] for common-finite log loss. Gains against this particular control are clear, while yardage bias and upper-tail misses worsened. The frozen reception input underforecast catches by 0.284 per scored player-game. This experiment cannot separate its opportunity contribution from the signed efficiency approximation. A stronger comparison would need a recent-player control that preserves zero-yard mass and has sound predictive tail support.

Of 29,496 frozen reception candidates across 532 test slates and 5,278 team-games, 474 lacked efficiency history and 29,022 issued yard laws. Of those, 6,386 did not settle, five were excluded for zero catches with nonzero yards, and 22,631 scored. The broader weekly-source scan found six such accounting records. They were never treated as zero or identified as confirmed laterals. No raw source rows were published.

Calibration chain tip `83aa3b8400da9fdace38aa0f3826c2e30d8f92291dbdc5fedb8a1615b923bac2`. Evaluation chain tip `c5e89a7157fe54b5d2008064a149668a842179758409f3fd50959a7298867722`.

## Model card and reproduction

| Arm | Opportunity and history | Updates and outcome |
| --- | --- | --- |
| Recent signed totals | Last six qualifying player/team yard totals, spread by a fixed symmetric integer kernel. No opponent input. | Use only embargo-cleared games and score signed weekly receiving yards. This control smooths a donor zero across its kernel and does not specially preserve structural zero mass. |
| Compounded signed marks | Frozen reception count law, signed pseudo-marks from the last six player/team games and prior-only WR/TE role pooling. No opponent input. | Refresh player and role marks after embargo. Sum one signed integer mark per modeled catch. Within-game gains are approximated as independent and per-play yard data are unavailable in these weekly inputs. |

The [nflverse weekly-stat dictionary](https://github.com/nflverse/nflfastR/blob/master/data-raw/nfl_stats_variables.json) describes receiving yards credited on pass-play laterals and excludes lateral receptions from reception count. The weekly source cannot identify those plays individually. Zero catches with nonzero yards are counted as outside the modeled accounting branch, rather than converted to zero yards. Zero yards with a catch and negative yardage are eligible. Current receptions, targets and yards are scoring inputs only. The reception model remains frozen.

```bash
python -m scripts.nfl_signed_receiving_yards tune STATIC_NFLVERSE INITIAL_RECEPTION_LOCKS PRIVATE_TUNING_LOCKS
python -m scripts.nfl_signed_receiving_yards test STATIC_NFLVERSE EVALUATION_RECEPTION_LOCKS PRIVATE_TEST_LOCKS \
  --selection PRIVATE_TUNING_LOCKS/selection.json
```

The [calibration artifact](../validation/nfl_signed_yards_initial_selection.json) and [test artifact](../validation/nfl_signed_yards_tuned_replay.json) retain the source, code, state and forecast-chain hashes and daily coverage. Both lock chains were read back. Thirty-six focused tests passed. Selection confidence stays null. The availability clock is reconstructed and the test decade had been viewed. No historical offer or rank is implied.
