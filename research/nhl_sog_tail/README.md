# NHL SOG full-count support challenger v1

Prespecified research diagnostic under P1-01/P1.5-04 and Phase 7. Freeze this rule before revealing any scores. Use the exact same played-with-explicit-SOG sample for both distributions. Keep 90% of the empirical mass and add 10% posterior predictive Gamma–Poisson mass, using a Gamma(shape 0.5, rate 0.5) prior and one unit of exposure per observed played game. The fixed mixture keeps most empirical mass while providing positive probability to every nonnegative count, even after an all-zero history. The fixed values are engineering choices and are independent of the December 2 observations. Do not tune the rule using this replay.

The baseline and challenger share the roster-free latest-team history rule, up to eight prior observations in 60 days and at least four for the latest team. Missing participation stays unresolved. Use the checked-in October 25–31 official NHL normalized finals at Git pin 56b6cb9b33d257b34130f2238d2d610fde137c6f. Use each file's original adding commit bytes and its committer time as an archive-availability proxy. Restrict history to earlier Toronto dates and commits strictly before midnight Toronto on the target date. This cutoff is conservative and date-level. It differs from the live deadline opening and carries no original as-of certification. The same historical event universe and selected rows go to both laws. Preserve game/date and player-game denominators, zero and 5+ calibration, CRPS, true infinite log loss and the matched finite-log-loss subset. December 2 and C10 are outside scope. No outcomes enter the forecast function.

## Reproduce

Use the existing SciPy validation environment.

```sh
python -m research.nhl_sog_tail.replay
python -m pytest -q tests/test_nhl_sog_tail_mixture.py tests/test_nhl_sog_p4_forecasts.py tests/test_nhl_sog_p4_slate.py
```

The rule and replay protocol were pinned at `2e8e4528a8187eb189f2f6ce3796a62074846a3d`. The replay found 47 archived games on seven dates. It yielded zero paired player-games, games or dates, with 871 thin-history attempts and 1,692 explicit played rows without an eligible forecast pair. Actual cohort CRPS, log loss and zero/5+ calibration are unavailable. The later CBJ-only packet has a common November 19 receipt for all its older observations, so it cannot furnish earlier chronological pairs. The checks were kept at the pinned sample minimum and clock.

Controlled illustration with history `[2, 2, 4, 4]`:

| Probe count | Empirical CRPS | Challenger CRPS | Empirical log loss | Challenger log loss |
|---|---:|---:|---:|---:|
| 2 | .500000 | .482869 | .693147 | .749285 |
| 3 | .500000 | .481558 | infinite | 3.914406 |

The same challenger forecasts 0.814% at zero and 1.665% at five or more, compared with zero for each event under that empirical histogram. These are model probabilities from a controlled example. The log scores use the actual mixture mass and preserve infinite empirical loss. CRPS uses survival sums with a bound on the omitted tail. An independent test checks the absolute-distance definition from the NB recurrence. The focused suite passed 26 tests and 10 subtests.

## Separate 2023–26 Phase 5 population replay

Use the fixed opening-day 2023 skater population and the original 2023-11-01 through 2026-04-25 evaluation interval reported at `44d757991e7b2e26f8d2481d24a6a3517c70c1ee`. The adapter retains the legacy Phase 5 candidate, past-only availability, own-history, peer and exposure gates and checks the original 17,723 / 2,705 / 482 matched player-game/game/date denominator. The 90/10 law and empirical histogram then share the same latest eight prior appearances within 60 days, filtered to the most recent team. Both require at least five eligible played observations here, preserving the historical minimum. The shared scored subset omits absent explicit results and team mismatches. Compute row-weighted paired CRPS and common-finite log loss with whole-game and whole-date bootstrap intervals. Keep infinite loss and exclusions explicit.

The Phase 5 run uses a retrospective schedule-plus-eight-hour availability proxy with prior local dates and the first opening on each day. The older 47-game October replay used original file-addition clocks and seven target dates. Its short history and later archive availability left every potential pair ineligible. The multi-season comparison has more lead-in history and a distinct retrospective availability assumption. It carries development exposure and played-only selection, excludes DNP from scoring, and supplies no original pregame acceptance or C10 evidence.

Use the existing normalized source archive under `reports/phase5_nhl_sog_historical/20261114T222036350236Z/` in project `9cc31536-93be-44db-bdeb-06fba3f61410`. The CLI pins the existing Phase 5 digests.

```sh
python -m research.nhl_sog_tail.population "$SOURCE_DIR/observations.jsonl" "$SOURCE_DIR/schedule.jsonl"
```

### Observed retrospective result

The source cohort reproduced 17,723 legacy matched appearances across 2,705 games and 482 dates. The new same-input comparison scored 16,737 appearances across 2,553 games and 465 dates. Of the 21,569 original candidates, 1,222 failed legacy exposure bins, 14 failed legacy own-history minimum, 1,257 lacked five same-team observations after the bounded count window, and 2,339 otherwise eligible forecasts lacked an explicit played result.

| Metric | Empirical | 90/10 mixture |
| --- | ---: | ---: |
| Mean CRPS | 0.785925 | 0.777934 |
| Full-population mean log loss | Infinite | 1.971635 |
| Infinite log losses | 2,933 | 0 |
| Mean log loss on 13,804 common finite pairs | 1.350503 | 1.346376 |
| Mean forecast P(SOG = 0), observed 24.2696% | 24.2819% | 24.5854% |
| Mean forecast P(SOG ≥ 5), observed 5.2518% | 5.2683% | 5.3050% |

Paired CRPS difference (mixture minus empirical) was −0.007991. The descriptive 95% whole-game bootstrap interval was [−0.008246, −0.007735] and the whole-date interval was [−0.008269, −0.007712]. Common-finite log loss difference was −0.004126, with game interval [−0.005015, −0.003217] and date interval [−0.005032, −0.003217]. Mean calibration errors grew slightly for both threshold events, especially zero. These development-exposed, within-sample exploratory intervals assume exchangeability of their resampled blocks. They do not account for serial dependence across blocks or establish future skill. No December 2 rows were used. The exact aggregate is in [population_result.json](population_result.json).
