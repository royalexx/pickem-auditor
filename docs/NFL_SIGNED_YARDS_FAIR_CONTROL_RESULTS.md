# Signed receiving yards against a moment-matched benchmark

The frozen compound law beat the full-support benchmark on both proper scores, while the shared mean was still 2.99 yards too low. Keep the compounded law in shadow. The [protocol](NFL_SIGNED_YARDS_FAIR_CONTROL_PROTOCOL.md) was committed at `acdc73b` before opening the outcomes. The original bounded empirical control remains as documented in the [prior study](NFL_SIGNED_RECEIVING_YARDS_RESULTS.md), including its 3,393 zero-mass outcomes. Neither the reception law nor the yardage challenger was retuned or regenerated.

| 22,631 matched observed-played outcomes | Moment-matched geometric | Frozen compounded marks |
| --- | ---: | ---: |
| Signed yard CRPS | 15.6071 | 15.1742 |
| Full and common-finite log loss | 4.7531 | 4.3405 |
| Infinite log loss count | 0 | 0 |
| Mean error (yards) | −2.991 | −2.991 |
| Predicted zero rate | 0.89% | 17.78% |
| Zero Brier | .14209 | .10906 |
| Actual above p90 | 19.38% | 16.38% |
| Central 80% coverage | 71.09% | 76.35% |
| Central 80% width (yards) | 48.67 | 53.14 |

Across 145 week clusters, the descriptive paired 95% intervals for compounded-minus-matched were [−0.458, −0.410] for CRPS, [−0.432, −0.394] for log loss, and [−3.22, −2.76] percentage points for p90 exceedance. Both predictive laws missed the upper tail more often than the nominal 10%. The compound law improved zero prediction against this reference, with 14.75% observed zeros, although it still put too much probability at zero. It also widened the central interval by 4.47 yards. This supports the compound distribution's shape over this particular symmetric smooth family. It does not resolve the opportunity mean error.

All 29,022 issued native forecasts on 532 Toronto dates had matchable variance. The original cohort was reproduced exactly, including 6,386 unmatched outcomes and five issued zero-catch/nonzero-yard rows excluded from scoring. There were 113 scored negative yard totals and 3,337 observed zeros. The common-finite cohort equals the full cohort.

## Model card and replay

| Arm | Opportunity and history | Shape and outcome |
| --- | --- | --- |
| Frozen compounded marks | Saved reception law and prior signed player/role efficiency. No opponent input. | One signed mark per modeled catch. Zero modeled catches yield exactly zero yards. |
| Moment-matched control | Same pregame mean and variance as compounded marks, calculated from the saved count and mark laws. No fitted parameters. | Signed two-sided geometric with a fractional-mean Bernoulli shift. Every integer has positive probability and there is no dedicated structural-zero state. |

```bash
python -m scripts.nfl_signed_yards_fair_control freeze SAVED_YARDS_LOCKS PRIVATE_CONTROL_LOCKS
python -m scripts.nfl_signed_yards_fair_control score SAVED_YARDS_LOCKS PRIVATE_CONTROL_LOCKS --sources STATIC_NFLVERSE
```

The [result](../validation/nfl_signed_yards_fair_control.json) retains daily denominators, source hashes and confidence abstention. The benchmark forecast chain tip is `f81a9ba1cd2ce56a299391842031e9b81bf07e1a56e2e31dc8717b97d02a6791`. All benchmark parameters were persisted before reading outcomes, and both source and benchmark chain tips were checked. Thirty-nine focused tests passed. The test decade had been viewed and the previous availability clock was reconstructed. No benchmark parameters were selected on labels. This compares distributional shape given shared opportunity and efficiency moments and does not establish the isolated contribution of reception conditioning.
