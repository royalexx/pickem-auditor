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
