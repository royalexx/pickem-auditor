# NBA Phase 7 prior two-team rebound pool

Locked offline development comparison. The later 2025–26 assists file exists in the existing population archive, but neither its presence nor repository experiment notes establish an untouched cohort. The frozen assists report was left intact. Native NBA J at #193 already allocates offensive/defensive rebound events from shot misses. This benchmark tests a simpler, distinct full-game univariate marginal using only prior observed rebound credits from both teams. It makes no claim about shot-miss accounting or simultaneous player allocation.

Warm up on 2023–24 and score 2024–25 conditional on play, updating only after each archive date. Require five prior same-team appearances and five prior eligible game totals for each of the two teams. A total uses the combined credited rebounds of both franchise teams, with at least five played rows each. Forecast the game pool as an equally weighted Poisson mixture with intensities from each team's last five such totals (ten components, shared by both sides). For each player, thin the sampled game pool by their prior five-game share of combined credited rebounds, with half-count smoothing. The individual draw cannot exceed the sampled game pool. Compare with the existing recent-rate Poisson formula and a complete, same-mean Poisson control.

Fix paired CRPS and date/game-block intervals, full and common finite log loss, zero and at least twelve rebound calibration/Brier, and central 90% coverage/width. Count every target played row or exclusion. Neither target minutes, rebound totals nor same-date labels form predictors. Calendar ordering is a retrospective proxy without authenticated historical publication clocks. Treat results as development and do not tune or promote.

## Development result

Protocol commit `3947268` preceded scoring. Inputs were the existing `2024.jsonl.gz` and `2025.jsonl.gz` blobs under `data/bayesian_warehouse/populations/nba/rebounds/` at `97a8bb566826afe5a3e5a7b8c632043d8a1dca24`. No live source was queried. The CLI pins both file digests.

```bash
python -m research.nba_ws2.prior_rebound_pool /path/to/rebound/population
python -m unittest discover -s tests -p 'test_nba_ws2_prior*pool.py' -v
```

Of 26,275 target played rows, 24,710 were paired (1,231 games and 164 dates), 1,521 lacked earlier eligible histories and 44 were non-franchise rows. The two archives had no game sides omitted from prior pools by the five-player threshold.

| Metric | Recent-rate Poisson | Same-mean Poisson | Rebound pool |
| --- | ---: | ---: | ---: |
| Count CRPS | 1.45855 | 1.43707 | 1.43341 |
| Common finite log loss (24,660 rows) | 2.38309 | 2.33519 | 2.32288 |
| Infinite log-loss rows | 50 | 0 | 0 |
| Predicted zero (observed 10.30%) | 10.28% | 8.40% | 8.54% |
| Zero Brier | 0.08373 | 0.08150 | 0.08142 |
| Predicted 12+ (observed 4.38%) | 4.27% | 4.16% | 4.27% |
| 12+ Brier | 0.03346 | 0.03276 | 0.03266 |
| Central 90% coverage | 85.90% | 87.02% | 87.74% |
| Mean interval width | 6.23 | 6.36 | 6.52 |

Pool minus recent-rate CRPS was −0.02515 (95% date-block [−0.03014, −0.02061], game-block [−0.02935, −0.02104]). At the same mean, shape contributed −0.00366 (date-block [−0.00393, −0.00341], game-block [−0.00392, −0.00340]). Lower zero Brier accompanies worse aggregate zero calibration than recent-rate Poisson. Coverage improved and still falls short of 90%. See the [exact results](PRIOR_REBOUND_POOL_RESULTS.json).

Both rebound fixture tests and the three existing assists fixture tests passed. They exercise two-sided pools, cutoff isolation and the upper-tail threshold. No assist archive scoring was run. Keep the rebound pool as a research challenger with both fixed controls. An untouched comparison with an original pregame history is required before claiming a predictive gain beyond development.
