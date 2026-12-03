# NHL blocks with the frozen TOI law

| Part | Rule |
| --- | --- |
| Opportunity | Blocks conditional on a played skater with an explicit official count. The reference uses median workload. The challenger averages the count law over pregame workload scenarios, using the same rate posterior for each scenario. |
| History | Same frozen prior player history, role, peer rate and rate posterior in all arms. The TOI distribution uses the existing recent-player/25%-peer mixture. |
| Opponent | Preserve original pregame team-block and opponent-pressure multipliers. Apply both equally to every workload scenario. |
| Control | Include a deterministic plug-in at the same mean TOI as the exposure mixture. This separates the mean replacement from the effect of mixing exposure at that mean, including higher moments. |
| Updates | Same reconstructed Toronto date and two-calendar-date embargo as both source engines. No target workload or roster enters the model. |
| Trade-off | A 16-cell quantile approximation retains complete negative-binomial count support and the exact workload mean. Its retained workload variance is reported. |

There is no new fit. The model is restricted to games, teams and
players that exist in both source forecasts. The exact earlier
appearance stream is shared across SOG-based TOI and blocks. The
TOI reconstruction must reproduce the recent seconds and off-player
histogram digest in the standalone forecast. Each day writes all
three count laws before joining played results. The comparison is
retrospective and uses the previously viewed 2016–25 decade.

```sh
python -m research.nhl_blocks_toi_transfer.replay "$ASSETS" "$PRIOR_ARCHIVE" "$TOI_LOCKS" "$OUTPUT"
python -m research.nhl_blocks_toi_transfer.calibration "$ASSETS" "$PRIOR_ARCHIVE" "$OUTPUT"
python -m pytest -q tests/test_nhl_blocks_toi_transfer.py
```

Use the early and prior archives of the previous replay and the
local forecast files from the frozen [TOI experiment](../nhl_skater_toi/README.md).
The previous blocks reference stays untouched. [Design](DESIGN.md)

## Result

All 466,607 frozen blocks forecasts matched a frozen TOI forecast.
The arms scored the same 388,439 explicit played results across
11,404 games and 1,587 dates. The other 78,168 forecasts lacked a
matching played result. Ordinal score horizons and both models' prior
eligibility were unchanged.

| Arm | Mean CRPS | Mean log loss | P(0) | P(3+) |
| --- | ---: | ---: | ---: | ---: |
| Frozen median TOI | 0.459196 | 1.138316 | 51.90% | 7.99% |
| Frozen TOI mean | 0.458975 | 1.137887 | 51.88% | 7.95% |
| Scenario TOI mixture | 0.458870 | 1.137499 | 52.13% | 8.03% |
| Observed | | | 51.26% | 7.63% |

The mean-only plug-in improved CRPS by 0.000221 (paired date 95%
interval [−0.000280, −0.000160]) and log loss by 0.000429.
Mixing workload at that same mean supplied a further CRPS
improvement of 0.000104 (interval [−0.000118, −0.000091]) and a
log-loss improvement of 0.000388 (interval [−0.000440, −0.000337]).
The scenario quadrature retained 94.58% of aggregate pregame TOI
variance. The remaining effect reflects the mixed law, including
higher exposure moments.

The scenario mixture worsened aggregate overprediction at both
thresholds. The mean-only arm slightly improved both calibration
errors relative to the median. Keep the frozen median as the active
research reference. Preserve the mean-only arm as the simpler
challenger and the mixture as evidence of a score/calibration
trade-off on the exposed decade.

All 1,704 daily forecast hashes verified. The frozen median arm
reproduced its previous scores and denominators. 17 targeted tests
passed. The replay used no fitting or market inputs.
[Proper scores and exclusions](test_result.json) ·
[Calibration errors and date intervals](calibration_result.json) ·
[Forecast hashes](lock_manifest.json)
