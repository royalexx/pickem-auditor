# Tackle shape, saved opportunity means and source exclusions

**Most of the CRPS difference appears in the forecast mean.** On the same 50,871 saved observed-defense forecasts, swapping just the count law from Poisson to the native alpha-8 negative binomial improved CRPS by .00201. The gap to the old NB incumbent was .02205. These are two descriptive comparisons on fixed predictions. They do not establish a causal or missingness-adjusted result.

| Held-fixed test cohort | Snap-share NB | Poisson at snap-share mean | Incumbent NB |
| --- | ---: | ---: | ---: |
| CRPS | 1.04624 | 1.04825 | 1.06829 |
| Full log loss | 1.97468 | 1.98394 | Infinite (two impossible counts) |
| Common-finite log loss (50,869) | 1.97471 | 1.98397 | 2.00175 |
| Signed mean error | −.08048 | −.08048 | −.05668 |
| Forecast zero rate | 9.90% | 7.17% | 11.81% |
| Zero Brier | .04386 | .04121 | .05026 |
| Actual above p90 | 6.87% | 9.14% | 7.64% |
| Central 80% coverage | 91.28% | 87.02% | 90.10% |
| Central 80% width | 5.07 | 4.32 | 5.04 |

The observed zero rate was 4.19%. Across 175 paired league-week clusters, snap-share NB minus matched Poisson CRPS was [−.00276, −.00120] and common-finite log loss was [−.01186, −.00688] at the descriptive 95% level. The wider NB law improved aggregate proper scores but was less well calibrated at zero and farther from nominal coverage. Snap-share NB minus incumbent CRPS was [−.02464, −.01955]. Keep the frozen candidate in research.

| Forecast team plays before kickoff | Issued | Scored | Snap-share NB CRPS | Matched Poisson CRPS |
| --- | ---: | ---: | ---: | ---: |
| Below 60 | 9,611 | 6,215 | 1.04824 | 1.04755 |
| 60 to below 70 | 69,374 | 44,375 | 1.04571 | 1.04804 |
| 70 or more | 486 | 281 | 1.08655 | 1.09617 |

Defensive linemen favored the matched Poisson on CRPS (.85591 vs .86132), while the paired defensive-back and linebacker strata favored the NB. These are prior-role and projected-team-volume strata. The saved forecasts do not store individual predicted snaps, so there is no individual forecast exposure split. Current snaps were used only to enforce the original outcome scope and characterize exclusions.

## Independently counted source exclusions

Across 2013–2025, the 22,915 snap/PBP conflicts were 20.35% of the 112,591 rows eligible before the PBP snap bound. Recorded defensive backs accounted for 16,118 of 42,521 (37.91%), linebackers 6,253 of 31,280 (19.99%), and defensive linemen 544 of 38,790 (1.40%). Across 416 team-seasons with at least 100 pre-bound rows, rates ranged from 3.31% (2025 LA Rams) to 35.57% (2013 Kansas City). Differences describe source compatibility. They do not identify the cause. The forecast analysis preserves the original exclusions and all 28,600 unmatched issued forecasts.

## Reproduction

```bash
PYTHONPATH=scripts:. python -m scripts.nfl_defense_matched_mean \
  STATIC_WEEKLY STATIC_PBP SAVED_NATIVE_TEST_LOCKS PRIVATE_REPORT.json
```

The [protocol](NFL_DEFENSE_MATCHED_MEAN_PROTOCOL.md) was locked at `da1f18b`. The [machine-readable result](../validation/nfl_defense_matched_mean.json) includes exact position and team-season source rows, frozen archive hashes and both paired contrast families. The prior incumbent and snap-share score values were reproduced. Benchmark output SHA-256 `db4a7c942b6806cb837f0a78cb780757d893fc14e4d80c3172887ef8b6146fb5`. Thirty-four tests passed. Official confidence stays null. No tuning, model refit, new data acquisition or forecast regeneration took place.
