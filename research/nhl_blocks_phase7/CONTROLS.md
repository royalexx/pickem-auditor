# Frozen NHL blocks component controls

Prespecified before scoring. Retain the model and eligibility from `9e3c62f`.
Use the untouched later period for this challenger, Jan. 6–Apr. 16, 2026,
from the same pinned warehouse files. Earlier dates supply inputs only.
Development scores ended Jan. 5. This is an event-date retrospective, with a
played-conditional estimand and no historical pregame availability claim.

- Same-mean Poisson uses the complete frozen Gamma–Poisson predictive mean.
  The contrast isolates its count-law dispersion on identical rows.
- Opponent-neutral Gamma–Poisson replaces the opponent ratio by one. The
  original opportunity modifier is sqrt(team ratio × opponent ratio), hence
  separable on the log scale. The team ratio, posterior role/rate, prior TOI
  and shape remain fixed. This isolates the modeled opponent component.
- Keep the empirical comparator for context and preserve explicit infinite
  loss. Report mean paired CRPS and log loss; zero and 3+ calibration use
  analytical probabilities. Whole-game and whole-date 95% intervals use
  1,000 paired block bootstrap replicates with seed 20261203, row-weighted.
  Separate intervals are descriptive and do not correct serial dependence.

```sh
python -m research.nhl_blocks_phase7.controls "$BLOCKS_FILE" "$SHOTS_FILE"
```

## Held-forward result

All four laws scored the same 22,018 played player-games across 644 games
and 81 dates. Of 27,728 prior-history candidates, 1,160 lacked minimum
history and 4,550 had no matching played outcome. A separate 1,237 played
source rows had no eligible matching prediction.

| Law | CRPS | Log loss | P(0) | P(3+) |
| --- | ---: | ---: | ---: | ---: |
| Frozen Gamma–Poisson | 0.446447 | 1.122043 | 52.54% | 7.10% |
| Same-mean Poisson | 0.446875 | 1.124968 | 51.32% | 6.66% |
| Opponent-neutral Gamma–Poisson | 0.447013 | 1.122864 | 52.40% | 7.16% |
| Empirical | 0.482892 | infinite | 51.44% | 6.80% |
| Observed | | | 51.66% | 6.60% |

Date-cluster 95% intervals for frozen model minus same-mean Poisson were
[-0.000561, -0.000285] for CRPS and [-0.003570, -0.002126] for log loss.
Against opponent-neutral, they were [-0.000787, -0.000344] and
[-0.001205, -0.000437]. Game-cluster intervals lead to the same sign for
all four contrasts. Both model components earned small proper-score gains
on this cohort. Same-mean Poisson had smaller aggregate errors at both
calibration thresholds. Empirical assigned zero mass to 2,152 outcomes.
On the other 19,866 pairs, frozen Gamma–Poisson log loss was 0.948755
versus 0.947981 for empirical.

Keep the frozen model as the research candidate with both components.
Defer promotion pending prospective played-conditional evidence. This
held-forward window uses the same archival source as development and
selects on matched play. These results do not measure roster coverage.
Full game- and date-cluster intervals are in `controls_result.json`.
