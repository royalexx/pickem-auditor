# NFL defensive tackle-credit source feasibility

**Use the existing native model.** P3-05's requested decomposition already exists in `scripts/nfl_tackle_snap_share.py` at `c36016c`. The native method predicts opponent offensive plays × player defensive snap share × credited tackles per defensive snap, with positional shrinkage and a fixed negative binomial count law. Its outcome-sealed 2025 pilot at `afa02ecbdb69e3fce9606d41dc1967760c4f8076` reported 2,616 forecasts and 1,837 observed-participation matches across 100 games. Those scores were on synthetic role lines. The separate native fixed-volume study documented worse results for the high-snap-share linebacker subgroup. This inventory does not turn either study into a new full-distribution longitudinal result.

## Exact static coverage

The weekly research label is the sum of `def_tackles_solo`, `def_tackles_with_assist`, and `def_tackle_assists`. nflfastR constructs these from distinct stat IDs 79, 80 and 82. No tackle-for-loss or sack field is added. This follows the native three-credit stat construction. It is the nflverse research label, with no assumed equivalence to commercial grading. [nflfastR aggregation code](https://github.com/nflverse/nflfastR/blob/master/R/calculate_stats.R) · [Weekly-stat dictionary](https://github.com/nflverse/nflfastR/blob/master/data-raw/nfl_stats_variables.json)

The locally available generic 2019 player extract lacks all three fields. The separate static [2019 defensive release](https://github.com/nflverse/nflverse-data/releases/download/player_stats/player_stats_def_2019.csv) supplies them. Its independently named `def_tackles` field differed from the selected sum in 5,037 of 8,286 compared defensive-position rows. It is not used. Linked positive defensive snaps mean observed defensive participation and do not establish the pregame dressed or active population. The inventory never imputes tackles from snap-only rows.

| Season | Qualified defender-games | Team-games with at least one qualified defender |
| --- | ---: | ---: |
| 2013 | 8,246 | 512 / 512 |
| 2014 | 8,489 | 512 / 512 |
| 2015 | 8,524 | 512 / 512 |
| 2016 | 8,543 | 512 / 512 |
| 2017 | 8,539 | 512 / 512 |
| 2018 | 8,467 | 512 / 512 |
| 2019 | 8,194 | 512 / 512 |
| 2020 | 8,598 | 512 / 512 |
| 2021 | 9,344 | 544 / 544 |
| 2022 | 9,149 | 542 / 542 |
| 2023 | 9,171 | 544 / 544 |
| 2024 | 9,273 | 544 / 544 |
| 2025 | 8,054 | 544 / 544 |

The 112,591 qualified defender-games included 4,474 explicit zero-credit rows with positive defensive snaps. Another 17,179 positive-snap rows had no matched weekly record in a native defender position. The exclusion ledger records 7,035 positive-credit rows with explicit zero defensive snaps and 255 where credits exceeded defensive snaps. These could reflect source scope or consistency differences, so they are excluded from this defensive-snap-compatible denominator. This inventory uses an unambiguous GSIS/PFR crosswalk and exact schedule binding. Its cohort is not asserted to reproduce the prior pilot's normalizer.

The local static input set lacks the native denominator of opponent offensive scrimmage plays reconstructed from qualifying play-by-play. Opponent weekly pass attempts + carries + sacks was tested strictly as a compatibility check. At least one observed player's defensive snaps exceeded it in 6,040 of 6,814 team-games. The proxy cannot replace the native denominator. Existing 2013–2015 and 2016–2025 labels are useful, but a new full-span native replay also needs a pinned official regular-season play-by-play extract for each season, processed with the existing native play classification and reconciled to PFR defensive snaps. The native coverage gate should account for rejected rows by season before opening a new tuning/test protocol. No duplicate model or replay was run here.

| Native model card | Description |
| --- | --- |
| Opportunity | Predict opposing offensive snaps and the fraction a defender plays. |
| History | Shrink prior player snap share and credits per snap toward observed positional peers. |
| Opponent | Opposing offense supplies volume. No implicit teammate availability adjustment from missing rows. |
| Updates and outcomes | Earlier completed games update the workload and credit estimates. Score explicitly observed three-credit defender outcomes. |

```bash
python -m scripts.nfl_defense_source_feasibility STATIC_NFLVERSE
```

The [inventory](../validation/nfl_defense_source_feasibility.json) pins source hashes and all per-season counters. The CLI reproduced it byte for byte. Twenty-eight tests passed, including the existing native model tests. The prior QB carry study remains frozen.
