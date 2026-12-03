# Presumed-QB weekly carries results

**Keep in shadow.** The [protocol](NFL_PRESUMED_QB_CARRIES_PROTOCOL.md) was locked at `6a2feb9`. The 2013–2015 calibration covered 149 Toronto-date slates, with 214 warmup team-games and 1,192 paired scores. Strength 72 won exact-count log loss at 2.04556 versus 2.04648 for 24 and 2.05072 for 8. It was committed at `86618231e1c74098d2c97f6f390109c2eb8d5e4e` before the decade replay.

| 4,682 identical presumed-QB outcomes | Recent-start Poisson | Continuity zero hurdle |
| --- | ---: | ---: |
| CRPS | 1.32683 | 1.30974 |
| Exact-count log loss | 2.24548 | 2.15952 |
| Signed bias, carries | +0.4450 | −0.2517 |
| Predicted zero rate | 8.93% | 23.44% |
| Zero Brier | 0.16087 | 0.16803 |
| Actual above p90 | 9.08% | 10.66% |
| Central 80% coverage | 77.57% | 89.34% |
| Central 80% width | 4.63 | 5.74 |

The observed zero rate was 19.41%. Across 175 week clusters, paired 95% intervals for hurdle-minus-control were [−0.04264, +0.00751] for CRPS and [−0.12248, −0.05215] for log loss. The hurdle predicted 44.21% zeros on 565 uncertain presumptions against 27.79% observed, and worsened uncertain CRPS from 1.40664 to 1.43314. Lower aggregate log loss did not resolve weak continuity-specific zero calibration.

The 532 test slates contained 5,278 scheduled team-games. Three lacked a presumed identity and 593 lacked sufficient starter history. All 4,682 issued forecasts settled. In 450, a different QB started, and those forecasts remained in the cohort. Thirty-nine of the 450 had positive offensive snaps for the presumed QB. The other 411 lacked verified snap evidence and were not labeled DNP. Exact weekly player counts supplied 4,242 outcomes. Independent same-team carry totals resolved the other 440 as zero without implying nonparticipation.

The endpoint is the source's official weekly `carries`, including scrambles and kneel-downs. No attempt subtype is inferred. The earlier 2025 depth-chart forecast and play-type decomposition remain independent. The current game starter, current snaps and team outcomes are not forecast features. [nflverse weekly-stat dictionary](https://github.com/nflverse/nflfastR/blob/master/data-raw/nfl_stats_variables.json)

## Model card and replay

| Arm | Opportunity and history | Opponent | Update and outcome |
| --- | --- | --- | --- |
| Recent-start Poisson | Presume the latest eligible prior team starter. Forecast from four to eight available historical player starts. | None | Refresh after the Toronto embargo. Score weekly carries for the original presumed player. |
| Continuity hurdle | Keep the recent-player positive count law. Estimate zero risk using stable/uncertain history and a league-pooled prior. | None | Update only from previously resolved presumptions, with seasonal group resets. Keep zero carries and starter changes on the original cohort. |

```bash
python -m scripts.nfl_presumed_qb_carries tune STATIC_NFLVERSE PRIVATE_TUNING_LOCKS
python -m scripts.nfl_presumed_qb_carries test STATIC_NFLVERSE PRIVATE_TEST_LOCKS \
  --selection PRIVATE_TUNING_LOCKS/selection.json
```

The [calibration selection](../validation/nfl_presumed_qb_carries_initial_selection.json) and [test report](../validation/nfl_presumed_qb_carries_tuned_replay.json) include per-week denominators, source hashes and forecast/state fingerprints. Both chains were read back. Evaluation chain tip `ae88bac023991edc4e238b19935e74c3f5cf5d14d05a6b12db69bf7a1cf29a6e`. Forty-four focused tests passed. Historical schedule possession and settlement availability are reconstructed. The decade had previously been seen. Selection confidence remains null.
