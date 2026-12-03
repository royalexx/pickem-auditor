# NFL defensive PBP volume and native tackle replay

**The real defensive-volume denominator is available.** Ordinary 2013 and 2025 static Parquet files first reproduced all 1,056 completed team-game totals against the native normalizer. The bounded local extension used 13 files (268 MiB), projected only native input columns, and reproduced the native counts for all **6,814 completed team-games and 431,942 eligible plays**. Known abbreviation aliases were resolved within the exact schedule game. Both historical teams required positive eligible volume. The validation artifact records per-season exclusions for administrative/nullified plays, two-point attempts, unbound or out-of-scope rows, non-scrimmage rows and duplicates.

The exact PBP denominator is smaller than the PFR player snap count in 22,915 otherwise qualifying defender rows. Those rows were excluded and the volume was never substituted or capped. This leaves 89,676 compatible observed defender-games across 2013–2025 under the previously documented three-credit definition. This confirms team volume coverage, with a narrower player cohort.

| Season | Completed teams with native PBP | Player rows excluded above PBP | Compatible observed rows | Test scored |
| --- | ---: | ---: | ---: | ---: |
| 2013 | 512 | 1,851 | 6,395 | Calibration |
| 2014 | 512 | 1,802 | 6,687 | Calibration |
| 2015 | 512 | 1,780 | 6,744 | Calibration |
| 2016 | 512 | 1,769 | 6,774 | 4,915 |
| 2017 | 512 | 1,745 | 6,794 | 4,985 |
| 2018 | 512 | 1,781 | 6,686 | 4,930 |
| 2019 | 512 | 1,868 | 6,326 | 4,584 |
| 2020 | 512 | 1,695 | 6,903 | 4,875 |
| 2021 | 544 | 1,753 | 7,591 | 5,476 |
| 2022 | 542 | 1,885 | 7,264 | 5,336 |
| 2023 | 544 | 1,831 | 7,340 | 5,380 |
| 2024 | 544 | 1,854 | 7,419 | 5,392 |
| 2025 | 544 | 1,301 | 6,753 | 4,998 |

## Forecast result

The [protocol](NFL_DEFENSE_PBP_REPLAY_PROTOCOL.md) was committed at `4a62c0e`. The 2013–2015 calibration scored 12,769 matched rows after 214 warmup team-games. Native constant shrinkage won at mean log loss 1.97610 versus 1.97697 for evidence-adaptive shrinkage. Selection was committed at `e20912d171936944899801aeeef56b0fe1582704` before running the decade replay.

| 50,871 matched 2016–2025 forecasts | Team-play-rate control | Native snap-share |
| --- | ---: | ---: |
| Count CRPS | 1.06829 | 1.04624 |
| Full exact-count log loss | Infinite (2 zero-mass outcomes) | 1.97468 |
| Mean signed error | −0.0567 | −0.0805 |
| Predicted zero rate | 11.81% | 9.90% |
| Zero Brier | 0.05026 | 0.04386 |
| Actual above p90 | 7.64% | 6.87% |
| Central 80% coverage | 90.10% | 91.28% |
| Central 80% width | 5.04 | 5.07 |

The native-minus-control week-cluster 95% interval for CRPS was [−0.02452, −0.01961] across 175 weeks. The study reports full log loss and keeps both impossible control outcomes in the denominator. The native arm still predicted more zero-credit results than observed (4.20%) and its central intervals overcovered. Keep it in research.

Of 90,849 pre-cutoff candidates, 11,378 lacked minimum history and 79,471 received both forecasts. Another 28,600 of those issued did not qualify for scoring. There were 18 scheduled team-games without adequate prior volume histories. The expected defensive play count used only earlier completed games and had a postgame MAE of 6.77 plays over 5,260 forecast team-games. No current-game snaps or volume entered the forecast.

Both forecast chains were read back. The 149-slate calibration chain tip is `41f721b2b115d548011c98ba9cfe6496e52ecf896db0df09ad1072e586c51442`. The 532-slate evaluation tip is `65195ffce25a37672264a558feb78d1ad1c9593d15b1df808b5904f6e879007b`.

## Model card and commands

| Arm | Opportunity and history | Opponent and update |
| --- | --- | --- |
| Native snap-share × credits | Prior expected defensive play count × estimated snap share × credited tackles per snap. Uses the existing native recency, peer shrinkage and fixed alpha-8 count law. | Average earlier own defensive volume and opponent offensive volume. Previous two qualifying same-team games supply candidates. Only embargo-cleared games update predictors. |
| Native team-play-rate control | Same expected defensive play count × prior weighted credited tackles per team defensive play. Same fixed alpha-8 count law. | Same candidates, clocks and expected volume. A historical zero rate can yield a degenerate zero-only distribution. |

```bash
PYTHONPATH=scripts:. python -m scripts.nfl_defense_pbp_volume STATIC_WEEKLY STATIC_PBP 2013 2025
PYTHONPATH=scripts:. python -m scripts.nfl_defense_pbp_replay tune STATIC_WEEKLY STATIC_PBP PRIVATE_TUNING_LOCKS
PYTHONPATH=scripts:. python -m scripts.nfl_defense_pbp_replay test STATIC_WEEKLY STATIC_PBP PRIVATE_TEST_LOCKS \
  --selection PRIVATE_TUNING_LOCKS/selection.json
```

Use one [static nflverse PBP Parquet per season](https://github.com/nflverse/nflverse-data/releases/tag/pbp), the weekly sources documented in the [defensive source inventory](NFL_DEFENSE_SOURCE_FEASIBILITY.md), and Polars for projected-column Parquet reads. Raw acquisitions and individual locks stay private. The [selection](../validation/nfl_defense_pbp_initial_selection.json) and [test artifact](../validation/nfl_defense_pbp_tuned_replay.json) contain exact hashes, dropped play reasons, incompatible snap counts, season/weekly counts, and forecast/state hashes. The synthetic mutation test changes a current game volume and tackle outcome and verifies byte-identical forecasts for that date. Thirty-one focused tests passed. No pricing or selection confidence is available. The date/availability clocks are reconstructed, the defensive-credit definition was unchanged, and the evaluation decade had already been explored.
