# Phase 7 paired prior-workload points marginal

Locked before outcome scoring. Native S integrates minutes with a conditional rate/minutes product assumption, and native S4/J models made threes and other scoring components from attempts. The archive provides played minutes and points but no complete shot-attempt or lineup history. This bounded univariate challenger retains the observed prior-game pairing of workload and efficiency. It supplies no shot-event, participation or team-allocation law.

Use 2023–24 as history and score 2024–25 in date order. For each played target with at least five earlier same-team played appearances, compare a Poisson with the mean of those five point totals to an equally weighted five-component Poisson mixture. Component j has rate m_j times the average of that game's points-per-minute and the pooled points-per-minute over the same five appearances. Their average equals the baseline expectation exactly. The 50% shrinkage is fixed. This one comparison tests a paired empirical workload/efficiency distribution plus mixture dispersion together. It does not isolate their individual effects.

All predictors come from strictly earlier dates. Update only after every game on the date has been evaluated. Membership reflects retrospective played-only outcomes and original historical feature availability is not established. Retain all target played rows and exclusion reasons. Primary comparison is paired count CRPS with date-block and game-block intervals. Report log loss with structural infinities, zero and 25+ frequency and Brier, and central 90% interval coverage and width on identical pairs. Classify this one replay as development. No tuning or native integration.

## One-shot development result

Protocol commit `be6973d` preceded scoring. Inputs are the pinned 2024 and 2025 played-points blobs in `data/bayesian_warehouse/populations/nba/points/` at `97a8bb566826afe5a3e5a7b8c632043d8a1dca24`. The offline runner checks their expected SHA-256. Native S/O/J at #193 (`7ed800d8`) already owns the complete coherent scoring mechanism. This comparison changes a stand-alone marginal and has no scored native head-to-head.

```bash
python -m research.nba_ws2.paired_points /path/to/points/population
python -m unittest discover -s tests -p 'test_nba_ws2_paired_points.py' -v
```

Of 26,275 target played rows, 24,710 matched (1,231 games and 164 dates), 1,521 lacked five prior same-team played appearances, and 44 were non-franchise. Both tests passed and the replay verified equal means on every scored pair.

| Metric | Recent points Poisson | Paired workload mixture |
| --- | ---: | ---: |
| CRPS | 3.72119 | 3.54264 |
| Common finite log loss (24,657 rows) | 3.98725 | 3.39190 |
| Structural infinite log loss | 53 | 53 |
| Predicted zero (observed 10.48%) | 3.20% | 6.27% |
| Zero Brier | 0.09053 | 0.08251 |
| Predicted 25+ (observed 8.56%) | 6.93% | 8.08% |
| 25+ Brier | 0.06260 | 0.06059 |
| Central 90% coverage | 64.02% | 78.80% |
| Mean interval width (points) | 10.12 | 14.13 |

Paired CRPS delta was −0.17855 with descriptive 95% date-block interval [−0.18580, −0.17125] and game-block interval [−0.18542, −0.17187]. Both sparse all-zero-history laws incur structural infinities and their full log loss is infinite. Coverage remains below nominal. The mixture improves this comparison with a simple Poisson, while the design cannot separate extra dispersion from retaining paired efficiency and workload. Preserve it for a future untouched comparison against an equally dispersed, predeclared control that breaks the historical pairing and a compatible admitted native marginal if one becomes available. [Exact output](PAIRED_POINTS_RESULTS.json)
