# NBA early-season expansion

The SportsDataverse hoopR player box and schedule releases are separate static ESPN products. Pin the ten original CSVs with EARLY_STATIC_MANIFEST.json. Their source namespace matches the previously used ESPN archive. The earliest CSVs provide final schedule time and team IDs, active box minutes and official count fields. Compute Toronto day from the final schedule's offset-aware `date`. This is a final schedule reconstruction and does not establish the original schedule revision or FINAL availability. Preserve the fixed D+2 Toronto embargo for every model.

The normalizer selects ESPN's regular-season franchise slate, joins by exact event and side IDs, preserves NULL/zero ambiguity for minutes by withholding it from played-conditional history, distinguishes explicit DNP, and lists games with no played box. Read these limits before using output as an independent schedule witness. No historic offer is inferred.

## Fixed minutes tuning

Before evaluating any newly added minutes test-season forecast, choose the M2 Ridge strength from exactly 100 and 300. Fit on seasons ending 2014 and 2015 only. Compare count-independent played-conditional minutes CRPS on the first 3,000 eligible chronological appearances of the season ending 2016, sorting tied candidates by game and player ID. Lower CRPS wins, with ties choosing 100. Refit once on all three initialization seasons. M0 and M1, the fixed 0.75 dispersion law and the fixed rejected blend inherit the same initialization cohort as the relevant reference. There is no selection, calibration or refit using any 2016–17 or later outcome. During the test only rolling eligibility-gated feature histories change. Keep model cards and results labeled retrospective development because the candidate families were previously evaluated on later data. The frozen count arms remain fixed and start with empty evaluation histories.

## Coverage and reproduction

The release supplies 1,230 final franchise games on the calendar for each early season. Three final-calendar games have no matching played box in the player release. Keep them as calendar gaps instead of imputing a player row or pretending the player-game test is schedule-complete. [Exact coverage and event IDs](EARLY_STATIC_COVERAGE.json)

This adapter joins final snapshots downloaded from the [hoopR player box CSV release](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nba_player_boxscores) and [hoopR final schedule CSV release](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nba_schedules). For 2018–19 through 2025–26 retain the existing `97a8bb566826afe5a3e5a7b8c632043d8a1dca24` warehouse and its reconstructed date labels. Use genuine prior player histories for all test candidates. Latest-team membership is a prior played-box proxy, so the model cannot know about an impending trade, unlisted activation or true availability. Final box DNP flags are retained in source coverage only. They do not identify a complete pregame roster.

```bash
python -m research.nba_ws2.early_static STATIC_FILES research/nba_ws2/EARLY_STATIC_MANIFEST.json ROOT
python -m research.nba_ws2.sequential_count_replay forecast ROOT assists /tmp/expanded.assists.gz
python -m research.nba_ws2.sequential_count_replay score ROOT assists /tmp/expanded.assists.gz
python -m research.nba_ws2.sequential_minutes train ROOT /tmp/early.minutes.model.json --code b2ac886d985ae73bccd6c77ac8651a0c478f5ee3
python -m research.nba_ws2.sequential_minutes forecast ROOT /tmp/expanded.minutes.gz --model /tmp/early.minutes.model.json
python -m research.nba_ws2.sequential_minutes score ROOT /tmp/expanded.minutes.gz
```

Minutes models use the original played-conditional scaled beta and geometric overtime family, with OT parameter inference from initialization-only team-minute sums as in the original experiment. The 0.75-concentration and rejected 50/50 law apply only to the original prior-mean-below-14 group. Use static source hashes, exact-date embargo, game keys and the state hash chain to reproduce a checkpoint. The replay keeps raw data, fitted parameters and private forecast files out of Git. Selection confidence is unrated for every forecast. The shared full-law runner would still need aligned per-game scheduling inputs for the later warehouse and the missing outcome gaps represented explicitly.
