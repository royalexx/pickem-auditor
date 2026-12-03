# NHL skater time-on-ice forecast

| Component | Rule |
| --- | --- |
| Outcome | Official positive TOI in integer seconds for a played skater, scored in minutes. Regulation plus possible overtime gives 1–3,900 seconds of fixed support. |
| History | Recent same-team, same-F/D played appearances. Match the forecast's team and player when scoring. No outcome-derived roster enters predictions. |
| Deployment | Apply a historical median-TOI bracket to each F/D group. The challenger shrinks the recent-player histogram toward previously classified off-player peers on that team, falling back to league peers or the baseline. |
| Opponent and overtime | No separate opponent coefficient or target overtime input. Rare overtime workloads can be represented by prior observations anywhere inside fixed support. |
| Updates | Toronto date batch with a two-calendar-date outcome embargo and a season reset. Peer classifier strata are locked before the corresponding TOI is observed. |
| Decision | Score TOI as its own quantity. The method does not identify active rosters or full line combinations and does not alter the frozen count distributions. |

The earlier SOG exposure path uses a coarse workload distribution as
input to a shot-rate law. This experiment adds a team/workload
conditioned estimator and directly tests its complete TOI distribution.
Selection on 118,000 matched 2013–15 appearances retained **25%** peer
weight, reducing mean CRPS from 1.48510 to 1.45155 minutes. The choice
was committed at `a8b5936` before testing the decade. [Design](DESIGN.md) · [Selection](selection.json)

```sh
python -m research.nhl_skater_toi.replay fit "$ASSETS" "$PRIOR_ARCHIVE" "$SELECTION" "$LOCKS"
python -m research.nhl_skater_toi.replay evaluate "$ASSETS" "$PRIOR_ARCHIVE" "$SELECTION" "$LOCKS"
python -m pytest -q tests/test_nhl_skater_toi.py
```

Input layout follows the [early NHL archive](../nhl_early_bulk/README.md).
The daily lock stores the recent seconds, role, pregame bucket and
digest of the exact off-player peer histogram. Reconstruct peer
histograms from the pinned preceding inputs. Dates are reconstructed,
and all decade seasons had been viewed for other NHL experiments.
The result is played-conditional and supplies no market ranking.

## Decade result

The paired evaluation used 390,294 played appearances from 468,559
forecasts across 1,704 reconstructed dates. Of 524,777 prior candidates,
56,218 lacked the minimum same-context history and 78,265 forecasts
had no matched played TOI. The 12,343 matched forecasts without an
eligible peer pool use the same distribution in both arms.

| Matched overall | Recent player | 25% peer mixture |
| --- | ---: | ---: |
| CRPS, minutes | 1.43487 | 1.40181 |
| Mean error, minutes | −0.00941 | −0.00974 |
| Central 80% coverage | 75.64% | 76.57% |
| Central 80% width, minutes | 6.110 | 5.912 |

The paired CRPS delta is −0.03306 minutes (date-cluster 95% interval
[−0.03402, −0.03217], game-cluster [−0.03393, −0.03215]). It improves
in all six prior F/D-workload strata. Mean bias moves toward zero
within each of those strata, while pooled bias is nearly unchanged.
The smaller intervals still under-cover at the nominal 80% level.
Use the mixture as a standalone TOI research candidate. A separate
fixed comparison is required before using it in a blocks or hits
count forecast.

All 1,704 daily forecast hashes, candidate denominators and frozen
weights verified. 14 targeted tests pass.
[Per-stratum scores](test_result.json) · [Daily lock hashes](lock_manifest.json)
