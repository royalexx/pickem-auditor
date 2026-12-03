# NBA assists shape contrast

Locked before this contrast. Preserve both laws and date-ordered cohort from 51d7427. For each matched appearance add a complete Poisson with rate equal to the arithmetic mean of that row's five assist-pool component rates. The difference between the pool and same-mean Poisson measures the effect of mixing at identical expectation. The difference between same-mean and recent-rate Poisson measures the changed mean within the same family.

Run one descriptive contrast on the previously viewed 2024–25 archive. No demonstrably unused chronological cohort has been established. Retain all attempted and excluded rows. Primary metric is paired count CRPS, with 2,000 paired archive-date block draws at seed 20261203 and game-block sensitivity. Secondary metrics are log loss with explicit infinities and common-finite comparisons, predicted/observed frequencies and Brier for zero and at least eight assists, and inclusive central 90% coverage and width.

For any untouched evaluation, lock all three laws, metrics, and a complete new cohort with original dated pregame features before labels are disclosed. A favorable shape result requires the upper date-block 95% bound for pool minus same-mean Poisson CRPS below zero, with zero and eight-plus Brier each degrading by no more than 0.002, coverage moving toward 90% or deviating by no more than one extra percentage point, and width increasing by no more than 0.25 assists. No interim looks, weight selection or automatic promotion.

## Development result

Protocol commit `bac2d54` preceded the comparison. The same executable and pinned inputs described in [the original replay](PRIOR_ASSIST_POOL.md) reproduce the new report. Three tests passed, including the control's exact per-row mean, positive-rate full support, and equality to the pool when component rates coincide. The cohort and all previously published metrics reproduced exactly. The 26,275 target played rows reconcile to 24,710 pairs (1,231 games, 164 dates), 1,521 insufficient prior histories and 44 non-franchise rows.

| Metric | Recent-rate Poisson | Same-mean Poisson | Assist pool |
| --- | ---: | ---: | ---: |
| Count CRPS | 1.00170 | 0.99295 | 0.98951 |
| Full log loss | Infinite (174 rows) | 1.88328 | 1.87115 |
| Common finite log loss (24,536 rows) | 1.89511 | 1.86755 | 1.85545 |
| Predicted zero (observed 22.87%) | 24.41% | 21.58% | 22.05% |
| Zero Brier | 0.15289 | 0.14878 | 0.14846 |
| Predicted eight-plus (observed 5.80%) | 6.06% | 6.04% | 6.24% |
| Eight-plus Brier | 0.04188 | 0.04175 | 0.04156 |
| Central 90% coverage | 90.31% | 91.42% | 92.23% |
| Mean interval width | 4.55 | 4.69 | 4.89 |

The changed mean accounts for −0.00875 CRPS versus the recent-rate Poisson (95% date-block interval [−0.01178, −0.00578]). Mixing at the same mean adds −0.00343 (date-block [−0.00391, −0.00298], game-block [−0.00386, −0.00299]). Pool shape also lowers log loss and event Brier compared with the same-mean control. It overpredicts the aggregate upper-tail frequency more and widens an already conservative central interval. Preserve both controls and the fixed mixture for the next independent evaluation. This decomposition is descriptive and establishes no untouched gain. [Exact results](ASSIST_POOL_SHAPE_RESULTS.json)
