# 2026 temporal QB hurdle decision

**Did not advance.** The one-shot protocol was committed at `af580e683479ba094743d153229a470152cf746f` before outcome scoring. Both candidate formulas were frozen at `b8482597502b0effcd84eab248a574b37a00c473`. Neither candidate was adjusted, and the 2025 development set was not rescored.

The locked through-December-2 cutoff included 26 Week 11 and 32 Week 12 team-games. Week 13 begins December 3. The nflverse schedule and team-stat exports contained every eligible completed team-game. There were **51 paired and seven abstained**. The evaluation period is later and separate from the 2025 candidate comparison. Project-wide exposure cannot be ruled out, and kickoff-plus-48-hours is a historical availability proxy.

| Metric | Volume only | Hurdle |
| --- | ---: | ---: |
| Count CRPS | 7.315 | 7.128 |
| Count log loss | 4.994 | 3.453 |
| Signed bias (attempts) | +4.35 | +0.83 |
| Zero Brier | .13650 | .12166 |
| Expected zeros (7 observed) | .06 | 5.76 |
| Central 80% interval width (attempts) | 25.16 | 33.47 |
| Central 80% interval coverage | 76.47% | 80.39% |
| Uncertain CRPS | 6.574 | 7.807 |
| Uncertain count log loss | 3.493 | 3.238 |

The locked gates failed on the five uncertain pairs versus ten required, higher uncertain CRPS, a 14.63 percentage-point uncertain zero calibration gap versus ten allowed, and an overall interval-width increase of 8.31 attempts versus six allowed. Overall log loss, zero Brier, zero calibration, CRPS and interval coverage met their criteria. Two scored weeks did not meet the minimum-five-week rule for paired cluster intervals. Weekly counts and every gate are in the [machine-readable result](../validation/nfl_qb_2026_temporal.json).

Six of 51 paired presumed starters were labelled nonstarters by the schedule. The seven observed zeros had unmatched snap records. They remain zero-attempt observations without verified nonparticipation. No paired positive-snap relief or explicit zero-offensive-snap records were observed. Preserve this participation distinction in any later work.

Reproduce with the same seven nflverse CSVs identified by name and byte hash in the result, using the [static releases](https://github.com/nflverse/nflverse-data/releases). Download the schedule, players, 2024–2026 weekly player stats, and 2026 weekly team stats and snaps.

```bash
python -m scripts.nfl_qb_temporal_2026 /path/to/seven-csvs > temporal-result.json
```

The recorded result SHA-256 is `0473e3c4513f43aff41116873ab8621c75cc4408412a0683055113b0f7a6d7fe`. Keep both candidates frozen and retain the hurdle as a reference for diagnosing participation risk. Any narrower or differently calibrated replacement would need its own prior lock and later data.
