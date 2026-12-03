# NFL attempts, targets and carries tuning results

The [protocol](NFL_VOLUME_FAMILY_TUNING_PROTOCOL.md) was locked at `592fb13`. A 149-slate 2013–2015 calendar supplied 214 warmup team-games and matched calibration cohorts of 1,192 QB, 5,935 WR/TE, and 2,704 RB observations. Calibration preserved 95, 362 and 282 observed zeros, respectively, and recorded 1,486 unresolved WR/TE and 935 unresolved RB outcomes. The three CRPS winners were committed at `2f9ef908ffd912fce6d7328a6286f6dafdd11f25` before the decade replay. Their calibration CRPS values were 6.85944, 1.47681 and 2.95628.

The exposed 2016–2025 calendar covered 532 slates and 5,278 regular-season team-games. Below, each challenger and the named incumbent share that family's exact evaluation cohort. Width is the mean central 80% interval width.

| Family and frozen setting | Matched | CRPS, incumbent → tuned | Log loss, incumbent → tuned | Width, incumbent → tuned |
| --- | ---: | ---: | ---: | ---: |
| QB attempts, team shrink 18 / zero pooling 12 vs frozen team | 4,122 | 6.8474 → 6.9832 | 4.9523 → 3.6534 | 25.15 → 32.73 |
| WR/TE targets, denominator 12 vs recent-player | 22,878 | 1.4035 → 1.3958 | 2.2860 → 2.2929 | 5.13 → 5.03 |
| RB carries, symmetric share prior 4 vs recent-player | 10,011 | 2.8741 → 3.0098 | 3.4333 → 3.4578 | 7.03 → 7.48 |

**No promotion.** The QB tuned law overpredicted zeros (13.11% vs 9.02% observed) and also lost on both scoring metrics against the earlier frozen hurdle (CRPS 6.9728, log loss 3.6376). The WR/TE result improves CRPS and log loss over the rejected pool arm, with a small CRPS improvement and small log-loss deterioration versus recent-player. That is mixed shadow evidence. RB smoothing removed all 55 zero-mass outcomes from the rejected committee control. It still lost to recent-player on both proper scores and underpredicted volume by 1.25 carries on average versus 0.15 for the reference. Existing negative labels stay in force.

Using 1,000 paired league-week bootstrap replicates with seed 20261203, the descriptive 95% tuned-minus-incumbent CRPS intervals were [−0.0667, +0.3715] for QB attempts, [−0.0115, −0.0039] for WR/TE targets, and [+0.1102, +0.1640] for RB carries. Test cohorts retained 372, 1,520 and 770 observed zeros. The QB common-population requirement excluded 169 of the earlier frozen-team forecast rows. Of the 29,496 WR/TE and 13,534 RB candidate forecasts, 6,618 and 3,523 respectively did not have a qualifying observed-played count. The rejected QB opponent and frozen player-only controls remain in the score artifact.

Tuning forecast-chain tip `c6a39220e0721320ed5d3ca07383259df55f9047557e88d28067f7e8edf589c2`. Test forecast-chain tip `926891c5ba4c8b37571a68973a95f7b15cf27d93106fee14d368b1f56b711012`.

## Model cards and replay

| Tuned model | Opportunity and history | Opponent | Update and outcome |
| --- | --- | --- | --- |
| QB daily attempts hurdle | Mix last 12 eligible player starts and six team starter counts. Learn zero-attempt risk from prior presumed QB outcomes by continuity. | None. The rejected opponent model remains a control. | Update daily after embargo, reset the hurdle by season, and score actual attempts for the originally presumed QB. |
| WR/TE targets | Allocate a reconciled empirical target pool using prior player shares. Retain the residual and finite support. | None. | Use six available earlier-week team games, and score observed-played counts, including explicit zeros. |
| RB carries | Use two historical committee-state team rates and a regularized simplex including other RBs. | None. | Update from six earlier-week team games and score observed-played official RB carries, excluding other positions. |

```bash
python -m scripts.nfl_volume_family_tuning tune STATIC_NFLVERSE PRIVATE_TUNING_LOCKS
python -m scripts.nfl_volume_family_tuning test STATIC_NFLVERSE PRIVATE_TEST_LOCKS \
  --selection PRIVATE_TUNING_LOCKS/selection.json
```

The [calibration artifact](../validation/nfl_volume_family_initial_selection.json) and [decade report](../validation/nfl_volume_family_tuned_replay.json) retain source and code hashes, state hashes, daily eligibility and missingness, and weekly paired CRPS sufficient statistics. Forecasts and daily state locks are written before the separate scoring pass reads them. Both lock chains were read back. The data are static nflverse releases and the third-Toronto-day availability clock is reconstructed. The decade had already been viewed. Selection confidence stays unrated because the source has no authentic as-of lines or sides. WR/TE role entry remains coverage-only and was excluded from tuning. The separately tuned QB completions laws remain frozen. Twenty-nine focused tests passed.
