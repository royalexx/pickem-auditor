# NHL integrated goalie replay

Phase 7 under PA-V25-MASTER-2026-11-09 v1.1. The retrospective scoring
in this branch follows explicit authorization to use reconstructed
fixtures and candidate histories. It supersedes the prior branch's
compatibility-only boundary for research, with no native roster claim.

| Component | Frozen rule |
| --- | --- |
| Start opportunity | Team recent-start shares from `9552f46` on the previous-start candidate list plus `other`. Identical in both arms. |
| History and exposure | Prior starter ice time, shots faced and save conversion from `41e69f8`. Use only outcomes released by Toronto midnight, with the two-calendar-date embargo. |
| Opponent | The control uses prior starter history. The challenger uses the unchanged 50/50 joint mixture at `cb15090`, applying one scenario to both shots and saves. |
| Non-start | Categorical event. Relief is outside this count experiment. |

The count replay first iterated all earlier-start goalies and both
teams, wrote daily forecast rows, then joined that day's observed
starters. This integration reuses those outcome-free laws and emits
each team-day start simplex and every named branch, including null
count arms, before consulting final labels.

The scored outcome space has atomic `other` and named-start
unavailable-count branches. Their log loss is the start-category
term. A named start with an available arm has a joint shots/saves
count outcome. Its joint log loss is start log loss plus conditional
joint count log loss. When a count-bearing arm is present but the
actual count is unusable, preserve the categorical start score and
exclude the observation from joint evaluation. An unknown starter is
also excluded from categorical evaluation. No count is imputed and
no start mass is redistributed. Because the arms share start law and
coverage, their paired difference isolates the conditional count law.

The initialization 2013–14 through 2015–16 and viewed 2016–17
through 2025–26 test windows are reported separately. Neither is
used to retune these laws. Uncertainty uses 1,000 descriptive paired
whole-game and whole-date bootstrap replicates with seed 782.

```sh
python -m research.nhl_goalie_integrated.joint_replay "$ASSETS" "$PRIOR_ARCHIVE" "$START_LOCKS" "$COUNT_LOCKS" "$OUTPUT"
```

For the initialization window use its existing start/count directories
and append `--initial`. Inputs are the same as the previous integrated
compatibility run. There is no prospective evidence, market ranking,
or modification to the SOG trial.

## Result

The decade emitted **24,564 team-games** and all **52,544 named
candidate branches** before outcome joins. The named branches included
52,110 count forecasts and 434 explicit unavailable arms. Among
actual starts, 22,964 had usable count forecasts and outcomes,
1,251 were `other` (366 cold starts), 265 had unavailable count
forecasts and 84 had unusable observed counts. All starter labels
were observed.

| Ten-season metric | Pairs | History | 50/50 | 50/50 minus history, date 95% interval |
| --- | ---: | ---: | ---: | ---: |
| Start log loss | 24,564 | 0.822692 | 0.822692 | 0 |
| Coarsened joint log loss | 24,480 | 5.985924 | 5.983124 | −0.002801 [−0.004135, −0.001341] |
| Complete-path start log loss | 22,964 | 0.766781 | 0.766781 | 0 |
| Complete-path joint log loss | 22,964 | 6.271280 | 6.268294 | −0.002985 [−0.004490, −0.001447] |
| Conditional joint log loss | 22,964 | 5.504498 | 5.501513 | −0.002985 [−0.004490, −0.001447] |
| Conditional shots CRPS | 22,964 | 4.325190 | 4.317824 | −0.007366 [−0.012596, −0.001833] |
| Conditional saves CRPS | 22,964 | 4.377870 | 4.373597 | −0.004272 [−0.009236, +0.000845] |

The 50/50 law slightly worsened existing tail underprediction. It
predicted 47.65% at 30+ shots and 60.58% at 25+ saves, versus
47.77% and 60.95% for history and 48.79% and 61.63% observed.
Observed zero rates were 0.0174% for shots and 0.0610% for saves;
both count laws substantially underpredicted those rates. Exact
calibration errors and their game/date intervals are in the score files.

The early comparison covered 7,380 start outcomes, including 6,933
complete count paths. Its coarsened joint loss delta was −0.002145,
with a date interval spanning zero. Keep the history incumbent and
50/50 as a research contender. The denominator and outcome space
explain differences from the older two-verified-starter count-only
report.

All 2,236 integrated slate hashes verified, along with the paired
denominator and joint log-loss identities. 26 local tests pass.
[Initial scores](initial_joint_score.json) · [Decade scores](test_joint_score.json)
