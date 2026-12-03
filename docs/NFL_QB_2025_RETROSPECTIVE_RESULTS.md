# 2025 NFL presumed-starter pass attempts

[Protocol locked before scoring](NFL_QB_2025_RETROSPECTIVE_PROTOCOL.md) at `1d08785a27c01e351cb7b1d3686177cc318ed06f`. Evaluation uses historical public data and a prior-only presumed starter. No target-game coaching, snap or starter evidence entered forecasts. The estimand is the presumed player's final attempt count, including zero if that player does not take the role. The challenger and control retain the same distributions as the original confirmed-starter experiment.

| Metric | Frozen QB control | Team-history mixture | Paired delta |
| --- | ---: | ---: | ---: |
| CRPS | 7.5034 | 7.2324 | −0.2710 |
| Count log loss | 5.5800 | 5.2633 | −0.3167 |
| Mean forecast minus actual | +4.5539 | +4.5464 | −0.0075 |
| Central 80% interval coverage | 73.09% | 75.11% | +2.02 pp |
| Expected zero counts | 0.0796 | 0.0532 | −0.0264 |
| Zero Brier | 0.11649 | 0.11653 | +0.00004 |

All 544 scheduled team-games remained in the ledger. Both models scored 446, and 98 lacked the required frozen player history. Descriptive 95% week-cluster intervals were [−0.3833, −0.1534] for paired CRPS, [−0.4640, −0.1872] for log loss, and [−0.0709, +0.0552] for signed bias. The challenger lost on CRPS in weeks 2, 5 and 11. Complete weekly sample sizes, metrics, calibration, and subgroup tables are in the [compact report](../validation/nfl_qb_2025_retrospective.json).

**Zero calibration is the largest problem.** There were 52 scored zeros (11.66%). Mean count log loss on those rows was 19.95 for the control and 17.81 for the mixture. There were 73 schedule-labelled nonstarts, 51 paired. The mixture overpredicted these by 30.93 attempts on average. Among 395 paired schedule-labelled starts the CRPS delta was −0.183 and log-loss delta −0.054. The ledger retained seven coach changes (five paired) and eleven short-appearance proxies (eight paired). No injury or early-exit cause was inferred from snap share.

The snap join was unmatched for 69 team-games (50 paired). This cannot establish who did not play. All 50 scored zeros with unmatched snaps remain visible. Four were schedule-labelled starters despite zero reconciled attempts and no matched snap row, including Carolina in Week 8, Washington in Week 8 and the Jets in Weeks 11 and 17. These are cross-source discrepancies and remain in the locked scores. The schedule dictionary defines its QB IDs as starters, but those cases make the starts-only subgroup provisional. Two scored nonstarting QBs with positive recorded offensive snaps had zero pass attempts. No explicit zero-offensive-snap rows were observed in the paired records.

## Reproduce

Download the seven CSVs from the [nflverse static releases](https://github.com/nflverse/nflverse-data/releases). Use `schedules/games.csv`, `players/players.csv`, `snap_counts/snap_counts_2025.csv`, `stats_player/stats_player_week_{2023,2024,2025}.csv`, and `stats_team/stats_team_week_2025.csv`. The compact report records every input byte hash. The [schedule dictionary](https://nflreadr.nflverse.com/articles/dictionary_schedules.html) defines kickoff time in Eastern and the game QB identifiers.

```bash
python -m scripts.nfl_qb_retrospective_2025 /path/to/seven-csvs --compact > /tmp/nfl-qb-2025.json
python -m pytest -q tests/test_nfl_qb_retrospective_2025.py tests/test_nfl_qb_starter_volume.py tests/test_phase15_qb_archive_bridge.py tests/test_phase15_diagnostics.py
```

Omit `--compact` to reproduce the 544-row ledger. The CLI produced byte-identical compact reports on repeat, SHA-256 `638b59b02767baad5f23b40beb929cab4ecbb5722f582a879234c662febdf975`. All 31 focused tests passed. Static releases do not prove historical publication clocks. The next forecasting comparison should isolate a pregame participation or replacement risk layer, lock it before the next evaluation slice, and measure zero calibration alongside conditional volume. This report provides no blind holdout or promotion evidence.
