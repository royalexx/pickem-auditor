# NBA Phase 7 low-role minutes blend

Offline development comparison, frozen before this comparison was scored. Use existing WS2 M0 and M2 conditional-minute laws and their frozen overtime weights. For pregame last-ten played mean below 14 minutes (the existing WS2 low-role definition), use a 50/50 mixture of the complete M0 and M2 CDFs. Else retain M2. No outcome-derived gate or tuned weight. The mixture is a univariate law conditional on play. It makes no participation, joint lineup or team-minute claim. Do not feed it into the team sampler.

Evaluate the archived 2024–25 development cohort in date order using frozen 2023–24-trained parameters, with last observation strictly before target day. This previously viewed archive is descriptive evidence. Compare paired CRPS, central 90% coverage/width, and signed expected-minus-actual minutes for all rows and the pregame low-role subset. Report date- and game-block paired CRPS intervals, 2,000 resamples with seed 20261203, as descriptive dependence sensitivity. Preserve archived rows and scores. No deployment, training or model selection on these outcomes.

## Reproduce

Protocol pin before scoring: `1c0f7a9c3dfe34fd948a2799e575d1c8d22c5757`.

```bash
python -m research.nba_ws2.low_role_blend \
  --archive research/nba_ws2/results/matched_predictions.csv.gz \
  --model research/nba_ws2/results/model.json
python -m unittest discover -s tests -p 'test_nba_ws2_low_role_blend.py' -v
```

The comparison reconstructs the Beta plus overtime CDF from the stored mean and variance parameters. It uses the original 0.25-minute grid through 120 minutes and checks baseline CRPS against the immutable archive at absolute tolerance `1e-8`. Intervals for the blend come from its CDF. Accuracy and interval width are expressed in minutes, and coverage in proportions. Bootstrap differences use the same player-game pairs within each sampled block. Date blocks use the archive's original game dates. Date and game block intervals are descriptive and do not account for every form of serial or within-player dependence.

## Development result

Values below are CRPS, central 90% coverage, mean interval width and signed bias (predicted minus actual). See the [machine-readable result](LOW_ROLE_BLEND_RESULTS.json) for both block intervals versus both fixed controls.

| Cohort | Law | CRPS | Coverage | Width | Bias |
| --- | --- | ---: | ---: | ---: | ---: |
| Overall (25,641 appearances, 1,231 games, 164 dates) | M0 | 3.956 | 90.58% | 21.97 | −0.14 |
| Overall | M2 | 3.553 | 89.19% | 20.00 | +0.02 |
| Overall | Blend | 3.592 | 89.93% | 20.30 | −0.20 |
| Pregame low role (5,062 appearances, 1,187 games, 163 dates) | M0 | 4.939 | 89.94% | 22.97 | −2.46 |
| Pregame low role | M2 | 4.112 | 87.00% | 21.21 | −0.26 |
| Pregame low role | Blend | 4.308 | 90.75% | 22.72 | −1.36 |

The blend restored low-role coverage toward 90% while widening intervals by 1.51 minutes. Relative to M2 it worsened low-role CRPS by +0.196 (95% date-block interval +0.151 to +0.245, game-block +0.157 to +0.234), and overall by +0.039 (date-block +0.029 to +0.049, game-block +0.031 to +0.047). Low-role CRPS improved versus M0 by −0.631 (date-block −0.689 to −0.577, game-block −0.676 to −0.590). Retain M2 as the stronger research comparator for this gate. Untouched predictive benefit remains unestablished.

The next bounded challenger should preserve M2's conditional mean and adjust dispersion for the same pregame role, with a fixed proposal or earlier development-only choice and an untouched comparison. This targets interval coverage without inheriting M0's negative mean bias. Do not tune a new blend weight on these rows.
