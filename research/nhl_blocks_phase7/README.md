# Phase 7 NHL blocked shots · prior-exposure Gamma–Poisson

Prespecified development comparison under PA-V25-MASTER-2026-11-09 v1.1.
The historical context challenger already specifies a PBP-attempt architecture.
This bounded alternative uses static box scores and a narrower declared proxy.
Its estimand is full-game official blocked shots conditional on a played skater
with an explicit stat, with positive TOI. No DNP or missing player maps to zero.
The rule produces a sampling zero through the count law and leaves participation
and any structural zero mechanism unestimated.

Use the 2025 NHL paired blocked-shots and shots-on-goal warehouse files at
`97a8bb566826afe5a3e5a7b8c632043d8a1dca24`. Use Oct. 7–Nov. 6, 2025 as
lead-in, then evaluate Nov. 7, 2025–Jan. 5, 2026 inclusive. Build candidates
from histories for the most recent team and F/D role within 21 days. Require
at least five of the latest eight appearances in that same team and role and
five earlier games each for team and opponent. Both laws see the same count
history and score the same matched played rows. Use only earlier dates and
apply updates after a whole date, with no target SOG, blocks or TOI inputs.
This is a retrospective event-date reproduction without certified historical
source availability or a confirmed roster forecast.

The reference is the equal-weight empirical histogram of those prior counts.
The challenger pools a Gamma prior at the season-to-date off-player F/D
blocked-shots-per-minute rate, with 60 pseudo-minutes. Add the player's
past blocks and minutes to get posterior shape and rate. Project exposure
from median prior TOI. Multiply by the geometric mean of the past team
block-volume ratio and the past opponent pressure ratio. Team and opponent
use their latest ten games, with ten pseudo-games at their prior league
means. Pressure is opponent skater SOG plus shots blocked by their opponents.
It excludes missed attempts and does not represent total shot attempts.
The fixed constants are engineering settings, with no outcome-based tuning.
Score CRPS, log loss and calibration at zero and at three-plus blocks.

## Result and offline reproduction

The comparison was committed at `d7d226e` before scoring. The pinned archive
produced **15,152 matched played skater-games, 440 games and 56 dates**.
Of 19,403 prior-history candidates, 1,113 lacked sufficient histories and
3,138 lacked a matched played result. A separate 687 explicit played
rows had no eligible matched prediction.

| Metric | Empirical | Gamma–Poisson |
|---|---:|---:|
| CRPS | 0.498082 | 0.460451 |
| All-pair log loss | Infinite | 1.144183 |
| Infinite log losses | 1,583 | 0 |
| Log loss on 13,569 common finite pairs | 0.951705 | 0.959140 |
| Mean predicted zero, observed 50.90% | 50.50% | 51.23% |
| Mean predicted 3+, observed 7.79% | 7.89% | 7.87% |

The CRPS difference is −0.037631. Providing positive count support removes
infinite loss in this cohort, while log loss is 0.007435 higher on pairs
already supported by the empirical law. The comparison combines pooling,
exposure and matchup effects. It cannot attribute the observed difference
to the matchup component. This development window supplies no prospective
or roster-coverage claim.

Extract `data/bayesian_warehouse/populations/nhl/blocked_shots/2025.jsonl.gz`
and `data/bayesian_warehouse/populations/nhl/shots_on_goal/2025.jsonl.gz`
from the pinned Git data revision above. The entry point checks both file
digests and reads them locally.

```sh
python -m research.nhl_blocks_phase7.replay "$BLOCKS_FILE" "$SHOTS_FILE"
python -m pytest -q tests/test_nhl_blocks_phase7.py
```

The exact aggregate is in [result.json](result.json).
