# QB completions tuning and exposed-decade replay

The [protocol](NFL_QB_COMPLETION_TUNING_PROTOCOL.md) froze the grid and primary scoring rule before calibration, at `856e7ad`. The 2013–2015 walk-forward processed 149 Toronto-date slates and 1,536 team-games. It held out 214 team-games for prior-only warmup and abstained on 130 for insufficient history. All eight candidates had 1,192 identical scoring rows, including 96 observed zeros. The [selection artifact](../validation/nfl_qb_completion_initial_selection.json) selected team shrinkage 18, efficiency concentration 80 and continuity pooling 12, with mean exact-count log loss 3.32110. The selection was committed at `caf615ce7ffcd2e8f5b7389189a5e0adbcdede7c` before the decade test. The source and code fingerprints and every grid score are in that artifact.

The [2016–2025 replay](../validation/nfl_qb_completion_tuned_replay.json) processed 532 slates and 5,278 team-games. It scored 4,122 matched presumed-QB completions forecasts, including 374 zeros and 525 uncertain presumptions. It abstained on 613 insufficient daily histories, 540 insufficient annually anchored histories and three unknown QB identities. All issued rows settled. The original anchored and recent scores reproduced the previous decade benchmark on the same cohort.

| Model | CRPS | Exact-count log loss | Bias | Predicted zero rate | Zero Brier | Central 80% coverage | Width |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Recent Poisson reference | 4.825 | 4.929 | +2.113 | <0.001% | 0.09073 | 65.0% | 11.91 |
| Annually anchored thinning | 4.654 | 4.103 | +2.187 | 0.06% | 0.09056 | 79.0% | 17.72 |
| Daily thinning | 4.643 | 4.153 | +2.057 | 0.05% | 0.09055 | 78.3% | 17.46 |
| Daily thinning with completion hurdle | 4.766 | 3.311 | −0.759 | 13.12% | 0.09360 | 85.0% | 22.38 |

The hurdle improved exact-count log loss versus daily thinning by 0.842, with a paired league-week 95% interval of [−0.999, −0.694]. The CRPS difference was +0.122 [−0.013, +0.275], and central intervals widened by 4.92 completions. Observed zeros were 9.07%. The hurdle overpredicted their frequency and worsened zero Brier. Daily thinning alone slightly improved CRPS versus annual anchoring while worsening exact-count log loss. **Keep both adaptive laws in shadow.** This is a sensitivity study on an already viewed evaluation decade. Other NFL families retain their earlier fixed benchmarks and no-go labels.

A controlled state test verifies that releasing a completed prior game changes both player and team sample counts, the positive law and completion-zero estimate. Historical source availability remains a reconstructed third-Toronto-day embargo. There are no authentic line and side timestamps in this source, so confidence remains unrated and no rankings were emitted.

```bash
python -m scripts.nfl_qb_completion_tuning tune STATIC_DIR PRIVATE_TUNING_LOCKS
python -m scripts.nfl_qb_completion_tuning test STATIC_DIR PRIVATE_TEST_LOCKS \
  --selection PRIVATE_TUNING_LOCKS/selection.json
```

The artifacts bind daily denominators, input/code hashes and the forecast chain tips. Both chains were independently read back. The tuning chain tip is `4abb7f63bffe182b6b5ddef55e46c5e7987f62f3a3f9387f361728841232fc64`. The decade chain tip is `d13cf594d60d3779b79b6aae8a531bfe8753ea00705869b6f9b4bec11df02aba`. Twenty-six focused tests passed.
