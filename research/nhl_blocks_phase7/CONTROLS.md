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
