# NBA Phase 7 points pairing attribution

Locked before scoring. Preserve the frozen points baseline and paired law at 93c10be. Break the pairing by crossing all five earlier minute exposures with all five earlier scoring efficiencies with equal weights. Use the same half-shrinkage toward the pooled points-per-minute rate. Match the paired law's exact predictive mean and variance by centering the crossed component rates, scaling by the ratio of the paired and crossed rate standard deviations, and adding back the paired mean. A zero-variance target is its constant Poisson limit. If affine matching requires negative rates or cannot generate the target variance from a constant crossed law, record the row as infeasible for the direct shape comparison. Report raw crossed moment differences, size of the affine correction and infeasible denominators.

As an explicit shape control on the full original matched cohort, use a negative binomial with mean equal to the paired mean and variance equal to paired mean plus paired rate variance. Use the exact Poisson limit at zero rate variance. No fitting to outcomes. This control separates the value of this empirical mixture shape from its first two moments. The affine crossed control compares higher-order shape after preserving those moments. Its transform changes component rates, so the result does not isolate a causal effect of preserving the original pairing.

Run one development comparison on the previously scored chronological 2024–25 cohort if no demonstrably unused later cohort can be established. Keep prior-only inputs, original played eligibility and all coverage denominators. For each comparison use identical eligible pairs; report CRPS with paired date-block intervals, log loss including structural infinities, zero and 25+ Brier and calibration, and central 90% interval coverage and width. Pairing earns further complexity only if it shows a clear predictive gain versus both matched-moment controls without unacceptable calibration or coverage tradeoffs on independently untouched data. Development results can rank further work, not promote a model.

## One-shot development result

Protocol commit `1364390` preceded scoring. Existing later-season population archives do not establish an untouched points cohort; the repository describes later validation as conditional on documented coverage, and no unused cohort registry was identified. This run used the two pinned blobs from [the frozen points comparison](PAIRED_POINTS.md). Its full paired metrics reproduced the prior frozen points result. Five focused tests passed, covering date-order separation, exact matched moments, failing closed on negative affine rates, and Poisson limits.

```bash
python -m research.nba_ws2.points_pairing_attribution /path/to/points/population
python -m unittest discover -s tests -p 'test_nba_ws2_*points*.py' -v
```

Of 26,275 target played rows, 24,710 matched (1,231 games and 164 dates), 1,521 lacked prior history and 44 were non-franchise. The direct crossed projection was infeasible for 267 pairs, which remain in the full paired/NB comparison. Unadjusted crossing changed mean by 0.211 points and predictive variance by 4.453 points² on average in absolute value. The affine adjustment eliminated both moment differences on its feasible rows. The NB shape is mean² / rate variance, with probability mean / (mean + rate variance), ensuring predictive variance equals the paired Poisson mixture's mean plus component-rate variance.

| Comparison | Paired / control CRPS | Paired − control date-block 95% interval | Paired / control finite log loss | Paired / control 90% coverage and width |
| --- | --- | --- | --- | --- |
| Crossed, 24,443 pairs | 3.55564 / 3.55642 | [−0.00181, +0.00035] | 3.39939 / 3.36864 | 78.70% / 78.47%; 14.17 / 14.22 |
| NB, 24,710 pairs | 3.54264 / 3.54475 | [−0.00370, −0.00042] | 3.39190 / 3.32790 | 78.80% / 78.40%; 14.13 / 14.09 |

Each comparison retained 53 structural infinities for both laws. Paired forecasts had the better zero Brier against both controls. Both controls had slightly better 25+ Brier. Predicted zeros on the full cohort were 6.27% for paired and 5.60% for NB versus 10.48% observed. Predicted 25+ was 8.08% and 8.07% versus 8.56% observed. [Exact score and calibration results](POINTS_PAIRING_ATTRIBUTION_RESULTS.json)

**Pairing does not earn added complexity on this evidence.** Most of the earlier advantage over the simple Poisson is reproduced by matching dispersion. The residual CRPS improvement is small and both matched-moment controls have better finite log loss here. Retain the frozen paired candidate and advance the simpler matched-moment NB as a comparison arm on a properly untouched cohort. No tuning or additional scoring on these viewed rows is warranted.
