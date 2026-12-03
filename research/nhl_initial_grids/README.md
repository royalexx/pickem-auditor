# NHL blocks, hits and goalie initial grids

## Model cards

| Family | Opportunity and history | Opponent | Outcome and trade-off |
| --- | --- | --- | --- |
| Blocks | Frozen prior team/role counts and TOI, pooled rates and team volume | Mixture of former opponent-neutral and full laws | Played blocks. Can reduce an opponent adjustment without changing exposure, role or dispersion rules. |
| Hits | Frozen position-count history and prior-TOI laws | No opponent or arena effect | Played hits. The earlier TOI variant remains a labeled no-go endpoint. Weighting can reduce its influence. |
| Goalie | Frozen starter history and prior team SOG | Mixture of prior-history and matchup joint laws | Shots faced and saves conditional on starting. The joint mixture preserves saves ≤ shots and does not estimate starting probability. |

All families update under the same Toronto day embargo from explicit
earlier played games, with season resets and fixed pre-period choices.
The forecast locks are compact overlays on already persisted native laws.
They bind the exact two input forecasts and fixed chosen weights before
any matching or scoring for that date. Absolute calibration errors are
predicted-minus-observed, with game/date bootstrap intervals. Paired
score deltas use the weight-zero endpoint.

## Run

Start from the exact 41e69f8 pin, asset directories, early/late skater
replays and ten-year goalie replay. Produce the missing three prior
goalie forecast sets with the same `goalies.exercise(assets, early,
work / "goalie-initial" / str(season), season)` for season labels
2013, 2014 and 2015. The goalie asset reader requires pyreadr.

```sh
python -m research.nhl_initial_grids.run fit "$ASSETS" "$PRIOR_ARCHIVE" "$WORK" "$SELECTION"
python -m research.nhl_initial_grids.run evaluate "$ASSETS" "$PRIOR_ARCHIVE" "$WORK" "$SELECTION"
python -m pytest -q tests/test_nhl_initial_grids.py
```

The asset directory follows the early archive exercise layout, with
the normalized warehouse and skater/goalie replay output subdirectories.
The prior archive directory contains the original `full` forecast
outputs and the older pinned warehouse. No raw data or forecast ledger
is redistributed. See the earlier extension for the untouched blocks
empirical and same-mean Poisson references and for the archived source
reconciliation. [Frozen controls](../nhl_early_bulk/frozen_10_seasons.json)

All ten seasons had been replayed at 41e69f8 before this grid extension.
Their outcomes were excluded from the grid objective and tie-break, but
the comparison is historically exposed rather than an untouched holdout.
The 2016–17 and 2017–18 skater inputs came from the earlier static archive
extension. The goalie comparison remains starter-conditional across all
ten seasons and is silent on actual pregame goalie availability.
