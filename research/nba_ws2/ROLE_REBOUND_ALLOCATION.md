# NBA Phase 7 role-aware rebound allocation

Locked single development contrast. Use the same prior eligible game roster, five-game histories, ten-intensity game-pool law and normalized named budget as 6d35dd1. The only change is a 1.15 multiplier on the normalized share of a named player whose median minutes in five earlier same-team played appearances is at least 28. Renormalize within the named budget. The 28-minute high-role boundary follows WS2; median prior minutes is the existing simple exposure estimator. Keep the original residual for others and every original named player. One multinomial on the same sampled count still conserves exactly.

No frozen live lineup is available. The earlier-date roster proxy and previously viewed 2024–25 outcomes support one development comparison. Freeze the published standalone and normalized comparators. Compare all three on the identical played match set and account for named forecasts without outcomes and outcomes without names. Report overall and high-role CRPS, log loss, 12+ observed/predicted frequencies and Brier, interval coverage, width, and per-name mean drift aggregated by role. Require exact conservation. A favorable development result requires improved overall 12+ absolute calibration error without worse 12+ Brier, CRPS or log loss versus normalized, and unchanged matching. Do not tune again or promote. No joint assists-plus-rebounds or production use.

## One-shot development result

Protocol committed at `7a8e20f` before scoring. Replay uses the same two pinned archive inputs as [the normalized pool](NORMALIZED_REBOUND_POOL.md). Every sampled game conserved credits. Six focused tests passed, including conservation, role boundary, same-role invariance and prior-roster leakage controls. Frozen and normalized control metrics, denominators and residual share reproduced exactly.

```bash
python -m research.nba_ws2.role_rebound_allocation /path/to/rebound/population
python -m unittest discover -s tests -p 'test_nba_ws2_*rebound*.py' -v
```

The replay retained 25,043 names over 1,231 games and 164 dates. Of those, 3,686 had no matched played row. Of 26,275 target played rows, 21,357 matched, 4,874 were outside the prior roster, and 44 were non-franchise exclusions. The average unassigned share stayed at 7.35%. Across all names, the adjusted mean changed by +0.343 rebounds for 9,581 high-role forecasts and −0.212 for 15,462 other named forecasts. On the matched rows, those changes were +0.341 and −0.225 respectively.

| Metric on 21,357 matched plays | Frozen | Normalized | Role-aware |
| --- | ---: | ---: | ---: |
| CRPS | 1.45614 | 1.45039 | 1.46129 |
| Log loss | 2.34895 | 2.35399 | 2.37022 |
| Predicted 12+ (observed 4.65%) | 4.53% | 3.55% | 3.99% |
| 12+ Brier | 0.03449 | 0.03446 | 0.03465 |
| Central 90% coverage | 87.79% | 87.45% | 86.92% |
| Mean interval width | 6.70 | 6.46 | 6.44 |

Role adjustment worsened CRPS by +0.01090 versus normalized (95% date-block interval +0.00790 to +0.01372). On 8,745 high-role matches, predicted 12+ moved from 7.03% to 8.56% against 8.23% observed. On the remaining 12,612, it fell from 1.14% to 0.82% against 2.16% observed. [Exact results and role slices](ROLE_REBOUND_ALLOCATION_RESULTS.json)

**Reject the role multiplier as a forecasting change.** It reduced aggregate 12+ calibration error while worsening 12+ Brier, CRPS, log loss and coverage. Keep both old laws fixed. The next useful comparison needs authentic pregame role/availability variation and a predeclared alternative that protects the lower-opportunity tail. Do not tune another multiplier on this viewed sample.
