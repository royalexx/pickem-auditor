# NHL team goalie-start opportunity model

## Model card

| Item | Specification |
| --- | --- |
| Outcome | The one explicitly designated starter for a team and game, among the reconstructed candidate names plus an `other` class. |
| History | At most the last 20 released team starts and 30 days. Goalies stay associated with their latest released team. Neither the target box roster nor its starter flag is a prediction input. |
| Incumbent | Recent starter shares with half a pseudo-start per name. Reserved `other` mass comes from the most recent 30 eligible, released team outcomes with Beta(1,9) smoothing. |
| Challenger | Boost the latest released starter on a nonconsecutive date. On a consecutive date, downweight names in proportion to their probability in the previous date's locked incumbent. Keep `other` mass fixed. |
| Opponent and rest | Use no opponent effect. The back-to-back signal uses the archived team's fixture sequence and refers to calendar dates, not exact hours of travel or rest. |
| Updates | Freeze the slate at Toronto midnight. Release outcomes on Toronto midnight two calendar days after the game and reset at each season boundary. |
| Scope | A reconstructed pregame probability distribution. It does not confirm a lineup, estimate an appearance off the bench, or change the starter-conditional shots/saves model. |
| Trade-off | Names represent recent proven starters, so new, traded, inactive or otherwise unresolved candidates can fall outside the list. `other` captures only the combined probability. |

The pinned skater fixture calendars and SportsDataverse NHL goalie boxes
are inherited from the earlier archive work. A label is admitted by exact
game/day/team/player identity and a unique explicit starter flag per
team. That test does not impose an after-the-fact restriction on workload
or shot counts. A slate's fixtures and previous locks are the only
current-date data passed to prediction. Historical observations were
already exposed to NHL model development. The embargo reconstructs
availability and the final past schedule can omit games once scheduled
but never played. No authentic offered line or selection rank is produced.

Selection on 7,270 eligible starts in 2013–14 through 2015–16 chose
strength **0.75**, with mean log loss 0.766581 versus 0.780433 at zero.
The exact configuration, coverage, and source pins were committed in
`752035f` before the decade score. [Design](DESIGN.md) · [Selection](selection.json)

## Reproduction

Use the same static asset paths and normalized fixture inputs as
[the earlier archive exercise](../nhl_early_bulk/README.md). Source
asset and fixture hashes are recorded in the selection and result.

```sh
python -m research.nhl_goalie_start.replay fit "$ASSETS" "$PRIOR_ARCHIVE" "$SELECTION" "$LOCKS"
python -m research.nhl_goalie_start.replay evaluate "$ASSETS" "$PRIOR_ARCHIVE" "$SELECTION" "$LOCKS"
python -m pytest -q tests/test_nhl_goalie_start.py
```

The replay emits a categorical law for every scheduled team-game. The
published hash manifest binds each day's local forecast file. Neither the
initializer nor the decade evaluation rewrites any previous NHL model.

## Ten-season result

Across 1,704 reconstructed dates, all 24,564 team-games had an explicit
starter. The comparison scored 24,198 paired forecasts across 12,132
games and 1,679 dates. Another 366 were cold-start forecasts with only
`other`. In the paired sample the actual starter was on the named list
23,313 times (96.34%), with 885 starts outside it.

| Test cohort | Pairs | Brier, incumbent → rotation | Log loss, incumbent → rotation | Log-loss delta, date 95% interval |
| --- | ---: | ---: | ---: | ---: |
| All eligible | 24,198 | 0.50817 → 0.52522 | 0.83514 → 0.85658 | +0.02145 [+0.01769, +0.02483] |
| Back-to-back | 3,910 | 0.69460 → 0.63443 | 1.10635 → 1.02464 | −0.08170 [−0.08848, −0.07484] |
| Other rest | 20,288 | 0.47224 → 0.50417 | 0.78287 → 0.82420 | +0.04133 [+0.03738, +0.04496] |

Top-label confidence averaged 62.58% versus 60.84% accuracy for the
incumbent, and 65.37% versus 57.77% for rotation. Mean `other` was
6.29% for both versus 3.66% observed. On back-to-backs, it was
6.10% versus 8.11% observed. The reported calibration bins are for
the categorical starter distribution, with no offer or ranking.
The challenger gains on the prespecified back-to-back slice and loses
overall, with the rest-day boost accounting for the opposite pattern.
Keep the incumbent for research. A back-to-back-only version would be
a separate hypothesis requiring unseen evaluation.

All 1,704 daily hashes and 24,564 forecast probability simplices
verified. [Results](test_result.json) · [Lock hashes](lock_manifest.json)
