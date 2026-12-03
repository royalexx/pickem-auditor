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

## Results

The three early seasons selected the full blocks model on 117,569
matched pairs, the hits position baseline on 118,000 pairs, and a
50/50 goalie joint mixture on 7,015 matched starts. Choices were
committed in `74dc0c3` before scoring the decade.

| Test comparison | Pairs | CRPS delta, date 95% interval | Log-loss delta, date 95% interval |
| --- | ---: | ---: | ---: |
| Full blocks vs opponent-neutral | 388,439 | −0.000433 [−0.000480, −0.000379] | −0.000681 [−0.000753, −0.000602] |
| Prior-TOI hits vs selected position baseline | 390,294 | +0.008421 [+0.008158, +0.008694] | +0.010387 [+0.010031, +0.010746] |
| Goalie 50/50, shots faced | 23,113 | −0.007872 [−0.013130, −0.002311] | −0.003180 [−0.004681, −0.001649] |
| Goalie 50/50, saves | 23,113 | −0.004731 [−0.009655, +0.000407] | −0.003050 [−0.004629, −0.001477] |
| Goalie 50/50, joint | 23,113 | | −0.003180 [−0.004681, −0.001649] |

Full blocks predicts 51.90% zeros and 7.99% 3+ versus 51.26% and
7.63% observed. The hits position baseline predicts 34.79% zeros and
14.47% 3+ versus 39.64% and 15.69% observed. The goalie mixture
slightly increases existing upper-tail underprediction. It predicts
47.66% at 30+ shots and 60.57% at 25+ saves versus 48.83% and 61.66%
observed. The goalie endpoints share conditional save conversion, so the
mixture's joint and shots log-loss deltas agree algebraically. The full
goalie matchup endpoint still worsens both count CRPS values and joint
log loss.

Retain the full blocks variant for research and the position hits
baseline. Keep the goalie prior-history reference and consider the
50/50 mixture only as an additional starter-conditional research
candidate. Its test gains come from an exposed reconstructed archive
and its tail calibration is weaker. There are no authentic offer ranks.

All 1,704 per-date lock hashes match the published manifest. The
frozen endpoint counts and scores reproduce the previous decade
report. 18 local tests pass. [Frozen selection](selection.json) ·
[Test results](test_result.json) · [Lock hashes](lock_manifest.json)
