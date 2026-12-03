# NBA Phase 7 prior team assist pool

Fixed offline development comparison. Native S4/J #193 already owns three-point attempt/conversion and the native event engine models assists from field goals. The available season rows have played minutes and final stat counts. This study tests a distinct, light **univariate assists marginal** using prior observed-box team assist totals directly, without fitting or importing the native event engine.

Forecast the team's assist opportunity count by uniformly choosing one of its last five earlier observed-box totals as a Poisson intensity. Thin the resulting pool with the player's share from their last five earlier played games for the same team, using half-count smoothing toward one-half. A sampled player's made assists cannot exceed that sampled pool. Integrate out the pool analytically as an equal Poisson mixture. Compare with the existing Phase 1 last-five count-per-minute × median prior minutes Poisson formula on the identical matched rows. No claim of simultaneous player conservation or eligibility for a joint engine.

Use the 2023–24 archive as warm-up and roll forward through 2024–25, updating only after each calendar date. Require five prior appearances on the target team and five prior team totals. A team total is the sum of the observed played rows in a two-sided game with at least five player rows per team. The archive lacks authentic intraday release clocks and verified complete eligible rosters. Only historical date-order played-conditional evidence is claimed. Target counts are outcomes only, and target workload is unused by forecasting. Keep all unavailable totals and insufficient histories in the denominator. Compare paired CRPS, log loss (report structural infinities distinctly), zero Brier and zero frequency, central 90% interval coverage and width, and descriptive date/game block CRPS intervals. This archive may have been used by earlier research and is treated as development.

## Development result

Both seasons come from archive commit `97a8bb566826afe5a3e5a7b8c632043d8a1dca24`, under `data/bayesian_warehouse/populations/nba/assists/`. Preserve the exact `2024.jsonl.gz` and `2025.jsonl.gz` inputs in a local directory. The executable pins their SHA-256 values. The design was committed at `9bc1fcb` before scoring.

```bash
python -m research.nba_ws2.prior_assist_pool /path/to/assist/population
python -m unittest discover -s tests -p 'test_nba_ws2_prior_assist_pool.py' -v
```

The paired cohort contains 24,710 played appearances, 1,231 games and 164 dates. Of 26,275 target played rows, 1,521 lacked sufficient prior histories and 44 were outside franchise games. No split uses outcomes from the target date for training or history.

| Metric | Existing recent-rate Poisson formula | Prior team assist pool |
| --- | ---: | ---: |
| Count CRPS | 1.00170 | 0.98951 |
| Log loss on 24,536 identical finite pairs | 1.89511 | 1.85545 |
| Structural infinite log-loss rows | 174 | 0 |
| Predicted zero (observed 22.87%) | 24.41% | 22.05% |
| Zero Brier | 0.15289 | 0.14846 |
| Central 90% coverage | 90.31% | 92.23% |
| Mean interval width (assists) | 4.55 | 4.89 |

Paired CRPS difference was −0.01218 with descriptive 95% date-block interval [−0.01524, −0.00918] and game-block interval [−0.01468, −0.00966]. Full-population log loss for the baseline is infinite. The challenger has full-cohort log loss 1.87115. The two synthetic checks passed and confirm equivalent conditional thinning, credit bounds, structural zeros and same-date isolation. See the [exact results](PRIOR_ASSIST_POOL_RESULTS.json).

Keep the challenger for independent research comparison. A predeclared same-mean Poisson ablation on future data can distinguish the contribution of the team/share mean from the extra mixture dispersion. The current development comparison cannot separate those effects and does not establish untouched benefit, native joint superiority or team allocation feasibility across several players.
