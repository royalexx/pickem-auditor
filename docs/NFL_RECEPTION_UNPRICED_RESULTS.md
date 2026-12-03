# WR/TE receptions unpriced calibration

The [frozen protocol](NFL_RECEPTION_UNPRICED_PROTOCOL.md) applies the shared artificial threshold and scoring rule to the saved reception forecasts. All 29,496 evaluation candidate laws were available from 532 Toronto-date slates. Of those, 22,878 had a qualifying observed-played reception count, and 6,618 were unavailable for scoring. Calibration learned only from earlier outcomes that passed both the strict cutoff and the date gate, including 5,935 observed-played rows from the 2013–2015 opening phase. Calibration support covered all 29,496 recent-player rows and 29,488 conversion rows. Six scored conversion rows lacked sufficient prior support.

| Arm and artificial side | Raw Brier | Calibrated Brier | Raw → calibrated ECE | Raw → calibrated slope | Simulated top-five selected / scored | Simulated top-five Brier |
| --- | ---: | ---: | --- | --- | ---: | ---: |
| Recent-player over | .23019 | .22872 | .02287 → .00267 | .501 → 1.020 | 2,200 / 1,802 | .24093 |
| Recent-player under | .23019 | .22872 | .02287 → .00237 | .501 → 1.020 | 2,200 / 1,651 | .22189 |
| Conversion over | .22898 | .22572 | .06798 → .00915 | .839 → 1.035 | 2,200 / 1,678 | .23953 |
| Conversion under | .22898 | .22572 | .06798 → .00915 | .839 → 1.035 | 2,200 / 1,569 | .20372 |

Both arms' calibrated slope moved toward one. Conversion had better pooled Brier and higher residual reliability error. The five-bin counts and means are in the [report](../validation/nfl_reception_unpriced_calibration.json). For example, 20,333 calibrated conversion overs averaged 33.13% predicted and 33.97% observed. The simulated conversion under subset averaged 71.65% predicted and 71.00% observed among its 1,569 settled rows. The top-five arm cohorts differ, so those subsets do not establish a paired improvement. Over and under are complementary descriptions of the same event and are not pooled. The slope is a descriptive linear observed-on-probability slope.

The native NFL archive has its own forecast schema. The adapter bound pre-existing lock chains and static outcome source hashes, froze thresholds in a separate artifact with no outcome path, and passed the normalized rows to the pinned shared scorer `76aeffe26f63b4543ebda6abb7239bb1811ddb2e`. It did not create fake shared-runner input manifests. Forecast models were not fit or regenerated. The date and outcome availability clocks are reconstructed; the decade was previously viewed. Every official confidence and rank field stays null. The results describe mathematical events at artificial thresholds rather than offered contracts, and the reception model remains in research.

```bash
python -m scripts.nfl_reception_unpriced freeze INITIAL_LOCKS EVALUATION_LOCKS PRIVATE_THRESHOLDS.json
python -m scripts.nfl_reception_unpriced score INITIAL_LOCKS EVALUATION_LOCKS PRIVATE_THRESHOLDS.json \
  --sources STATIC_NFLVERSE --shared PINNED_SHARED_CHECKOUT --report PRIVATE_REPORT.json
```

Frozen simulation SHA-256 `bd1eb5a0b462374cfa5d4c89635be6d381d415c887e35bdceacc0d8e17f240b3` (canonical). Raw report SHA-256 `93944fa8b7ddadde1c24ce78e5baf9abfa8e6d95acb2aec755f2386363a75c6d`. Seven local and 17 pinned shared tests passed. The private threshold rows and native outcomes are excluded from publication.
