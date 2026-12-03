# NHL blocks with the frozen TOI law

| Part | Rule |
| --- | --- |
| Opportunity | Blocks conditional on a played skater with an explicit official count. The reference uses median workload. The challenger averages the count law over pregame workload scenarios. |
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
python -m pytest -q tests/test_nhl_blocks_toi_transfer.py
```

Use the early and prior archives of the previous replay and the
local forecast files from the frozen [TOI experiment](../nhl_skater_toi/README.md).
The previous blocks reference stays untouched. [Design](DESIGN.md)
