# NBA Phase 7 appearance from recent team boxes

This is an offline probability of appearing in the game within a recent-team candidate proxy. It supplies an appearance component that could later be composed with conditional minutes under a compatible roster contract. The experiment does not combine models, publish picks, or modify the count and minutes forecasts at `6fe75f0`.

## Fixed protocol before scoring

- Source: paired static hoopR ESPN player boxes and final schedules, season end years 2014–2026. Select final regular-season franchise games, excluding Cup finals. Scheduled-but-postponed records are excluded. Use the Toronto date of the archived final schedule. Original pregame roster, schedule revision, correction and final-observation clocks are unavailable.
- Target: played requires an explicit false DNP flag and positive reported minutes. DNP requires an explicit true flag and blank or zero minutes. Blank or inconsistent flags/minutes, a missing player box row, a missing game box, or a player listed only for the opposite club all yield unknown for that player/team forecast.
- Universe: the union of each club's three latest eligible explicit settled box rosters, with the player's latest settled club matching the target side and latest explicit evidence no more than 30 calendar days old. A player newly seen in a target box never enters that game's candidates. The resulting universe can miss new arrivals, omitted injured players and debuts. Count separately explicit source labels outside it and candidate rows without a label.
- Baseline: recent played fraction over up to ten explicit same-club results, smoothed by four pseudo-games at a role-specific historical rate. Role is based on mean minutes over the last five positive exposures for that club, with fixed low and high cutoffs at 14 and 28. Role rates use matched explicit outcomes already eligible before cutoff and start with Beta(3,1) smoothing.
- Challenger: add a bounded learned adjustment on the baseline log-odds. The fixed features are intercept, team back-to-back from the earlier-date final schedule, days since the last observed same-club play capped at 14 and divided by 14, trailing explicit DNP streak capped at three and divided by three, mean played minutes divided by 48 and capped at one, and high-role × back-to-back. Use zero starting coefficients, mean daily log-loss gradient, step 0.15, L2 coefficient 0.01, and coefficient bounds [−2,2]. There is no grid or threshold selection. A never-observed play takes the capped gap and a zero played-minutes input, alongside its separate unknown-role baseline.
- Replay: initialization 2013–14 through 2015–16, then score 2016–17 through 2025–26 while continuing the same updates. Every Toronto-date slate freezes before any of its results can enter model state. A historical box becomes eligible at the second subsequent Toronto midnight, a reconstructed clock. No unknown row updates either model. Use no target minutes, starter status, team assignment from the target box, injury label or sportsbook line as a predictor.

The primary comparison is paired Brier on candidates with explicit outcome labels. Also report paired log loss, observed played frequency, forecast mean, fixed B2B slice, matched-label and proxy coverage, and descriptive 95% date-block resampling with 1,000 draws and fixed seed 20261203. The result is a retrospective study of an appearance proxy, with label selection tied to the published box. It cannot measure true roster-wide participation or pregame market confidence.

## Held-out chronology within the reconstructed archive

The previously pinned earliest assets have the same hashes in the expanded manifest. The full appearance run covers 3,690 initialization games and 11,979 test games. The appearance calendar retains three test games without a player box as unknown-outcome forecasts. The static source contained 33 box rows with no player ID, all in 2025–26. They remain quarantined and never carry a player label.

| Test cohort | Matched played/DNP rows | Baseline → challenger Brier | Baseline → challenger log loss |
| --- | ---: | ---: | ---: |
| All | 293,932 | 0.10051 → 0.09924 | 0.32158 → 0.31853 |
| Team back-to-back | 51,741 | 0.10952 → 0.10868 | 0.35598 → 0.35488 |
| No prior positive club minutes | 2,343 | 0.25676 → 0.27083 | 0.71521 → 0.75824 |

The overall paired 95% date-block interval for the Brier change was −0.001381 to −0.001166 across 1,581 dates. Brier improved in each test season. The no-prior-minutes cohort deteriorated: its observed play rate was 40.38%, compared with 27.09% mean baseline probability and 22.70% mean challenger probability. The fixed challenger therefore remains a research diagnostic, with no post-scoring change to the unknown-role policy.

The candidate proxy named 331,026 test appearances. Explicit outcomes matched 88.79% (244,856 played and 49,076 DNP). Among the remaining candidates, 36,189 had no box row on either team, 889 had a same-team row with unknown participation, and 16 were listed only on the other team. The proxy covered 95.51% of archived explicit player/team labels. The 13,829 explicit labels outside it included 9,263 played rows and 4,566 DNPs. The labels describe reporting in the static box, and the denominator omits people outside both the proxy and the published player box. Resampling dates gives a descriptive uncertainty interval under this archive, with no guarantee about roster-wide performance.

```bash
python -m research.nba_ws2.appearance_replay forecast STATIC_ROOT research/nba_ws2/APPEARANCE_STATIC_MANIFEST.json PRIVATE_FORECAST.gz
python -m research.nba_ws2.appearance_replay score STATIC_ROOT research/nba_ws2/APPEARANCE_STATIC_MANIFEST.json PRIVATE_FORECAST.gz --forecast-sha256 VERIFIED_HASH
```

Forty-one focused NBA tests passed. The scorer re-read the forecast SHA-256 before joining outcomes. The raw CSVs and forecast stream remain private. [Full scores, exclusions and hashes](APPEARANCE_REPLAY_RESULTS.json)
