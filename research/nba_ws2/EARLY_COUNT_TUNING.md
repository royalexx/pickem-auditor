# Early-only NBA count tuning and fixed decade evaluation

Selection protocol frozen before examining early count scores. Each stat starts from empty state at the first 2013–14 slate. Use only 2013–14 through 2015–16 snapshots and the existing fixed update rule, five-game histories, 60-day latest observed team eligibility, and the reconstructed two-Toronto-midnight availability embargo. Choose exactly one setting per stat across all eligible common played rows by mean discrete CRPS. Treat differences within 1e-10 as ties, preferring the existing value 1, then the smaller remaining setting. Keep all denominator and excluded calendar gaps.

| Market | Fixed grid | Mechanism |
| --- | --- | --- |
| Assists | Pool weights 1, 0.5, 0 | Average the existing equal-weight team-rate mixture with its same-mean single Poisson. Changing the weight preserves the mean. |
| Rebounds | Pool weights 1, 0.5, 0 | Same interpolation on the existing independent combined-team rebound marginal. It makes no claim to allocate a shared pool. |
| Points | NB excess-variance multipliers 1, 0.5, 1.5 | Scale the extra-Poisson variance of the existing matched-moment NB while holding the mean fixed. Preserve its Poisson limit. |

Commit and publish the chosen settings and early input/forecast hashes before generating or scoring any selected-law decade forecasts. Use the already verified frozen 2016–17 through 2025–26 forecast streams as the prior-only feature source. Their state, game, candidate, outcome join, and cutoff stay fixed. The decade has been viewed by earlier studies, so this is a locked retrospective comparison. Never reselect on decade losses. The decade check uses one selected law per stat beside all existing fixed comparators, with same-row metrics for prioritized comparisons: selected versus existing default, assist/rebound pool versus same-mean Poisson, normalized rebound versus standalone pool, role adjustment versus normalized, points paired versus default NB, and crossed versus paired.

Use tail events of at least 8 assists, 12 rebounds, and 25 points, inherited from the original mechanism studies. Report zero/tail probability and Brier, interval coverage and width, count CRPS and structural infinite log loss with common finite log loss for comparisons. Report matched appearances, games, dates, game wins and a descriptive 95% paired date-block bootstrap interval on mean CRPS difference using 1,000 draws and fixed seed 20261203. Keep the existing 2016–17/2017–18 missing-game and reconstructed date/clock limitations. The unobserved target roster and original contract side/line remain unavailable. No minutes or NHL evaluation is in this protocol.

## Locked early selection

Published `9117499472be0129513bb54fcde693a612d2b52b` before starting decade scoring. The early sample used 3,689 games with played boxes. A separate final calendar recorded one additional initialization game with no matching played box. [Coverage](EARLY_STATIC_COVERAGE.json) · [Selected settings, exact early scores, and source hashes](EARLY_COUNT_SELECTION.json)

| Market | Matched appearances | CRPS at grid settings | Locked setting |
| --- | ---: | --- | ---: |
| Assists | 71,046 | 1: 0.87551, 0.5: 0.87683, 0: 0.87871 | 1 |
| Rebounds | 70,998 | 1: 1.43170, 0.5: 1.43354, 0: 1.43552 | 1 |
| Points | 71,046 | 1: 3.25210, 0.5: 3.30014, 1.5: 3.22842 | 1.5 |

The decade stage verifies the earlier prior-only artifact's uncompressed SHA-256, writes every named selected-law forecast to a private immutable file, and verifies its hash before opening decade outcome rows for scoring. The tuned forecast carries the prior state hash, date, game, player and team, and keeps abstentions and null confidence. It keeps the entire Poisson mixture or NB law and evaluates the CDF on a numerical CRPS grid with a checked upper-tail tolerance of `1e-12`. No synthetic contract line enters selection or evaluation.

See the [original model cards](SEQUENTIAL_MODEL_CARDS.json) for the fixed reference features and outcome definitions. The selected assist and rebound arms use the same count and team-pool features as their defaults. The selected points arm uses the default NB's historical player mean and nested rate variance, and multiplies only its extra-Poisson variance by 1.5. The normalized and role-adjusted rebound arms and crossed and paired points controls remain distinct.

Reproduce each stat using the prior archive and a new private output path:

```bash
python -m research.nba_ws2.early_count_tuning select ROOT points PRIVATE_EARLY_FORECAST.gz
python -m research.nba_ws2.early_count_tuning evaluate ROOT points PRIVATE_PRIOR_DECADE.gz \
  --selection research/nba_ws2/EARLY_COUNT_SELECTION.json \
  --prior-result research/nba_ws2/NBA_EXPANDED_REPLAY_RESULTS.json \
  --selected-output PRIVATE_SELECTED_DECADE.gz
```

## Decade comparison

The test spans 11,977 regular-season games with played boxes from 2016–17 through 2025–26 and 254,131 observed played stat rows per market. The candidate universe came from previous played boxes. Unmatched projected appearances do not establish DNP status. The fixed filters excluded the NBA Cup finals and exhibitions and retained the two missing boxes in the calendar coverage ledger. Two Toronto midnights are a reconstructed settlement embargo. There are no authentic as-of offers or confidence ranks.

- **Assists.** The early choice reproduced the fixed pool exactly. Against the same-mean Poisson it improved CRPS by 0.00314 (paired date-block interval −0.00328 to −0.00300) on 234,060 appearances and won 7,774 of 11,765 matched games. Log loss, zero Brier and 8+ assist Brier all improved. Mean predicted zero probability remained below observed zero frequency (23.93% versus 24.73%) and mean 8+ probability above observed frequency (5.70% versus 5.38%).
- **Rebounds.** The early choice reproduced the fixed standalone pool exactly. Against the same-mean Poisson it improved CRPS by 0.00349 (−0.00358 to −0.00340) on 233,958 appearances and won 9,406 of 11,752 matched games. Normalized allocation improved CRPS by 0.00628 on its narrower 207,802-row pairing while worsening log loss and winning only 4,675 of 11,752 paired games. The role-adjusted variant raised CRPS by 0.01287 against normalization.
- **Points.** The locked 1.5× excess-variance setting beat the original NB by 0.02635 CRPS (−0.02703 to −0.02572) and won 9,205 of 11,765 paired games on 234,060 appearances. Common-finite log loss improved from 3.30986 to 3.23399. Both NB settings had 311 structural infinite-loss rows. Zero and 25+ Brier improved, with the mean 25+ forecast moving from 7.42% to 7.93% against 7.88% observed. Mean predicted zero remained below the observed 9.65% (6.03% with tuning, up from 4.96%). Central coverage rose from 78.53% to 82.10%, with intervals 1.41 points wider. The original paired mixture improved CRPS against the original NB by just 0.00256 and worsened common-finite log loss. The early-selected NB is the strongest points arm in this retrospective comparison.

Date-block intervals describe historical paired differences and do not establish prospective calibration. Thirty focused tests passed. The sole rerun corrected JSON serialization of paired game counts, with identical SHA-256 digests for all three selected forecast streams. [Exact metrics for all arms, game outcomes, source hashes, and score denominators](EARLY_COUNT_DECADE_RESULTS.json)
