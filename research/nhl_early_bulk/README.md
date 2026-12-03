# NHL archive extension and initialization-only SOG comparison

The SportsDataverse fastRhockey release is a static derivative of NHL game
data. Its boxed skater columns are `shots_on_goal`, `blocked_shots`,
`hits`, position and `toi`. Schedule joins use the official NHL game ID,
game date and team pair, retaining only regular-season finals. The 2018–19
overlap had 45,755 exact player-game joins per skater stat and no
count, TOI or team differences. It had 50 F/D differences. Early predictions
use the published position of each earlier appearance, and the eight
later seasons keep the original warehouse position. No role labels were
reconciled using subsequent games. [Release and field definitions](https://github.com/sportsdataverse/fastRhockey/blob/main/R/nhl_loaders.R)

The early source has 1,230 regular-season games in each of 2013–14
through 2016–17 and 1,271 in 2017–18. No accepted skater stat was
missing. Nine rows with zero or unavailable TOI were excluded across
those five seasons. [Asset hashes and validation](source.json)

The date and feature streams use the same fixed reconstructed Toronto
embargo and season reset as the original experiment. The two early
evaluations use the new archive; the later eight reproduce their original
frozen inputs. No 2018–2025 score informed the grid or selected weight.
These eight years were previously viewed during model development.
The two new test years still have reconstructed clocks and no
independent prospective certification.

Goalie shots faced and saves are scored separately and jointly,
conditional on verified historical starts. The matchup law was implemented
before this study and is unchanged. Its effect is assessed against the
same goalie’s prior-history model on identical starters, without target
TOI or target starter status as a predictor. The archive does not establish
pregame goalie availability. No start/appearance model or marginal goalie
count result was fitted or scored.

No authentic as-of lines were present, so all selection confidence and
rankings remain unavailable. This work does not modify the private trial.

## Reproduction

Download the small static release files identified by `source.json`,
plus the goalie asset files in `goalie_test_result.json`. Verify their
SHA-256 values. No provider calls are needed after downloading the
release assets. Use the existing warehouse and its eight-season archive
exercise outputs, or rebuild them from the previous branch instructions.

```sh
python -m research.nhl_early_bulk.normalize "$ASSETS" "$EARLY_WAREHOUSE" --warehouse "$WAREHOUSE"
for year in 2013 2014 2015; do
  python -m research.nhl_sequential.archive_exercise "$EARLY_WAREHOUSE" "$EARLY_REPLAY" "$year"
done
python -m research.nhl_early_bulk.sog_grid fit "$EARLY_WAREHOUSE" "$EARLY_REPLAY" "$SELECTION"
for year in 2016 2017; do
  python -m research.nhl_sequential.archive_exercise "$EARLY_WAREHOUSE" "$EARLY_REPLAY" "$year"
done
python -m research.nhl_early_bulk.sog_grid evaluate "$EARLY_WAREHOUSE" "$EARLY_REPLAY" "$WAREHOUSE" "$PRIOR_REPLAY" "$SELECTION" "$SOG_OUTPUT"
python -m research.nhl_early_bulk.goalies "$ASSETS" "$EARLY_WAREHOUSE" "$WAREHOUSE" "$GOALIE_OUTPUT"
python -m research.nhl_early_bulk.report "$COMBINED_TEST_SEASON_DIRS"
```

The combined directory contains the two early test-season output
directories and the eight prior test-season output directories.
The source reader uses `pyreadr 0.5.9`; numerical tests use NumPy and SciPy.
The output manifests hash per-date forecast bytes. The frozen skater
manifests also identify recoverable prior-state snapshots.

## Results

The initial-only grid scored 52,375 matched SOG pairs and selected 20%
predictive-tail weight. It is a separate 80/20 challenger. The 90/10 rule
remains frozen. The 10-season result contains 1,704 slate dates and
258,964 SOG, 388,439 blocks and 390,294 hits matched played observations.

| SOG model | CRPS | Log loss | P(0) | P(5+) |
| --- | ---: | ---: | ---: | ---: |
| Frozen 90/10 | 0.789112 | 2.001967 | 24.18% | 5.36% |
| Initial-only 80/20 | 0.781622 | 1.873160 | 24.49% | 5.40% |
| Observed | | | 24.04% | 5.29% |

The 80/20 CRPS delta was −0.007490 (date-cluster 95% interval
[−0.007571, −0.007405]); the log-loss delta was −0.128807
([−0.130149, −0.127486]). The two added test seasons contribute 64,273
SOG pairs, and both score differences favor 80/20 in each season.
80/20 slightly worsened aggregate zero and 5+ calibration. Preserve
it as a research candidate, pending unseen prospective evaluation.

The goalie comparison scored 23,113 known starts in 11,805 games on
1,652 dates. The matchup model had higher CRPS by 0.019965 for shots
faced and 0.021874 for saves. Joint log loss increased by 0.006873
(date-cluster 95% interval [0.003948, 0.009978]). Keep prior history
as the goalie reference. Of the slate games, 86 lacked two verified
starters under this scoring definition. Another 1,279 retained starters
had no matched forecast. Neither analysis rates a betting contract.

- [Initial selection and input hashes](selection.json)
- [Frozen 10-season skater results](frozen_10_seasons.json)
- [SOG results by test season](sog_test_result.json)
- [Starter-conditional goalie results and asset pins](goalie_test_result.json)
- [Verified forecast and state manifest hashes](verified_manifests.json)
