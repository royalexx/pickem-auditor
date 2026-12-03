# NBA Phase 7 mean-preserving dispersion comparison

Research only. Lock the M2 law, frozen prior-ten mean threshold below 14 minutes, and the following single challenger before scoring. Multiply both shapes of M2's played-conditional Beta minute share by **0.75** in the low-role stratum. This moderate 25% concentration reduction leaves the shape ratio, and therefore the mean at each game length, unchanged. Keep M2's pregame overtime mixture and eligible support at each length. Outside the stratum, return M2. DNP and occurrence probabilities stay outside the conditional law. No joint or team allocation use.

Compare against M2 on the same previously viewed 2024–25 chronological development appearance archive. No sweep or row-level tuning. Report paired CRPS, 90% coverage and width, bias, counts and seeded game/date block intervals using the earlier protocol. The complete theoretical law preserves all overtime mass. Numerical replay uses the archived grid and the same existing small-tail omission as M2. Retain M2 as research champion pending independent untouched evidence.

## Result

Protocol was committed at `01d23e46891c3742b5fa672bd67e952f9c7fd268` before scoring. The recomputed challenger mean agreed per forecast within a relative tolerance of `1e-13`. The same geometric remainder of about `1.54e-13` was omitted from the numerical replay. Unit controls cover the normalized complete OT law, conditional minute support, near-endpoint means, invalid degenerate laws, and rejection of missing or zero workload as a played observation in this archive.

| Cohort | Paired appearances / games / dates | M2 → widened CRPS | M2 → widened 90% coverage | M2 → widened width | Signed bias, both |
| --- | --- | ---: | ---: | ---: | ---: |
| Overall | 25,641 / 1,231 / 164 | 3.55335 → 3.55411 | 89.19% → 90.11% | 20.00 → 20.51 | +0.018 min |
| Pregame low role | 5,062 / 1,187 / 163 | 4.11188 → 4.11574 | 87.00% → 91.66% | 21.21 → 23.79 | −0.258 min |

Low-role CRPS difference was +0.00386, with descriptive 95% date-block interval [−0.00472, +0.01311] and game-block interval [−0.00499, +0.01220]. Overall difference was +0.00076, with date-block interval [−0.00090, +0.00251] and game-block interval [−0.00100, +0.00244]. See the [exact result](LOW_ROLE_DISPERSION_RESULTS.json). Coverage moved closer to 90%, with wider intervals and unchanged bias. CRPS improvement and untouched benefit remain unestablished. Keep M2 as champion. Carry the fixed challenger forward unchanged and preregister the allowable CRPS degradation and interval-width tradeoff before a genuine untouched comparison.

```bash
python -m research.nba_ws2.low_role_dispersion \
  --archive research/nba_ws2/results/matched_predictions.csv.gz \
  --model research/nba_ws2/results/model.json
python -m unittest discover -s tests -p 'test_nba_ws2_low_role_dispersion.py'
```
